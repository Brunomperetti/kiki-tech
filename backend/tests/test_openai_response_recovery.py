"""Reconstructed contracts, NOT authentic Turrón/Ultraflex provider responses."""
# ruff: noqa: F811
import json
from copy import deepcopy
import pytest
from sqlalchemy.orm import Session
from sqlalchemy import select
from app.database.models import CatalogSnapshot
from app.services.documental.source_intake_storage import SourceIntakeJob
from test_openai_web_research import response, valid, IDENTITY, URL, OTHER, web, workflow, new_flow, IDENT, now, engine, config  # noqa: F401


def mutate(raw, **changes):
    content = raw["output"][1]["content"][0]
    data, _ = json.JSONDecoder().raw_decode(content["text"], content["text"].index("{"))
    data.update(changes)
    content.update(text="```json\n" + json.dumps(data, ensure_ascii=False) + "\n```", annotations=[])
    return raw


@pytest.mark.parametrize("missing", [{"brand": "Fuente del fabricante pendiente", "nutrition": {"status": "pending"}}, None, 42, "certificaciones", [None, "marca", {}]])
def test_secondary_missing_never_discards_cited_fields(missing):
    result = valid(mutate(response(), missing=missing))
    assert result["fields"]["description"]["citations"] == [URL, OTHER]
    assert all(isinstance(row, str) for row in result["missing"])
    assert result["automatic_approvals"] == 0


def test_bad_technical_shape_is_diagnostic_not_commercial_evidence():
    result = valid(mutate(response(), technical_candidates=["nutrición no comprobada"]))
    assert result["fields"] and result["normalization_warnings"]
    assert not result["held_claims"]


def test_contradiction_dictionary_normalizes_but_identity_stays_blocked():
    result = valid(mutate(response(), contradictions={"description": "Dos textos diferentes"}))
    assert "description" not in result["fields"] and "title" in result["fields"]
    for value in ({"ean": "Código diferente"}, {"presentation": "pack x2"}, {"brand": "Otra marca"}, ["sin formato"]):
        with pytest.raises(web.WebResearchError):
            valid(mutate(response(), contradictions=value))


def test_explicit_aliases_and_tag_array_preserve_full_reference_and_original_spans():
    raw = response(fields={"long_description": {"text": "Mix de semillas para ensaladas y sopas. Presentación de 250 g.", "citations": [URL]}, "tags": {"text": ["semillas", "ensaladas"], "citations": [URL]}})
    result = valid(raw)
    assert result["fields"]["description"]["citation_kind"] == "NATIVE_URL_CITATION"
    assert result["fields"]["seo_keywords"]["value"] == "semillas, ensaladas"
    assert result["fields"]["description"]["reference_matches"]


def test_alias_collision_does_not_choose_a_value_silently():
    raw = response(fields={"description": {"text": "Mix de semillas para ensaladas.", "citations": [URL]}, "long_description": {"text": "Mix de semillas para sopas.", "citations": [URL]}})
    result = valid(raw)
    assert not result["fields"] and len(result["held_fields"]) == 2


def test_supermarket_is_excluded_even_when_provider_consulted_it():
    url = "https://www.carrefour.com.ar/mix-250g/p"
    raw = mutate(response(), fields={"description": {"text": "Mix de semillas para ensaladas.", "citations": [url]}})
    raw["output"][0]["action"]["sources"].append({"url": url})
    result = valid(raw)
    assert not result["fields"] and result["excluded_sources"] == [url]
    assert url in result["sources_consulted"]
    assert "supermercado" in result["held_fields"][0]["reason"]
    raw["output"][0]["action"]["sources"] = [{"url": url}]
    assert not valid(raw)["fields"]


def test_current_content_policy_does_not_skip_new_normalization():
    result = valid(response())
    result.pop("normalization_policy")
    result["fields"] = {"brand": {"value": "No reutilizar una proyección antigua"}}
    refreshed = web.revalidate_content(result, IDENTITY)
    assert "brand" not in refreshed["fields"] and "description" in refreshed["fields"]
    assert refreshed["researched_at"] == result["researched_at"]


@pytest.mark.parametrize("failure", ["OPENAI_RESEARCH_REJECTED", "OPENAI_INVALID_FIELDS", None])
def test_offline_recovery_preserves_receipt_and_never_schedules_paid_copy(engine, config, monkeypatch, failure):
    with Session(engine) as db:
        flow, job = new_flow(db)
        stored = db.get(SourceIntakeJob, job["id"])
        rows = deepcopy(stored.items)
        rows[0]["automation"]["commercial_flow"]["editorial_pipeline"] = True
        raw = mutate(response(), missing={"brand": "Pendiente"})
        original = {"state": "FAILED" if failure else "COMPLETED", "failure": {"code": failure} if failure else None, "model": "gpt-4.1-mini", "job_id": job["id"], "ecomm_id": IDENT, "identity": rows[0]["expected_identity_v2"], "provider_response_id": raw["id"], "provider_trace": web.diagnostic_trace(raw), "usage_reported": web.reported_usage(raw), "finished_at": now().isoformat(), "cost": {"usd": None, "kind": "UNKNOWN"}}
        key = "OAIWEB:recovery-synthetic"
        db.add(CatalogSnapshot(source=key, payload=[original]))
        rows[0].update(state="BLOCKED")
        rows[0]["automation"].update(openai_attempt=key, openai_diagnostic={"synthetic": True})
        flow.service.queue._update(stored, rows, "SYNTHETIC_RESPONSE")
        monkeypatch.setattr(web, "call", lambda *_: pytest.fail("Paid call forbidden"))
        recovered = workflow.revalidate_stored(flow, job["id"], IDENT, stored.revision)
        row = recovered["items"][0]
        assert row["state"] == "ALREADY_PRESENT"
        assert row["automation"]["editorial"]["state"] == "RECOVERED_CANDIDATES"
        assert row["automation"]["openai_research"]["fields"]
        receipt = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == key)).payload[0]
        assert {k: v for k, v in receipt.items() if k != "validation_history"} == original
        assert receipt["validation_history"][0]["new_paid_requests"] == 0
        assert workflow.revalidate_stored(flow, job["id"], IDENT, stored.revision)["revision"] == recovered["revision"]


@pytest.mark.parametrize("code,status", [("OPENAI_RESULT_UNCERTAIN", "completed"), ("OPENAI_HTTP_429", "completed"), ("OPENAI_RESEARCH_REJECTED", "incomplete")])
def test_replay_does_not_reconstruct_incomplete_or_uncertain_results(code, status):
    assert not workflow.replayable({"failure": {"code": code}, "provider_trace": {"provider_status": status, "generated_content": ["{}"]}})


def test_candidate_keywords_use_their_own_cited_fragments_without_weakening_approved_mode():
    from app.services.documental import evidence_ai
    candidate = {"id": "tags:0", "field": "seo_keywords", "value": "semillas, ensaladas", "state": "CANDIDATE", "verified": False}
    output = {"seo_keywords": {"text": "semillas, ensaladas", "evidence_ids": ["tags:0"]}}
    assert evidence_ai.validate_candidates(output, [candidate])["seo_keywords"]["value"] == "semillas, ensaladas"
    with pytest.raises(ValueError):
        evidence_ai.validate(output, [candidate])
    with pytest.raises(ValueError):
        evidence_ai.validate_candidates({"seo_keywords": {"text": "orgánico", "evidence_ids": ["tags:0"]}}, [candidate])


@pytest.mark.parametrize("changed_reference", [False, True])
def test_reuse_saved_copy_keeps_identical_support_without_another_paid_call(engine, config, monkeypatch, changed_reference):
    from app.services.documental import automatic_editorial as editorial
    from test_automatic_editorial import rewrite
    with Session(engine) as db:
        flow, job = new_flow(db)
        stored = db.get(SourceIntakeJob, job["id"])
        rows = deepcopy(stored.items)
        rows[0]["automation"]["commercial_flow"]["editorial_pipeline"] = True
        flow.service.queue._update(stored, rows, "SYNTHETIC_PIPELINE")
        research = workflow.step(flow.service, job["id"], stored.revision, client=lambda identity, cfg: response(identity))
        copied = editorial.step(flow.service, job["id"], research["revision"], client=rewrite)
        original = copied["items"][0]["automation"]["editorial"]
        assert original["state"] == "COMPLETED"
        if changed_reference:
            attempt_key = copied["items"][0]["automation"]["openai_attempt"]
            attempt = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == attempt_key))
            body = deepcopy(attempt.payload[0])
            raw_content = body["provider_trace"]["generated_content"][0]
            data = json.loads(raw_content)
            data["fields"]["description"]["citations"] = [OTHER]
            body["provider_trace"]["generated_content"] = [json.dumps(data)]
            body["provider_trace"]["native_annotations"] = []
            attempt.payload = [body]
            db.commit()
        monkeypatch.setattr(web, "call", lambda *_: pytest.fail("Paid research forbidden"))
        monkeypatch.setattr(editorial.evidence_ai, "call_openai", lambda *_: pytest.fail("Paid copy forbidden"))
        replayed = workflow.revalidate_stored(flow, job["id"], IDENT, copied["revision"])
        assert replayed["items"][0]["automation"]["openai_research"]["synthetic"]
        assert replayed["items"][0]["automation"]["openai_research"]["researched_at"] == research["items"][0]["automation"]["openai_research"]["researched_at"]
        copy = replayed["items"][0]["automation"]["editorial"]
        assert copy["state"] == "COMPLETED" and copy["revalidated_from_stored"]
        if changed_reference:
            assert not copy["fields"]["description"].get("editorial_candidate")
            assert copy["fields"]["description"]["citations"] == [OTHER]
        else:
            assert copy["fields"]["description"]["value"] == original["fields"]["description"]["value"]
        assert copy["usage"] == original["usage"]


@pytest.mark.parametrize("name,ean,brand,presentation", [("Turrón de Alicante El Antiguo", "8410771100649", "El Antiguo", "150 g"), ("Ultraflex", "7795371459443", None, "Presentación pendiente")])
def test_reported_product_contract_reconstruction_is_explicitly_synthetic(name, ean, brand, presentation):
    # Identity supplied by the user; text below is a format fixture, not source research.
    identity = {**IDENTITY, "product_name": name, "brand": brand, "gtin": ean, "variant_description": presentation}
    raw = response(identity, fields={"title": {"text": name, "citations": [URL]}, "brand": {"text": "Pendiente", "citations": [URL]}})
    fixture_url = "https://manufacturer.example.org/reconstructed-contract"
    raw["output"][0]["action"]["sources"] = [{"url": fixture_url}]
    raw = mutate(raw, fields={"title": {"text": name, "citations": [fixture_url]}, "brand": {"text": "Pendiente", "citations": [fixture_url]}})
    result = valid(mutate(raw, missing={"brand": "Sin campo comercial citado", "seo": "Requiere redacción respaldada"}), identity)
    assert result["fields"]["title"]["value"] == name
    assert "brand" not in result["fields"]
    assert not result["identity_validation"]["model_ean_is_independent_verification"]
    assert not result["facts_verified"]



def test_cache_consuming_batch_cannot_offer_or_replay_original_batch_receipt(engine, config, monkeypatch):
    from test_openai_web_research import execute
    from app.services.commercial_cards import cards
    with Session(engine) as db:
        origin, first = new_flow(db)
        execute(origin, first)
        consumer, second = new_flow(db)
        def forbidden(*_):
            pytest.fail("Cache/revalidation must not make paid calls")
        monkeypatch.setattr(web, "call", forbidden)
        cached = execute(consumer, second, forbidden)
        attempt = cached["items"][0]["automation"]["openai_attempt"]
        record = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == attempt))
        original = deepcopy(record.payload[0])
        assert original["job_id"] == first["id"] != second["id"]
        assert cached["items"][0]["automation"]["openai_cache_reused"]
        before_origin = cards(origin, first["id"])["items"][0]
        before_consumer = cards(consumer, second["id"])["items"][0]
        assert before_origin["web_research"]["stored_response_reprocess_available"]
        assert not before_consumer["web_research"]["stored_response_reprocess_available"]
        assert before_consumer["web_proposals"]  # Reuse still supports ordinary human review.
        assert not before_consumer["approved"]
        # Interrupted-process recovery must not erase cache provenance and
        # re-expose the action for the original job's receipt.
        recovered_row = deepcopy(db.get(SourceIntakeJob, second["id"]).items[0])
        workflow.recover_row(db, recovered_row)
        assert recovered_row["state"] == "ALREADY_PRESENT"
        assert recovered_row["automation"]["openai_cache_reused"]
        assert not workflow.proposals(recovered_row, original["identity"])[1]["stored_response_reprocess_available"]
        with pytest.raises(ValueError, match="no pertenece"):
            workflow.revalidate_stored(consumer, second["id"], IDENT, cached["revision"])
        db.rollback()
        assert db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == attempt)).payload[0] == original
        assert consumer.detail(second["id"])["revision"] == cached["revision"]
        # Only the original batch can audit replay; it stays offline/idempotent.
        revision = origin.detail(first["id"])["revision"]
        recovered = workflow.revalidate_stored(origin, first["id"], IDENT, revision)
        assert recovered["items"][0]["automation"]["openai_research"]["fields"]
        receipt = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == attempt)).payload[0]
        assert len(receipt["validation_history"]) == 1
        event = receipt["validation_history"][0]
        assert event["new_paid_requests"] == event["network_requests"] == 0
        assert {k: v for k, v in receipt.items() if k != "validation_history"} == original
        assert not cards(consumer, second["id"])["items"][0]["web_research"]["stored_response_reprocess_available"]
        assert not cards(origin, first["id"])["items"][0]["web_research"]["stored_response_reprocess_available"]
        assert workflow.revalidate_stored(origin, first["id"], IDENT, revision)["revision"] == recovered["revision"]
