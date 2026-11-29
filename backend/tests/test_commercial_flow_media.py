"""Grouped licence decisions reuse original-byte validation and atomic SQL."""

from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session
from app.api.routes import commercial_flow as api
from app.services.documental.research import Research
from app.services.documental.media_rights import media_grant_current
from app.services.ecomm_api_product_workspace_service import EcommApiProductWorkspace
from test_stage4_channel_preparation import database as _database, USER
from test_documental_channel_readiness_guard import IDENT

database = _database


def choice(db):
    research = Research(db, USER)
    case = research.dossier(IDENT)
    doc = research._document("local-" + "a" * 32)
    saved = EcommApiProductWorkspace(db).get(IDENT)
    media = saved["fields"]["media"][0]
    return {
        "ecomm_id": IDENT,
        "expected_dossier_version": case.version,
        "expected_workspace_version": saved["version"],
        "document_id": doc.id,
        "document_version": doc.version,
        "media_url": media["url"],
        "media_kind": media["kind"],
        "source_url": media["source_url"],
        "location": "texto/linea/6",
        "quote": doc.body["sections"]["texto/linea/6"],
        "reason": "Revisión humana sintética de la licencia exacta, presentación y recurso guardado.",
        "decision": "APPROVED",
        "licence_basis": "OWNER_AUTHORIZATION",
    }


def test_grouped_permissions_atomic_and_never_approve_facts_or_wrong_variants(
    database, monkeypatch
):
    monkeypatch.setattr(
        api,
        "CommercialFlow",
        lambda *_: SimpleNamespace(
            job=lambda _: SimpleNamespace(items=[{"ecomm_id": IDENT}])
        ),
    )
    with Session(database) as db:
        research = Research(db, USER)
        case = research.dossier(IDENT)
        case.history = [
            event
            for event in case.history
            if event.get("action") != "MEDIA_RIGHTS_REVIEW"
        ]
        db.commit()
        original = deepcopy(case.facts)
        body = choice(db)
        invalid = {
            **body,
            "media_url": "https://unauthorized.example.com/other-product.jpg",
        }
        with pytest.raises(HTTPException) as caught:
            api.media_review(
                uuid4(), api.MediaReviews(items=[body, invalid], confirm=True), db, USER
            )
        assert caught.value.status_code == 409
        case = research.dossier(IDENT)
        resource = EcommApiProductWorkspace(db).get(IDENT)["fields"]["media"][0]
        assert not media_grant_current(research, case, resource)
        assert case.facts == original
        success = api.media_review(
            uuid4(), api.MediaReviews(items=[choice(db)], confirm=True), db, USER
        )
        assert success["automatic_permissions"] == 0 and len(success["items"]) == 1
        assert media_grant_current(research, research.dossier(IDENT), resource)
        assert research.dossier(IDENT).facts == original


def test_grouped_permission_rejects_duplicates_and_stale_editor(database, monkeypatch):
    monkeypatch.setattr(
        api,
        "CommercialFlow",
        lambda *_: SimpleNamespace(
            job=lambda _: SimpleNamespace(items=[{"ecomm_id": IDENT}])
        ),
    )
    with Session(database) as db:
        body = choice(db)
        with pytest.raises(HTTPException, match="409"):
            api.media_review(
                uuid4(), api.MediaReviews(items=[body, body], confirm=True), db, USER
            )
        body["expected_workspace_version"] -= 1
        with pytest.raises(HTTPException, match="409"):
            api.media_review(
                uuid4(), api.MediaReviews(items=[body], confirm=True), db, USER
            )
