"""One provider branch in the existing queue/editor, with independent paid ledger.

No Document, fake original/hash or automatic fact approval is created. A reserved
attempt is never retried, even after a crash or unknown HTTP outcome.
"""
from copy import deepcopy
from datetime import datetime, timedelta
import json
from uuid import uuid4
from sqlalchemy import select, text

from app.core.config import get_settings
from app.database.models import CatalogSnapshot
from app.services.editorial_batches.context import sources
from .storage import digest
from .source_intake_pipeline import identity_pin, check_research_identity
from .source_intake_queue import now, _processing
from . import openai_web_research as web

POLICY = "OPENAI_WEB_PILOT"
REPLAYABLE_FAILURES = frozenset({"OPENAI_NO_NATIVE_CITATIONS", "OPENAI_INVALID_FIELDS", "OPENAI_RESEARCH_REJECTED"})


def replayable(receipt):
    trace = receipt.get("provider_trace") or receipt.get("trace") or {}
    # Old post-envelope validation failures passed the completed-response gate.
    # Never infer completion for HTTP errors, interrupted/uncertain attempts.
    completed = receipt.get("state") == "COMPLETED" and not receipt.get("failure")
    known_failure = (receipt.get("failure") or {}).get("code") in REPLAYABLE_FAILURES
    status = trace.get("provider_status")
    return bool((completed or known_failure) and status in (None, "completed") and trace.get("generated_content"))



def settings():
    config = get_settings()
    if not config.kiki_openai_research_enabled or not config.kiki_ai_enabled or not config.kiki_ai_api_key.strip():
        raise ValueError("OpenAI Web Search no está habilitado/configurado; no se consultó ningún proveedor")
    return config


def pilot(db):
    record = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == POLICY))
    return deepcopy(record.payload[0]) if record else {"version": 0, "max_items": 1, "history": []}


def provider(job):
    return job.items[0].get("automation", {}).get("research_provider", "TAVILY")


def initialize(service, job, selected):
    existing = job.items[0].get("automation", {}).get("research_provider")
    if not existing and job.items[0].get("automation", {}).get("commercial_flow"):
        existing = "TAVILY"
    if existing:
        if existing != selected:
            raise ValueError("La clave del lote ya pertenece a otro proveedor; no se consumieron ambos")
        return
    rows = deepcopy(job.items)
    for row in rows:
        row["automation"]["research_provider"] = selected
        if selected == web.PROVIDER:
            row.update(state="PENDING", document_id=None, url="", error=None, next_action="RESEARCH_WITH_OPENAI", attempts=0, claim_token=None, claim_until=None)
            row["processing"] = {**_processing(row), "phase": "PENDING", "retryable": False, "error_code": None}
            row["automation"].update(phase="OPENAI_WEB_RESEARCH", search=None, proposal=None, additional_cached_originals=[], contrasted_originals=[])
    service.queue._update(job, rows, "RESEARCH_PROVIDER_EXPLICITLY_SELECTED")


def cache_key(identity, config):
    return digest({"schema": 1, "identity": identity, "model": config.kiki_openai_research_model or config.kiki_ai_model, "max_tool_calls": config.kiki_openai_research_max_tool_calls, "max_output_tokens": config.kiki_openai_research_max_output_tokens})


def cached(db, key, hours):
    # Read only bounded research receipts, never provider tokens or originals.
    records = db.scalars(select(CatalogSnapshot).where(CatalogSnapshot.source.startswith("OAIWEB:"), CatalogSnapshot.updated_at >= now() - timedelta(hours=hours)).order_by(CatalogSnapshot.updated_at.desc()).limit(1000))
    for record in records:
        attempt = record.payload[0]
        result = attempt.get("result") if attempt.get("state") == "COMPLETED" else next((r.get("result") for r in reversed(attempt.get("validation_history", [])) if r.get("policy") == web.CITATION_POLICY and r.get("state") == "COMPLETED"), None)
        if attempt.get("cache_key") == key and result:
            try:
                result = web.revalidate_content(result, attempt["identity"])
            except (ValueError, KeyError):
                continue
            if not result.get("fields"):
                continue
            when = datetime.fromisoformat(result["researched_at"])
            if when.tzinfo and timedelta(0) <= now() - when <= timedelta(hours=hours):
                return record.source, deepcopy(result)
    return None


def _recover_editorial(flow, row):
    """Reuse only saved copy with identical candidate support, never call OpenAI."""
    from . import automatic_editorial as editorial
    previous = row["automation"].get("editorial_before_recovery") or {}
    if previous.get("state") != "COMPLETED" or not previous.get("receipt"):
        return
    record = flow.db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == previous["receipt"]))
    body = record.payload[0] if record else {}
    if body.get("state") != "COMPLETED" or body.get("ecomm_id") != row["ecomm_id"] or body.get("input_pin") != previous.get("input_pin"):
        return
    try:
        ctx = editorial.context(flow.service, row, get_settings())
        old = {c["id"]: c for c in body.get("input_candidates", [])}
        current = {c["id"]: c for c in ctx["candidates"]}
        supported = {}
        for key, value in previous.get("fields", {}).items():
            ids = value.get("input_candidate_ids") or []
            if ids and all(i in old and old[i] == current.get(i) for i in ids):
                supported[key] = value
        checked, held = editorial.validate(supported, ctx, row["expected_identity_v2"])
        if checked:
            row["automation"]["editorial"] = {**previous, "fields": {**ctx["fields"], **checked}, "input_pin": ctx["pin"], "held": held,
                "revalidated_from_stored": True, "cache_reused": True, "reason": "Redacción guardada revalidada con respaldo idéntico; sin nueva llamada paga"}
    except ValueError:
        # Expired/changed evidence cannot be renewed by local recovery.
        return


def _attach(row, record, result, *, reused=False, offline=False):
    reused = reused or row.get("automation", {}).get("openai_cache_reused", False)
    row["automation"].update(openai_attempt=record, openai_research=deepcopy(result), openai_cache_reused=reused, phase="HUMAN_FIELD_REVIEW")
    row.update(state="ALREADY_PRESENT", document_id=None, error=None, claim_token=None, claim_until=None, next_action="REVIEW_CITED_WEB_CANDIDATES")
    if not result["fields"]:
        _blocked(row, "La búsqueda se ejecutó, pero no hay campos ordinarios con citas válidas para aprobar; revisar faltantes y evidencia crítica", "OPENAI_NO_REVIEWABLE_FIELDS")
        return
    row["processing"] = {**_processing(row), "phase": "WEB_CANDIDATES", "finished_at": now().isoformat(), "retryable": False, "error_code": None}
    if offline and row["automation"].get("commercial_flow", {}).get("editorial_pipeline"):
        previous = row["automation"].get("editorial")
        if previous:
            row["automation"]["editorial_before_recovery"] = previous
        row["automation"]["editorial"] = {"state": "RECOVERED_CANDIDATES", "reason": "Candidatos recuperados para revisión humana; sin nueva redacción paga ni aprobación automática"}
    elif row["automation"].get("commercial_flow", {}).get("editorial_pipeline"):
        row["automation"]["editorial"] = {"state": "PENDING"}
        row.update(state="PENDING", next_action="AUTOMATIC_EDITORIAL")


def _blocked(row, message, code):
    row.update(state="BLOCKED", error=message, claim_token=None, claim_until=None, next_action="REVIEW_RESEARCH_ATTEMPT")
    row["processing"] = {**_processing(row), "phase": "BLOCKED", "finished_at": now().isoformat(), "retryable": False, "error_code": code}


def _same_identity(db, row):
    current = sources(db)
    check_research_identity(row, current)
    if identity_pin(current[row["ecomm_id"]]) != row["expected_identity_v2"]:
        raise ValueError("Cambió la identidad exacta de la variante durante la investigación")


def step(service, ident, revision, *, client=None):
    config = settings()
    job = service._job(ident, locked=True)
    if provider(job) != web.PROVIDER or job.revision != revision or job.state == "CANCELLED":
        raise ValueError("El lote cambió, fue cancelado o pertenece a otro proveedor")
    from app.services.commercial_flow import CommercialFlow
    if CommercialFlow.paused(job):
        raise ValueError("El lote está pausado")
    if any(r.get("automation", {}).get("editorial", {}).get("state") in {"PENDING", "RUNNING"} for r in job.items):
        from .automatic_editorial import step as editorial_step
        return editorial_step(service, ident, revision)
    rows = deepcopy(job.items)
    running = next((r for r in rows if r["state"] == "RUNNING"), None)
    if running:
        record = service.db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == running["automation"].get("openai_attempt")))
        body = record.payload[0] if record else {}
        if body.get("state") == "COMPLETED":
            _same_identity(service.db, running)
            _attach(running, record.source, body["result"])
            service.queue._update(job, rows, "OPENAI_RECEIPT_RECOVERED_WITHOUT_REQUEST")
            return service.detail(ident)
        if running.get("claim_until") and datetime.fromisoformat(running["claim_until"]) > now():
            raise ValueError("La investigación OpenAI sigue en curso; no se repitió")
        _blocked(running, "Investigación interrumpida: consumo incierto; revisar el comprobante antes de autorizar otra operación", "OPENAI_RESULT_UNCERTAIN")
        service.queue._update(job, rows, "OPENAI_INTERRUPTED_NO_AUTOMATIC_RETRY")
        return service.detail(ident)
    selected = next((r for r in rows if r["state"] == "PENDING"), None)
    if selected is None:
        service.db.rollback()
        return service.detail(ident)
    try:
        _same_identity(service.db, selected)
    except ValueError:
        _blocked(selected, "La variante cambió o presenta códigos contradictorios; no se investigó", "OPENAI_IDENTITY_CHANGED")
        service.queue._update(job, rows, "OPENAI_IDENTITY_BLOCKED_NO_CALL")
        return service.detail(ident)
    if selected["automation"].get("openai_attempt"):
        _blocked(selected, "Ya existe un intento OpenAI: no se repite aunque se reinicie o recupere el lote", "OPENAI_ALREADY_RESERVED")
        service.queue._update(job, rows, "OPENAI_DUPLICATE_PREVENTED")
        return service.detail(ident)
    # Same global work mutex as the documentary queue; no parallel paid step.
    expression = "EXISTS (SELECT 1 FROM json_array_elements(items) AS e WHERE e->>'state'='RUNNING')" if service.db.bind.dialect.name == "postgresql" else "EXISTS (SELECT 1 FROM json_each(items) AS e WHERE json_extract(e.value,'$.state')='RUNNING')"
    if service.db.scalar(text("SELECT id FROM kiki_source_intake_jobs WHERE state != 'CANCELLED' AND " + expression + " LIMIT 1")):
        raise ValueError("Ya existe un paso de investigación en curso")
    fingerprint = cache_key(selected["expected_identity_v2"], config)
    hit = cached(service.db, fingerprint, config.kiki_openai_research_cache_hours)
    if hit:
        _attach(selected, *hit, reused=True)
        service.queue._update(job, rows, "OPENAI_WEB_CACHE_REUSED_NO_COST_NO_APPROVAL")
        return service.detail(ident)
    quota_key = "OAIWEB_QUOTA:" + now().date().isoformat()
    quota = service.db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == quota_key))
    counters = deepcopy(quota.payload[0]) if quota else {"responses_reserved": 0, "tool_calls_reserved": 0, "output_tokens_reserved": 0}
    requested = {"responses_reserved": 1, "tool_calls_reserved": config.kiki_openai_research_max_tool_calls, "output_tokens_reserved": config.kiki_openai_research_max_output_tokens}
    limits = {"responses_reserved": config.kiki_openai_research_daily_responses, "tool_calls_reserved": config.kiki_openai_research_daily_tool_calls, "output_tokens_reserved": config.kiki_openai_research_daily_output_tokens}
    if any(counters[k] + requested[k] > limits[k] for k in requested):
        _blocked(selected, "Cuota independiente de OpenAI alcanzada; no se consultó Tavily ni se inició otro intento", "OPENAI_QUOTA_REACHED")
        service.queue._update(job, rows, "OPENAI_QUOTA_BLOCKED_NO_CALL")
        return service.detail(ident)
    counters = {k: counters[k] + requested[k] for k in requested}
    if quota:
        quota.payload = [counters]
    else:
        service.db.add(CatalogSnapshot(source=quota_key, payload=[counters]))
    attempt_id = "OAIWEB:" + uuid4().hex[:22]
    try:
        pricing = json.loads(config.kiki_openai_research_pricing_json)
    except (ValueError, TypeError):
        pricing = {}
    receipt = {"state": "RESERVED", "cache_key": fingerprint, "identity": deepcopy(selected["expected_identity_v2"]), "ecomm_id": selected["ecomm_id"], "job_id": job.id, "authorized_by": selected["automation"]["commercial_flow"]["authorized_by"], "reserved_at": now().isoformat(), "limits": limits, "reservation": requested, "pricing": pricing, "pilot_stage": pilot(service.db)["max_items"], "model": config.kiki_openai_research_model or config.kiki_ai_model}
    service.db.add(CatalogSnapshot(source=attempt_id, payload=[receipt]))
    token = str(uuid4())
    selected.update(state="RUNNING", claim_token=token, claim_until=(now() + timedelta(minutes=10)).isoformat(), attempts=selected["attempts"] + 1)
    selected["automation"]["openai_attempt"] = attempt_id
    selected["processing"] = {**_processing(selected), "phase": "OPENAI_REQUEST_RESERVED", "retryable": False}
    # Commits quota + attempt + claim BEFORE HTTP, never holds a DB lock in I/O.
    service.queue._update(job, rows, "OPENAI_PAID_REQUEST_AUTHORIZED_RESERVED")
    failure, result, raw = None, None, None
    try:
        settings()  # Recheck default-off switch before leaving the process.
        raw = (client or web.call)(deepcopy(selected["expected_identity_v2"]), config)
        result = web.validate_response(raw, selected["expected_identity_v2"], expected_model=config.kiki_openai_research_model or config.kiki_ai_model, max_tool_calls=config.kiki_openai_research_max_tool_calls)
        result["synthetic"] = client is not None or getattr(web.call, "synthetic", False) is True
        result["cost"] = web.cost(result["usage"], pricing, model=result["requested_model"])
    except Exception as error:
        failure = {"code": error.code if isinstance(error, web.WebResearchError) else "OPENAI_RESEARCH_REJECTED", "message": str(error) if isinstance(error, web.WebResearchError) else "La investigación no pasó la validación; revisar el intento, sin reintento automático"}
    service.db.rollback()
    job = service._job(ident, locked=True)
    record = service.db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == attempt_id).execution_options(populate_existing=True))
    receipt = deepcopy(record.payload[0])
    # Even invalid/incomplete responses preserve metering/response ID, not bodies
    # of HTTP errors, credentials or private catalogues.
    if isinstance(raw, dict):
        receipt["provider_response_id"] = str(raw.get("id") or "")[:150]
        receipt["usage_reported"] = web.reported_usage(raw)
        receipt["cost"] = web.cost(receipt["usage_reported"], pricing, model=config.kiki_openai_research_model or config.kiki_ai_model)
        receipt["provider_trace"] = web.diagnostic_trace(raw)
    receipt.update(state="FAILED" if failure else "COMPLETED", result=result, failure=failure, finished_at=now().isoformat())
    record.payload = [receipt]
    record.updated_at = now()
    rows = deepcopy(job.items)
    target = next(r for r in rows if r["ecomm_id"] == selected["ecomm_id"])
    if target.get("claim_token") != token or job.state == "CANCELLED":
        service.db.commit()  # Paid receipt survives cancellation or lease recovery.
        return service.detail(ident)
    try:
        _same_identity(service.db, target)
    except ValueError:
        failure = {"code": "OPENAI_IDENTITY_CHANGED", "message": "Cambió la identidad Ecomm-App; se conserva la respuesta pero no se aplica a esta variante"}
    if failure:
        target["automation"]["openai_diagnostic"] = {"response_id": receipt.get("provider_response_id") or attempt_id, "model": receipt["model"], "researched_at": receipt["finished_at"], "failure": failure, "usage": receipt.get("usage_reported", {"input_tokens": None, "output_tokens": None, "search_calls": 0, "web_tool_calls": 0}), "cost": receipt.get("cost", {"usd": None, "kind": "UNKNOWN"}), "trace": receipt.get("provider_trace", {}), "synthetic": client is not None or getattr(web.call, "synthetic", False) is True}
        _blocked(target, failure["message"], failure["code"])
    else:
        _attach(target, attempt_id, result)
    service.queue._update(job, rows, "OPENAI_WEB_RESULT_RECORDED_NO_APPROVAL")
    return service.detail(ident)


def proposals(row, source):
    result = row.get("automation", {}).get("openai_research")
    if not result:
        diagnostic = row.get("automation", {}).get("openai_diagnostic")
        if diagnostic:
            info = deepcopy(diagnostic)
            info["stored_response_reprocess_available"] = replayable(diagnostic)
            urls = [u for c in info.pop("trace", {}).get("tool_calls", []) for u in c["sources"]]
            info.update(fresh=False, cache_reused=False, original_archived=False, sources_consulted=list(dict.fromkeys(urls)), held_fields=[], contradictions=[], missing=[], provenance="OPENAI_WEB_RESEARCH_ATTEMPT")
            info["fingerprint"] = digest(info)
            return {}, info
        return {}, None
    result = web.revalidate_content(result, source)
    editorial = row.get("automation", {}).get("editorial") or {}
    if editorial.get("state") == "COMPLETED":
        # The card supplies the context check under the existing read transaction.
        result = deepcopy(result)
        result["fields"].update(editorial.get("fields", {}))
    when = datetime.fromisoformat(result["researched_at"])
    fresh = when.tzinfo is not None and timedelta(0) <= now() - when <= timedelta(hours=get_settings().kiki_openai_research_cache_hours)
    current = identity_pin(source) == row["expected_identity_v2"]
    held = deepcopy(result["held_fields"])
    safe = {}
    held_claims = deepcopy(result.get("held_claims", []))
    for key, field in result["fields"].items():
        field = deepcopy(field)
        if editorial and (key == "seo_title" and len(field["value"]) > 70 or key == "seo_description" and len(field["value"]) > 160):
            held.append({"field": key, "reason": "Falta una redacción dentro del límite SEO del canal"})
            continue
        if editorial and key == "seo_keywords" and any(len(tag.strip().split()) > 4 or len(tag.strip()) > 60 for tag in field["value"].split(",")):
            held.append({"field": key, "reason": "Faltan tags individuales; no se usa el título completo como etiqueta"})
            continue
        value, fragments, pending = web.claims.separate(field["value"], key, field["citations"])
        held_claims.extend(pending)
        reason = web.field_identity_issue(source, key, value)
        if field.get("citation_kind") != "CATALOG_CONTEXT":
            urls = field.get("citations")
            registry = {web.normalized_reference(u) for u in result["sources_consulted"]}
            if not isinstance(urls, list) or not urls or any(web.reference_problem(u) or web.normalized_reference(u) not in registry for u in urls):
                reason = "Referencia genérica, excluida o no registrada; revisar el respaldo guardado"
            reason = reason or web.role_problem(key, value)
        if not value:
            reason = "Sin afirmaciones comerciales independientes; requiere evidencia reforzada"
        web.claims.preserve_traces(fragments,field.get("fragments",[]))
        field.update(value=value, fragments=fragments, clauses=[p["text"] for p in fragments])
        if pending:
            held.append({"field": key, "reason": "Afirmaciones críticas separadas del resultado guardado", "partial": bool(value)})
        if reason:
            held.append({"field": key, "reason": reason})
        else:
            safe[key] = field
    web.claims.filter_candidates(safe, held_claims)
    for claim in held_claims:
        if web.claims.no_applicable(claim.get("text", "")):
            claim["status"] = "DECLARED_NOT_APPLICABLE_UNVERIFIED"
    from .commercial_editorial_composition import compose
    editorial_warnings = compose(safe, held_claims)
    from .commercial_editorial_composition import assess
    quality = assess(safe, [*held_claims, *held], editorial_warnings)
    from .research_diagnostics import reference_statistics
    accounting = reference_statistics(result, safe)
    eligible = safe if fresh and current and row["state"] != "RUNNING" else {}
    # Cache consumers retain another job's receipt; the endpoint requires ownership.
    reprocessable = bool(result.get("generated_content")) and not row.get("automation", {}).get("openai_cache_reused", False)
    return deepcopy(eligible), {"response_id": result["response_id"], "model": result["model"], "researched_at": result["researched_at"], "provenance": result["provenance"], "identity": result["identity"], "identity_validation": result["identity_validation"], "editorial": deepcopy(editorial) if editorial else None, "content_policy": web.claims.POLICY, "content_revalidated_from_stored": result.get("content_revalidated_from_stored", False), "normalization_warnings": result.get("normalization_warnings", []), "excluded_sources": result.get("excluded_sources", []), "stored_response_reprocess_available": reprocessable, "held_claims": held_claims, "citation_kind": result.get("citation_kind", "NATIVE_URL_CITATION"), "stored_response_revalidated": result.get("stored_response_revalidated", False), **accounting, "quality": quality, "editorial_warnings": editorial_warnings, "field_references": {k: {"value": f["value"], "kind": f.get("citation_kind", "NATIVE_URL_CITATION"), "references": f.get("reference_matches", []), "fragments": f.get("fragments", [])} for k, f in safe.items()}, "usage": result["usage"], "cost": result["cost"], "sources_consulted": result["sources_consulted"], "held_fields": held, "contradictions": result["contradictions"], "missing": result["missing"], "original_archived": False, "fresh": fresh, "synthetic": result.get("synthetic", False), "cache_reused": row.get("automation", {}).get("openai_cache_reused", False), "fingerprint": digest(result)}


def promote(flow, job_id, expected_version, target, reason):
    """A separate explicit human acceptance unlocks 1 -> 5 -> 20, never auto."""
    settings()
    job = flow.service._job(job_id, locked=True)
    current = pilot(flow.db)
    if current["version"] != expected_version or target != {1: 5, 5: 20}.get(current["max_items"]) or len(reason.strip()) < 30:
        raise ValueError("Etapa, versión o revisión del piloto inválida")
    if provider(job) != web.PROVIDER or len(job.items) < current["max_items"]:
        raise ValueError("Primero ejecutar y revisar el piloto de la etapa actual")
    for row in job.items:
        _, info = proposals(row, sources(flow.db)[row["ecomm_id"]])
        approval = row.get("automation", {}).get("commercial_flow", {}).get("card_approval") or {}
        result = row.get("automation", {}).get("openai_research") or {}
        from app.services.commercial_cards import card
        if not card(flow, row)["approved"] or not info or not info["fresh"] or not approval.get("web_field_decisions") or result.get("synthetic") or not result["usage"].get("search_calls") or any(type(result["usage"].get(k)) is not int for k in ("input_tokens", "output_tokens")):
            raise ValueError("El piloto necesita investigación web auténtica y aprobación humana de campos citados; los fixtures no habilitan etapas")
    updated = {"version": current["version"] + 1, "max_items": target, "history": [*current["history"], {"from": current["max_items"], "to": target, "job_id": job_id, "by": str(flow.session.id), "reason": reason.strip(), "at": now().isoformat()}]}
    record = flow.db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == POLICY))
    if record:
        record.payload = [updated]
    else:
        flow.db.add(CatalogSnapshot(source=POLICY, payload=[updated]))
    flow.db.commit()
    return updated


def recover_row(db, row):
    """Generic queue recovery must not turn a paid unknown result into a retry."""
    record = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == row.get("automation", {}).get("openai_attempt")))
    body = record.payload[0] if record else {}
    try:
        _same_identity(db, row)
        if body.get("state") != "COMPLETED":
            raise ValueError("Sin resultado confirmado")
        _attach(row, record.source, web.revalidate_content(body["result"], row["expected_identity_v2"]), offline=True)
    except ValueError:
        _blocked(row, "Investigación interrumpida o identidad modificada; consumo incierto, sin reintento automático", "OPENAI_RESULT_UNCERTAIN")


def revalidate_stored(flow, job_id, eid, expected_revision):
    """Explicit local replay of completed stored responses; no HTTP.

    The original FAILED receipt, metering and trace remain untouched. Its old
    rejection proves the response reached the completed-search validation gate;
    a derived envelope is labelled as such, never presented as original bytes.
    """
    job = flow.service._job(job_id, locked=True)
    if provider(job) != web.PROVIDER or job.state == "CANCELLED" or any(r["state"] == "RUNNING" for r in job.items):
        raise ValueError("El lote no admite reprocesamiento local en este estado")
    row = next((r for r in job.items if r["ecomm_id"] == eid), None)
    if not row:
        raise ValueError("La variante no pertenece al lote")
    _same_identity(flow.db, row)
    record = flow.db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == row["automation"].get("openai_attempt")).with_for_update().execution_options(populate_existing=True))
    receipt = deepcopy(record.payload[0]) if record else {}
    if receipt.get("job_id") != job_id or receipt.get("ecomm_id") != eid or receipt.get("identity") != row["expected_identity_v2"]:
        raise ValueError("El comprobante no pertenece a esta identidad y lote exactos")
    if not replayable(receipt):
        raise ValueError("Sólo se revalidan respuestas completas guardadas y rechazos de validación conocidos; no resultados inciertos")
    trace = receipt.get("provider_trace") or {}
    texts = trace.get("generated_content")
    if not isinstance(texts, list) or len(texts) != 1 or not isinstance(texts[0], str) or len(texts[0]) > 65000 or not receipt.get("provider_response_id", "").startswith("resp_"):
        raise ValueError("No se conservó una respuesta suficiente para revalidarla sin consultar al proveedor")
    input_digest = digest({"trace": trace, "identity": receipt["identity"], "response_id": receipt["provider_response_id"], "model": receipt["model"], "finished_at": receipt["finished_at"], "usage": receipt.get("usage_reported")})
    key = digest([web.CITATION_POLICY, web.claims.POLICY, web.contract.POLICY, input_digest])
    if row["automation"].get("openai_revalidation_key") == key:
        flow.db.rollback()
        return flow.detail(job_id)
    if job.revision != expected_revision:
        raise ValueError("El lote cambió; actualizá la ficha antes de revalidar")
    if len(receipt.get("validation_history", [])) >= 8:
        raise ValueError("Se alcanzó el límite de revalidaciones auditadas del comprobante")
    calls = []
    for call in trace.get("tool_calls", []):
        if not isinstance(call, dict) or call.get("action") not in {"search", "open_page", "find_in_page"}:
            continue
        urls = call.get("sources") or []
        action = {"type": call["action"], "sources": [{"type": "url", "url": u} for u in urls]}
        if call["action"] != "search" and len(urls) == 1:
            action["url"] = urls[0]
        calls.append({"type": "web_search_call", "status": call["status"], "action": action})
    # Historical diagnostic traces retained only URL citations, but omitted
    # their type. Restore it so replay cannot downgrade native field scoping.
    annotations = [{**a, "type": "url_citation"} for a in trace.get("native_annotations", []) if isinstance(a, dict)]
    metered = receipt.get("usage_reported") or {}
    raw = {"id": receipt["provider_response_id"], "status": "completed", "model": receipt["model"],
           "usage": {**metered, "input_tokens_details": {"cached_tokens": metered.get("cached_input_tokens")}},
           "output": [*calls, {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": texts[0], "annotations": annotations}]}]}
    event = {"normalization_policy": web.contract.POLICY, "content_policy": web.claims.POLICY, "policy": web.CITATION_POLICY, "input_digest": input_digest, "key": key, "at": now().isoformat(), "by": str(flow.session.id), "network_requests": 0, "new_paid_requests": 0, "envelope_origin": "DERIVED_FROM_STORED_PROVIDER_TRACE"}
    rows = deepcopy(job.items)
    target = next(r for r in rows if r["ecomm_id"] == eid)
    try:
        result = web.validate_response(raw, row["expected_identity_v2"], expected_model=receipt["model"], max_tool_calls=receipt.get("reservation", {}).get("tool_calls_reserved", 4))
        # Revalidation is not a new observation or a refresh of source freshness.
        # A successful receipt already has its research timestamp. Completion of
        # bookkeeping can be later; replay must not renew even milliseconds.
        original_researched_at = (receipt.get("result") or {}).get("researched_at") or receipt["finished_at"]
        original_usage = (receipt.get("result") or {}).get("usage") or metered
        result.update(researched_at=original_researched_at, usage=deepcopy(original_usage or result["usage"]), provider_created_at=(receipt.get("result") or {}).get("provider_created_at"), cost=deepcopy(receipt.get("cost", {"usd": None, "kind": "UNKNOWN"})), synthetic=bool((row["automation"].get("openai_diagnostic") or {}).get("synthetic") or (row["automation"].get("openai_research") or {}).get("synthetic") or (receipt.get("result") or {}).get("synthetic")), stored_response_revalidated=True)
        event.update(state="COMPLETED", result=result)
        _attach(target, record.source, result, reused=True, offline=True)
        _recover_editorial(flow, target)
        event["editorial_reused_without_network"] = target["automation"].get("editorial", {}).get("revalidated_from_stored", False)
    except web.WebResearchError as error:
        event.update(state="REJECTED", failure={"code": error.code, "message": str(error)})
        diagnostic = deepcopy(target["automation"].get("openai_diagnostic", {}))
        diagnostic.update(failure=event["failure"], stored_response_revalidated=True)
        target["automation"]["openai_diagnostic"] = diagnostic
        _blocked(target, str(error), error.code)
    receipt["validation_history"] = [*receipt.get("validation_history", []), event]
    record.payload = [receipt]
    target["automation"]["openai_revalidation_key"] = key
    flow.service.queue._update(job, rows, "OPENAI_STORED_RESPONSE_REVALIDATED_NO_NETWORK")
    return flow.detail(job_id)
