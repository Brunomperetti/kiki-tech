"""Whole existing documentary pipeline, isolated SQL and synthetic providers."""

from copy import deepcopy
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import KikiAiEditorialDraft
from app.services import commercial_flow as flow_module
from app.services.commercial_flow import (
    CommercialFlow,
    CommercialFlowRunner,
    category_suggestions,
)
from app.services.documental.catalog_automation import CatalogAutomation
from app.services.documental.source_intake_storage import SourceIntakeJob
from app.services.documental.storage import Dossier, Document
from app.services.documental.search_cache import CachedSearch
from app.services.documental.media_candidates import ProductResources
from test_catalog_automation import Search
from test_stage3_pipeline import engine as _engine, importer, USER
from test_documental_manufacturer_batch_intake import HOST
from test_documental_complete_draft_flow import IDENT


@pytest.fixture
def engine(tmp_path, monkeypatch):
    yield from _engine.__wrapped__(tmp_path, monkeypatch)


@pytest.fixture
def factory(monkeypatch):
    class CurrentSearch(Search):
        def search(self, identity):
            result = super().search(identity)
            result["queried_at"] = datetime.now(timezone.utc).isoformat()
            return result

    search = CurrentSearch()
    run, http = importer()

    class Offline(CatalogAutomation):
        def step(self, ident, revision, **kwargs):
            return super().step(ident, revision, explicit_importer=run)

    monkeypatch.setattr(
        flow_module,
        "automation",
        lambda db, session: Offline(db, session, search, HOST, network_enabled=True),
    )
    monkeypatch.setattr(
        flow_module,
        "get_settings",
        lambda: SimpleNamespace(
            kiki_editorial_executor_enabled=True,
            kiki_document_workspace_enabled=True,
            kiki_document_resumable_intake_enabled=True,
            tiendanube_store_id="123",
        ),
    )
    return search, http


def test_durable_explicit_authorization_pause_backend_runner_and_no_auto_approvals(
    engine, factory
):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=True)
        key = db.get(SourceIntakeJob, job["id"]).request_key
        assert flow.create(key, [IDENT], background=True)["id"] == job["id"]
        paused = flow.control(job["id"], job["revision"], "pause")
        with pytest.raises(ValueError, match="pausado"):
            flow.step(job["id"], paused["revision"])
    runner = CommercialFlowRunner(lambda: Session(engine))
    assert not runner.tick() and not factory[0].calls
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        current = flow.detail(job["id"])
        flow.control(job["id"], current["revision"], "resume")
    # No browser or HTTP request is running; same existing executor drains it.
    assert runner.tick()
    assert not runner.tick()
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        final = flow.detail(job["id"])
        assert final["items"][0]["processing"]["phase"] == "EXTRACTED"
        assert final["background_available"] and not final["manual_steps_only"]
        assert len(factory[0].calls) == 1 and len(factory[1].requests) == 2
        assert (
            db.get(Document, final["items"][0]["document_id"]).body["source"][
                "review_state"
            ]
            == "PENDING"
        )
        assert all(f["state"] == "PENDING" for f in db.get(Dossier, IDENT).facts)
        assert not db.scalar(select(KikiAiEditorialDraft))
        assert flow.listing()["items"][0]["id"] == job["id"]


def test_recover_reference_pauses_existing_background_authorization_until_resume(
    engine, factory
):
    from test_commercial_research_optimization import reference

    search, http = factory
    search.results = []
    runner = CommercialFlowRunner(lambda: Session(engine))
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=True)
        paused = flow.control(job["id"], job["revision"], "pause")
        flow.control(job["id"], paused["revision"], "resume")
    assert runner.tick()
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        failed = flow.detail(job["id"])
        assert failed["items"][0]["state"] == "BLOCKED"
        ref_id = reference(db).id
        recovered = flow.service.revisit_references(
            job["id"], failed["revision"], IDENT
        )
        current = flow.detail(job["id"])
        assert current["commercial_flow"]["paused"]
        assert recovered["search_requests"] == failed["search_requests"]
        assert recovered["items"][0]["attempts"] == failed["items"][0]["attempts"]
        with pytest.raises(ValueError, match="pausado"):
            flow.step(job["id"], current["revision"])
    assert not runner.tick()
    assert len(search.calls) == 1 and not http.requests
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        current = flow.detail(job["id"])
        flow.control(job["id"], current["revision"], "resume")
    assert runner.tick()
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        final = flow.detail(job["id"])
        assert final["items"][0]["document_id"] == ref_id
        assert db.get(Document, ref_id).version == 2
    assert len(search.calls) == 1 and len(http.requests) == 2


def test_manual_only_job_never_runs_in_background_and_stale_revision_rejected(
    engine, factory
):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False)
        paused = flow.control(job["id"], job["revision"], "pause")
        with pytest.raises(ValueError, match="cambió"):
            flow.control(job["id"], job["revision"], "resume")
        assert paused["commercial_flow"]["paused"]
    assert not CommercialFlowRunner(lambda: Session(engine)).tick()
    assert not factory[0].calls


def test_budget_pauses_without_consuming_retry_and_can_resume_next_day(
    engine, factory, monkeypatch
):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        flow.service.daily_search_limit = 0
        job = flow.create(str(uuid4()), [IDENT], background=True)
        result = flow.step(job["id"], job["revision"])
        assert result["commercial_flow"]["paused"]
        assert result["items"][0]["state"] == "PENDING"
        assert result["items"][0]["attempts"] == 0
        assert not factory[0].calls
        flow.service.daily_search_limit = 20
        resumed = flow.control(job["id"], result["revision"], "resume")
        result = flow.step(job["id"], resumed["revision"])
        assert result["items"][0]["processing"]["phase"] == "EXTRACTED"


def test_cached_references_exact_identity_expiry_and_no_permission_transfer(
    engine, factory
):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=True)
        done = flow.step(job["id"], job["revision"])
        row = db.get(SourceIntakeJob, job["id"])
        identity = {**row.items[0]["expected_identity_v2"]}
        identity.update(
            name=identity["product_name"], presentation=identity["variant_description"]
        )
        cached = CachedSearch(db, factory[0])
        before = len(factory[0].calls)
        assert cached.search(identity)["cache_reused_from_job"] == job["id"]
        assert len(factory[0].calls) == before
        assert (
            cached.search({**identity, "presentation": "Pack x6"})["provider"]
            == "SYNTHETIC_TEST"
        )
        assert len(factory[0].calls) == before + 1
        data = deepcopy(row.items)
        data[0]["automation"]["search"]["queried_at"] = (
            datetime.now(timezone.utc) - timedelta(days=2)
        ).isoformat()
        row.items = data
        db.commit()
        assert "cache_reused_from_job" not in cached.search(identity)
        assert done["automatic_fact_approvals"] == 0


def test_category_proposal_only_existing_ids_and_explicit_versioned_equivalences(
    engine,
):
    from app.services.documental.taxonomy_catalog import TaxonomyCatalog

    options = {
        "categories": [
            {"id": 7, "name": "Almacén", "parent": None},
            {"id": 8, "name": "Semillas", "parent": 7},
        ]
    }
    with Session(engine) as db:
        TaxonomyCatalog(db, USER).save(
            expected_version=0,
            revision="TEST-only-v1",
            entries=[
                {
                    "id": "seeds",
                    "category": "Dietética",
                    "subcategory": "Semillas",
                    "state": "ACTIVE",
                }
            ],
            mappings=[
                {
                    "id": "tn-seeds",
                    "pair_id": "seeds",
                    "channel": "TN",
                    "category": "Almacén",
                    "subcategory": "Semillas",
                    "state": "ACTIVE",
                }
            ],
            reason="Clasificación sintética revisada exclusivamente para esta prueba.",
        )
        result = category_suggestions(
            {},
            [
                {"field": "category", "value": "Dietética"},
                {"field": "subcategory", "value": "Semillas"},
            ],
            options,
            db,
        )
        assert [c["id"] for c in result["candidates"]] == [7, 8]
        assert result["taxonomy_version"] == 1 and not result["automatic_assignment"]
        assert not category_suggestions({}, [], options, db)["candidates"]


def test_jsonld_does_not_execute_remote_code_or_parse_truncated_json():
    parser = ProductResources()
    parser.feed(
        '<script type="application/ld+json">{"@type":"Product","name":"TEST","image":"https://example.com/a.jpg"}</script>'
    )
    assert len(parser.products) == 1
    parser = ProductResources()
    parser.feed('<script type="application/ld+json">')
    parser.handle_data('{"@type":"Product"}')
    parser.handle_data(" " * (512 * 1024))
    parser.feed("</script>")
    assert parser.products == []


def test_commercial_routes_enforce_auth_csrf_and_closed_contracts(engine, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.routes.commercial_flow import router
    from app.core.security import require_session, require_csrf
    from app.database.session import get_db
    from app.api.routes.commercial_exports import enabled
    from fastapi import HTTPException

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[enabled] = lambda: None

    def denied():
        raise HTTPException(401, "Synthetic session required")

    app.dependency_overrides[require_session] = denied

    def no_csrf():
        raise HTTPException(403, "Synthetic CSRF required")

    app.dependency_overrides[require_csrf] = no_csrf

    def database():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = database
    with TestClient(app) as client:
        root = "/api/ecomm-app/workspace/commercial-flow"
        assert client.get(root).status_code == 401
        job_url = root + "/" + str(uuid4())
        assert client.get(job_url + "/cards").status_code == 401
        assert client.post(job_url + "/cards/approve", json={"confirm": True, "items": [{
            "ecomm_id": IDENT, "expected_fingerprint": "a" * 64, "fields": {},
            "reason": "Decisión SINTÉTICA sin CSRF; no debe aprobarse."}]}).status_code == 403
        assert (
            client.post(
                root,
                json={
                    "request_key": str(uuid4()),
                    "ecomm_ids": [IDENT],
                    "confirm": True,
                },
            ).status_code
            == 403
        )
        from app.api.routes.commercial_flow import require_operator

        app.dependency_overrides[require_operator] = lambda: USER
        assert (
            client.post(
                root,
                json={
                    "request_key": str(uuid4()),
                    "ecomm_ids": [IDENT] * 21,
                    "confirm": True,
                },
            ).status_code
            == 422
        )
        assert (
            client.post(
                root,
                json={
                    "request_key": str(uuid4()),
                    "ecomm_ids": [IDENT],
                    "confirm": False,
                },
            ).status_code
            == 422
        )


def test_central_review_exposes_18_fields_then_explicit_source_and_fact_review(
    engine, factory
):
    from app.services.documental.research import Research

    with Session(engine) as db:
        service = CommercialFlow(db, USER)
        job = service.create(str(uuid4()), [IDENT], background=False)
        result = service.step(job["id"], job["revision"])
        initial = service.inspect(job["id"])
        row = initial["items"][0]
        assert not row.get("blocked"), row
        assert row["coverage"]["total_fields"] == 18
        assert (
            not row["proposal"]["available"]
            and initial["automatic_fact_approvals"] == 0
        )
        docid = result["items"][0]["document_id"]
        current = service.review_source(
            job["id"],
            IDENT,
            docid,
            1,
            "Revisión humana sintética explícita de procedencia de este documento.",
        )
        row = current["items"][0]
        assert all(f["state"] != "APPROVED" for f in row["facts"])
        research = Research(db, USER)
        case = research.dossier(IDENT)
        doc = db.get(Document, docid)
        eligible = [
            f for f in row["facts"] if f["state"] == "PENDING" and not f["blockers"]
        ]
        assert eligible
        result = service.review_facts(
            job["id"],
            [
                {
                    "ecomm_id": IDENT,
                    "expected_version": case.version,
                    "document_id": docid,
                    "document_version": doc.version,
                    "facts": [
                        {
                            "fact_id": f["id"],
                            "expected_fact_version": f["version"],
                            "reason": "Aprobación humana explícita sintética de la cita de prueba.",
                        }
                        for f in eligible
                    ],
                }
            ],
        )
        assert result["results"][0]["state"] == "REVIEWED", result
        after = service.inspect(job["id"])["items"][0]
        assert after["proposal"]["available"]
        assert after["proposal"]["fields"]["title"]["evidence_ids"]
        assert "history" not in after["proposal"]
        assert all("history" not in fact and fact["quote"] for fact in after["facts"])
        assert all("sections" not in doc["body"] and doc["body"]["original"]["sha256"] for doc in after["documents"])
        assert research.dossier(IDENT).history  # persistent audit remains intact
        assert (
            after["workspace_version"] == 0
        )  # A proposal cannot save/approve an editor automatically.


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_real_application_routes_do_not_treat_the_flow_name_as_a_variant(method):
    from app.main import create_app
    from starlette.routing import Match

    app = create_app()
    scope = {
        "type": "http",
        "path": "/api/ecomm-app/workspace/commercial-flow",
        "method": method,
    }
    route = next(route for route in app.routes if route.matches(scope)[0] == Match.FULL)
    assert route.endpoint.__module__ == "app.api.routes.commercial_flow"


def test_media_candidates_require_exact_identity_original_hash_and_never_grant_licence():
    import base64
    import json
    from hashlib import sha256
    from app.services.documental.media_candidates import candidates

    product = {
        "@type": "Product",
        "name": "Semillas de prueba",
        "gtin13": "7794940000796",
        "image": "https://fabricante.example.com/semillas.jpg",
        "video": {"contentUrl": "https://fabricante.example.com/semillas.mp4"},
    }

    def document(data):
        raw = (
            '<script type="application/ld+json">' + json.dumps(data) + "</script>"
        ).encode()
        return SimpleNamespace(
            id="local-" + "f" * 32,
            version=1,
            body={
                "parse_status": "TEXT_EXTRACTED",
                "associated_ecomm_id": "101",
                "original": {
                    "sha256": sha256(raw).hexdigest(),
                    "content_type": "text/html",
                },
                "original_base64": base64.b64encode(raw).decode(),
                "identity": {"name": "Semillas de prueba", "presentation": "250 g"},
                "source": {
                    "reference_url": "https://fabricante.example.com/semillas/",
                    "review_state": "PENDING",
                },
            },
        )

    doc = document(product)
    research = SimpleNamespace(
        edit_record=lambda _: None,
        documents=lambda _: [doc],
        identity_blockers=lambda *_: [],
    )
    case = SimpleNamespace(ecomm_id="101", identity={"ean": "7794940000796"})
    rows = candidates(research, case)
    assert [r["kind"] for r in rows] == ["IMAGE", "VIDEO"]
    assert all(
        r["authorization"] == "PENDING_PERMISSION"
        and r["ecomm_id"] == "101"
        and r["document_id"] == doc.id
        for r in rows
    )
    doc.body["original"]["sha256"] = "0" * 64
    assert not candidates(research, case)
    doc = document({**product, "gtin13": "2000000000008"})
    assert not candidates(research, case)
    doc = document({**product, "gtin13": "7790000000000"})
    assert not candidates(research, case)
