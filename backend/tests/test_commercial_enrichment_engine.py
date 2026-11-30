"""Enrichment acceptance against real services with offline providers only."""

from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.database.models import KikiEcommAiDailySlot, KikiAiEditorialDraft
from app.services.commercial_flow import CommercialFlow
from app.services.commercial_cards import cards, approve
from app.services.commercial_enrichment_operations import (
    generate_copy,
    media_context,
    add_media,
)
from app.services.documental import proposals as proposal_module
from app.services.documental.evidence_ai import validate, EvidenceAIError
from app.services.documental.source_comparison import compare
from app.services.ecomm_ai_editor_service import EcommAiEditor
from app.services.ecomm_api_product_workspace_service import EcommApiProductWorkspace
from test_commercial_flow import engine as _engine, factory as _factory
from test_commercial_three_step import decision
from test_documental_complete_draft_flow import IDENT
from test_stage3_pipeline import USER
from test_documental_saved_page_html import parsed


@pytest.fixture
def engine(tmp_path, monkeypatch):
    yield from _engine.__wrapped__(tmp_path, monkeypatch)


@pytest.fixture
def factory(monkeypatch):
    return _factory.__wrapped__(monkeypatch)


def prepared(db):
    flow = CommercialFlow(db, USER)
    job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
    flow.step(job["id"], job["revision"])
    row = cards(flow, job["id"])["items"][0]
    assert (
        approve(flow, job["id"], [decision(row)])["items"][0]["state"] == "SAVED_DRAFT"
    )
    return flow, job, cards(flow, job["id"])["items"][0]


def ai(monkeypatch, fail=False):
    settings = proposal_module.get_settings().model_copy(
        update={
            "kiki_v2_ai_generation_enabled": True,
            "kiki_ai_enabled": True,
            "kiki_document_workspace_enabled": True,
            "kiki_ai_api_key": "SYNTHETIC-NOT-A-CREDENTIAL",
        }
    )
    monkeypatch.setattr(proposal_module, "get_settings", lambda: settings)
    calls = []

    def generate(facts, model, key):
        calls.append(deepcopy(facts))
        assert all(f["verified"] and f["state"] == "APPROVED" for f in facts)
        if fail:
            raise EvidenceAIError(
                "OPENAI_NETWORK",
                "Resultado incierto simulado; no repetir automáticamente.",
            )
        fact = next(f for f in facts if f["field"] == "product_name")
        return validate(
            {"short_title": {"text": fact["value"], "evidence_ids": [fact["id"]]}},
            facts,
        ), {"synthetic": True, "total_tokens": 0}

    monkeypatch.setattr(proposal_module, "call_openai", generate)
    return calls


def test_approved_evidence_copy_cache_human_field_save_and_persistence(
    engine, factory, monkeypatch
):
    calls = ai(monkeypatch)
    with Session(engine) as db:
        flow, job, row = prepared(db)
        saved = EcommApiProductWorkspace(db).get(IDENT)
        request = [{"ecomm_id": IDENT, "expected_fingerprint": row["fingerprint"]}]
        result = generate_copy(flow, job["id"], request)
        assert result["items"][0]["state"] == "REVIEW_REQUIRED", result
        assert EcommApiProductWorkspace(db).get(IDENT)["version"] == saved["version"]
        assert (
            generate_copy(flow, job["id"], request)["items"][0]["state"]
            == "REVIEW_REQUIRED"
        )
        assert len(calls) == 1
        assert db.scalar(select(func.count()).select_from(KikiEcommAiDailySlot)) == 1
        row = cards(flow, job["id"])["items"][0]
        copy = row["copy_suggestion"]
        assert copy and row["approved"]
        result = approve(
            flow,
            job["id"],
            [
                decision(
                    row,
                    fields={"short_title": copy["fields"]["short_title"]["value"]},
                    copy_id=copy["id"],
                    copy_revision=copy["revision"],
                )
            ],
        )
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        assert db.get(KikiAiEditorialDraft, copy["id"]).review_status == "APPLIED"
    with Session(engine) as db:
        editor = EcommApiProductWorkspace(db).get(IDENT)
        assert editor["fields"]["short_title"] == next(
            f["value"] for f in calls[0] if f["field"] == "product_name"
        )
        assert editor["version"] >= saved["version"]


def test_uncertain_paid_result_cannot_repeat_or_write_editor(
    engine, factory, monkeypatch
):
    calls = ai(monkeypatch, fail=True)
    with Session(engine) as db:
        flow, job, row = prepared(db)
        version = row["workspace_version"]
        request = [{"ecomm_id": IDENT, "expected_fingerprint": row["fingerprint"]}]
        assert generate_copy(flow, job["id"], request)["items"][0]["state"] == "BLOCKED"
        assert generate_copy(flow, job["id"], request)["items"][0]["state"] == "BLOCKED"
        assert len(calls) == 1
        assert EcommApiProductWorkspace(db).get(IDENT)["version"] == version


def test_unapproved_stale_and_foreign_variant_never_call_ai(
    engine, factory, monkeypatch
):
    calls = ai(monkeypatch)
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        for eid, pin in [
            (IDENT, row["fingerprint"]),
            (IDENT, "stale"),
            ("999999999", row["fingerprint"]),
        ]:
            result = generate_copy(
                flow, job["id"], [{"ecomm_id": eid, "expected_fingerprint": pin}]
            )
            assert result["items"][0]["state"] == "BLOCKED"
        assert not calls


def test_media_add_rejects_forged_candidate_without_saving(engine, factory):
    with Session(engine) as db:
        flow, job, row = prepared(db)
        ctx = media_context(flow, job["id"], IDENT)
        with pytest.raises(ValueError, match="original vigente"):
            add_media(
                flow,
                job["id"],
                IDENT,
                ctx["workspace_version"],
                "https://unlicensed.invalid/a.jpg",
                "IMAGE",
                "local-" + "f" * 32,
                1,
            )
        db.rollback()
        assert (
            EcommApiProductWorkspace(db).get(IDENT)["version"]
            == row["workspace_version"]
        )


def test_shared_ai_quota_and_pending_reservation_remain_bounded(engine):
    with Session(engine) as db:
        service = EcommAiEditor(db)
        first = service._reserve(IDENT, prevent_uncertain_repeat=True)
        with pytest.raises(ValueError, match="incierto"):
            service._reserve(IDENT, prevent_uncertain_repeat=True)
        first.status = "SUCCEEDED"
        db.commit()
        for i in range(9):
            slot = service._reserve(str(800000 + i), prevent_uncertain_repeat=True)
            slot.status = "SUCCEEDED"
            db.commit()
        with pytest.raises(ValueError, match="límite de 10"):
            service._reserve("888888", prevent_uncertain_repeat=True)


def test_comparison_contradictions_and_duplicate_original_do_not_approve():
    docs = {
        i: SimpleNamespace(
            id=i,
            version=1,
            body={
                "source": {
                    "reference_url": f"https://{i}.invalid/p",
                    "review_state": "PENDING",
                },
                "original": {"sha256": "same"},
            },
        )
        for i in ["a", "b"]
    }
    facts = [
        {
            "id": i,
            "field": "presentation",
            "value": "250 g",
            "state": "PENDING",
            "document_id": i,
            "quote": "250 g",
            "location": "line/1",
        }
        for i in docs
    ]
    research = SimpleNamespace(
        documents=lambda eid: list(docs.values()), blockers=lambda *a, **k: []
    )
    case = SimpleNamespace(ecomm_id=IDENT, facts=facts)
    assert compare(research, case)["fields"][0]["state"] == "SINGLE_SOURCE"
    docs["b"].body["original"]["sha256"] = "different"
    assert compare(research, case)["fields"][0]["state"] == "CORROBORATED"
    facts[1]["value"] = "500 g"
    # The real research service invalidates an approved fact on contradiction.
    # Its current original must remain visible in the comparison.
    facts[0]["state"] = "STALE"
    result = compare(research, case)
    assert result["contradictions"] == 1 and result["automatic_approvals"] == 0
    assert [f["state"] for f in facts] == ["STALE", "PENDING"]


def page(product, heading="Semillas ensayo"):
    import json

    return (
        '<html><head><script type="application/ld+json">'
        + json.dumps(product)
        + "</script></head><body><main><h1>"
        + heading
        + "</h1></main></body></html>"
    )


def test_passive_product_jsonld_extracts_only_literal_matching_identity():
    product = {
        "@type": "Product",
        "name": "Semillas ensayo",
        "brand": {"name": "Marca ensayo"},
        "manufacturer": {"name": "Fabricante ensayo"},
        "size": "250 g",
        "gtin13": "7794940000796",
        "additionalProperty": [{"name": "Conservación", "value": "Lugar seco"}],
    }
    doc = parsed(page(product))
    assert doc["identity"]["ean"] == "7794940000796"
    assert doc["identity"]["brand"] == "Marca ensayo"
    assert doc["identity"]["presentation"] == "250 g"
    assert any(c["field"] == "manufacturer" for c in doc["claims"])
    assert not any(c["field"] == "ingredients" for c in doc["claims"])
    assert all(c["quote"] in doc["sections"][c["location"]] for c in doc["claims"])


@pytest.mark.parametrize("change", ["other", "multiple", "numeric", "oversized"])
def test_jsonld_never_borrows_other_product_or_coerces_codes(change):
    product = {"@type": "Product", "name": "Semillas ensayo", "gtin13": "7794940000796"}
    if change == "other":
        product["name"] = "Otra presentación"
    if change == "multiple":
        product = [product, deepcopy(product)]
    if change == "numeric":
        product["gtin13"] = 7794940000796
    if change == "oversized":
        product["description"] = "x" * 128001
    assert parsed(page(product))["identity"]["ean"] is None


def test_reused_empty_search_does_not_reserve_daily_or_batch_quota(engine, factory):
    from app.services.documental.search_cache import CachedSearch

    search, _ = factory
    search.results = []
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        flow.service.searcher = CachedSearch(db, search)
        flow.service.daily_search_limit = 1
        first = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(first["id"], first["revision"])
        assert len(search.calls) == 1
        second = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        done = flow.step(second["id"], second["revision"])
        assert len(search.calls) == 1
        assert done["search_requests"] == 0
        assert done["items"][0]["automation"]["cache_hits"] >= 1


def test_media_human_permission_original_atomic_failure_persistence_and_revocation(
    engine, factory
):
    import base64
    from app.services.documental.contracts import Incorporate
    from app.services.documental.local_documents import LocalDocuments
    from document_reader.parser import parse
    from app.services.documental.storage import Document
    from app.services.commercial_enrichment_operations import review_resource

    with Session(engine) as db:
        flow, job, row = prepared(db)
        url = "https://fabricante-prueba.invalid/foto-mix.jpg"
        permission = f"El titular autoriza el uso comercial de {url} para el catálogo KIKI, presentación 250 g."
        raw = (
            "Nombre: Mix Ensaladas y Sopas\nPresentación: 250 g\nLicencia: "
            + permission
        )
        ctx = media_context(flow, job["id"], IDENT)
        request = Incorporate(
            kind="FILE",
            expected_version=ctx["dossier_version"],
            filename="permiso-sintetico.txt",
            content_type="text/plain",
            content_base64=base64.b64encode(raw.encode()).decode(),
            reference_url="https://fabricante-prueba.invalid/licencia",
            provenance_note="Documento de prueba local; no permiso auténtico del fabricante.",
            authorized_local_processing=True,
        )
        doc_id = LocalDocuments(db, USER).incorporate(
            IDENT,
            request,
            parse(request.filename, request.content_type, request.content_base64),
        )["incorporated_document_id"]
        saved = EcommApiProductWorkspace(db).get(IDENT)
        fields = deepcopy(saved["fields"])
        fields["media"] = [
            {
                "kind": "IMAGE",
                "url": url,
                "alt": "Imagen sintética ensayo",
                "source_url": "https://fabricante-prueba.invalid/licencia",
            }
        ]
        EcommApiProductWorkspace(db).save(
            IDENT, fields, "DRAFT", saved["version"], session=USER
        )

        def choice(quote, decision="APPROVED"):
            ctx = media_context(flow, job["id"], IDENT)
            doc = db.get(Document, doc_id)
            location = next(
                k for k, v in doc.body["sections"].items() if permission in v
            )
            return SimpleNamespace(
                ecomm_id=IDENT,
                expected_dossier_version=ctx["dossier_version"],
                expected_workspace_version=ctx["workspace_version"],
                document_id=doc_id,
                document_version=doc.version,
                media_url=url,
                media_kind="IMAGE",
                source_url="https://fabricante-prueba.invalid/licencia",
                location=location,
                quote=quote,
                reason="Revisión SINTÉTICA de autorización literal y presentación exacta.",
                decision=decision,
                licence_basis="OWNER_AUTHORIZATION",
                valid_until=None,
            )

        with pytest.raises(ValueError, match="permiso explícito"):
            review_resource(
                flow,
                job["id"],
                IDENT,
                choice("Una autorización inventada que no figura en el original."),
            )
        db.rollback()
        assert db.get(Document, doc_id).body["source"]["review_state"] == "PENDING"
        result = review_resource(flow, job["id"], IDENT, choice(permission))
        assert result["entries"][0]["preview_allowed"]
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        current = media_context(flow, job["id"], IDENT)
        assert current["entries"][0]["state"] == "APPROVED_CURRENT"
        # Reuse current versions, never transfer a permission to another asset.
        request = choice(permission, "REVOKED")
        assert (
            review_resource(flow, job["id"], IDENT, request)["entries"][0]["state"]
            == "REVOKED"
        )


def test_conflicting_literal_jsonld_size_blocks_claim_and_identity():
    from test_documental_saved_page_html import saved_page
    import json

    product = {"@type": "Product", "name": "Mix Ensaladas y Sopas", "size": "500 g"}
    doc = parsed(
        saved_page(
            extra_html='<script type="application/ld+json">'
            + json.dumps(product)
            + "</script>"
        )
    )
    assert doc["identity"]["presentation"] is None
    assert doc["parser_blockers"]


def test_copy_batch_limit_duplicate_and_mixed_results_keep_success(
    engine, factory, monkeypatch
):
    calls = ai(monkeypatch)
    with Session(engine) as db:
        flow, job, row = prepared(db)
        request = {"ecomm_id": IDENT, "expected_fingerprint": row["fingerprint"]}
        with pytest.raises(ValueError, match="20 variantes"):
            generate_copy(flow, job["id"], [request] * 21)
        result = generate_copy(
            flow,
            job["id"],
            [request, {"ecomm_id": "999999999", "expected_fingerprint": "bad"}],
        )
        assert [r["state"] for r in result["items"]] == ["REVIEW_REQUIRED", "BLOCKED"]
        assert len(calls) == 1
        assert cards(flow, job["id"])["items"][0]["copy_suggestion"]


@pytest.mark.parametrize(
    "database", ["", "postgresql+psycopg://production.invalid/kiki"]
)
def test_offline_ai_fixture_rejects_other_environments_before_database_import(
    monkeypatch, database
):
    from integration_sandbox.enrichment_fixtures import install

    monkeypatch.setenv("KIKI_INTEGRATION_MODE", "local-synthetic")
    monkeypatch.setenv("DATABASE_URL", database)
    with pytest.raises(RuntimeError, match="disposable local database"):
        install()
