"""Adapters over the existing editor, proposal and media-rights services."""

from copy import deepcopy
from sqlalchemy import select
from app.database.models import KikiAiEditorialDraft
from app.services.documental.proposals import Proposals, AI_MODEL
from app.services.documental.research import Research
from app.services.documental.media_candidates import candidates
from app.services.documental.media_rights import media_review_registry
from app.services.editorial_batches.context import AtomicSession
from app.services.ecomm_api_product_workspace_service import EcommApiProductWorkspace


def belongs(flow, job_id, eid):
    job = flow.job(job_id)
    if job.state == "CANCELLED" or not any(r["ecomm_id"] == eid for r in job.items):
        raise ValueError("La variante no pertenece a este trabajo comercial activo")
    return job


def collect_documents(flow, job_id, ids):
    """Corroborate archived originals without another download or approval."""
    from .commercial_channel_export_service import _budget
    from .documental.source_intake_pipeline import check_identity, receipt_for_document
    from .editorial_batches.context import sources
    from .documental.storage import Document

    _budget(flow.db, ids)
    catalog = sources(flow.db)
    job = flow.job(job_id)
    for row in job.items:
        if row["ecomm_id"] not in ids:
            continue
        try:
            check_identity(row, catalog)
        except ValueError:
            continue
        docs = flow.db.scalars(
            select(Document)
            .where(Document.body["associated_ecomm_id"].as_string() == row["ecomm_id"])
            .limit(11)
        ).all()
        if len(docs) > 10:
            continue
        for doc in docs:
            if doc.body.get("parse_status") != "TEXT_EXTRACTED" or doc.body.get(
                "source", {}
            ).get("review_state") in {"REJECTED", "REVOKED"}:
                continue
            try:
                with flow.db.begin_nested():
                    probe = {
                        **row,
                        "url": doc.body.get("source", {}).get("reference_url"),
                        "document_id": doc.id,
                        "processing": {},
                    }
                    # Match provenance review's Control -> Document lock order.
                    research = Research(AtomicSession(flow.db), flow.session)
                    receipt_for_document(flow.db, probe, doc.id, allow_current=True)
                    case = research.dossier(row["ecomm_id"])
                    research.extract(row["ecomm_id"], case.version, doc.id, doc.version)
            except ValueError:
                continue  # Unusable originals stay visible for human review.
    flow.db.commit()


def copy_proposal(db, session, eid):
    # No draft creation or provider call from a read-only card.
    record = db.scalar(
        select(KikiAiEditorialDraft)
        .where(
            KikiAiEditorialDraft.product_key == Proposals.product_prefix + eid,
            KikiAiEditorialDraft.model == AI_MODEL,
        )
        .order_by(KikiAiEditorialDraft.id.desc())
        .limit(1)
    )
    if record is None:
        return None

    class ReadPreview(Proposals):
        def lock_edit(self, ident):
            pass  # Only a preview; applying always revalidates under editor CAS.

    proposals = ReadPreview(AtomicSession(db), session)
    edit, item, facts, pin = proposals.context(eid)
    if record.review_status not in {"PENDING_REVIEW", "REVIEWED"} or proposals.validity(
        record, edit, item, pin
    ):
        return None
    meta = proposals.meta(record)
    return {
        "id": record.id,
        "revision": len(record.history),
        "fields": deepcopy(
            {
                key: value
                for key, value in meta["fields"].items()
                if key in meta.get("ai_fields", [])
            }
        ),
        "usage": meta.get("provider_usage"),
        "automatic_save": False,
    }


def generate_copy(flow, job_id, items):
    if (
        not items
        or len(items) > 20
        or len({i["ecomm_id"] for i in items}) != len(items)
    ):
        raise ValueError("Seleccioná hasta 20 variantes diferentes")
    from .commercial_cards import card
    from .commercial_channel_export_service import _budget

    _budget(flow.db, [i["ecomm_id"] for i in items])
    results = []
    for item in items:
        eid = item["ecomm_id"]
        try:
            job = belongs(flow, job_id, eid)
            row = next(r for r in job.items if r["ecomm_id"] == eid)
            preview = card(flow, row, budget_checked=True)
            if (
                not preview["approved"]
                or preview["fingerprint"] != item["expected_fingerprint"]
            ):
                raise ValueError(
                    "Revisá y aprobá la ficha vigente antes de mejorar la redacción"
                )
            proposal = Proposals(flow.db, flow.session).generate_ai(
                eid, preview["workspace_version"], commercial_flow=True
            )
            flow.db.commit()
            results.append(
                {
                    "ecomm_id": eid,
                    "state": "REVIEW_REQUIRED",
                    "draft_id": proposal["draft_id"],
                }
            )
        except ValueError as exc:
            flow.db.rollback()
            results.append({"ecomm_id": eid, "state": "BLOCKED", "reason": str(exc)})
    return {
        "items": results,
        "automatic_save": False,
        "automatic_external_writes": False,
    }


def media_context(flow, job_id, eid):
    belongs(flow, job_id, eid)
    from .commercial_channel_export_service import _budget

    _budget(flow.db, [eid])
    research = Research(AtomicSession(flow.db), flow.session)
    saved = EcommApiProductWorkspace(AtomicSession(flow.db)).get(
        eid, session=flow.session
    )
    result = media_review_registry(research, eid, saved["fields"])
    result["candidates"] = candidates(research, research.dossier(eid))
    return result


def add_media(
    flow, job_id, eid, expected_version, url, kind, document_id, document_version
):
    belongs(flow, job_id, eid)
    atomic = AtomicSession(flow.db)
    Proposals(atomic, flow.session).lock_edit(eid)
    data = media_context(flow, job_id, eid)
    if data["workspace_version"] != expected_version:
        raise ValueError("Cambió la ficha antes de incorporar el recurso")
    candidate = next(
        (
            r
            for r in data["candidates"]
            if r["url"] == url
            and r["kind"] == kind
            and r.get("document_id") == document_id
            and r.get("document_version") == document_version
        ),
        None,
    )
    if not candidate:
        raise ValueError(
            "El recurso no pertenece al original vigente del producto exacto"
        )
    editor = EcommApiProductWorkspace(atomic)
    saved = editor.get(eid, session=flow.session)
    fields = deepcopy(saved["fields"])
    if not any(r["url"] == url and r["kind"] == kind for r in fields["media"]):
        fields["media"].append(
            {key: candidate[key] for key in ("url", "kind", "alt", "source_url")}
        )
        editor.save(eid, fields, "DRAFT", expected_version, session=flow.session)
    flow.db.commit()
    return media_context(flow, job_id, eid)


def review_resource(flow, job_id, eid, request):
    """One human licence decision; keep the original rights verifier authoritative."""
    from types import SimpleNamespace
    from .documental.local_documents import LocalDocuments
    from .documental.media_rights import review_media_rights

    belongs(flow, job_id, eid)
    if request.ecomm_id != eid:
        raise ValueError("El permiso pertenece a otra variante")
    atomic = AtomicSession(flow.db)
    Proposals(atomic, flow.session).lock_edit(eid)
    research = Research(atomic, flow.session)
    case = research.dossier(eid)
    research.expect(case, request.expected_dossier_version)
    editor = EcommApiProductWorkspace(atomic)
    saved = editor.get(eid, session=flow.session)
    if saved["version"] != request.expected_workspace_version:
        raise ValueError("La ficha cambió antes de revisar el permiso")
    doc = research._document(request.document_id)
    research.validate_document(eid, doc)
    if doc.version != request.document_version:
        raise ValueError("El documento del permiso cambió")
    fields = deepcopy(saved["fields"])
    media = next(
        (
            r
            for r in fields["media"]
            if r["url"] == request.media_url and r["kind"] == request.media_kind
        ),
        None,
    )
    if media is None:
        raise ValueError("Incorporá primero este recurso a la ficha")
    if request.decision == "APPROVED":
        if doc.body.get("source", {}).get("review_state") == "PENDING":
            LocalDocuments(atomic, flow.session).provenance(
                eid,
                doc.id,
                SimpleNamespace(
                    expected_document_version=doc.version,
                    decision="REVIEWED",
                    reason=request.reason,
                ),
            )
            case = research.dossier(eid)
            if doc.body.get("parse_status") == "TEXT_EXTRACTED":
                research.extract(eid, case.version, doc.id, doc.version)
        if request.source_url != doc.body.get("source", {}).get("reference_url"):
            raise ValueError(
                "La autorización debe señalar la procedencia real del documento"
            )
        if media.get("source_url") != request.source_url:
            media["source_url"] = request.source_url
            saved = editor.save(
                eid, fields, "DRAFT", saved["version"], session=flow.session
            )
    case = research.dossier(eid)
    review_media_rights(
        research,
        eid,
        case.version,
        doc.id,
        doc.version,
        request.media_url,
        request.media_kind,
        request.source_url,
        request.decision,
        request.licence_basis,
        request.location,
        request.quote,
        request.reason,
        alt_text=media["alt"],
        presentation=fields["presentation"],
        valid_until=request.valid_until,
        expected_workspace_version=saved["version"],
    )
    flow.db.commit()
    return media_context(flow, job_id, eid)
