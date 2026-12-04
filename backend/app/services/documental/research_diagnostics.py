"""Source-backed research results; references never count as recovered documents."""
from urllib.parse import urlsplit
from sqlalchemy import select
from .storage import Document, Dossier
from .commercial_secondary import search_references

LABELS = {
    "CITED_WEB_REVIEW": "Propuesta web citada para revisar",
    "DOCUMENTARY_READY": "Ficha enriquecida para revisar", "USEFUL_PARTIAL": "Ficha parcial útil",
    "CATALOG_ONLY": "Sólo datos de catálogo", "IDENTITY_REVIEW": "Revisión de identidad necesaria",
    "ACCESS_REVIEW": "Fuente pendiente de autorización", "INACCESSIBLE": "Fuentes inaccesibles",
    "CONTRADICTORY": "Evidencia contradictoria", "QUOTA": "Límite de consultas alcanzado",
    "SAFETY_REVIEW": "Referencia de alerta pendiente de contraste", "PENDING": "Investigación pendiente", "NO_MATCH": "Investigación sin coincidencias suficientes",
}


def summarize(db, rows):
    ids = [r["ecomm_id"] for r in rows]
    # No original bodies, unbounded catalogue loads or per-row DB queries.
    documents = db.execute(select(Document.id,
        Document.body["associated_ecomm_id"].as_string(),
        Document.body["source"]["reference_url"].as_string(),
        Document.body["original"]["sha256"].as_string(),
        Document.body["source"]["registered_at"].as_string(),
        Document.body["original"]["size"].as_integer(),
    ).where(Document.body["associated_ecomm_id"].as_string().in_(ids))).all()
    facts = dict(db.execute(select(Dossier.ecomm_id, Dossier.facts).where(Dossier.ecomm_id.in_(ids))).all())
    result = []
    for row in rows:
        eid, meta = row["ecomm_id"], row.get("automation", {})
        refs = search_references(row)
        used = {row.get("document_id"), *meta.get("additional_cached_originals", []), *[d["document_id"] for d in meta.get("contrasted_originals", [])]}
        originals = [{"id": did, "url": url, "sha256": sha, "registered_at": date,
                      "newly_recovered": did == row.get("document_id") and not meta.get("reused_original")}
                     for did, ident, url, sha, date, size in documents if ident == eid and did in used and sha and size and size > 0]
        current = [f for f in facts.get(eid, []) if f.get("state") not in {"REJECTED", "REVOKED", "STALE"} and f.get("document_id") in used]
        useful = [f for f in current if f.get("field") not in {"product_name", "presentation", "ean", "logistic_dun", "logistic_units"}]
        code = (row.get("processing") or {}).get("error_code") or ""
        ident = row.get("expected_identity_v2", {})
        if ident.get("is_combo") is True or ident.get("parent_is_combo") is True or code in {"API_CODE_CONFLICT", "DOCUMENT_IDENTITY_MISMATCH", "API_IDENTITY_CHANGED"}:
            state = "IDENTITY_REVIEW"
        elif any(r.get("safety_review_required") for r in refs): state = "SAFETY_REVIEW"
        elif contradictory(current): state = "CONTRADICTORY"
        elif useful and originals: state = "DOCUMENTARY_READY" if len({f["field"] for f in useful}) >= 3 else "USEFUL_PARTIAL"
        elif "BUDGET" in code or "LIMIT" in code: state = "QUOTA"
        elif row.get("state") in {"PENDING", "RUNNING"}: state = "PENDING"
        elif any(r.get("access_review_required") for r in refs): state = "ACCESS_REVIEW"
        elif meta.get("source_failures"): state = "INACCESSIBLE"
        elif meta.get("search") and not refs: state = "NO_MATCH"
        else: state = "CATALOG_ONLY"
        stages = [*meta.get("search_history", []), meta.get("search") or {}]
        result.append({"ecomm_id": eid, "state": state, "label": LABELS[state],
            "references_found": len({r["url"] for r in refs}),
            "accessible_candidates": len({r["url"] for r in refs if r.get("access_authorized") or r.get("domain_authorized")}),
            "sources_consulted": len({r.get("url") for r in meta.get("source_failures", []) if r.get("url")} | {d["url"] for d in originals}),
            "documents_recovered": len(originals), "originals": originals,
            "facts_extracted": len(current), "documentary_fields": sorted({f["field"] for f in useful}),
            "facts_approved": sum(f.get("state") == "APPROVED" for f in current),
            "search_requests": meta.get("search_requests", 0), "cache_hits": meta.get("cache_hits", 0),
            "provider_usage": [r["usage"] for r in stages if r.get("usage")],
            "monetary_cost": None, "failure_code": code or None,
            "identity_assigned_automatically": False,
            "domains": sorted({urlsplit(r["url"]).hostname for r in refs if urlsplit(r["url"]).hostname}),
            "warnings": list(dict.fromkeys(w for r in refs for w in r.get("identity_warnings", []))),
            "fiche_state": "DOCUMENTARY_PROPOSAL" if useful and originals else "CATALOG_ONLY",
            "references": refs, "identity": ident})
    web_options = None
    for outcome, row in zip(result, rows):
        outcome.update(web_sources_consulted=0, commercial_fields_recovered=0, fields_pending_validation=0)
        web = row.get("automation", {}).get("openai_research")
        if web:
            from .openai_research_workflow import proposals
            from .commercial_claims import taxonomy_candidates
            from app.services.tiendanube_product_fields import option_snapshot
            from app.core.config import get_settings
            fields, info = proposals(row, row["expected_identity_v2"])
            if web_options is None:
                try:
                    web_options = option_snapshot(db, str(get_settings().tiendanube_store_id))
                except ValueError:
                    web_options = {"categories": []}
            taxonomy_candidates(fields, info, web_options)
            pending = {r["field"] for r in [*info.get("held_fields", []), *info.get("held_claims", [])]}
            outcome.update(web_sources_consulted=len(set(info["sources_consulted"])), commercial_fields_recovered=len(fields), fields_pending_validation=len(pending), held_claims=info.get("held_claims", []))
            outcome.update(state="CITED_WEB_REVIEW", label=LABELS["CITED_WEB_REVIEW"], references_found=len(web["sources_consulted"]), sources_consulted=len(web["sources_consulted"]), cited_web_fields=list(web["fields"]), fiche_state="CITED_WEB_CANDIDATE", provider="OPENAI_WEB_SEARCH", web_usage=web["usage"], web_cost=web["cost"], original_archived=False)
    for outcome, row in zip(result, rows):
        meta = row.get("automation", {})
        native = meta.get("openai_research") or meta.get("openai_diagnostic") or {}
        outcome["openai_response_reserved"] = int(bool(meta.get("openai_attempt")) and not meta.get("openai_cache_reused"))
        outcome["openai_tool_calls"] = native.get("usage", {}).get("web_tool_calls", 0) if not meta.get("openai_cache_reused") else 0
        outcome["openai_cache_hits"] = int(bool(meta.get("openai_cache_reused")))
        outcome["synthetic_research"] = native.get("synthetic", False)
    return {"schema": "KIKI_RESEARCH_DIAGNOSTICS_V1", "total_variants": len(rows), "items": result,
        "totals": {key: sum(r[key] for r in result) for key in ("references_found", "accessible_candidates", "documents_recovered", "facts_extracted", "facts_approved", "search_requests", "cache_hits", "openai_response_reserved", "openai_tool_calls", "openai_cache_hits", "web_sources_consulted", "commercial_fields_recovered", "fields_pending_validation")},
        "effectiveness_validated_with_live_sources": False}


def contradictory(facts):
    from document_reader.product_measures import compatible
    for index, fact in enumerate(facts):
        for other in facts[index + 1:]:
            if fact.get("field") == other.get("field") and not compatible(fact["field"], fact, other):
                return True
    return False
