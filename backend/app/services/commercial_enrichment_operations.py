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
    from .documental.source_intake_pipeline import (
        check_research_identity,
        receipt_for_document,
    )
    from .editorial_batches.context import sources
    from .documental.storage import Document

    _budget(flow.db, ids)
    catalog = sources(flow.db)
    job = flow.job(job_id)
    for row in job.items:
        if row["ecomm_id"] not in ids:
            continue
        try:
            check_research_identity(row, catalog)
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
    case = research.dossier(eid)
    result["candidates"] = candidates(research, case)
    from .documental.catalog_media import captured_candidates
    for resource in captured_candidates(flow.db, case, research.source_record(eid)):
        if not any(r["url"] == resource["url"] and r["kind"] == resource["kind"] for r in result["candidates"]):
            result["candidates"].append(resource)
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
    if not candidate or (not document_id and candidate.get("origin") not in {"ECOMM_VARIANT_CAPTURE", "TN_VERIFIED_LINK_CAPTURE"}):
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


def continue_research(flow, job_id, eid):
    """At most three existing transport attempts; no additional paid searches.

    Keep every original and receipt. Failures on an additional source never
    discard the first usable original or retry an uncertain result.
    """
    from .documental.source_intake_queue import _processing, MAX_ATTEMPTS, now
    from .documental.source_access import permit
    from .documental.storage import Dossier
    from .documental.commercial_secondary import search_references

    job = flow.service._job(job_id, locked=True)
    rows = deepcopy(job.items)
    row = next(r for r in rows if r["ecomm_id"] == eid)
    metadata = row["automation"]
    archived = metadata.get("contrasted_originals", [])
    if row["state"] == "BLOCKED" and archived:
        prior = archived[-1]
        failed_url = row.get("url")
        failed_code = row.get("processing", {}).get("error_code")
        usage = {
            k: row.get("processing", {}).get(k)
            for k in ("download_attempts", "http_requests_reported")
        }
        metadata["additional_source_errors"] = [
            *metadata.get("additional_source_errors", []),
            {
                "url": row.get("url"),
                "reason": row.get("error"),
                "at": now().isoformat(),
            },
        ][-3:]
        row.update(
            state="IMPORTED",
            document_id=prior["document_id"],
            url=prior["url"],
            error=None,
            next_action="REVIEW_EVIDENCE",
            processing={**deepcopy(prior["processing"]), **usage},
        )
        metadata["attempted_sources"] = [
            *metadata.get("attempted_sources", []),
            failed_url,
        ][-10:]
        if (
            failed_code
            not in {
                "SOURCE_HTTP_403",
                "SOURCE_HTTP_404",
                "SOURCE_HTTP_410",
                "SOURCE_ROBOTS_BLOCKED",
            }
            or row["attempts"] >= MAX_ATTEMPTS
        ):
            flow.service.queue._update(job, rows, "PARTIAL_RESEARCH_PRESERVED")
            return
    if row["state"] not in {"IMPORTED", "ALREADY_PRESENT"} or not row.get(
        "document_id"
    ):
        return
    if not any(r["document_id"] == row["document_id"] for r in archived):
        archived.append(
            {
                "document_id": row["document_id"],
                "url": row["url"],
                "processing": deepcopy(row["processing"]),
            }
        )
    metadata["contrasted_originals"] = archived[-3:]
    if len(archived) >= 3 or row["attempts"] >= MAX_ATTEMPTS:
        flow.service.queue._update(job, rows, "RESEARCH_SOURCE_LIMIT")
        return
    case = flow.db.get(Dossier, eid)
    facts = [
        f
        for f in (case.facts if case else [])
        if f["state"] not in {"REVOKED", "REJECTED", "STALE"}
    ]
    from .documental.media_candidates import candidates

    research = Research(AtomicSession(flow.db), flow.session)
    if (
        case
        and any(f["field"] == "product_description" for f in facts)
        and any(c.get("document_id") for c in candidates(research, case))
    ):
        flow.service.queue._update(job, rows, "RESEARCH_SUFFICIENT_FOR_REVIEW")
        return
    docs = research.documents(eid)
    if (
        sum((d.body.get("original") or {}).get("size", 0) for d in docs)
        > 2 * 1024 * 1024
    ):
        flow.service.queue._update(job, rows, "RESEARCH_CONTEXT_BUDGET")
        return
    attempted = {r["url"] for r in archived} | set(
        metadata.get("attempted_sources", [])
    )
    refs = search_references(row)
    from .documental.research_strategy import source_priority
    for ref in sorted(refs, key=lambda r: (source_priority(r),-r.get("score", 0))):
        if (
            ref["url"] in attempted
            or ref.get("identity_blockers")
            or ref.get("score", 0) < 20
        ):
            continue
        try:
            permit(flow.db, ref["url"], flow.service.queue.base_hosts)
        except ValueError:
            continue
        metadata["attempted_sources"] = list(attempted)
        metadata.pop("refresh_receipt", None)
        metadata["reused_original"] = False
        usage = {
            k: row.get("processing", {}).get(k, 0)
            for k in ("download_attempts", "http_requests_reported")
        }
        row.update(
            state="PENDING",
            url=ref["url"],
            document_id=None,
            error=None,
            next_action="FETCH_URL",
            claim_token=None,
            claim_until=None,
            processing={},
        )
        row["processing"] = {**_processing(row), **usage}
        flow.service.queue._update(job, rows, "DEEPEN_AUTHORIZED_SOURCE")
        return
    flow.service.queue._update(job, rows, "RESEARCH_REVIEW_AVAILABLE")


def source_choices(research, case, source, current):
    """Human alternatives, never a consensus that silently approves sources."""
    from .commercial_cards import card_proposals, captured_facts
    from document_reader.product_measures import compatible

    facts = [
        f
        for f in case.facts
        if f["state"] in {"PENDING", "APPROVED", "STALE"}
        and not research.blockers(case, f, include_conflicts=False)
    ]
    conflicting = {
        f["field"]
        for f in facts
        if any(
            o["field"] == f["field"] and not compatible(f["field"], f, o) for o in facts
        )
    }
    if not conflicting:
        return []
    result = []
    for doc in research.documents(case.ecomm_id):
        chosen = [f for f in facts if f["document_id"] == doc.id]
        relevant = {f["field"] for f in chosen} & conflicting
        if not relevant:
            continue
        others = [
            f
            for f in facts
            if f["field"] not in conflicting
            and f["field"] not in {c["field"] for c in chosen}
        ]
        proposals, _ = card_proposals(
            captured_facts(source, [*others, *chosen], enhanced=True), enhanced=True
        )
        rejected = [
            o["id"]
            for o in facts
            if o["document_id"] != doc.id
            and o["field"] in relevant
            and any(
                c["field"] == o["field"] and not compatible(o["field"], o, c)
                for c in chosen
            )
        ]
        changes = {k: v for k, v in proposals.items() if current.get(k) != v["value"]}
        result.append(
            {
                "document_id": doc.id,
                "document_version": doc.version,
                "title": doc.body.get("title", doc.id),
                "url": doc.body.get("source", {}).get("reference_url"),
                "changes": changes,
                "rejected_fact_ids": rejected,
                "automatic_approval": False,
            }
        )
    return result[:10]


def preview_resource(flow,job_id,eid,request):
    """Explicit same-origin raster preview under the existing access policy.

    No original/editor/media write and no grant. Only request accounting is
    persisted, before I/O; uncertain requests consume a slot, never auto-retry.
    """
    import base64
    from datetime import datetime,timezone
    from .documental.source_access import permit,effective_hosts,recheck
    from .documental.source_fetch import fetch_preview_image
    from .documental.storage import Document
    belongs(flow,job_id,eid)
    data=media_context(flow,job_id,eid)
    resource=next((c for c in [*data['candidates'],*data['entries']] if c['url']==request.url and c['kind']=='IMAGE' and c.get('document_id')==request.document_id),None)
    if not resource:raise ValueError('La imagen no corresponde a un candidato documental de esta variante')
    doc=flow.db.get(Document,request.document_id)
    if not doc or doc.version!=request.document_version or doc.body.get('associated_ecomm_id')!=eid:
        raise ValueError('Cambió el documento de la imagen')
    pin=(doc.version,doc.digest)
    access=permit(flow.db,request.url,flow.service.queue.base_hosts)
    configured=','.join(sorted(effective_hosts(flow.db,flow.service.queue.base_hosts)))
    flow.service._before_network()
    job=flow.service._job(job_id,locked=True)
    rows=deepcopy(job.items);row=next(r for r in rows if r['ecomm_id']==eid)
    day=datetime.now(timezone.utc).date().isoformat()
    usage=row['automation'].get('image_previews',{})
    from .documental.storage import digest
    failure_key = digest({"url":request.url,"document":pin,"access":access,"day":day})
    previous_error = row['automation'].get('image_preview_failures',{}).get(failure_key)
    if previous_error:
        raise ValueError(previous_error + ". No se repitió la consulta; revisá la fuente o actualizá su permiso/documento.")
    count=usage.get('count',0) if usage.get('day')==day else 0
    if count>=8:raise ValueError('Límite de ocho consultas de imágenes por variante y día en este trabajo')
    row['automation']['image_previews']={'day':day,'count':count+1}
    flow.service.queue._update(job,rows,'EXPLICIT_IDENTIFICATION_IMAGE_REQUEST')
    flow.service._before_network()
    try:
        raw,trace=fetch_preview_image(request.url,configured)
    except Exception as exc:
        # Persist a bounded, non-sensitive error category. Repeated clicks do
        # not spend more requests on an unchanged failed source/policy/version.
        text = str(exc).casefold() if isinstance(exc, ValueError) else ""
        code = getattr(exc, "code", "")
        message = ("Miniatura bloqueada por robots" if "ROBOT" in code or "robots" in text else
                   "Miniatura rechazada: formato, firma, tamaño o dimensiones no admitidos" if any(t in text for t in ("formato","firma","tipo","tamaño","dimensiones")) else
                   "Miniatura no disponible: error de red o restricción de acceso")
        flow.db.rollback()
        current_job=flow.service._job(job_id,locked=True)
        current_rows=deepcopy(current_job.items)
        current_row=next(r for r in current_rows if r['ecomm_id']==eid)
        errors=current_row['automation'].get('image_preview_failures',{})
        current_row['automation']['image_preview_failures']={**dict(list(errors.items())[-15:]), failure_key:message}
        flow.service.queue._update(current_job,current_rows,'IDENTIFICATION_IMAGE_REJECTED')
        raise ValueError(message) from None
    flow.db.expire_all()
    doc=flow.db.get(Document,request.document_id)
    if not doc or (doc.version,doc.digest)!=pin:raise ValueError('Cambió el original durante la consulta')
    current=media_context(flow,job_id,eid)
    if not any(c["url"]==request.url and c.get("document_id")==request.document_id for c in [*current["candidates"],*current["entries"]]):
        raise ValueError("Cambió la identidad de la variante durante la consulta")
    recheck(flow.db,request.url,flow.service.queue.base_hosts,access)
    return {'data_url':'data:'+trace['content_type']+';base64,'+base64.b64encode(raw).decode(),
            'sha256':trace['sha256'],'width':trace['width'],'height':trace['height'],
            'commercial_permission_granted':False,'stored':False,'source_url':request.url}
