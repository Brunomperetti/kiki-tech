"""One bounded commercial journey over existing queues, editor and TN receipts.

No new catalogue, tables, provider or approval shortcuts. Background research is
explicitly authorized per job; existing evidence/review/write services own rules.
"""

from copy import deepcopy
from types import SimpleNamespace
from uuid import UUID, uuid5, NAMESPACE_URL
from sqlalchemy import select, or_, inspect
from app.core.config import get_settings
from app.database.models import CatalogSnapshot
from app.services.documental.source_intake_storage import SourceIntakeJob
from app.services.documental.storage import digest
from app.services.documental.research import Research
from app.services.documental.proposals import Proposals
from app.services.documental.local_documents import LocalDocuments
from app.services.documental.contracts import BatchFactApproval
from app.services.ecomm_api_product_workspace_service import EcommApiProductWorkspace
from app.services.tiendanube_controlled_submission import (
    prepare_submission,
    send_submission,
    list_submissions,
    CHECKS,
)
from app.services.tiendanube_product_fields import linked_products, option_snapshot


def automation(db, session):
    # Same factory as the already tested API. Test harness replaces it once;
    # production still uses configured Tavily/allowlist/reader/budget controls.
    from app.api.routes.catalog_automation import make_automation

    return make_automation(db, session)


class CommercialFlow:
    def __init__(self, db, session):
        self.db, self.session = db, session
        self.service = automation(db, session)
        from app.services.documental.search_cache import CachedSearch

        self.service.searcher = CachedSearch(db, self.service.searcher)

    def job(self, ident):
        job = self.service._job(ident)
        if (
            not (job.items[0].get("automation", {}).get("commercial_flow") or {}).get(
                "schema"
            )
            == 1
        ):
            raise ValueError("El lote no pertenece a Preparar fichas comerciales")
        return job

    def create(self, key, ids, *, background, simple=False, research_provider=None, editorial_pipeline=False):
        selected = research_provider or getattr(get_settings(), "kiki_commercial_research_provider", "TAVILY")
        if selected not in {"TAVILY", "OPENAI_WEB_SEARCH"}:
            raise ValueError("Proveedor de investigación no permitido")
        if selected == "OPENAI_WEB_SEARCH":
            from .documental.openai_research_workflow import settings, pilot
            config = settings()
            if len(ids) > min(config.kiki_openai_research_max_items, pilot(self.db)["max_items"]):
                raise ValueError("El piloto OpenAI permite inicialmente un producto; revisar y habilitar las etapas 5 y 20")
        result = self.service.create(key, ids, **({"allow_shared_code_candidates":True} if simple else {}))
        job = self.service._job(result["id"], locked=True)
        from .documental.openai_research_workflow import initialize
        initialize(self.service, job, selected)
        job = self.service._job(result["id"], locked=True)
        if not job.items[0]["automation"].get("commercial_flow"):
            rows = deepcopy(job.items)
            for row in rows:
                row["automation"]["commercial_flow"] = {
                    "schema": 1,
                    "authorized_by": str(self.session.id),
                    "background": background is True,
                    "paused": False,
                    "network_authorization": "EXPLICIT_SINGLE_BATCH",
                    "simple": simple is True,
                    "editorial_pipeline": editorial_pipeline is True and selected == "OPENAI_WEB_SEARCH",
                }
            self.service.queue._update(job, rows, "COMMERCIAL_FLOW_AUTHORIZED")
        if simple and selected != "OPENAI_WEB_SEARCH":
            self.alternative_sources(job.id)
            from .commercial_enrichment_operations import collect_documents
            collect_documents(self, job.id, ids)
        return self.detail(job.id)

    def alternative_sources(self, ident):
        """Continue with another already-authorized candidate after a definite
        access rejection. Never retry uncertain results or relax identity/quotas.
        """
        from .documental.source_intake_pipeline import check_research_identity
        from .documental.source_intake_queue import MAX_ATTEMPTS, _processing
        from .documental.source_fetch import target
        from .editorial_batches.context import sources

        job = self.service._job(ident, locked=True)
        if self.paused(job) or not job.items[0]["automation"]["commercial_flow"].get("simple"):
            self.db.rollback()
            return
        rows, changed = deepcopy(job.items), False
        for row in rows:
            metadata = row["automation"]
            code = _processing(row).get("error_code")
            if (row["state"] != "BLOCKED" or row.get("document_id") or
                    row.get("attempts", 0) >= MAX_ATTEMPTS or
                    code not in {"SOURCE_HTTP_403", "SOURCE_HTTP_404", "SOURCE_HTTP_410", "SOURCE_ROBOTS_BLOCKED", "AMBIGUOUS_SEARCH_RESULTS", "NO_AUTHORIZED_SOURCE", "SOURCE_COOLDOWN", "SOURCE_DOMAIN_LIMIT"}):
                continue
            try:
                check_research_identity(row, sources(self.db))
            except ValueError:
                continue
            attempted = list(metadata.get("attempted_sources", []))
            if row.get("url") and row["url"] not in attempted:
                attempted.append(row["url"])
            candidates = [c["url"] for c in (metadata.get("internal_context", {}).get("references") or [])]
            candidates += [c["url"] for c in (metadata.get("search", {}).get("results") or [])
                           if (c.get("source_kind") == "OFFICIAL_CANDIDATE" or c.get("access_authorized")) and not c.get("identity_blockers")]
            selected = None
            for url in dict.fromkeys(candidates):
                if url in attempted:
                    continue
                try:
                    target(url, self.service.queue.hosts)
                except ValueError:
                    continue
                selected = url
                break
            if selected:
                metadata["attempted_sources"] = attempted
                if row.get("url"):
                    metadata["source_failures"] = [*(metadata.get("source_failures") or []), {
                        "url": row["url"], "error_code": code,
                        "at": _processing(row).get("finished_at"),
                    }][-MAX_ATTEMPTS:]
                metadata["alternative_source_reason"] = code
                row.update(url=selected, state="PENDING", error=None, next_action="IMPORT_SELECTED_SOURCE")
                row["processing"] = {**_processing(row), "phase": "PENDING", "error_code": None, "retryable": False}
                changed = True
        if changed:
            self.service.queue._update(job, rows, "AUTHORIZED_ALTERNATIVE_SOURCE_SELECTED_NO_APPROVAL")
        else:
            self.db.rollback()

    def control(self, ident, revision, action):
        self.job(ident)
        job = self.service._job(ident, locked=True)
        if job.revision != revision or job.state == "CANCELLED":
            raise ValueError("El lote cambió o fue cancelado")
        if action not in {"pause", "resume"}:
            raise ValueError("Acción inválida")
        rows = deepcopy(job.items)
        for row in rows:
            row["automation"]["commercial_flow"]["paused"] = action == "pause"
        self.service.queue._update(job, rows, "COMMERCIAL_" + action.upper())
        return self.detail(ident)

    @staticmethod
    def paused(job):
        for event in reversed(job.history or []):
            if event.get("action") in {"COMMERCIAL_PAUSE", "COMMERCIAL_RESUME"}:
                return event["action"] == "COMMERCIAL_PAUSE"
        return job.items[0]["automation"]["commercial_flow"]["paused"]

    def step(self, ident, revision):
        job = self.job(ident)
        simple = job.items[0]["automation"]["commercial_flow"].get("simple")
        next_id = next((r["ecomm_id"] for r in job.items if r["state"] == "PENDING"), None)
        if self.paused(job):
            raise ValueError("El lote está pausado; no se consultó ningún proveedor")
        result = self.service.step(ident, revision)
        if job.items[0]["automation"].get("research_provider") == "OPENAI_WEB_SEARCH":
            return self.detail(ident)
        if simple and next_id:
            from .commercial_enrichment_operations import collect_documents
            collect_documents(self, ident, [next_id])
            from .commercial_enrichment_operations import continue_research
            continue_research(self,ident,next_id)
        if not self.paused(self.job(ident)):
            self.alternative_sources(ident)
        if any(
            (r.get("processing") or {}).get("error_code")
            in {"SEARCH_BUDGET_EXHAUSTED", "GLOBAL_SEARCH_DAILY_BUDGET"}
            for r in result["items"]
        ):
            job = self.service._job(ident, locked=True)
            rows = deepcopy(job.items)
            for row in rows:
                row["automation"]["commercial_flow"]["paused"] = True
                if (row.get("processing") or {}).get("error_code") in {
                    "SEARCH_BUDGET_EXHAUSTED",
                    "GLOBAL_SEARCH_DAILY_BUDGET",
                }:
                    row["state"] = "PENDING"
                    row["attempts"] = max(0, row["attempts"] - 1)
            self.service.queue._update(job, rows, "COMMERCIAL_PAUSE")
        return self.detail(ident)

    def detail(self, ident):
        job = self.job(ident)
        report = self.service.detail(ident)
        report["commercial_flow"] = deepcopy(
            job.items[0]["automation"]["commercial_flow"]
        )
        report["commercial_flow"]["paused"] = self.paused(job)
        report["background_available"] = bool(
            get_settings().kiki_editorial_executor_enabled
        )
        report["manual_steps_only"] = not (
            report["background_available"] and report["commercial_flow"]["background"]
        )
        report["search_daily_limit"] = self.service.daily_search_limit
        report["search_batch_limit"] = self.service.max_search_requests
        report["research_provider"] = job.items[0]["automation"].get("research_provider", "TAVILY")
        if report["research_provider"] == "OPENAI_WEB_SEARCH":
            from .documental.openai_research_workflow import pilot
            report["openai_pilot"] = pilot(self.db)
            report["openai_limits"] = {k: getattr(get_settings(), "kiki_openai_research_" + k) for k in ("daily_responses", "daily_tool_calls", "daily_output_tokens", "max_tool_calls", "max_output_tokens")}
            report["paid_ai_enabled"] = True
            report["search_daily_limit"] = report["search_batch_limit"] = None
            report["tavily_limits_apply"] = False
        report["actual_monetary_cost"] = None
        report["cost_notice"] = (
            "Se miden intentos reservados; costo monetario depende del plan del proveedor. No hay llamadas OpenAI automáticas."
        )
        if report["research_provider"] == "OPENAI_WEB_SEARCH":
            report["cost_notice"] = "OpenAI: consumo real por comprobante y cálculo con tarifas configuradas; no es una factura ni un límite monetario garantizado. Sin consumo Tavily."
        return report

    def listing(self):
        result = self.service.listing()
        result["items"] = [
            self.detail(row["id"])
            for row in result["items"]
            if (row["items"][0].get("automation", {}).get("commercial_flow") or {}).get(
                "schema"
            )
            == 1
        ]
        return result

    def inspect(self, ident):
        job = self.job(ident)
        ids = [r["ecomm_id"] for r in job.items]
        from app.services.commercial_channel_export_service import _budget

        _budget(self.db, ids)  # Check aggregate JSON/original size BEFORE ORM loads.
        from app.services.documental.media_candidates import candidates
        from app.services.documental.completion import saved_field_coverage

        editor, research = (
            EcommApiProductWorkspace(self.db),
            Research(self.db, self.session),
        )
        config = get_settings()
        try:
            options = option_snapshot(self.db, str(config.tiendanube_store_id))
        except ValueError:
            options = {"categories": [], "locations": [], "captured_at": None}
        rows = []
        for row in job.items:
            eid = row["ecomm_id"]
            try:
                saved = editor.get(eid, session=self.session)
                case = research.dossier(eid)
                evidence = research.serialize(case)
                edit, dossier, facts, fingerprint = Proposals(
                    self.db, self.session
                ).context(eid)
                coverage = saved_field_coverage(research, dossier, saved["fields"])
                proposal = Proposals(self.db, self.session).latest(eid)
                # This is the bounded commercial summary, not a second history
                # or document-download endpoint. Keep quotes/current versions;
                # full originals and audit bodies remain in their existing APIs.
                proposal = {key: value for key, value in proposal.items() if key in {
                    "available", "id", "revision", "state", "ecomm_id", "workspace_version",
                    "fields", "missing", "blockers", "completion", "review_status",
                    "saved_to_product_fields",
                }}
                evidence["facts"] = [{key: value for key, value in fact.items() if key != "history"}
                                     for fact in evidence["facts"]]
                evidence["documents"] = [{**doc,
                    "body": {key: value for key, value in doc["body"].items() if key in {
                        "title", "source", "identity", "parse_status", "original",
                    }},
                    "history": [{key: value for key, value in event.items() if key != "body"}
                                for event in doc.get("history", [])],
                } for doc in evidence["documents"]]
                links = linked_products(self.db, str(config.tiendanube_store_id), eid)
                from app.services.tiendanube_native_link import native_candidates

                native = native_candidates(self.db, config, eid)
                rows.append(
                    {
                        "ecomm_id": eid,
                        "identity": saved["source"],
                        "workspace_version": saved["version"],
                        "fields": saved["fields"],
                        "research": {"state":row.get("state"), "context": row.get("automation", {}).get("internal_context", {}),
                            "search": row.get("automation", {}).get("search"), "error": row.get("error"),
                            "next_action": row.get("next_action")},
                        "coverage": coverage,
                        "documents": evidence["documents"],
                        "facts": evidence["facts"],
                        "dossier_version": evidence["version"],
                        "media": candidates(research, dossier),
                        "media_rights": evidence["media_rights"],
                        "proposal": proposal,
                        "taxonomy": category_suggestions(
                            saved["fields"], facts, options, self.db
                        ),
                        "destinations": links,
                        "channel_candidates": native,
                        "submissions": list_submissions(self.db, eid),
                        "channel_differences": channel_differences(
                            self.db, str(config.tiendanube_store_id), saved, links
                        ),
                        "commercial_data": {
                            "source": "ECOMM_APP_API_STAGE",
                            "captured_at": saved["source"].get("captured_at"),
                            "stock_at_capture": saved["source"].get("stock_at_capture"),
                            "authorized_for_external_write": False,
                            "prices_and_package_dimensions": "Only explicit authorized editor values; never inferred from manufacturer pages",
                        },
                    }
                )
            except (ValueError, RuntimeError) as exc:
                rows.append(
                    {
                        "ecomm_id": eid,
                        "blocked": str(exc),
                        "fields": {},
                        "facts": [],
                        "documents": [],
                    }
                )
        return {
            "job": self.detail(ident),
            "items": rows,
            "options": options,
            "fingerprint": digest(rows),
            "automatic_fact_approvals": 0,
            "external_writes_enabled": False,
        }

    def review_source(self, ident, eid, document_id, document_version, reason):
        if eid not in [r["ecomm_id"] for r in self.job(ident).items]:
            raise ValueError("La variante no pertenece al lote")
        research = Research(self.db, self.session)
        LocalDocuments(self.db, self.session).provenance(
            eid,
            document_id,
            SimpleNamespace(
                expected_document_version=document_version,
                decision="REVIEWED",
                reason=reason,
            ),
        )
        doc = research._document(document_id)
        case = research.dossier(eid)
        research.extract(eid, case.version, document_id, doc.version)
        return self.inspect(ident)

    def review_facts(self, ident, decisions):
        """One explicit grouped review; existing service validates every fact/citation."""
        selected = {r["ecomm_id"] for r in self.job(ident).items}
        if not decisions or len(decisions) > 20:
            raise ValueError("Revisá entre 1 y 20 variantes")
        if any(request["ecomm_id"] not in selected for request in decisions):
            raise ValueError("Hechos fuera del lote")
        results = []
        for request in decisions:
            research = Research(self.db, self.session)
            try:
                result = research.review_batch(
                    request["ecomm_id"],
                    request["expected_version"],
                    request["document_id"],
                    request["document_version"],
                    [BatchFactApproval(**fact) for fact in request["facts"]],
                )
                results.append(
                    {
                        "ecomm_id": request["ecomm_id"],
                        "version": result["version"],
                        "state": "REVIEWED",
                    }
                )
            except ValueError as exc:
                self.db.rollback()
                results.append(
                    {
                        "ecomm_id": request["ecomm_id"],
                        "state": "BLOCKED",
                        "reason": str(exc),
                    }
                )
        current = self.job(ident)
        self.service.prepare_proposals(ident, current.revision)
        return {
            "results": results,
            "automatic_fact_approvals": 0,
            "human_decisions": True,
        }

    def prepare_sends(self, ident, request_key, choices):
        job = self.job(ident)
        selected = {r["ecomm_id"] for r in job.items}
        if not 1 <= len(choices) <= 20 or len({c["ecomm_id"] for c in choices}) != len(
            choices
        ):
            raise ValueError("Seleccioná hasta 20 destinos diferentes")
        UUID(request_key)
        settings = get_settings()
        if any(c["ecomm_id"] not in selected for c in choices):
            raise ValueError("Envío fuera del lote")
        receipts, blocked = [], []
        for request in choices:
            eid = request["ecomm_id"]
            try:
                if job.items[0]["automation"]["commercial_flow"].get("simple"):
                    from .commercial_cards import card
                    current_row = next(r for r in job.items if r["ecomm_id"] == eid)
                    reviewed = card(self, current_row)
                    if not reviewed["approved"] or reviewed["blockers"]:
                        raise ValueError("Aprobá la ficha actual antes de enviarla")
                    if set(request["selected_fields"]) - set(reviewed["send_fields"]):
                        raise ValueError("El recorrido simplificado envía sólo contenido disponible y autorizado; precios y stock requieren sus controles avanzados")
                links = linked_products(self.db, str(settings.tiendanube_store_id), eid)
                if len(links) > 1:
                    raise ValueError(
                        "Existen varios destinos; resolvé la identidad antes de enviar"
                    )
                target = links[0] if links else {}
                operation = "UPDATE_CONTENT" if target else "CREATE_HIDDEN"
                receipt = prepare_submission(
                    self.db,
                    self.session,
                    settings,
                    request_key=str(uuid5(NAMESPACE_URL, request_key + ":" + eid)),
                    ecomm_id=eid,
                    operation=operation,
                    review_mode="MANUAL",
                    selected_fields=request["selected_fields"],
                    target_product_id=target.get("product_id"),
                    target_variant_id=target.get("variant_id"),
                    identity_checks=sorted(CHECKS),
                    reason=request["reason"],
                )
                if receipt["state"] == "PREVIEW":
                    receipts.append(receipt)
                else:
                    blocked.append(receipt)
            except (ValueError, PermissionError) as exc:
                self.db.rollback()
                blocked.append(
                    {"ecomm_id": eid, "state": "BLOCKED", "reason": str(exc)}
                )
        return {
            "items": receipts,
            "blocked": blocked,
            "fingerprint": digest(receipts),
            "scope": "TN_EXPLICIT_BATCH_PREVIEW",
        }

    def send_batch(self, ident, expected_fingerprint, receipts):
        """Persist exact human-authorized receipts before dispatch; never auto-retry.

        With the existing executor enabled, one receipt is drained per tick. The
        browser only polls. Without it, the confirmed request drains incrementally;
        individual receipts remain authoritative after a disconnect/interruption.
        """
        from app.services.tiendanube_controlled_submission import get_submission

        selected = {r["ecomm_id"] for r in self.job(ident).items}
        if not 1 <= len(receipts) <= 20 or len(set(receipts)) != len(receipts):
            raise ValueError("Seleccioná hasta 20 envíos previsualizados")
        current = [get_submission(self.db, i) for i in receipts]
        if self.job(ident).items[0]["automation"]["commercial_flow"].get("simple"):
            from .commercial_cards import card
            for receipt in current:
                row = next((r for r in self.job(ident).items if r["ecomm_id"] == receipt["ecomm_id"]), None)
                if row is None or not card(self, row)["approved"]:
                    raise ValueError("Cambió una ficha o sus fuentes; revisá antes de confirmar el envío")
        if (
            any(
                r["ecomm_id"] not in selected or r["state"] != "PREVIEW"
                for r in current
            )
            or digest(current) != expected_fingerprint
        ):
            raise ValueError(
                "Cambió una previsualización; revisá el lote antes de confirmar"
            )
        if type(self.session.id) is not int:
            raise ValueError("Se necesita confirmación de una sesión humana")
        job = self.service._job(ident, locked=True)
        rows = deepcopy(job.items)
        meta = rows[0]["automation"]["commercial_flow"]
        previous = meta.get("send_batch")
        if previous and previous["state"] == "QUEUED":
            raise ValueError("El lote ya tiene envíos confirmados en curso")
        meta["send_batch"] = {
            "state": "QUEUED",
            "authorized_by": self.session.id,
            "fingerprint": expected_fingerprint,
            "items": [
                {
                    "id": r["id"],
                    "revision": r["revision"],
                    "preview_fingerprint": r["preview_fingerprint"],
                    "state": "PENDING",
                }
                for r in current
            ],
        }
        self.service.queue._update(job, rows, "TN_BATCH_EXPLICITLY_CONFIRMED")
        if not get_settings().kiki_editorial_executor_enabled:
            for _ in range(len(receipts)):
                self.dispatch_next(ident)
        return {
            "items": [get_submission(self.db, i) for i in receipts],
            "batch": self.detail(ident)["commercial_flow"]["send_batch"],
            "automatic_retries": 0,
        }

    def dispatch_next(self, ident):
        from app.services.tiendanube_controlled_submission import get_submission

        job = self.service._job(ident, locked=True)
        meta = job.items[0]["automation"]["commercial_flow"]
        batch = meta.get("send_batch")
        if (
            job.state == "CANCELLED"
            or not batch
            or batch["state"] != "QUEUED"
            or self.paused(job)
        ):
            return False
        row = next((r for r in batch["items"] if r["state"] == "PENDING"), None)
        if row is None:
            return False
        # Claim in the existing job under its mutex, before provider I/O. A lost
        # response stays DISPATCHING: human receipt inspection, never automatic retry.
        rows = deepcopy(job.items)
        claim = next(
            r
            for r in rows[0]["automation"]["commercial_flow"]["send_batch"]["items"]
            if r["id"] == row["id"]
        )
        claim["state"] = "DISPATCHING"
        self.service.queue._update(job, rows, "TN_BATCH_RECEIPT_CLAIMED")
        current = get_submission(self.db, row["id"])
        error = None
        try:
            if meta.get("simple"):
                from .commercial_cards import card
                original_row = next(r for r in job.items if r["ecomm_id"] == current["ecomm_id"])
                if not card(self, original_row)["approved"]:
                    raise ValueError("La ficha o sus fuentes cambiaron; el envío quedó bloqueado")
            if current["state"] == "PREVIEW":
                result = send_submission(
                    self.db,
                    SimpleNamespace(id=batch["authorized_by"]),
                    get_settings(),
                    row["id"],
                    expected_revision=row["revision"],
                    expected_preview_fingerprint=row["preview_fingerprint"],
                    confirm=True,
                )
            else:
                result = (
                    current  # Never repeat a persisted RUNNING/UNKNOWN/terminal result.
                )
            result_state = result.get("result_state", result["state"])
            state = "SUCCEEDED" if result_state == "SUCCEEDED_VERIFIED" else result_state
        except (ValueError, PermissionError) as exc:
            self.db.rollback()
            state, error = "BLOCKED", str(exc)[:600]
        job = self.service._job(ident, locked=True)
        rows = deepcopy(job.items)
        stored = rows[0]["automation"]["commercial_flow"]["send_batch"]
        outcome = next(r for r in stored["items"] if r["id"] == row["id"])
        outcome["state"], outcome["error"] = state, error
        if not any(r["state"] == "PENDING" for r in stored["items"]):
            stored["state"] = (
                "REVIEW_REQUIRED"
                if any(r["state"] != "SUCCEEDED" for r in stored["items"])
                else "COMPLETED"
            )
        self.service.queue._update(job, rows, "TN_BATCH_RECEIPT_RECORDED")
        return True


def channel_differences(db, store, saved, links):
    if len(links) != 1:
        return {
            "state": "NO_VERIFIED_DESTINATION",
            "fields": [],
            "notice": "Ausencia de vínculo no demuestra ausencia de publicación",
        }
    row = db.scalar(
        select(CatalogSnapshot).where(
            CatalogSnapshot.source
            == "TN_DETAIL:" + store + ":" + links[0]["product_id"]
        )
    )
    if not row or not row.payload:
        return {
            "state": "READ_REQUIRED",
            "fields": [],
            "notice": "Falta consulta autorizada del producto remoto; no se inventan diferencias",
        }
    snapshot = row.payload[0]
    mapping = {
        "title": "name",
        "description": "description",
        "brand": "brand",
        "seo_title": "seo_title",
        "seo_description": "seo_description",
    }
    from .tiendanube_consistency import equivalent, merge_tags
    from html import escape
    comparisons = []
    for local, remote in mapping.items():
        value = snapshot["product"].get(remote)
        if isinstance(value, dict):
            value = value.get("es")
        ours = saved["fields"].get(local)
        comparisons.append(
            {
                "field": local,
                "current": ours,
                "remote": value,
                "different": not equivalent(escape(ours or "").replace("\n","<br>") if local=="description" else ours, value, remote),
                "comparison": "CAPTURED_VALUES_NOT_LIVE",
            }
        )
    product = snapshot["product"]
    extra = saved["fields"].get("tiendanube", {})
    for key in ("tags", "categories", "video_url"):
        ours = (
            extra.get(key)
            if key != "video_url"
            else next(
                (
                    m["url"]
                    for m in saved["fields"].get("media", [])
                    if m["kind"] == "VIDEO"
                ),
                None,
            )
        )
        remote = product.get(key)
        if key == "categories":
            ours = sorted(
                int(i.strip()) for i in (ours or "").split(",") if i.strip().isdigit()
            )
            remote = sorted(
                int(i["id"] if isinstance(i, dict) else i) for i in (remote or [])
            )
        comparisons.append(
            {
                "field": key,
                "current": ours,
                "remote": remote,
                "different": (merge_tags(remote,ours or "")!=merge_tags("",remote)) if key=="tags" and isinstance(remote,str) else ours != remote,
                "comparison": "CAPTURED_VALUES_NOT_LIVE",
            }
        )
    variant = next(
        (
            v
            for v in product.get("variants", [])
            if str(v.get("id")) == links[0]["variant_id"]
        ),
        {},
    )
    for key in (
        "sku",
        "barcode",
        "price",
        "promotional_price",
        "stock",
        "weight",
        "width",
        "height",
        "depth",
    ):
        ours = (
            saved["source"].get("sku")
            if key == "sku"
            else (saved["source"].get("barcode") or saved["source"].get("gtin_raw"))
            if key == "barcode"
            else extra.get(key)
        )
        remote = variant.get(key)
        comparisons.append(
            {
                "field": key,
                "current": ours,
                "remote": remote,
                "different": str(ours) != str(remote),
                "comparison": "CAPTURED_VALUES_NOT_LIVE",
                "authorization_required": key not in {"sku", "barcode"},
            }
        )
    from datetime import datetime, timezone, timedelta

    at = datetime.fromisoformat(snapshot["captured_at"])
    fresh = at.tzinfo is not None and timedelta(0) <= datetime.now(
        timezone.utc
    ) - at <= timedelta(hours=24)
    return {
        "state": "CAPTURED" if fresh else "STALE_CAPTURE",
        "fields": comparisons,
        "captured_at": snapshot["captured_at"],
        "media_comparison": {
            "authorized_candidates": [
                m["url"] for m in saved["fields"].get("media", [])
            ],
            "captured_images": [m.get("src") for m in product.get("images", [])],
            "notice": "Las URLs CDN pueden diferir del original; no se eliminan ni se duplican imágenes automáticamente",
        },
    }


def category_suggestions(saved, facts, options, db=None):
    """Only exact taxonomy labels backed by approved facts or saved operator data.

    No fuzzy assignment, invented category IDs or automatic overwrites.
    """
    labels = {
        str(f["value"]).casefold()
        for f in facts
        if f["field"] in {"category", "subcategory"}
    }
    labels.update(
        str(saved.get(k, "")).casefold()
        for k in ("category", "subcategory")
        if saved.get(k)
    )
    version, mapped = 0, []
    if db is not None:
        from app.services.documental.taxonomy_catalog import catalog_state

        taxonomy = catalog_state(db)
        version = taxonomy["version"]
        import re
        import unicodedata

        def words(text):
            plain = unicodedata.normalize("NFKD", str(text).casefold())
            return {
                word
                for word in re.findall(r"[a-z]+", plain)
                if len(word) >= 4
                and word
                not in {"para", "tipo", "otros", "otras", "producto", "productos"}
            }

        signals = set().union(
            *(
                words(f["value"])
                for f in facts
                if f["field"]
                in {"product_name", "details", "ingredients", "attributes"}
            )
        )
        supported = {
            p["id"]
            for p in taxonomy["entries"]
            if p["state"] == "ACTIVE"
            and (
                (
                    p["category"].casefold() in labels
                    and p["subcategory"].casefold() in labels
                )
                or (
                    words(p["subcategory"])
                    and words(p["subcategory"]).issubset(signals)
                )
            )
        }
        mapped = [
            m
            for m in taxonomy["mappings"]
            if m["state"] == "ACTIVE"
            and m["channel"] == "TN"
            and m["pair_id"] in supported
        ]
        labels.update(
            str(m[k]).casefold() for m in mapped for k in ("category", "subcategory")
        )
    matches = [c for c in options["categories"] if c["name"].casefold() in labels]
    return {
        "taxonomy_version": version,
        "equivalences": mapped,
        "candidates": matches,
        "state": "PROPOSED_EXACT_LABEL"
        if len(matches) in (1, 2)
        else "REVIEW_REQUIRED",
        "reason": "Etiquetas guardadas o términos de hechos aprobados cruzados con equivalencias activas del vocabulario versionado y categorías reales del canal. La clasificación es una propuesta editorial: requiere confirmación del operador, nunca aprobación factual automática.",
        "automatic_assignment": False,
    }


class CommercialFlowRunner:
    """Use the existing executor, queue leases, retries and global budget. No cron."""

    def __init__(self, factory):
        self.factory = factory

    def tick(self):
        config = get_settings()
        if not (
            config.kiki_editorial_executor_enabled
            and config.kiki_document_workspace_enabled
            and config.kiki_document_resumable_intake_enabled
        ):
            return False
        with self.factory() as db:
            if not inspect(db.get_bind()).has_table(SourceIntakeJob.__tablename__):
                return False
            # Bounded, oldest authorized jobs first. Existing claim mutex and CAS
            # serialize workers; no DB transaction is held during provider I/O.
            jobs = db.scalars(
                select(SourceIntakeJob)
                .where(
                    or_(
                        SourceIntakeJob.items[0]["automation"]["commercial_flow"][
                            "background"
                        ]
                        .as_boolean()
                        .is_(True),
                        SourceIntakeJob.items[0]["automation"]["commercial_flow"][
                            "send_batch"
                        ]["state"].as_string()
                        == "QUEUED",
                    ),
                    or_(
                        SourceIntakeJob.items[0]["automation"]["commercial_flow"][
                            "send_batch"
                        ]["state"].as_string()
                        == "QUEUED",
                        *(
                            SourceIntakeJob.items[i]["state"]
                            .as_string()
                            .in_(["PENDING", "RUNNING"])
                            for i in range(20)
                        ),
                    ),
                    SourceIntakeJob.items[0]["automation"]["commercial_flow"]["paused"]
                    .as_boolean()
                    .is_(False),
                    SourceIntakeJob.state != "CANCELLED",
                )
                .order_by(SourceIntakeJob.created_at)
                .limit(100)
            ).all()
            for job in jobs:
                flow = CommercialFlow(db, SimpleNamespace(id="background:" + job.id))
                try:
                    if flow.paused(job):
                        continue
                    if flow.dispatch_next(job.id):
                        return True
                    if not any(r["state"] in {"PENDING", "RUNNING"} for r in job.items):
                        continue
                    flow.step(job.id, job.revision)
                except (ValueError, RuntimeError):
                    db.rollback()
                    continue  # Existing persisted lease/error remains authoritative.
                return True
        return False
