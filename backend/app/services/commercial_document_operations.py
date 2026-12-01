"""Small commercial adapters over existing originals, identity review and queue."""

from copy import deepcopy
from types import SimpleNamespace
from .commercial_enrichment_operations import belongs, collect_documents
from .documental.research import Research
from .documental.local_documents import LocalDocuments
from .documental.contracts import Incorporate
from .documental.proposals import Proposals
from .editorial_batches.context import AtomicSession


def context(flow, job_id, eid):
    belongs(flow, job_id, eid)
    from .commercial_channel_export_service import _budget

    _budget(flow.db, [eid])
    research = Research(AtomicSession(flow.db), flow.session)
    case = research.dossier(eid)
    docs = research.documents(eid)
    return {
        "dossier_version": case.version,
        "identity": case.identity,
        "documents": [
            {
                "id": d.id,
                "version": d.version,
                "title": d.body.get("title", d.id),
                "source_url": d.body.get("source", {}).get("reference_url"),
                "identity": d.body.get("identity", {}),
                "status": d.body.get("parse_status"),
                "source_state": d.body.get("source", {}).get("review_state"),
                "sha256": d.body.get("original", {}).get("sha256"),
                "reader_version": d.body.get("reader_version"),
                "can_reparse": d.body.get("origin_kind") == "FILE"
                and d.body.get("original", {}).get("content_type") == "text/html"
                and d.body.get("source", {}).get("review_state")
                in {"PENDING", "REVIEWED"},
                "issues": research.identity_blockers(case, d),
                "claims": d.body.get("claims", [])[:40],
            }
            for d in docs[:10]
        ],
        "automatic_approvals": 0,
    }


def operate(flow, job_id, eid, body):
    try:
        return _operate(flow, job_id, eid, body)
    except Exception:
        # Legacy HTTP wrappers preserve automatic invalidations on 409. This
        # composed human decision must instead be atomic (including provenance).
        flow.db.rollback()
        raise


def _operate(flow, job_id, eid, body):
    """Explicit local decisions or resume of the already authorized queue."""
    atomic = AtomicSession(flow.db)
    Proposals(atomic, flow.session).lock_edit(eid)
    job = flow.service._job(job_id, locked=True)
    belongs(flow, job_id, eid)
    if job.revision != body.expected_job_revision or any(
        r["state"] == "RUNNING" for r in job.items
    ):
        raise ValueError(
            "El trabajo cambió o está ejecutándose; actualizá antes de decidir"
        )
    research = Research(atomic, flow.session)
    case = research.dossier(eid)
    research.expect(case, body.expected_dossier_version)
    if body.action == "REGISTER_URL":
        LocalDocuments(atomic, flow.session).incorporate(
            eid,
            Incorporate(
                kind="URL",
                expected_version=case.version,
                reference_url=body.url,
                provenance_note=body.reason,
                authorized_local_processing=True,
            ),
            {},
        )
        from .documental.research_strategy import context as source_context
        from .documental.source_access import permit
        from .documental.source_intake_queue import now
        from .editorial_batches.context import sources

        rows = deepcopy(job.items)
        row = next(r for r in rows if r["ecomm_id"] == eid)
        metadata = row["automation"]
        internal = source_context(
            flow.db, eid, sources(flow.db)[eid], research.documents(eid)
        )
        metadata["internal_context"] = internal
        if metadata.get("search"):
            metadata["search_history"] = [
                *metadata.get("search_history", []),
                metadata["search"],
            ][-2:]
        candidates = []
        for ref in internal["references"]:
            try:
                permit(flow.db, ref["url"], flow.service.queue.base_hosts)
                allowed = True
            except ValueError:
                allowed = False
            candidates.append(
                {
                    **ref,
                    "title": "Referencia registrada por el operador",
                    "snippet": "",
                    "domain_authorized": allowed,
                    "access_review_required": not allowed,
                    "source_kind": "OFFICIAL_CANDIDATE" if allowed else "SECONDARY",
                    "official_verified": False,
                }
            )
        metadata["search"] = {
            "provider": "INTERNAL_REFERENCES",
            "queried_at": now().isoformat(),
            "results": candidates,
            "official_verified": False,
            "cost_known": False,
        }
        flow.service.queue._update(
            job, rows, "OPERATOR_REFERENCE_REGISTERED_NO_NETWORK"
        )
    elif body.action in {"REPARSE", "REVIEW_IDENTITY"}:
        doc = LocalDocuments(atomic, flow.session).document(eid, body.document_id)
        if doc.version != body.document_version:
            raise ValueError("El original cambió; recuperá la versión vigente")
        if body.action == "REPARSE":
            LocalDocuments(atomic, flow.session).reparse_saved_html(
                eid, doc.id, case.version, doc.version
            )
        else:
            from .documental.source_intake_pipeline import check_identity
            from .editorial_batches.context import sources

            row = next(r for r in job.items if r["ecomm_id"] == eid)
            check_identity(
                row, sources(flow.db)
            )  # shared codes/packs/conflicts remain unwaivable
            if doc.body.get("source", {}).get("review_state") == "PENDING":
                LocalDocuments(atomic, flow.session).provenance(
                    eid,
                    doc.id,
                    SimpleNamespace(
                        expected_document_version=doc.version,
                        decision="REVIEWED",
                        reason=body.reason,
                    ),
                )
            case = research.dossier(eid)
            research.review_document_identity(
                eid, case.version, doc.id, doc.version, "APPROVED", body.reason
            )
        case = research.dossier(eid)
        research.extract(
            eid, case.version, doc.id, doc.version
        )  # pending only; no automatic fact review
    elif body.action != "CONTINUE":
        raise ValueError("Operación documental desconocida")
    if body.action == "CONTINUE":
        flow.db.commit()
        # Existing URL references, policies, quotas, claims and executor remain authoritative.
        current = flow.detail(job_id)
        flow.service.revisit_references(
            job_id,
            current["revision"],
            eid,
            selected_url=body.url,
            allow_completed=True,
        )
        current = flow.detail(job_id)
        flow.control(job_id, current["revision"], "resume")
    elif body.action in {"REPARSE", "REVIEW_IDENTITY"}:
        job = flow.service._job(job_id, locked=True)
        rows = deepcopy(job.items)
        row = next(r for r in rows if r["ecomm_id"] == eid)
        row.update(
            document_id=doc.id,
            url=doc.body["source"].get("reference_url"),
            state="IMPORTED",
            error=None,
            next_action="REVIEW_EVIDENCE",
        )
        from .documental.source_intake_pipeline import (
            receipt_for_document,
            PipelineError,
        )

        row["processing"] = {
            k: v
            for k, v in row.get("processing", {}).items()
            if k in {"download_attempts", "http_requests_reported"}
        }
        try:
            row["processing"].update(
                receipt_for_document(flow.db, row, doc.id, allow_current=True)
            )
        except PipelineError as exc:
            row["error"] = exc.public_message
        flow.service.queue._update(job, rows, "SAVED_ORIGINAL_REVIEWED_LOCALLY")
        collect_documents(flow, job_id, [eid])
    flow.db.commit()
    return context(flow, job_id, eid)
