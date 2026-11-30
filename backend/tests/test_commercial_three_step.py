"""Three commercial actions, real editor/document rules, synthetic transport."""

from copy import deepcopy
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.services.commercial_flow import CommercialFlow
from app.services.commercial_cards import cards, approve
from app.services.documental.storage import Document, Dossier
from app.services.ecomm_api_product_workspace_service import EcommApiProductWorkspace
from test_commercial_flow import engine as _engine, factory as _factory
from test_documental_complete_draft_flow import IDENT
from test_stage3_pipeline import USER


@pytest.fixture
def engine(tmp_path, monkeypatch):
    yield from _engine.__wrapped__(tmp_path, monkeypatch)


@pytest.fixture
def factory(monkeypatch):
    return _factory.__wrapped__(monkeypatch)


def decision(row, **changes):
    return {
        "ecomm_id": row["ecomm_id"],
        "expected_fingerprint": row["fingerprint"],
        "fields": {k: v["value"] for k, v in row["changes"].items()},
        "reason": "Revisé identidad, fuentes y citas de esta ficha y acepto sus datos para el borrador.",
        **changes,
    }


def test_complete_approve_and_recover_same_editor_without_technical_approvals(
    engine, factory
):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        done = flow.step(job["id"], job["revision"])
        doc_id = done["items"][0]["document_id"]
        before = cards(flow, job["id"])["items"][0]
        assert before["changes"] and before["citations"]
        assert not before["approved"]
        assert all(f["state"] == "PENDING" for f in db.get(Dossier, IDENT).facts)

        assert db.get(Document, doc_id).body["source"]["review_state"] == "PENDING"
        result = approve(flow, job["id"], [decision(before)])
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        saved = EcommApiProductWorkspace(db).get(IDENT)
        assert saved["fields"]["title"] and saved["fields"]["description"]
        assert db.get(Document, doc_id).body["source"]["review_state"] == "REVIEWED"
        assert any(f["state"] == "APPROVED" for f in db.get(Dossier, IDENT).facts)
    with Session(engine) as db:
        row = cards(CommercialFlow(db, USER), job["id"])["items"][0]
        assert row["approved"] and row["fields"] == saved["fields"]
        assert row["missing_fields"]  # partial does not block editorial approval
    assert len(factory[0].calls) == 1


def test_late_validation_failure_rolls_back_source_facts_and_editor(engine, factory):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        done = flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        result = approve(flow, job["id"], [decision(row, category_ids=[999999])])
        assert result["items"][0]["state"] == "CONFLICT"
        db.expire_all()
        assert db.get(Document, done["items"][0]["document_id"]).body["source"]["review_state"] == "PENDING"
        assert all(f["state"] == "PENDING" for f in db.get(Dossier, IDENT).facts)
        assert EcommApiProductWorkspace(db).get(IDENT)["version"] == 0


def test_existing_approved_fiche_can_be_edited_and_saved_without_new_content(engine, factory):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        assert approve(flow, job["id"], [decision(row)])["items"][0]["state"] == "SAVED_DRAFT"
        current = cards(flow, job["id"])["items"][0]
        shorter = current["fields"]["description"].splitlines()[0]
        change = decision(current, fields={"description": shorter})
        assert approve(flow, job["id"], [change])["items"][0]["state"] == "SAVED_DRAFT"
        saved = EcommApiProductWorkspace(db).get(IDENT)
        assert saved["fields"]["description"] == shorter
        assert cards(flow, job["id"])["items"][0]["approved"]
        # Lost-response replay never creates an additional editor version.
        assert approve(flow, job["id"], [change])["items"][0]["state"] == "CONFLICT"
        assert EcommApiProductWorkspace(db).get(IDENT)["version"] == saved["version"]


def test_partial_card_uses_captured_identity_when_documentation_unavailable(
    engine, factory
):
    search, _ = factory
    search.results = []
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        assert row["research_error"] and row["fields"]["title"]
        assert not row["citations"] and not row["blockers"]
        result = approve(flow, job["id"], [decision(row)])
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        assert not db.get(Dossier, IDENT).facts


def test_stale_review_and_invented_claim_do_not_approve_source_or_save(engine, factory):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        done = flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        forged = decision(row)
        forged["fields"]["description"] = "Cura enfermedades. Sin gluten."
        result = approve(flow, job["id"], [forged])
        assert result["items"][0]["state"] == "CONFLICT"
        assert all(f["state"] == "PENDING" for f in db.get(Dossier, IDENT).facts)
        assert (
            db.get(Document, done["items"][0]["document_id"]).body["source"][
                "review_state"
            ]
            == "PENDING"
        )
        editor = EcommApiProductWorkspace(db)
        saved = editor.get(IDENT)
        fields = deepcopy(saved["fields"])
        fields["note"] = "Cambio de otro operador"
        editor.save(IDENT, fields, "DRAFT", saved["version"], session=USER)
        assert (
            approve(flow, job["id"], [decision(row)])["items"][0]["state"] == "CONFLICT"
        )
        assert editor.get(IDENT)["fields"]["note"] == "Cambio de otro operador"


def test_unrelated_identity_and_duplicate_decisions_rejected(engine, factory):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        row = cards(flow, job["id"])["items"][0]
        with pytest.raises(ValueError):
            approve(flow, job["id"], [decision(row), decision(row)])
        assert (
            approve(flow, job["id"], [decision(row, ecomm_id="999999999")])["items"][0][
                "state"
            ]
            == "CONFLICT"
        )


def test_denied_source_uses_another_authorized_reference_without_resetting_limits(
    engine, factory, monkeypatch
):
    from urllib.parse import urlsplit
    from test_commercial_research_optimization import reference
    from test_documental_manufacturer_batch_intake import FIRST, SECOND
    from app.services.documental.source_fetch import Result

    search, http = factory
    original = http.get

    def route(host, ip, path, limit):
        if path == urlsplit(FIRST).path:
            http.requests.append((host, ip, path, limit))
            return Result(403, "text/html", b"Access denied", ip)
        return original(
            host,
            ip,
            urlsplit(FIRST).path if path == urlsplit(SECOND).path else path,
            limit,
        )

    monkeypatch.setattr(http, "get", route)
    with Session(engine) as db:
        reference(db, FIRST)
        second = reference(db, SECOND).id
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        assert job["items"][0]["url"] == FIRST
        rejected = flow.step(job["id"], job["revision"])
        assert rejected["items"][0]["url"] == SECOND
        assert rejected["items"][0]["state"] == "PENDING"
        assert rejected["items"][0]["attempts"] == 1
        done = flow.step(job["id"], rejected["revision"])
        assert done["items"][0]["document_id"] == second
        assert done["items"][0]["attempts"] == 2
        assert done["search_requests"] == 0 and not search.calls
        assert all(f["state"] == "PENDING" for f in db.get(Dossier, IDENT).facts)


def test_unchanged_master_recapture_preserves_human_fiche_approval(engine, factory):
    from sqlalchemy import select
    from app.database.models import CatalogSnapshot
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        assert approve(flow, job["id"], [decision(row)])["items"][0]["state"] == "SAVED_DRAFT"
        snapshot = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == "ECOMM_APP_API_STAGE"))
        payload = deepcopy(snapshot.payload)
        payload[0]["captured_at"] = "2026-11-30T12:00:00+00:00"
        snapshot.payload = payload
        db.commit()
        assert cards(flow, job["id"])["items"][0]["approved"]


def test_existing_multi_category_selection_is_not_reinterpreted_as_one_family(engine, factory):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        editor = EcommApiProductWorkspace(db)
        saved = editor.get(IDENT)
        fields = deepcopy(saved["fields"])
        fields["tiendanube"] = {"categories": "1,2,3"}
        editor.save(IDENT, fields, "DRAFT", saved["version"], session=USER)
        row = cards(flow, job["id"])["items"][0]
        result = approve(flow, job["id"], [decision(row)])
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        assert editor.get(IDENT)["fields"]["tiendanube"]["categories"] == "1,2,3"
        # Missing/stale optional categories cannot block a partial hidden send.
        final = cards(flow, job["id"])["items"][0]
        assert "categories" not in final["send_fields"]
        assert final["pending_send"]


def test_optional_seo_over_channel_limit_remains_in_editor_but_not_partial_send(engine, factory):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        editor = EcommApiProductWorkspace(db)
        saved = editor.get(IDENT)
        fields = deepcopy(saved["fields"])
        fields["seo_title"] = "Título comercial de prueba " * 4
        editor.save(IDENT, fields, "DRAFT", saved["version"], session=USER)
        row = cards(flow, job["id"])["items"][0]
        assert "name" in row["send_fields"] and "seo_title" not in row["send_fields"]
        assert row["fields"]["seo_title"] == fields["seo_title"].strip() and row["pending_send"]


def test_explicit_empty_categories_clear_only_local_selection(engine, factory):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        editor = EcommApiProductWorkspace(db)
        saved = editor.get(IDENT)
        fields = deepcopy(saved["fields"])
        fields["tiendanube"] = {"categories": "1,2,3", "clear_categories": "SI", "tags": "conservar"}
        editor.save(IDENT, fields, "DRAFT", saved["version"], session=USER)
        row = cards(flow, job["id"])["items"][0]
        result = approve(flow, job["id"], [decision(row, category_ids=[])])
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        final = cards(flow, job["id"])["items"][0]
        assert final["approved"]
        assert editor.get(IDENT)["fields"]["tiendanube"] == {"tags": "conservar"}
        assert "categories" not in final["send_fields"]
