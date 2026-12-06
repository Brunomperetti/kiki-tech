"""Visual review over the existing documentary rules and versioned editor.

Previewing a pending source never approves it. One explicit human card decision
can review the displayed source/quotes and save selected backed fields atomically.
"""

import re
from copy import deepcopy
from urllib.parse import urlsplit
from types import SimpleNamespace

from app.services.documental.proposals import Proposals
from app.services.documental.research import Research
from app.services.documental.local_documents import LocalDocuments
from app.services.documental.contracts import BatchFactApproval
from app.services.documental.storage import digest
from app.services.documental.source_intake_pipeline import check_identity, identity_pin
from app.services.editorial_batches.context import AtomicSession, sources
from app.services.ecomm_api_product_workspace_service import (
    EcommApiProductWorkspace,
    TEXT_LIMITS,
)
from app.services.tiendanube_product_fields import option_snapshot
from app.core.config import get_settings
from app.services.documental.commercial_secondary import secondary_brand, search_references, tokens
from app.services.documental.commercial_enrichment import commercial_title, suggest_categories, reference_links, explicit_presentation, suggested_tags


class PendingPreview(Research):
    """Only model the provenance consent required by the visible card.

    All identity, citations, conflicts, expiry and certification checks remain.
    This copy is never persisted and cannot be used by the approval path.
    """

    def _document(self, ident):
        doc = super()._document(ident)
        body = deepcopy(doc.body)
        if body.get("source", {}).get("review_state") == "PENDING":
            body["source"]["review_state"] = "REVIEWED"
        return SimpleNamespace(
            id=doc.id, version=doc.version, digest=doc.digest, body=body
        )

    def identity_blockers(self,item,doc):
        issues=super().identity_blockers(item,doc)
        from .documental.identity_candidate import candidate
        if candidate(item.identity,doc.body):
            return [issue for issue in issues if not issue.startswith(("Nombre incompatible","Presentación incompatible"))]
        return issues

    def blockers(self,item,fact,*,include_conflicts=True):
        issues=super().blockers(item,fact,include_conflicts=include_conflicts)
        from .documental.identity_candidate import candidate
        doc=self._document(fact["document_id"])
        if candidate(item.identity,doc.body) and fact.get("presentation")==doc.body.get("identity",{}).get("presentation"):
            issues=[i for i in issues if i!="La presentación del hecho no corresponde a la variante."]
        return issues


def captured_facts(source, documentary, *, enhanced=False):
    """Identity from the exact API variant; never parent codes or channel guesses."""
    result = deepcopy(documentary)
    present = {r["field"] for r in result}
    for field, key in (
        ("product_name", "product_name"),
        ("presentation", "variant_description"),
        ("brand", "brand"),
        ("manufacturer", "manufacturer"),
    ):
        value = source.get(key)
        if field == "presentation" and (not value or tokens(value) == tokens(source.get("product_name"))):
            value = explicit_presentation(source.get("product_name")) if enhanced and source.get("is_combo") is False and source.get("parent_is_combo") is not True else None
            if not value:
                continue
        if field not in present and isinstance(value, str) and value.strip():
            result.append(
                {
                    "id": "api:" + source["ecomm_id"] + ":" + field,
                    "field": field,
                    "value": value.strip(),
                    "unit": None,
                    "origin": "ECOMM_APP_API_STAGE",
                    "captured_at": source.get("captured_at"),
                }
            )
    return result


def card_proposals(facts, *, enhanced=False):
    """Keep documentary generator intact; improve only the visual card fallback."""
    proposals, missing = Proposals.generate_fields(facts)
    name = next((f for f in facts if f["field"] == "product_name"), None)
    if not name:
        return proposals, missing
    presentation = next((f for f in facts if f["field"] == "presentation"), None)
    distinct_presentation = presentation and tokens(presentation["value"]) != tokens(name["value"])
    if distinct_presentation and not enhanced:
        return proposals, missing
    from .documental.commercial_enrichment import commercial_value, neutral_title, commercial_layout
    from document_reader.product_structured import commercial_sentences
    for key in ("details", "characteristics"):
        if key in proposals:
            proposals[key]["value"] = commercial_value(proposals[key]["value"])
            proposals[key]["clauses"] = proposals[key]["value"].splitlines()
    certified = any(f["field"] in {"certification", "certification_evidence"} and f.get("state") == "APPROVED" for f in facts)
    title = neutral_title(" ".join(name["value"].split()), certified)
    if title.isupper():
        # Normalize a catalogue's all-capitals text; preserve short
        # identifiers such as DR, XL or a size suffix.
        title = " ".join(
            word if len(word) <= 3 and word not in {"DE", "DEL", "LA", "EL", "LOS", "LAS", "CON", "SIN", "POR", "PARA", "Y"} else word.lower()
            for word in title.split()
        )
        title = title[:1].upper() + title[1:]
    title = commercial_title(title, None)
    if not title:
        return proposals, missing
    if presentation and not distinct_presentation:
        # A repeated documented presentation is not a second title.
        proposals.pop("presentation", None)
    brand = next((f for f in facts if f["field"] == "brand"), None)
    title_ids = [name["id"]]
    if enhanced and brand:
        improved = commercial_title(title, brand["value"])
        if improved != title:
            title_ids.append(brand["id"])
            title = improved
    if enhanced and distinct_presentation:
        size = presentation["value"]
        if (" " + " ".join(tokens(size)) + " ") not in (" " + " ".join(tokens(title)) + " ") and explicit_presentation(title) != explicit_presentation(size):
            title += " · " + size
            title_ids.append(presentation["id"])
        elif (" " + " ".join(tokens(size)) + " ") not in (" " + " ".join(tokens(title)) + " ") and not explicit_presentation(size):
            title += " · " + size
            title_ids.append(presentation["id"])
    lead = title.rstrip(".") + "."
    documentary_description = next((f for f in facts if f["field"] == "product_description"), None)
    description_value = commercial_sentences(documentary_description["value"]) if documentary_description else None
    lines, ids = ([description_value], [documentary_description["id"]]) if description_value else ([lead],list(title_ids))
    if brand and " ".join(tokens(brand["value"])) not in " ".join(tokens(title)):
        lines.append("Marca: " + brand["value"].rstrip(".") + ".")
        ids.append(brand["id"])
    details = proposals.get("details")
    if details:
        lines.extend(commercial_value(details["value"]).splitlines())
        ids.extend(details["evidence_ids"])
    if presentation and not any(explicit_presentation(line) == explicit_presentation(presentation["value"]) for line in lines):
        lines.append("Presentación: " + presentation["value"].rstrip(".") + ".")
        ids.append(presentation["id"])
    if re.search(r"\b(?:suelta|suelto)\b", name["value"], re.I):
        lines.append("Modalidad de venta: suelta.")
        ids.append(name["id"])
    lines = commercial_layout(name["value"], list(dict.fromkeys(" ".join(line.split()).rstrip(". ") + "." for line in lines if line.strip())))
    title_clauses = title.split(" · ") if enhanced else [title]
    if enhanced and "seo_keywords" not in proposals:
        keyword_values = list(dict.fromkeys([neutral_title(name["value"], certified), *([brand["value"]] if brand else []), *([presentation["value"]] if distinct_presentation else [])]))
        keyword_value = ", ".join(keyword_values)
        if len(keyword_value) <= TEXT_LIMITS["seo_keywords"]:
            keyword_ids = [name["id"], *([brand["id"]] if brand else []), *([presentation["id"]] if distinct_presentation else [])]
            proposals["seo_keywords"] = {"value": keyword_value, "evidence_ids": keyword_ids, "clauses": [keyword_value]}
    for key, value, evidence_ids, clauses in (
        ("title", title, title_ids, title_clauses),
        ("short_title", title, title_ids, title_clauses),
        ("seo_title", title, title_ids, title_clauses),
        ("description", "\n".join(lines), ids, lines),
        ("short_description", "\n".join(lines[:2]), ids[:2] if brand else [name["id"]], lines[:2]),
        ("seo_description", "\n".join(lines[:2]), ids[:2] if brand else [name["id"]], lines[:2]),
    ):
        if key in {"short_description", "seo_description"}:
            limit = min(TEXT_LIMITS[key], 160 if key == "seo_description" else TEXT_LIMITS[key])
            # Short copy keeps the lead and, when space permits, ingredients
            # and allergen cautions. Never append the full title again or copy
            # an entire nutritional table into an SEO paragraph.
            short_lines = []
            first_line = lines[0] if len(lines[0]) <= limit else lead
            candidates = [first_line] + [line for line in lines[1:] if line.startswith(("Ingredientes:", "Alérgenos:"))]
            for line in candidates:
                if line not in short_lines and len("\n".join([*short_lines, line])) <= limit:
                    short_lines.append(line)
            if not short_lines and len(lead) <= limit:
                short_lines = [lead]
            value, clauses, evidence_ids = "\n".join(short_lines), short_lines, list(dict.fromkeys([*ids, *title_ids]))
        if value and len(value) <= min(TEXT_LIMITS[key], 70 if key == "seo_title" else 160 if key == "seo_description" else TEXT_LIMITS[key]):
            # Only include cited clauses; documentary details carry all their IDs.
            if key in {"short_description", "seo_description"}:
                evidence_ids = ids
            proposals[key] = {"value": value, "evidence_ids": list(dict.fromkeys(evidence_ids)), "clauses": clauses}
        else:
            proposals.pop(key, None)
    return proposals, missing


def fill_internal_classification(fields, selected_categories, options=()):
    """Fill only a compatible internal classification, never join two families."""
    if not selected_categories:
        return
    if selected_categories[0].get("parent") is not None:
        if len(selected_categories)!=1:
            return
        parent_option=next((c for c in options if c["id"]==selected_categories[0]["parent"] and c.get("parent") is None),None)
        if parent_option is None:
            return
        selected_categories=[parent_option,selected_categories[0]]
    parent = selected_categories[0]["name"].strip()
    existing_parent = str(fields.get("category") or "").strip()
    existing_child = str(fields.get("subcategory") or "").strip()
    if not existing_parent and not existing_child and len(parent) <= TEXT_LIMITS["category"]:
        fields["category"] = parent
        existing_parent = parent
    if (len(selected_categories) == 2 and not existing_child
            and existing_parent.casefold() == parent.casefold()):
        child = selected_categories[1]["name"].strip()
        if child and len(child) <= TEXT_LIMITS["subcategory"]:
            fields["subcategory"] = child


def card(flow, row, catalog=None, *, budget_checked=False):
    eid = row["ecomm_id"]
    if not budget_checked:
        from app.services.commercial_channel_export_service import _budget
        _budget(flow.db, [eid])
    research = PendingPreview(AtomicSession(flow.db), flow.session)
    source = (catalog or sources(flow.db))[eid]
    item = research.dossier(eid)
    saved = EcommApiProductWorkspace(AtomicSession(flow.db)).get(
        eid, session=flow.session
    )
    blockers = []
    try:
        check_identity(row, catalog or sources(flow.db))
        if saved["source_sku_changed"]:
            raise ValueError("Cambió la identidad de la ficha")
    except ValueError as exc:
        blockers.append(str(exc))
    eligible = [
        deepcopy(f)
        for f in item.facts
        if f["state"] in {"PENDING", "APPROVED"} and not research.blockers(item, f)
    ]
    prior_approval = (row.get("automation", {}).get("commercial_flow") or {}).get("card_approval")
    enhanced = True  # Recompute enrichment even for previously sent legacy cards.
    facts = captured_facts(source, eligible, enhanced=enhanced)
    secondary = None
    if not saved["fields"].get("brand") and not any(f["field"] == "brand" for f in facts):
        secondary = secondary_brand(source, search_references(row))
        if secondary:
            facts.append(secondary)
    proposed, missing = card_proposals(facts, enhanced=enhanced)
    from .documental.openai_research_workflow import proposals as web_proposals
    try:
        options = option_snapshot(flow.db, str(get_settings().tiendanube_store_id))
    except ValueError:
        options = {"categories": [], "captured_at": None}
    editorial = row.get("automation", {}).get("editorial") or {}
    preview_row = row
    if editorial.get("state") in {"PENDING", "RUNNING"}:
        blockers.append("Investigación validada; redacción editorial automática en curso")
    elif editorial.get("state") == "COMPLETED":
        from .documental.automatic_editorial import context as editorial_context, validate as validate_editorial
        try:
            ctx = editorial_context(flow.service, row, get_settings())
            if ctx["pin"] != editorial["input_pin"]:
                raise ValueError("La ficha o sus fuentes cambiaron después de redactar")
            valid_copy, _ = validate_editorial({k:v for k,v in editorial["fields"].items() if k in {"title","short_title","short_description","description","details","seo_title","seo_description","seo_keywords"}}, ctx, row["expected_identity_v2"])
            if not valid_copy:
                raise ValueError("La redacción no conserva respaldo")
            preview_row = deepcopy(row)
            preview_row["automation"]["editorial"]["fields"] = {**{k:v for k,v in ctx["fields"].items() if k not in {"title","short_title","short_description","description","details","seo_title","seo_description","seo_keywords"}}, **valid_copy}
        except ValueError:
            preview_row = deepcopy(row)
            preview_row["automation"]["editorial"] = {"state": "STALE", "reason": "Cambió la ficha, identidad, taxonomía o respaldo; no se aplica la redacción anterior"}
            blockers.append("Redacción desactualizada; se conserva la ficha guardada")
    web_fields, web_info = web_proposals(preview_row, source)
    if web_info and web_fields:
        from .documental.commercial_claims import taxonomy_candidates
        taxonomy_candidates(web_fields, web_info, options)
    if web_info:
        from .documental.commercial_claims import filter_candidates
        filter_candidates(proposed, web_info.setdefault("held_claims", []))
    proposed.update(web_fields)
    # A name alone can support a partial title, never an inferred presentation.
    if "title" not in proposed and source.get("product_name"):
        value = source["product_name"]
        if len(value) <= TEXT_LIMITS["title"]:
            proposed["title"] = {
                "value": value,
                "evidence_ids": ["api:" + eid + ":product_name"],
                "clauses": [value],
            }
    if web_info:
        from .documental import commercial_claims
        # A catalogue-name/documentary fallback must not reintroduce a held
        # clinical claim into the automatic pre-review commercial proposal.
        commercial_claims.filter_candidates(proposed, web_info.setdefault("held_claims", []))
        # Web fields already use the shared canonical composition projection;
        # do not rewrite them a second time with unrelated catalogue fallbacks.
    if web_info:
        # Do not mask a missing researched description with the deterministic
        # catalogue-name fallback. Existing saved content is never erased.
        from .documental.commercial_claims import avoid_repetition
        web_info["held_fields"].extend(avoid_repetition(proposed))
    # The documentary route must not offer a repeated title as short copy/SEO
    # either. Keep reinforced documentary claims in their original fields;
    # deterministic reconstruction consumes only independently ordinary inputs.
    from .documental import commercial_claims
    from .documental.commercial_editorial_composition import compose
    editorial_warnings = commercial_claims.avoid_repetition(proposed)
    ordinary = {k: deepcopy(v) for k, v in proposed.items()
                if isinstance(v.get("value"), str) and not commercial_claims.separate(v["value"], k, v.get("citations", []))[2]}
    compose(ordinary)
    proposed.update({k: v for k, v in ordinary.items() if k not in proposed})
    if web_info and web_info.get("fresh"):
        # Last shared boundary: no fallback may restore retained ingredient tags.
        commercial_claims.filter_candidates(proposed, web_info.setdefault("held_claims", []))
        web_fields = {k:v for k,v in proposed.items() if k in web_fields}
        web_info["field_references"] = {k:{"value":v["value"],"kind":v.get("citation_kind","SEARCH_SOURCE_REFERENCE"),"references":v.get("reference_matches",[]),"fragments":v.get("fragments",[])} for k,v in web_fields.items()}
        from .documental.commercial_editorial_composition import assess
        web_info["quality"] = assess(web_fields,[*web_info.get("held_fields",[]),*web_info.get("held_claims",[])],web_info.get("editorial_warnings",[]))
    fields = deepcopy(saved["fields"])
    from .commercial_incremental import compare_fields, same
    comparisons = compare_fields(saved["fields"], proposed, prior_approval)
    changes = {key: value for key, value in proposed.items()
               if not same(saved["fields"].get(key), value["value"]) and not comparisons[key]["rejected"]}
    for key, value in changes.items():
        if not fields.get(key):
            fields[key] = deepcopy(value["value"])
    from .commercial_flow import category_suggestions

    categories = category_suggestions(fields, facts, options, flow.db)["candidates"]
    suggested_editorially = False
    if enhanced and not categories and not fields.get("category") and not fields.get("subcategory"):
        categories = suggest_categories(" ".join([source.get("product_name") or "", *[f["value"] for f in proposed.values() if isinstance(f.get("value"), str)]]), options["categories"])
        suggested_editorially = bool(categories)
    suggestion = [c["id"] for c in categories] if len(categories) in (1, 2) else []
    if len(suggestion) == 2:
        categories.sort(key=lambda c: bool(c["parent"]))
        suggestion = (
            [c["id"] for c in categories]
            if categories[1]["parent"] == categories[0]["id"]
            else []
        )
    from app.services.documental.media_rights import media_grant_current

    send_media = []
    for kind, key in (("IMAGE", "images"), ("VIDEO", "video_url")):
        resources = [r for r in fields["media"] if r["kind"] == kind]
        if resources and all(
            media_grant_current(Research(AtomicSession(flow.db), flow.session), item, r)
            for r in resources
        ):
            send_media.append(key)
    send_fields = ["name", "description", "brand", "sku", "barcode", "categories", "tags", "seo_title", "seo_description", *send_media]
    pending_send = []
    if "description" in changes and saved["fields"].get("description"):
        pending_send.append("Hay una descripción enriquecida pendiente: seleccioná la mejora para enviar sus datos; conservar el texto anterior no los incorpora al canal.")
    if len(fields.get("seo_title", "")) > 70:
        send_fields.remove("seo_title")
        pending_send.append("Título SEO: reducir a 70 caracteres antes de enviarlo")
    selected_categories = str(fields.get("tiendanube", {}).get("categories") or "")
    if not selected_categories:
        # "Enviar sin categoría" omits this field; never delete remote categories
        # implicitly, even if an advanced editor requested a clear previously.
        send_fields.remove("categories")
    elif any(code.strip() not in {str(c["id"]) for c in options["categories"]} for code in selected_categories.split(",")):
        send_fields.remove("categories")
        pending_send.append("Categorías: falta una captura vigente que confirme los IDs; se conserva el destino")
    documents = research.documents(eid)
    citations = []
    media_candidates = []
    if enhanced and documents:
        from app.services.documental.media_candidates import candidates
        # Expose only already archived resources, never download a new image
        # or grant its use. Existing media rights workflow stays authoritative.
        media_candidates = [
            {k: m.get(k) for k in ("kind", "url", "source_url", "authorization", "ecomm_id", "presentation", "document_id", "document_version", "original_sha256", "origin", "blockers", "identity_status", "discovery_status")}
            for m in candidates(research, item)
            if m.get("origin") in {"ARCHIVED_PRODUCT_JSONLD", "ARCHIVED_PRODUCT_METADATA"}
        ][:8]
    from .documental.catalog_media import source_candidates
    media_candidates.extend(source_candidates(source, eid))
    research_links = reference_links(source, search_references(row), fields.get("brand")) if enhanced else []
    for fact in eligible:
        doc = next(d for d in documents if d.id == fact["document_id"])
        citations.append(
            {
                k: fact[k]
                for k in (
                    "id",
                    "field",
                    "value",
                    "quote",
                    "location",
                    "state",
                    "document_id",
                )
            }
        )
        citations[-1].update(
            url=doc.body["source"].get("reference_url"),
            source_pending=doc.body["source"].get("review_state") == "PENDING",
        )
    for key, field in web_fields.items():
        for url in field["citations"]:
            citations.append({"id": field["evidence_ids"][0], "field": key, "value": field["value"], "quote": ("Contenido candidato con cita nativa" if field.get("citation_kind", "NATIVE_URL_CITATION") == "NATIVE_URL_CITATION" else "Contexto declarado por Ecomm-App; no evidencia de fabricante" if field.get("citation_kind") == "CATALOG_CONTEXT" else "Referencia explícita contrastada con el registro web_search; no verifica la afirmación") + "; no es una transcripción de un original archivado", "citation_kind": field.get("citation_kind", "NATIVE_URL_CITATION"), "location": "OPENAI_WEB_RESEARCH · " + web_info["response_id"], "url": url, "source_pending": True, "web_research": True})
    if secondary:
        for ref in secondary["references"]:
            citations.append({
                "id": secondary["id"] + ":" + digest(ref["url"]),
                "field": "brand", "value": secondary["value"],
                "quote": (ref["title"] + " · " + ref["snippet"])[:1000],
                "location": "Referencia comercial por EAN; no es una ficha oficial verificada",
                "url": ref["url"], "source_pending": True, "secondary": True,
            })
    # Pin all existing facts/documents, not only the selected ones: a conflicting
    # or revoked source added during review must invalidate the human preview.
    pin = digest(
        {
            "identity": identity_pin(source),
            "fields": saved["fields"],
            "version": saved["version"],
            "dossier": item.version,
            "documents": [(d.id, d.version, d.digest) for d in documents],
            "proposed": proposed,
            "categories": options["categories"],
            "send_media": send_media,
            **({"web_research": web_info["fingerprint"]} if web_info else {}),
        }
    )
    approval = (row.get("automation", {}).get("commercial_flow") or {}).get(
        "card_approval"
    )
    from .commercial_enrichment_operations import copy_proposal,source_choices
    from .documental.source_comparison import compare
    from .documental.completion import proposal_completion
    copy = copy_proposal(flow.db, flow.session, eid)
    from .documental.identity_candidate import candidate as identity_candidate
    comparison = compare(research, item)
    completion = proposal_completion(proposed, saved["fields"], {}, [f for f in eligible if f["state"] == "APPROVED"], current=True)
    from app.services.tiendanube_product_fields import linked_products
    links = linked_products(flow.db, str(get_settings().tiendanube_store_id), eid)
    tag_suggestion = ""
    tag_suggestion = (web_fields.get("seo_keywords") or {}).get("value", "") if editorial.get("state") in {"COMPLETED", "RECOVERED_CANDIDATES"} else suggested_tags(fields)
    from .documental.commercial_claims import separate
    tag_suggestion = separate(tag_suggestion, "seo_keywords", [])[0]
    if web_info:
        tags = {"seo_keywords":{"value":tag_suggestion,"citations":[]}}
        commercial_claims.filter_candidates(tags, web_info.setdefault("held_claims", []))
        tag_suggestion = (tags.get("seo_keywords") or {}).get("value","")
    return {
        "ecomm_id": eid,
        "web_research": web_info,
        "web_field_ids": [i for f in web_fields.values() for i in f["evidence_ids"]],
        "web_proposals": web_fields,
        "approval_changed_fields": (prior_approval or {}).get("changed_fields"),
        "identity": saved["source"],
        "workspace_version": saved["version"],
        "fingerprint": pin,
        "fields": fields,
        "current": saved["fields"],
        "changes": changes,
        "field_comparisons": comparisons,
        "citations": citations,
        "blockers": blockers,
        "missing_fields": [k for k in TEXT_LIMITS if not fields.get(k)],
        "missing": missing,
        "editorial_warnings": editorial_warnings,
        "research_error": row.get("error"),
        "category_options": options["categories"],
        "category_suggestion_ids": suggestion,
        "send_media_fields": send_media,
        "send_fields": send_fields,
        "pending_send": pending_send,
        "approved": bool(approval and approval.get("fingerprint") == pin),
        "source_notice": "Datos de Ecomm-App y citas de esta variante. Las referencias comerciales son candidatas, no hechos oficiales; revisalas al aprobar. No acredita derechos multimedia.",
        "secondary": secondary,
        "editorial_schema": 2 if enhanced else 1,
        "category_editorial_suggestion": suggested_editorially,
        "research_links": research_links,
        "source_access_candidates": list({c["url"]:c for c in [
            *[c for c in search_references(row) if c.get("access_review_required") and not c.get("identity_blockers")],
            *[{"url":d.body["source"]["reference_url"],"title":d.body.get("title","Fuente guardada"),"snippet":"Fuente registrada, sin aprobación automática"} for d in documents if d.body.get("source",{}).get("reference_url") and d.body.get("source",{}).get("review_state") in {"PENDING","REVIEWED"} and urlsplit(d.body["source"]["reference_url"]).hostname not in flow.service.queue.hosts],
            *[{"url":m["url"],"title":"Recurso para identificación · revisar acceso","snippet":"Acceso de lectura, sin licencia comercial"} for m in media_candidates if m.get("document_id") and urlsplit(m["url"]).hostname not in flow.service.queue.hosts]
        ]}.values())[:10],
        "media_candidates": media_candidates,
        "tag_suggestion": tag_suggestion,
        "existing_channel_link": bool(links),
        "copy_suggestion": copy,
        "source_choices":source_choices(research,item,source,saved["fields"]),
        "source_comparison": comparison,
        "identity_candidates":[c for d in documents if (c := identity_candidate(item.identity,d.body)) and Research.identity_issues(item.identity,d.body)],
        "completion": completion,
        "research_warnings":row.get("automation",{}).get("additional_source_errors",[]),
    }


def cards(flow, ident):
    from app.services.commercial_channel_export_service import _budget

    job = flow.job(ident)
    _budget(flow.db, [r["ecomm_id"] for r in job.items])
    catalog = sources(flow.db)
    items = []
    for row in job.items:
        try:
            items.append(card(flow, row, catalog, budget_checked=True))
        except (ValueError, KeyError) as exc:
            from app.services.ecomm_api_product_workspace_service import blank_fields

            fields = blank_fields()
            items.append(
                {
                    "ecomm_id": row["ecomm_id"],
                    "identity": catalog.get(row["ecomm_id"], {}),
                    "workspace_version": 0,
                    "fingerprint": digest({"blocked": row["ecomm_id"]}),
                    "fields": fields,
                    "current": fields,
                    "changes": {},
                    "citations": [],
                    "blockers": [str(exc)],
                    "missing_fields": list(TEXT_LIMITS),
                    "missing": [],
                    "category_options": [],
                    "category_suggestion_ids": [],
                    "send_media_fields": [],
                    "send_fields": [],
                    "pending_send": [],
                    "approved": False,
                    "source_notice": "Revisar identidad antes de preparar esta ficha",
                }
            )
    config = get_settings()
    from .documental.source_access import registry
    _,access_policies=registry(flow.db)
    return {"source_access_policies":[{k:p.get(k) for k in ("host","version","state","expires_at","path_prefixes","organization","source_type","platform","aliases","request_limit")} for p in access_policies],"job": flow.detail(ident), "items": items, "copy_available": bool(
        config.kiki_v2_ai_generation_enabled and config.kiki_ai_enabled and config.kiki_ai_api_key.strip()
    )}


def approve(flow, ident, choices):
    if not 1 <= len(choices) <= 20 or len({r["ecomm_id"] for r in choices}) != len(
        choices
    ):
        raise ValueError("Seleccioná entre 1 y 20 fichas diferentes")
    if type(getattr(flow.session, "id", None)) is not int or flow.session.id <= 0:
        raise ValueError("Se requiere aprobación de una sesión humana")
    from app.services.commercial_channel_export_service import _budget

    _budget(flow.db, [r["ecomm_id"] for r in choices])
    results = []
    for choice in choices:
        try:
            # Reuse the editor -> documentary control lock order. Each fiche is
            # atomic; other products continue if one has a conflict.
            eid = choice["ecomm_id"]
            atomic = AtomicSession(flow.db)
            Proposals(atomic, flow.session).lock_edit(eid)
            job = flow.service._job(ident, locked=True)
            row = next((r for r in job.items if r["ecomm_id"] == eid), None)
            if (
                row is None
                or job.state == "CANCELLED"
                or row["state"] == "PENDING"
                or any(r["state"] == "RUNNING" for r in job.items)
            ):
                raise ValueError("La ficha no pertenece al lote o sigue en proceso")
            before = card(flow, row, budget_checked=True)
            if (
                before["fingerprint"] != choice["expected_fingerprint"]
                or before["blockers"]
            ):
                raise ValueError(
                    "Cambió la ficha, su identidad o sus fuentes; revisá nuevamente"
                )
            preferred = None
            if choice.get("preferred_source_id"):
                if choice.get("copy_id"): raise ValueError("Revisá las diferencias documentales antes de aplicar redacción IA")
                preferred=next((s for s in before.get("source_choices",[]) if s["document_id"]==choice["preferred_source_id"]),None)
                if not preferred: raise ValueError("La alternativa documental cambió o ya no es admisible")
                before={**before,"changes":preferred["changes"]}
            values = choice["fields"]
            copy = before.get("copy_suggestion")
            ai_fields = copy["fields"] if copy else {}
            if choice.get("copy_id") is not None and (not copy or copy["id"] != choice["copy_id"] or copy["revision"] != choice.get("copy_revision")):
                raise ValueError("La propuesta IA cambió; revisá la versión vigente")
            editable = {key for key in TEXT_LIMITS if key not in {"note", "proposed_gtin"} and before["current"].get(key)}
            if set(values) - (set(before["changes"]) | editable | (set(ai_fields) if choice.get("copy_id") else set())):
                raise ValueError("Seleccioná campos propuestos o texto existente; agregar datos requiere respaldo")
            required = set()
            ai_decisions = {}
            for key, value in values.items():
                if choice.get("copy_id") and key in ai_fields:
                    Proposals.validate_edit(key, value, ai_fields[key])
                    required.update(ai_fields[key]["evidence_ids"])
                    ai_decisions[key] = {"decision": "ACCEPTED", "value": value}
                elif key in before["changes"] and value != before["current"].get(key):
                    Proposals.validate_edit(key, value, before["changes"][key])
                    required.update(before["changes"][key]["evidence_ids"])
                else:
                    old = before["current"][key]
                    clauses = old.split(" · ") if key in {"title", "short_title", "seo_title"} else old.splitlines()
                    Proposals.validate_edit(key, value, {"value": old, "clauses": clauses})
            research = Research(atomic, flow.session)
            case = research.dossier(eid)
            if preferred:
                for fact_id in preferred["rejected_fact_ids"]:
                    case=research.dossier(eid)
                    fact=next(f for f in case.facts if f["id"]==fact_id)
                    research.review(eid,case.version,fact_id,fact["version"],"REJECTED",choice["reason"])
                case=research.dossier(eid)
            selected = [
                f for f in case.facts if f["id"] in required and f["state"] == "PENDING"
            ]
            for doc_id in sorted({f["document_id"] for f in selected}):
                doc = research._document(doc_id)
                if doc.body["source"]["review_state"] == "PENDING":
                    LocalDocuments(atomic, flow.session).provenance(
                        eid,
                        doc_id,
                        SimpleNamespace(
                            expected_document_version=doc.version,
                            decision="REVIEWED",
                            reason=choice["reason"],
                        ),
                    )
                    case = research.dossier(eid)
                    research.extract(eid, case.version, doc_id, doc.version)
                from .documental.identity_candidate import candidate
                case=research.dossier(eid)
                if research.identity_blockers(case,doc) and candidate(case.identity,doc.body):
                    if not choice.get("accept_identity_candidates"):
                        raise ValueError("Revisá y confirmá la correspondencia nominal con la fuente antes de aprobar")
                    research.review_document_identity(eid,case.version,doc.id,doc.version,"APPROVED",choice["reason"])
                    case=research.dossier(eid)
                case = research.dossier(eid)
                decisions = [
                    BatchFactApproval(
                        fact_id=f["id"],
                        expected_fact_version=f["version"],
                        reason=choice["reason"],
                    )
                    for f in case.facts
                    if f["id"] in required
                    and f["document_id"] == doc_id
                    and f["state"] == "PENDING"
                ]
                for offset in range(0, len(decisions), 20):
                    case = research.dossier(eid)
                    research.review_batch(
                        eid,
                        case.version,
                        doc_id,
                        doc.version,
                        decisions[offset : offset + 20],
                    )
            case = research.dossier(eid)
            authorized = [
                f
                for f in case.facts
                if f["state"] == "APPROVED" and not research.blockers(case, f)
            ]
            if (
                required
                - {f["id"] for f in authorized}
                - {f["id"] for f in captured_facts(sources(flow.db)[eid], [], enhanced=before["editorial_schema"] == 2)}
                - ({before["secondary"]["id"]} if before.get("secondary") else set())
                - set(before.get("web_field_ids", []))
            ):
                raise ValueError(
                    "Un dato no conserva respaldo válido después de la revisión"
                )
            merged = deepcopy(before["current"])
            merged.update(values)
            # One explicit human card decision accepts ordinary cited candidates;
            # it does not verify source, create documentary facts or grant rights.
            web_decisions = {}
            for key, web_candidate in before.get("web_proposals", {}).items():
                changed_with_support = key in values and any(i in required for i in web_candidate["evidence_ids"])
                retained_with_same_support = merged.get(key) == web_candidate["value"] == before["current"].get(key)
                if not changed_with_support and not retained_with_same_support:
                    continue
                web_decisions[key] = {"value": merged[key], "citations": web_candidate["citations"], "response_id": before["web_research"]["response_id"], "provenance": "HUMAN_REVIEWED_OPENAI_WEB_CANDIDATE", "citation_kind": web_candidate.get("citation_kind", "NATIVE_URL_CITATION"), "reference_matches": web_candidate.get("reference_matches", []), "fragments": web_candidate.get("fragments", []), "content_policy": before["web_research"].get("content_policy"), "editorial_receipt": (before["web_research"].get("editorial") or {}).get("receipt"), "verified_documentary_fact": False, "values_retained": retained_with_same_support}

            if web_decisions:
                references = deepcopy(merged.get("sources", []))
                for url in dict.fromkeys(u for decision in web_decisions.values() for u in decision["citations"]):
                    if not any(r.get("url") == url for r in references):
                        if len(references) >= 20:
                            raise ValueError("No hay espacio para preservar todas las citas seleccionadas")
                        references.append({"name": "Investigación web OpenAI", "url": url, "kind": "OTRO", "verified": False, "note": "Candidato citado revisado por operador; no original archivado ni fabricante certificado. Respuesta " + before["web_research"]["response_id"]})
                merged["sources"] = references
            secondary = before.get("secondary")
            if secondary and secondary["id"] in required:
                # Editorial acceptance only: retain source URLs as unverified
                # references; never promote snippets to documentary facts.
                existing = list(merged.get("sources", []))
                for ref in secondary["references"]:
                    if len(existing) >= 20:
                        raise ValueError("La ficha no tiene espacio para conservar las referencias candidatas")
                    if not any(s.get("url") == ref["url"] for s in existing):
                        existing.append({"name": "Referencia comercial por EAN", "url": ref["url"],
                                         "kind": "OTRO", "verified": False,
                                         "note": ("Candidata revisada por el operador; no fabricante verificado. " + ref["title"])[:500]})
                merged["sources"] = existing
            category_ids = choice.get("category_ids")
            # The historical editor supports multiple channel categories, not
            # necessarily one parent/child pair. Preserve an unchanged selection;
            # only newly chosen pairs use this simplified UI's hierarchy rules.
            previous_categories = str(before["current"].get("tiendanube", {}).get("categories") or "")
            unchanged_categories = previous_categories == ",".join(str(i) for i in category_ids or [])
            if category_ids == []:
                channel = deepcopy(merged.get("tiendanube", {}))
                channel.pop("categories", None)
                channel.pop("clear_categories", None)
                merged["tiendanube"] = channel
            elif category_ids and not unchanged_categories:
                options = before["category_options"]
                selected_categories = [
                    next((c for c in options if c["id"] == i), None)
                    for i in category_ids
                ]
                if (
                    len(category_ids) > 2
                    or len(set(category_ids)) != len(category_ids)
                    or any(c is None for c in selected_categories)
                    or (
                        len(category_ids) == 2
                        and selected_categories[1]["parent"]
                        != selected_categories[0]["id"]
                    )
                ):
                    raise ValueError(
                        "Seleccioná categoría y subcategoría reales de la misma familia"
                    )
                merged["tiendanube"] = {
                    **merged.get("tiendanube", {}),
                    "categories": ",".join(str(i) for i in category_ids),
                }
            # A human-selected real category can also classify the internal
            # draft. Never overwrite existing internal taxonomy.
            if category_ids and not unchanged_categories:
                fill_internal_classification(merged, selected_categories, before["category_options"])
            if category_ids and unchanged_categories:
                # Explicitly reselecting a stored remote pair can fill missing
                # internal labels too; never invent an ID/name or replace a
                # conflicting human classification.
                selected_categories=[next((c for c in before["category_options"] if c["id"]==i),None) for i in category_ids]
                if (1<=len(selected_categories)<=2 and all(c is not None for c in selected_categories)
                        and (len(selected_categories)==1 or selected_categories[1]["parent"]==selected_categories[0]["id"])):
                    fill_internal_classification(merged,selected_categories,before["category_options"])
            if choice.get("include_suggested_tags") is True:
                tags = before.get("tag_suggestion")
                # Tags cannot implicitly approve a proposed identity field
                # that the operator left unselected. Existing reviewed aliases
                # may be retained while the commercial title is enriched.
                if not tags or any(
                    before["fields"].get(key) != before["current"].get(key)
                    and values.get(key) != before["fields"].get(key)
                    for key in ("title", "brand")
                ):
                    raise ValueError("La sugerencia de tags cambió; revisá la ficha antes de aprobar")
                merged["tiendanube"] = {**merged.get("tiendanube", {}), "tags": tags}
            if ai_decisions:
                proposals = Proposals(atomic, flow.session)
                proposals.review(eid, copy["id"], copy["revision"], ai_decisions)
                record = proposals.get_record(eid, copy["id"])
                proposals.mark_applied(record, {"version": before["workspace_version"]}, ai_decisions)
            saved = EcommApiProductWorkspace(atomic).save(
                eid, merged, "DRAFT", before["workspace_version"], session=flow.session
            )
            from .commercial_incremental import decision_record
            field_decisions = decision_record(
                before["current"], values, {**before["changes"], **{k: ai_fields[k] for k in ai_decisions}},
                before["field_comparisons"],
                prior_approval=row["automation"]["commercial_flow"].get("card_approval"),
                saved_fields=saved["fields"],
            )
            current = card(flow, row, budget_checked=True)
            rows = deepcopy(job.items)
            target = next(r for r in rows if r["ecomm_id"] == eid)
            target["automation"]["commercial_flow"]["card_approval"] = {
                "fingerprint": current["fingerprint"],
                "workspace_version": saved["version"],
                "by": research.actor,
                "fields": sorted(values),
                "changed_fields": [k for k, v in saved["fields"].items() if k not in {"note", "sources"} and v != before["current"].get(k)],
                "field_decisions": field_decisions,
                "web_field_decisions": web_decisions,
                "reason": choice["reason"],
                "category_ids": category_ids,
                "reviewed_sources_and_quotes": True,
                "multimedia_permissions_granted": False,
                "secondary_reference_review": secondary if secondary and secondary["id"] in required else None,
                "editorial_schema": before["editorial_schema"],
                "copy_proposal_id": copy["id"] if ai_decisions else None,
            }
            target["automation"]["commercial_flow"]["card_approval"]["fingerprint"] = card(flow, target, budget_checked=True)["fingerprint"]
            # _update commits only after source review + facts + fiche succeeded.
            flow.service.queue._update(job, rows, "COMMERCIAL_CARD_HUMAN_APPROVED")
            results.append(
                {"ecomm_id": eid, "state": "SAVED_DRAFT", "version": saved["version"],
                 "changed_fields": target["automation"]["commercial_flow"]["card_approval"]["changed_fields"],
                 "values_retained": not target["automation"]["commercial_flow"]["card_approval"]["changed_fields"]}
            )
        except ValueError as exc:
            flow.db.rollback()
            results.append(
                {
                    "ecomm_id": choice["ecomm_id"],
                    "state": "CONFLICT",
                    "reason": str(exc),
                }
            )
    return {"items": results}
