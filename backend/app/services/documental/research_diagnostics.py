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
    from app.database.models import EcommApiProductEdit
    media_by_variant = dict(db.execute(select(EcommApiProductEdit.ecomm_id, EcommApiProductEdit.fields["media"]).where(EcommApiProductEdit.ecomm_id.in_(ids))).all())
    for outcome in result:
        media = media_by_variant.get(outcome["ecomm_id"]) or []
        outcome["multimedia"] = {"images": sum(m.get("kind") == "IMAGE" for m in media), "videos": sum(m.get("kind") == "VIDEO" for m in media),
                                 "resources": [{k: m.get(k) for k in ("kind", "url", "source_url", "alt")} for m in media],
                                 "rights": "REQUIRES_CURRENT_REGISTRY_VALIDATION", "permissions_granted_by_export": False}
    web_options = None
    for outcome, row in zip(result, rows):
        outcome.update(web_sources_consulted=0, commercial_fields_recovered=0, fields_pending_validation=0)
        web = row.get("automation", {}).get("openai_research")
        if web:
            from .openai_research_workflow import proposals
            from .commercial_claims import taxonomy_candidates
            from app.services.tiendanube_product_fields import option_snapshot
            from .openai_research_workflow import get_settings
            fields, info = proposals(row, row["expected_identity_v2"])
            if web_options is None:
                try:
                    web_options = option_snapshot(db, str(get_settings().tiendanube_store_id))
                except ValueError:
                    web_options = {"categories": []}
            taxonomy_candidates(fields, info, web_options)
            info.update(reference_statistics(info, fields))
            from .commercial_editorial_composition import assess
            info["quality"] = assess(fields,[*info.get("held_claims",[]),*info.get("held_fields",[])],info.get("editorial_warnings",[]))
            from .commercial_claims import no_applicable
            held = list({(r["field"], r.get("code"), r.get("text"), r.get("reason")): r for r in info.get("held_claims", [])}.values())
            not_applicable = [r for r in held if no_applicable(r.get("text", ""))]
            held = [r for r in held if r not in not_applicable]
            pending = {"details" if r["field"] == "characteristics" else r["field"] for r in [*info.get("held_fields", []), *held]}
            references = {k: v for k, v in info.get("field_references", {}).items() if k in fields}
            from .commercial_enrichment import suggest_categories
            classification_candidates = suggest_categories(" ".join([row["expected_identity_v2"].get("product_name") or "", *[f["value"] for f in fields.values()]]), web_options.get("categories", []))
            outcome.update(classification_candidates=[{**c, "state": "HUMAN_SELECTION_REQUIRED", "captured_at": web_options.get("captured_at"), "basis": "Identidad de catálogo y fragmentos comerciales respaldados; clasificación editorial, no hecho del fabricante"} for c in classification_candidates])
            outcome.update(source_accounting=info["source_accounting"], quality=info["quality"], editorial_warnings=info.get("editorial_warnings",[]), recovered_and_pending_fields=sorted(set(fields)&pending), coverage_note="Campos recuperados y pendientes se superponen cuando sólo parte de sus afirmaciones tiene respaldo admisible; no son categorías excluyentes", commercial_values={k: f["value"] for k, f in fields.items()}, field_references=references,
                stored_cited_web_fields=sorted(web["fields"]), held_fields=info.get("held_fields", []),
                pending_fields=sorted(pending), missing_information=info.get("missing", []),
                not_applicable_candidates=[{**r, "status": "DECLARED_NOT_APPLICABLE_UNVERIFIED"} for r in not_applicable],
                classification={k: f.get("taxonomy_validation") for k, f in fields.items() if k in {"category", "subcategory"}},
                held_claims_count=len(held), not_applicable_count=len(not_applicable),
                review_only_candidates={k: v for k, v in info.get("field_references", {}).items() if k not in fields},
                normalization_warnings=info.get("normalization_warnings", []), excluded_sources=info.get("excluded_sources", []),
                count_scope="VALIDATED_WEB_PROPOSALS", original_response_available=bool(web.get("generated_content")))
            outcome.update(web_sources_consulted=len(set(info["sources_consulted"])), commercial_fields_recovered=len(fields), fields_pending_validation=len(pending), held_claims=held)
            outcome.update(state="CITED_WEB_REVIEW", label=LABELS["CITED_WEB_REVIEW"], references_found=len(web["sources_consulted"]), sources_consulted=len(web["sources_consulted"]), cited_web_fields=sorted(fields), fiche_state="CITED_WEB_CANDIDATE", provider="OPENAI_WEB_SEARCH", web_usage=web["usage"], web_cost=web["cost"], original_archived=False)
    from app.database.models import ImportJobRecord
    batch = next((r.get("automation", {}).get("commercial_flow", {}).get("send_batch") for r in rows if r.get("automation", {}).get("commercial_flow", {}).get("send_batch")), {})
    receipt_ids = [r["id"] for r in batch.get("items", [])][:20]
    sending = {}
    if receipt_ids:
        model = ImportJobRecord
        for eid, state, target, verified, at in db.execute(select(model.unknown_columns["ecomm_id"].as_string(), model.status,
                model.unknown_columns["target_product_id"].as_string(), model.unknown_columns["verification"]["state"].as_string(),
                model.unknown_columns["finished_at"].as_string()).where(model.source == "TN_CONTROLLED", model.id.in_(receipt_ids))):
            sending[eid] = {"state": verified or state, "receipt_state": state, "target_product_id": target, "verification": verified, "recorded_at": at}
    for outcome, row in zip(result, rows):
        meta = row.get("automation", {})
        native = meta.get("openai_research") or meta.get("openai_diagnostic") or {}
        outcome["openai_response_reserved"] = int(bool(meta.get("openai_attempt")) and not meta.get("openai_cache_reused"))
        outcome["openai_tool_calls"] = native.get("usage", {}).get("web_tool_calls", 0) if not meta.get("openai_cache_reused") else 0
        outcome["openai_cache_hits"] = int(bool(meta.get("openai_cache_reused")))
        outcome["synthetic_research"] = native.get("synthetic", False)
        flow = meta.get("commercial_flow", {})
        approval = flow.get("card_approval") or {}
        send = sending.get(row["ecomm_id"])
        # Stored acknowledgements are not proof of current validity. The editor
        # recomputes the fingerprint before approving or sending.
        outcome.update(researched_at=native.get("researched_at"),
            approval={"state": "ACKNOWLEDGEMENT_RECORDED" if approval else "PENDING", "current_validity_recomputed_on_review": True,
                      "workspace_version": approval.get("workspace_version"), "fields": approval.get("fields", [])},
            sending={"state": (send or {}).get("state", "NOT_REQUESTED" if not receipt_ids else "NO_RECEIPT_FOR_THIS_VARIANT"), "target_product_id": (send or {}).get("target_product_id"), "verification": (send or {}).get("verification"),
                     "visibility_policy": "HIDDEN_ONLY", "live_verification_performed_by_export": False},
            editorial={"state": meta.get("editorial", {}).get("state", "NOT_REQUESTED"), "usage": meta.get("editorial", {}).get("usage", {}),
                       "cost": meta.get("editorial", {}).get("cost", {"usd": None, "kind": "UNKNOWN"})})
    from .diagnostic_security import redact
    return redact({"schema": "KIKI_RESEARCH_DIAGNOSTICS_V1", "total_variants": len(rows), "items": result,
        "totals": {key: sum(r[key] for r in result) for key in ("references_found", "accessible_candidates", "documents_recovered", "facts_extracted", "facts_approved", "search_requests", "cache_hits", "openai_response_reserved", "openai_tool_calls", "openai_cache_hits", "web_sources_consulted", "commercial_fields_recovered", "fields_pending_validation")},
        "effectiveness_validated_with_live_sources": False, "security": {"private_url_parameters_redacted": True}})


def contradictory(facts):
    from document_reader.product_measures import compatible
    for index, fact in enumerate(facts):
        for other in facts[index + 1:]:
            if fact.get("field") == other.get("field") and not compatible(fact["field"], fact, other):
                return True
    return False


def reference_statistics(info, fields):
    from .openai_web_research import normalized_reference
    reported={v for u in info.get('sources_consulted',[]) if (v:=normalized_reference(u))}
    used={v for f in fields.values() for u in f.get('citations',[]) if (v:=normalized_reference(u))}
    domains={urlsplit(u).hostname for u in used}
    claims={(fragment.get('text'),tuple(sorted(normalized_reference(u) for u in fragment.get('citations',[]))))
            for f in fields.values() for fragment in f.get('fragments',[])}
    return {'source_accounting':{'provider_reported_urls':len(set(info.get('sources_consulted',[]))), 'provider_unique_normalized_urls':len(reported), 'claim_associated_unique_urls':len(used),
             'claim_associated_domains':len(domains), 'verified_web_sources':0, 'candidate_claims':len(claims),
             'reported_urls':sorted(reported), 'claim_urls':sorted(used), 'independent_corroboration_established':False,
             'verification_basis':'URLs registradas no equivalen a páginas leídas, hechos verificados o corroboración independiente'}}
