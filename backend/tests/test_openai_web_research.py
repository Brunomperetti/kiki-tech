"""Offline Responses transport, native citations, durable costs and human review."""
from copy import deepcopy
from datetime import timedelta
import json
from uuid import uuid4
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.database.models import CatalogSnapshot
from app.services.documental import openai_web_research as web
from app.services.documental import openai_research_workflow as workflow
from app.services.documental.storage import Document, Dossier
from app.services.documental.source_intake_storage import SourceIntakeJob
from app.services.documental.source_intake_queue import now
from app.services.commercial_flow import CommercialFlow
from app.services.commercial_cards import cards, approve
from app.services.ecomm_api_product_workspace_service import EcommApiProductWorkspace
from test_stage3_pipeline import engine as _engine, USER
from test_documental_complete_draft_flow import IDENT

URL = "https://manufacturer.example.org/products/mix-250g"
OTHER = "https://specialist.example.org/products/mix-250g"
IDENTITY = {"ecomm_id": IDENT, "product_name": "Mix Ensaladas y Sopas", "variant_description": "250 g", "gtin": None, "barcode": None, "is_combo": False, "parent_is_combo": False}


def response(source=IDENTITY, fields=None, **extra):
    identity = source
    data = {"identity": {"name": identity["product_name"], "presentation": identity.get("variant_description") or "250 g", "gtin": identity.get("gtin"), "brand": None},
            "fields": fields or {"title": {"text": "Mix Ensaladas y Sopas · 250 g", "citations": [URL]}, "description": {"text": "Mix de semillas para ensaladas y sopas. Presentación de 250 g.", "citations": [URL, OTHER]}, "seo_title": {"text": "Mix para ensaladas y sopas 250 g", "citations": [URL]}},
            "contradictions": [], "missing": ["ingredientes", "certificaciones"]}
    data.update(extra)
    text = json.dumps(data, ensure_ascii=False)
    annotations = []
    for key, row in data["fields"].items():
        if not isinstance(row, dict):
            continue
        start = text.index('"' + key + '"', text.index('"fields"'))
        for url in row.get("citations", []):
            index = text.index(url, start)
            annotations.append({"type": "url_citation", "start_index": index, "end_index": index + len(url), "url": url, "title": "Synthetic product source"})
    return {"id": "resp_synthetic_" + uuid4().hex, "status": "completed", "model": "gpt-4.1-mini", "usage": {"input_tokens": 2500, "output_tokens": 900, "total_tokens": 3400, "input_tokens_details": {"cached_tokens": 0}},
            "output": [{"id": "ws_synthetic", "type": "web_search_call", "status": "completed", "action": {"type": "search", "queries": ["Synthetic mix 250g"], "sources": [{"type": "url", "url": URL}, {"type": "url", "url": OTHER}]}}, {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text, "annotations": annotations}]}]}


def valid(raw, identity=IDENTITY):
    return web.validate_response(raw, identity, expected_model="gpt-4.1-mini", max_tool_calls=4)


@pytest.fixture
def engine(tmp_path, monkeypatch):
    yield from _engine.__wrapped__(tmp_path, monkeypatch)


@pytest.fixture
def config(monkeypatch):
    cfg = Settings(_env_file=None, database_url="sqlite:////tmp/openai-fixture-never-production.db", kiki_ai_enabled=True, kiki_ai_api_key="SYNTHETIC-NOT-A-KEY", kiki_openai_research_enabled=True, kiki_editorial_executor_enabled=True, tiendanube_store_id="123")
    import app.services.commercial_flow as flow
    import app.services.commercial_cards as card_module
    monkeypatch.setattr(workflow, "get_settings", lambda: cfg)
    monkeypatch.setattr(flow, "get_settings", lambda: cfg)
    monkeypatch.setattr(card_module, "get_settings", lambda: cfg)
    return cfg


def new_flow(db):
    flow = CommercialFlow(db, USER)
    report = flow.create(str(uuid4()), [IDENT], background=False, simple=True, research_provider=web.PROVIDER)
    return flow, report


def execute(flow, job, fn=None):
    fn = fn or (lambda identity, cfg: response(identity))
    return workflow.step(flow.service, job["id"], job["revision"], client=fn)


def test_native_web_search_and_citations_are_required_not_model_urls():
    original = response()
    result = valid(original)
    assert result["fields"]["description"]["citations"] == [URL, OTHER]
    assert result["usage"]["search_calls"] == 1
    assert not result["original_archived"] and not result["facts_verified"]
    for change, code in [(lambda r: r.update(output=r["output"][1:]), "WEB_NOT_EXECUTED"),
                         (lambda r: r["output"][0]["action"].update(sources=[]), "NO_SEARCH_SOURCES"),
                         (lambda r: r.update(status="incomplete"), "INCOMPLETE")]:
        raw = deepcopy(original); change(raw)
        with pytest.raises(web.WebResearchError, match=".") as error:
            valid(raw)
        assert code in error.value.code


def test_citation_from_another_field_does_not_back_a_claim():
    raw = response()
    raw["output"][1]["content"][0]["annotations"] = raw["output"][1]["content"][0]["annotations"][:1]
    result = valid(raw)
    assert set(result["fields"]) == {"title"}
    assert {r["field"] for r in result["held_fields"]} == {"description", "seo_title"}


def test_brand_and_presentation_citations_are_scoped_to_fields_not_identity():
    fields = {"brand": {"text": "Marca ensayo", "citations": [URL]},
              "presentation": {"text": "250 g", "citations": [OTHER]}}
    result = valid(response(fields=fields))
    assert result["fields"]["brand"]["value"] == "Marca ensayo"
    assert result["fields"]["presentation"]["value"] == "250 g"
    assert not result["held_fields"]


def test_identity_annotation_cannot_be_borrowed_by_brand_field():
    raw = response(fields={"brand": {"text": "Marca ensayo", "citations": [URL]}},
                   identity={"name": IDENTITY["product_name"], "brand": URL, "presentation": "250 g", "gtin": None})
    message = raw["output"][1]["content"][0]
    start = message["text"].index(URL)
    message["annotations"][0].update(start_index=start, end_index=start + len(URL))
    result = valid(raw)
    assert "brand" not in result["fields"]
    assert result["held_fields"][0]["field"] == "brand"


@pytest.mark.parametrize("claim", ["Sin gluten", "Ingredientes: cacao", "Mejora la salud", "Dosis diaria: 20 g", "Sodio: 50mg", "Certificado orgánico"])
def test_critical_claims_never_bypass_stronger_evidence(claim):
    result = valid(response(fields={"description": {"text": claim, "citations": [URL]}}))
    assert not result["fields"] and result["held_fields"]


@pytest.mark.parametrize("field", ["ingredients", "allergens", "nutrition", "proposed_gtin", "media", "price", "stock"])
def test_critical_and_external_fields_are_held(field):
    result = valid(response(fields={field: {"text": "Synthetic candidate", "citations": [URL]}}))
    assert not result["fields"]


def test_wrong_product_pack_or_gtin_blocks_the_response():
    for change in [{"gtin": "7798290581059"}, {"presentation": "pack x2 250 g"}, {"name": "Otro producto chocolate 500 g", "presentation": "500 g"}]:
        identity = {**IDENTITY, "gtin": "7795371459443"}
        raw = response(identity)
        text = json.loads(raw["output"][1]["content"][0]["text"])
        # Regenerate to preserve exact native offsets after changing identity.
        raw = response(identity, identity={**text["identity"], **change})
        with pytest.raises(web.WebResearchError):
            valid(raw, identity)


@pytest.mark.parametrize("url", ["http://example.org/a", "https://127.0.0.1/a", "https://[::1]/a", "https://x.local/a", "https://user:secret@example.org/a", "https://example.org:bad/a", "https://example.org:444/a", "javascript:alert(1)"])
def test_private_unsafe_or_credentialed_citations_are_rejected(url):
    assert not web.public_url(url)


def test_actual_metering_is_not_fabricated_usd_or_a_billing_cap():
    usage = valid(response())["usage"]
    assert web.cost(usage, {}, model="gpt-4.1-mini")["usd"] is None
    prices = {"model": "gpt-4.1-mini", "source": "https://developers.openai.com/api/docs/pricing", "checked_at": "SYNTHETIC-TARIFF-NOT-CURRENT", "input_per_million": "0.4", "output_per_million": "1.6", "web_search_per_thousand": "10", "additional_search_input_tokens_per_call": 0}
    calculated = web.cost(usage, prices, model="gpt-4.1-mini")
    assert calculated["usd"] == "0.012440" and not calculated["invoice_verified"]
    assert web.cost({}, prices, model="gpt-4.1-mini")["usd"] is None


def test_transport_one_post_required_search_limits_no_redirect_or_secrets_in_input(monkeypatch, config):
    seen = []
    class Reply:
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def read(self, count): return json.dumps(response()).encode()
    class Opener:
        def open(self, request, timeout):
            seen.append(request)
            assert timeout == 90
            return Reply()
    monkeypatch.setattr(web, "build_opener", lambda handler: Opener())
    web.call(IDENTITY, config)
    assert len(seen) == 1 and seen[0].method == "POST" and seen[0].full_url == "https://api.openai.com/v1/responses"
    payload = json.loads(seen[0].data)
    assert payload["tool_choice"] == "required" and payload["tools"][0]["external_web_access"]
    assert payload["max_tool_calls"] == 4 and payload["max_output_tokens"] == 5000 and not payload["store"]
    assert IDENT not in payload["input"] and config.kiki_ai_api_key not in payload["input"]
    assert web.NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil.example.org") is None


def test_complete_review_save_recover_without_fake_originals_or_fact_approvals(engine, config):
    with Session(engine) as db:
        before_docs = db.scalar(select(func.count()).select_from(Document))
        flow, job = new_flow(db)
        result = execute(flow, job)
        assert flow.detail(job["id"])["search_daily_limit"] is None
        assert flow.detail(job["id"])["openai_limits"]["daily_responses"] == 50
        assert result["coverage"]["documents_recorded"] == 0
        assert result["coverage"]["without_recorded_document"] == 1
        before = cards(flow, job["id"])["items"][0]
        assert before["web_research"] and not before["approved"]
        assert before["changes"]["description"]["citations"]
        decisions = {"ecomm_id": IDENT, "expected_fingerprint": before["fingerprint"], "fields": {k: v["value"] for k, v in before["changes"].items()}, "reason": "SYNTHETIC human review of cited ordinary content; no official facts or media rights."}
        saved = approve(flow, job["id"], [decisions])
        assert saved["items"][0]["state"] == "SAVED_DRAFT", saved
        current = EcommApiProductWorkspace(db).get(IDENT)
        assert "Mix de semillas" in current["fields"]["description"]
        assert any(r["url"] == URL and not r["verified"] for r in current["fields"]["sources"])
        assert db.scalar(select(func.count()).select_from(Document)) == before_docs
        assert not any(f["state"] == "APPROVED" for f in db.get(Dossier, IDENT).facts)
        record = db.get(SourceIntakeJob, job["id"])
        approval = record.items[0]["automation"]["commercial_flow"]["card_approval"]
        assert approval["web_field_decisions"]["description"]["verified_documentary_fact"] is False
        assert approval["field_decisions"]["description"]["origin"] == "WEB_CITED_HUMAN_REVIEWED"
    with Session(engine) as db:
        row = cards(CommercialFlow(db, USER), job["id"])["items"][0]
        assert row["approved"] and row["fields"]["description"] == current["fields"]["description"]


def test_cache_reuses_exact_identity_not_approvals_and_no_tavily_quota(engine, config):
    with Session(engine) as db:
        flow, job = new_flow(db); execute(flow, job)
        later, another = new_flow(db)
        def forbidden(*_): raise AssertionError("No paid retry/cache miss allowed")
        result = execute(later, another, forbidden)
        assert result["items"][0]["automation"]["openai_cache_reused"]
        assert not cards(later, another["id"])["items"][0]["approved"]
        receipts = list(db.scalars(select(CatalogSnapshot).where(CatalogSnapshot.source.startswith("OAIWEB:"))))
        assert len(receipts) == 1
        assert db.get(SourceIntakeJob, job["id"]).items[0]["automation"]["search_requests"] == 0


def test_unknown_result_consumes_own_quota_and_never_retries_after_recovery(engine, config):
    with Session(engine) as db:
        flow, job = new_flow(db)
        calls = []
        def broken(*_): calls.append(1); raise TimeoutError("A secret must not be logged")
        done = execute(flow, job, broken)
        assert done["items"][0]["state"] == "BLOCKED" and len(calls) == 1
        assert not done["items"][0]["processing"]["retryable"]
        stored = db.get(SourceIntakeJob, job["id"])
        rows = deepcopy(stored.items); rows[0]["state"] = "PENDING"
        flow.service.queue._update(stored, rows, "SYNTHETIC forced manual recovery")
        done = execute(flow, flow.detail(job["id"]), broken)
        assert len(calls) == 1 and done["items"][0]["state"] == "BLOCKED"
        assert "secret" not in str(done)


def test_independent_quota_and_initial_stage_prevent_twenty_without_acceptance(engine, config, monkeypatch):
    monkeypatch.setattr(workflow, "get_settings", lambda: config.model_copy(update={"kiki_openai_research_daily_responses": 1}))
    with Session(engine) as db:
        flow, job = new_flow(db); execute(flow, job)
        with pytest.raises(ValueError, match="piloto"):
            flow.create(str(uuid4()), [IDENT, "7518950"], background=False, research_provider=web.PROVIDER)
        record = db.get(SourceIntakeJob, job["id"])
        rows = deepcopy(record.items); rows[0]["automation"]["openai_research"] = None
        # Expire cache only; consumed reservation remains durable.
        receipt = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source.startswith("OAIWEB:")))
        receipt.updated_at = now() - timedelta(days=4); db.commit()
        later, another = new_flow(db)
        done = execute(later, another, lambda *_: (_ for _ in ()).throw(AssertionError("Quota must stop before API")))
        assert done["items"][0]["processing"]["error_code"] == "OPENAI_QUOTA_REACHED"


def test_synthetic_pilots_cannot_unlock_more_paid_products(engine, config):
    with Session(engine) as db:
        flow, job = new_flow(db); execute(flow, job)
        with pytest.raises(ValueError, match="auténtica"):
            workflow.promote(flow, job["id"], 0, 5, "Synthetic result is not authentic pilot acceptance.")


def test_response_does_not_upload_identifiers_prices_stock_or_credentials():
    text = web.prompt({**IDENTITY, "ecomm_id": "PRIVATE-ID-DO-NOT-SEND", "sku": "PRIVATE-SKU", "stock": 22, "price": "123.45", "token": "SECRET"})
    assert "PRIVATE-ID" not in text and "PRIVATE-SKU" not in text and "123.45" not in text and "SECRET" not in text


def test_native_url_cannot_be_fabricated_in_json_or_borrowed_from_other_source():
    raw = response()
    message = raw["output"][1]["content"][0]
    # A model-written URL alone cannot substitute a native annotation.
    message["annotations"] = [a for a in message["annotations"] if a["url"] != OTHER]
    result = valid(raw)
    assert "description" not in result["fields"] and result["fields"]["title"]


def test_default_off_no_database_job_and_no_calls(engine, config, monkeypatch):
    monkeypatch.setattr(workflow, "get_settings", lambda: config.model_copy(update={"kiki_openai_research_enabled": False}))
    with Session(engine) as db:
        with pytest.raises(ValueError, match="habilitado"):
            new_flow(db)
        assert db.scalar(select(func.count()).select_from(SourceIntakeJob)) == 0


def test_lost_process_recovers_only_paid_receipt_without_retry(engine, config):
    with Session(engine) as db:
        flow, job = new_flow(db)
        def crash(*_): raise SystemExit("Simulated process termination, not provider retry")
        with pytest.raises(SystemExit):
            execute(flow, job, crash)
        stored = db.get(SourceIntakeJob, job["id"])
        rows = deepcopy(stored.items)
        rows[0]["claim_until"] = (now() - timedelta(minutes=1)).isoformat()
        flow.service.queue._update(stored, rows, "SYNTHETIC_EXPIRE_LEASE")
        stored = flow.service._job(job["id"])
        recovered = flow.service.queue.recover(job["id"], stored.revision)
        assert recovered["items"][0]["state"] == "BLOCKED"
        assert not recovered["items"][0]["processing"]["retryable"]
        assert len(list(db.scalars(select(CatalogSnapshot).where(CatalogSnapshot.source.startswith("OAIWEB:"))))) == 1


def test_approved_web_candidate_respects_editor_version_and_evidence_identity(engine, config):
    with Session(engine) as db:
        flow, job = new_flow(db); execute(flow, job)
        before = cards(flow, job["id"])["items"][0]
        editor = EcommApiProductWorkspace(db)
        current = editor.get(IDENT)
        changed = deepcopy(current["fields"]); changed["note"] = "SYNTHETIC concurrent operator"
        editor.save(IDENT, changed, "DRAFT", current["version"], session=USER)
        choice = {"ecomm_id": IDENT, "expected_fingerprint": before["fingerprint"], "fields": {"description": before["changes"]["description"]["value"]}, "reason": "SYNTHETIC stale operator cannot overwrite a concurrent edit."}
        rejected = approve(flow, job["id"], [choice])
        assert rejected["items"][0]["state"] == "CONFLICT"
        assert editor.get(IDENT)["fields"]["note"] == changed["note"]


def test_new_routes_keep_auth_csrf_and_closed_contracts(engine, config):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from app.api.routes import commercial_flow as routes
    from app.api.routes.commercial_exports import enabled
    from app.core.security import require_csrf, require_session
    from app.database.session import get_db
    app = FastAPI(); app.include_router(routes.router)
    app.dependency_overrides[enabled] = lambda: None
    def denied(): raise HTTPException(401, "Synthetic session required")
    def no_csrf(): raise HTTPException(403, "Synthetic CSRF required")
    def database():
        with Session(engine) as db: yield db
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[require_session] = denied
    app.dependency_overrides[require_csrf] = no_csrf
    with TestClient(app) as client:
        base = "/api/ecomm-app/workspace/commercial-flow"
        assert client.get(base + "/research-options").status_code == 401
        assert client.post(base + "/" + str(uuid4()) + "/research-pilot-stage", json={"confirm": True, "expected_version": 0, "max_items": 5, "reason": "No synthetic CSRF; never authorize real consumption."}).status_code == 403


def test_cached_retained_values_need_new_human_decision_not_transferred_approval(engine, config):
    with Session(engine) as db:
        flow, job = new_flow(db); execute(flow, job)
        row = cards(flow, job["id"])["items"][0]
        choice = {"ecomm_id": IDENT, "expected_fingerprint": row["fingerprint"], "fields": {k: v["value"] for k, v in row["changes"].items()}, "reason": "SYNTHETIC explicit review of ordinary cited fields only, no documentary verification."}
        assert approve(flow, job["id"], [choice])["items"][0]["state"] == "SAVED_DRAFT"
        another, next_job = new_flow(db); execute(another, next_job)
        row = cards(another, next_job["id"])["items"][0]
        assert not row["approved"]
        # Explicitly confirm unchanged matching content and its current citations.
        choice.update(expected_fingerprint=row["fingerprint"], fields={})
        saved = approve(another, next_job["id"], [choice])
        assert saved["items"][0]["state"] == "SAVED_DRAFT"
        record = db.get(SourceIntakeJob, next_job["id"])
        decisions = record.items[0]["automation"]["commercial_flow"]["card_approval"]["web_field_decisions"]
        assert decisions["description"]["values_retained"]
        assert decisions["description"]["verified_documentary_fact"] is False


@pytest.mark.parametrize("status", [301, 400, 401, 403, 429, 500])
def test_http_errors_and_redirects_are_single_attempt_and_redacted(monkeypatch, config, status):
    from urllib.error import HTTPError
    calls = []
    class Opener:
        def open(self, request, timeout):
            calls.append(request.full_url)
            raise HTTPError(request.full_url, status, "PRIVATE-PROVIDER-DETAIL", {}, None)
    monkeypatch.setattr(web, "build_opener", lambda _: Opener())
    with pytest.raises(web.WebResearchError) as error:
        web.call(IDENTITY, config)
    assert error.value.code == "OPENAI_HTTP_" + str(status)
    assert len(calls) == 1 and "PRIVATE-PROVIDER" not in str(error.value)


def test_tls_failure_is_uncertain_and_never_retried(monkeypatch, config):
    import ssl
    calls = []
    class Opener:
        def open(self, request, timeout):
            calls.append(request.full_url)
            raise ssl.SSLCertVerificationError("PRIVATE certificate details")
    monkeypatch.setattr(web, "build_opener", lambda _: Opener())
    with pytest.raises(web.WebResearchError) as error:
        web.call(IDENTITY, config)
    assert error.value.code == "OPENAI_RESULT_UNCERTAIN" and len(calls) == 1
    assert "PRIVATE" not in str(error.value)


def test_no_native_annotations_uses_explicit_provider_matched_references():
    raw = response()
    raw["output"][1]["content"][0]["annotations"] = []
    result = valid(raw)
    assert result["citation_kind"] == "SEARCH_SOURCE_REFERENCE"
    assert set(result["fields"]) == {"title", "description", "seo_title"}
    assert not result["facts_verified"] and not result["original_archived"]
    assert all(not match["claim_verified"] for field in result["fields"].values() for match in field["reference_matches"])


def test_incident_ultraflex_markdown_utm_and_no_annotations_reproduction():
    from pathlib import Path
    fixture = json.loads((Path(__file__).parent / 'fixtures/openai-ultraflex-no-native.json').read_text())
    raw = fixture["response"]
    identity = {"ecomm_id": "9445383", "sku": "1505", "product_name": "SUPLEMENTO DIETARIO X 300 GRS ULTRAFLEX", "variant_description": "300 g", "gtin": "7795371459443", "is_combo": False, "parent_is_combo": False}
    result = web.validate_response(raw, identity, expected_model="gpt-4.1-mini", max_tool_calls=4)
    assert len(result["sources_consulted"]) == 12 and result["usage"]["search_calls"] == 1
    assert result["usage"]["input_tokens"] == 9316 and result["usage"]["output_tokens"] == 987
    assert len(result["fields"]) == 11
    assert {f["field"] for f in result["held_fields"]} == {"seo_description", "ingredients"}
    assert result["fields"]["description"]["citation_kind"] == "SEARCH_SOURCE_REFERENCE"
    assert result["fields"]["title"]["reference_matches"][0]["provider_urls"][0].endswith("?utm_source=openai")
    assert not result["identity_validation"]["model_ean_is_independent_verification"]


@pytest.mark.parametrize("suffix", ["?utm_source=openai", "?utm_source=openai&utm_medium=web", "?UTM_SOURCE=openai"])
def test_only_known_tracking_parameters_are_removed(suffix):
    assert web.normalized_reference(URL + suffix) == web.normalized_reference(URL)


@pytest.mark.parametrize("suffix", ["?variant=2", "?product_id=7795371459443", "?sku=2", "?presentation=pack6", "?ref=other", "?source=product", "?utm_variant=6", "?id=001", "?id=1&id=2"])
def test_identifying_and_unknown_parameters_are_preserved(suffix):
    assert web.normalized_reference(URL + suffix) != web.normalized_reference(URL)


@pytest.mark.parametrize("candidate", [URL + "/other-product", "https://manufacturer.example.org/", URL + "?variant=6", "https://invented.example.org/item", URL.replace("250g", "500g")])
def test_fallback_rejects_unconsulted_same_domain_and_wrong_variant(candidate):
    raw = response(fields={"description": {"text": "Mix de ensayo 250 g", "citations": [candidate]}})
    raw["output"][1]["content"][0]["annotations"] = []
    result = valid(raw)
    assert not result["fields"] and result["held_fields"]


def test_repeated_model_ean_does_not_replace_distinguishing_identity():
    source = {**IDENTITY, "gtin": "7795371459443"}
    raw = response(source, identity={"name": "Producto totalmente diferente", "presentation": "250 g", "gtin": source["gtin"]})
    with pytest.raises(web.WebResearchError, match="identidad"):
        valid(raw, source)


@pytest.mark.parametrize("key", ["title", "description", "details", "seo_title", "seo_description"])
@pytest.mark.parametrize("text", ["Ingredientes sin declarar", "Sin gluten", "Ayuda a las articulaciones", "Consumir 2 cucharadas por día", "Fórmula con vitamina C", "Orgánico certificado", "Puede contener trazas de maní"])
def test_critical_claims_inside_ordinary_fields_remain_held(key, text):
    raw = response(fields={key: {"text": text, "citations": [URL]}})
    raw["output"][1]["content"][0]["annotations"] = []
    result = valid(raw)
    assert not result["fields"] and result["held_fields"]


@pytest.mark.parametrize("age_hours", [0, 36])
@pytest.mark.parametrize("has_native", [False, True])
def test_revalidate_stored_response_is_audited_idempotent_and_offline(engine, config, monkeypatch, age_hours, has_native):
    with Session(engine) as db:
        flow, job = new_flow(db)
        raw = response()
        # The old validator rejected native citations when source URLs differed
        # by UTM. Replay must retain the annotation scoped only to title.
        raw["output"][1]["content"][0]["annotations"] = raw["output"][1]["content"][0]["annotations"][:1] if has_native else []
        for source_url in raw["output"][0]["action"]["sources"]:
            source_url["url"] += "?utm_source=openai"
        trace = web.diagnostic_trace(raw)
        if has_native:
            assert len(trace["native_annotations"]) == 1
            trace["native_annotations"][0].pop("type", None)
        rows = deepcopy(db.get(SourceIntakeJob, job["id"]).items)
        source = 'OAIWEB:synthetic-stored'
        # The trace is bounded. Its retained tool records cannot override metering.
        reported = {**web.reported_usage(raw), "web_tool_calls": 2, "search_calls": 2}
        original = {"state": "FAILED", "failure": {"code": "OPENAI_NO_NATIVE_CITATIONS"}, "model": "gpt-4.1-mini", "job_id": job["id"], "ecomm_id": IDENT, "identity": rows[0]["expected_identity_v2"], "provider_response_id": raw["id"], "provider_trace": trace, "usage_reported": reported, "finished_at": (now() - timedelta(hours=age_hours)).isoformat(), "reservation": {"tool_calls_reserved": 4}, "cost": {"usd": None, "kind": "UNKNOWN"}}
        db.add(CatalogSnapshot(source=source, payload=[original]))
        rows[0].update(state="BLOCKED")
        rows[0]["automation"].update(openai_attempt=source, openai_diagnostic={"synthetic": True, "failure": original["failure"]})
        stored = db.get(SourceIntakeJob, job["id"])
        flow.service.queue._update(stored, rows, "SYNTHETIC_OLD_VALIDATOR_FAILURE")
        revision = stored.revision
        monkeypatch.setattr(web, "call", lambda *_: (_ for _ in ()).throw(AssertionError("No paid call permitted")))
        with pytest.raises(ValueError, match="lote cambió"):
            workflow.revalidate_stored(flow, job["id"], IDENT, revision - 1)
        db.rollback()
        report = workflow.revalidate_stored(flow, job["id"], IDENT, revision)
        research = report["items"][0]["automation"]["openai_research"]
        assert research["fields"]
        if has_native:
            assert research["citation_kind"] == "NATIVE_URL_CITATION"
            assert set(research["fields"]) == {"title"}
            assert {f["field"] for f in research["held_fields"]} == {"description", "seo_title"}
        else:
            assert research["citation_kind"] == "SEARCH_SOURCE_REFERENCE"
        first_revision = flow.job(job["id"]).revision
        again = workflow.revalidate_stored(flow, job["id"], IDENT, revision)
        assert again["revision"] == first_revision
        receipt = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == source)).payload[0]
        assert receipt["state"] == original["state"] and receipt["failure"] == original["failure"]
        assert receipt["provider_trace"] == original["provider_trace"] and receipt["usage_reported"] == original["usage_reported"]
        assert len(receipt["validation_history"]) == 1
        event = receipt["validation_history"][0]
        assert event["new_paid_requests"] == 0 and event["network_requests"] == 0
        assert event["result"]["researched_at"] == original["finished_at"]
        assert event["result"]["usage"] == reported
        preview = cards(flow, job["id"])["items"][0]
        assert not preview["approved"]
        assert preview["web_research"]["fresh"] is (age_hours == 0)
        if age_hours:
            assert not preview["web_proposals"]
            assert preview["web_research"]["field_references"]["title" if has_native else "description"]["value"]
        assert workflow.pilot(db)["max_items"] == 1


def test_presentation_conflict_inside_cited_field_is_held():
    raw = response(fields={"description": {"text": "Mix en pack x2 de 250 g.", "citations": [URL]}})
    raw["output"][1]["content"][0]["annotations"] = []
    assert not valid(raw)["fields"]


def test_consulted_url_with_a_different_valid_gtin_is_not_identity_proof():
    identity = {**IDENTITY, "gtin": "7795371459443"}
    wrong = "https://manufacturer.example.org/7798290581059/mix-250g"
    raw = response(identity, fields={"title": {"text": "Mix Ensaladas y Sopas 250g", "citations": [wrong]}})
    raw["output"][0]["action"]["sources"] = [{"type": "url", "url": wrong}]
    raw["output"][1]["content"][0]["annotations"] = []
    assert not valid(raw, identity)["fields"]


def test_revalidation_route_requires_auth_and_csrf(engine):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from app.api.routes.commercial_flow import router
    from app.api.routes.commercial_exports import enabled
    from app.core.security import require_csrf
    from app.database.session import get_db
    app = FastAPI(); app.include_router(router)
    app.dependency_overrides[enabled] = lambda: None
    def database():
        with Session(engine) as db: yield db
    def denied(): raise HTTPException(403, "CSRF required")
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[require_csrf] = denied
    with TestClient(app) as client:
        assert client.post(f"/api/ecomm-app/workspace/commercial-flow/{uuid4()}/research-revalidate/{IDENT}", json={"expected_revision": 1, "confirm": True}).status_code == 403


def test_cached_web_result_cannot_bypass_current_critical_claim_guards(engine, config):
    with Session(engine) as db:
        flow, job = new_flow(db); execute(flow, job)
        stored = db.get(SourceIntakeJob, job["id"])
        rows = deepcopy(stored.items)
        rows[0]["automation"]["openai_research"]["fields"]["description"]["value"] = "Ayuda a las articulaciones"
        flow.service.queue._update(stored, rows, "SYNTHETIC legacy cached unsafe claim")
        preview = cards(flow, job["id"])["items"][0]
        assert not any(i.endswith(":description") for i in preview["web_field_ids"])
        assert any(f["field"] == "description" for f in preview["web_research"]["held_fields"])


def test_partial_claims_diagnostics_save_audit_and_recovery(engine, config):
    with Session(engine) as db:
        flow, job = new_flow(db)
        def client(identity, cfg):
            raw = response(identity, fields={"description": {"text": "Semillas para ensaladas y sopas. Ayuda a las articulaciones. Presentación de 250 g.", "citations": [URL]}})
            raw["output"][0]["action"]["sources"].extend({"url": f"https://specialist.example.org/test-source-{n}"} for n in range(10))
            return raw
        execute(flow, job, client)
        before = cards(flow, job["id"])["items"][0]
        candidate = before["changes"]["description"]
        assert "articulaciones" not in candidate["value"] and "Semillas para ensaladas" in candidate["value"]
        assert len(candidate["fragments"]) == 2
        for key in ("short_description", "seo_description"):
            assert not before["fields"].get(key) or before["fields"][key] != before["fields"].get("short_title")
        assert len(before["web_research"]["held_claims"]) == 1
        totals = flow.detail(job["id"])["research_diagnostics"]["totals"]
        assert totals["documents_recovered"] == totals["facts_extracted"] == 0
        assert totals["web_sources_consulted"] == 12
        assert totals["fields_pending_validation"] == 1
        diagnostics = flow.detail(job["id"])["research_diagnostics"]["items"][0]
        assert totals["commercial_fields_recovered"] == len(diagnostics["commercial_values"]) == len(diagnostics["cited_web_fields"])
        assert diagnostics["commercial_values"]["short_description"] in candidate["value"]
        decision = {"ecomm_id": IDENT, "expected_fingerprint": before["fingerprint"], "fields": {"description": candidate["value"]}, "reason": "SYNTHETIC human review of ordinary fragments, health statement remains pending."}
        report = approve(flow, job["id"], [decision])
        assert report["items"][0]["state"] == "SAVED_DRAFT"
        current = EcommApiProductWorkspace(db).get(IDENT)
        assert "articulaciones" not in current["fields"]["description"]
        stored = db.get(SourceIntakeJob, job["id"])
        approval = stored.items[0]["automation"]["commercial_flow"]["card_approval"]
        assert approval["web_field_decisions"]["description"]["fragments"] == candidate["fragments"]
        assert approval["web_field_decisions"]["description"]["content_policy"] == web.claims.POLICY
        assert not any(f["state"] == "APPROVED" for f in db.get(Dossier, IDENT).facts)


def test_cache_reuses_previously_whole_field_rejection_without_new_consumption(engine, config, monkeypatch):
    with Session(engine) as db:
        raw = response(fields={"description": {"text": "Semillas para ensaladas. Ayuda a las articulaciones. Envase de 250 g.", "citations": [URL]}})
        result = valid(raw)
        result.pop("content_policy")
        result["fields"] = {}
        original_time = result["researched_at"]
        db.add(CatalogSnapshot(source="OAIWEB:synthetic-old-critical-filter", payload=[{"cache_key": "synthetic-key", "state": "COMPLETED", "result": result, "identity": IDENTITY}]))
        db.commit()
        monkeypatch.setattr(web, "call", lambda *_: pytest.fail("No paid call permitted"))
        source, recovered = workflow.cached(db, "synthetic-key", 24)
        assert source == "OAIWEB:synthetic-old-critical-filter"
        assert recovered["fields"]["description"]["value"] == "Semillas para ensaladas. Envase de 250 g."
        assert recovered["researched_at"] == original_time
