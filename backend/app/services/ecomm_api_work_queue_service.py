"""Read-only work queue derived exclusively from the complete Ecomm-App API capture.

Triage automation: identify missing internal editorial work without guessing
brand, GTIN, pack composition or ML/TN publication status. No writes.
"""

from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import select

from ..core.config import get_settings
from ..database.models import CatalogSnapshot, EcommApiProductEdit, ImportJobRecord
from ..integrations.ecomm_app.catalog_stage import STAGE_SOURCE, stage_status
from ..integrations.ecomm_app.api_catalog_browser import api_variant_row
from .ecomm_api_product_workspace_service import (
    _readiness,
    blank_fields,
    review_schedule,
)
from .ecomm_channel_coverage_service import build_channel_coverage
from .tiendanube_queue_status import FILTERS as TN_API_FILTERS, TiendanubeQueueStatus
from .ecomm_api_barcode_service import api_candidates_for_pages
from .ecomm_catalog_quality import (
    LABELS as QUALITY_FILTERS,
    identity_index,
    flags as quality_flags,
)

FILTERS = {
    "commercial_pending", "tn_content_changed",
    "all",
    "ai_eligible",
    "research_gtin_unique",
    "identity",
    "draft",
    "ready",
    "untouched",
    "pack",
    "missing_title",
    "missing_brand",
    "missing_description",
    "missing_gtin",
    "ready_for_channels",
    "needs_completion",
    "review_due",
    "missing_source_name",
    "ml_candidate",
    "tn_candidate",
    "ml_no_exact",
    "tn_no_exact",
    "both_candidates",
    "channel_review",
    "neither_sku_in_snapshots",
    "ml_confirmed",
    "tn_confirmed",
    "tn_verified",
    "channel_candidates",
    "channel_conflicts",
    "channel_no_evidence",
    "channel_stale",
    "evidence_approved",
    "needs_research",
    "evidence_revoked",
    "documents_changed",
    "review_soon",
}
COMPARISON_STATES = (
    "verified",
    "candidates",
    "conflicts",
    "no_match",
    "insufficient",
)
FILTERS |= {
    f"{channel}_comparison_{state}"
    for channel in ("ml", "tn")
    for state in COMPARISON_STATES
}
FILTERS |= {
    "ml_found",
    "tn_found",
    "ml_pending_candidates",
    "tn_pending_candidates",
    "ml_comparison_stale",
    "tn_comparison_stale",
}
FILTERS |= set(QUALITY_FILTERS) | TN_API_FILTERS


def filter_parts(value):
    parts = value.split("+")
    if (
        len(parts) > 2
        or len(set(parts)) != len(parts)
        or any(p not in FILTERS for p in parts)
    ):
        raise ValueError("Filtro de cola desconocido o combinación inválida.")
    return [p for p in parts if p != "all"]


def _value(raw):
    return str(raw).strip() if raw is not None else ""


def _date(raw):
    if not raw:
        return None
    return raw.isoformat() if isinstance(raw, datetime) else str(raw)


def _queue_item(
    id_value,
    sku,
    product_name,
    source_gtin,
    is_combo,
    captured_at,
    edit,
    duplicate_sku,
    coverage,
    identity_blockers=(),
):
    saved = bool(edit)
    fields = edit.fields or {} if saved else {}
    source_sku_changed = bool(saved and edit.source_sku != sku)
    status = edit.status if saved else "NOT_STARTED"
    # For some products an own GTIN may not exist; missing does not
    # automatically mean noncompliant or that a GTIN should be invented.
    # Pending editorial fields are meaningful ONLY in fichas that someone
    # already started. Untouched API products are not "missing" three times:
    # they already have source names, but no commercial overlay in KIKI.
    # They are counted once under "untouched" and "needs_completion".
    missing = {
        "missing_source_name": not bool(_value(product_name)),
        "missing_brand": saved and not bool(_value(fields.get("brand"))),
        "missing_title": saved and not bool(_value(fields.get("title"))),
        "missing_description": saved and not bool(_value(fields.get("description"))),
        # GTIN absent from the API is a source-coverage issue (shown separately).
        # Only started, incomplete fichas receive a GTIN documentation flag.
        "missing_gtin": saved
        and not bool(_value(source_gtin) or _value(fields.get("proposed_gtin"))),
    }
    identity_issue = (
        duplicate_sku
        or source_sku_changed
        or not id_value
        or not sku
        or bool(identity_blockers)
    )
    flags = [k for k, enabled in missing.items() if enabled]
    if is_combo:
        flags.append("pack")
    if identity_issue:
        flags.append("identity")
    # Matches the guards in the batch AI preview: a unique, stable,
    # API-identified non-combo variant. This is NOT a factual verification
    # of ingredients, GTIN, price or commercial publication readiness.
    if not is_combo and not identity_issue and _value(product_name):
        flags.append("ai_eligible")
    flags.append(
        "untouched"
        if not saved
        else "draft"
        if status == "DRAFT"
        else "ready_for_channels"
        if status == "READY_FOR_CHANNELS"
        else "ready"
    )
    # An untouched product is not an incomplete edited fiche. Separate
    # commercial production from evidence of listings in both channels.
    if saved and not _readiness({**blank_fields(), **fields})["ready"]:
        flags.append("needs_completion")
    ml = (coverage or {}).get("ml") or {"status": "UNAVAILABLE"}
    tn = (coverage or {}).get("tn") or {"status": "UNAVAILABLE"}
    for channel, evidence in (("ml", ml), ("tn", tn)):
        if evidence.get("pending_candidates_count", 0) > 0:
            flags.append(channel + "_pending_candidates")
        if evidence.get("candidates_total", 0) > 0:
            flags.append(channel + "_found")
        if evidence.get("snapshot_available") and not evidence.get("freshness", {}).get(
            "fresh"
        ):
            flags.append(channel + "_comparison_stale")
        if evidence.get("comparison_state") in COMPARISON_STATES:
            flags.append(f"{channel}_comparison_{evidence['comparison_state']}")
        if evidence.get("confirmed_listing"):
            flags.append(channel + "_confirmed")
    if tn.get("identity_verified"):
        flags.append("tn_verified")
    for flag, states in {
        "channel_candidates": {"CANDIDATE", "PENDING_VALIDATION"},
        "channel_conflicts": {"IDENTITY_CONFLICT"},
        "channel_no_evidence": {"INSUFFICIENT_EVIDENCE"},
        "channel_stale": {"STALE"},
    }.items():
        if (
            any(c.get("evidence_state") in states for c in (ml, tn))
            or (
                flag == "channel_candidates"
                and any(
                    not r["identity_verified"] and r.get("review_state") != "REVOKED"
                    for c in (ml, tn)
                    for r in c.get("candidates", [])
                )
            )
            or (
                flag == "channel_stale"
                and any(
                    c.get("snapshot_available")
                    and c.get("freshness", {}).get("fresh") is False
                    for c in (ml, tn)
                )
            )
            or (
                flag == "channel_no_evidence"
                and any(
                    not c.get("snapshot_available") or c.get("candidates_total") == 0
                    for c in (ml, tn)
                )
            )
        ):
            flags.append(flag)
    if ml["status"] == "SKU_CANDIDATE" and not ml.get("identity_verified"):
        flags.append("ml_candidate")
    if tn["status"] == "SKU_CANDIDATE" and not tn.get("identity_verified"):
        flags.append("tn_candidate")
    if ml["status"] == "NO_EXACT_SKU_IN_SNAPSHOT":
        flags.append("ml_no_exact")
    if tn["status"] == "NO_EXACT_SKU_IN_SNAPSHOT":
        flags.append("tn_no_exact")
    if (
        ml["status"] == "SKU_CANDIDATE"
        and tn["status"] == "SKU_CANDIDATE"
        and not ml.get("identity_verified")
        and not tn.get("identity_verified")
    ):
        flags.append("both_candidates")
    if (coverage or {}).get("review_required"):
        flags.append("channel_review")
    if (coverage or {}).get("combined") == "NO_EXACT_EVIDENCE_IN_BOTH_SNAPSHOTS":
        flags.append("neither_sku_in_snapshots")
    if review_schedule(edit)["review_due"]:
        flags.append("review_due")
    if identity_issue:
        priority = 0
        reason = (
            "Identidad SKU ambigua, incompleta o modificada; revisar antes de editar."
        )
    elif missing["missing_source_name"]:
        priority = 1
        reason = "La API no informó un nombre para esta variante: verificar antes de redactar."
    elif status == "DRAFT":
        priority = 1
        reason = "Borrador guardado pendiente de continuar o revisar."
    elif review_schedule(edit)["review_due"]:
        priority = 1
        reason = (
            "Venció la revisión mensual: volver a corroborar fuentes y presentación."
        )
    elif "channel_review" in flags:
        priority = 2
        reason = "La copia del canal tiene SKU repetidos, packs o conflictos. Verificar antes de vincular."
    elif status == "READY_FOR_CHANNELS":
        priority = 6
        reason = "Ficha comercial completa en KIKI; todavía falta verificar cada canal."
    elif is_combo:
        priority = 2
        reason = "Pack/combos requieren verificación de presentación y composición."
    elif status == "READY_FOR_REVIEW":
        priority = 5
        reason = "Ficha preparada para revisión interna; no equivale a publicación."
    elif "ml_no_exact" in flags or "tn_no_exact" in flags:
        priority = 3
        reason = (
            "No se encontró SKU exacto en la copia de uno o ambos canales. "
            "Antes de crear publicaciones, verificar el catálogo actual."
        )
    elif "both_candidates" in flags:
        priority = 5
        reason = "Ambos canales tienen un candidato por SKU. Confirmar identidad antes de cambiar publicaciones."
    elif "ml_candidate" in flags or "tn_candidate" in flags:
        priority = 4
        reason = "Hay al menos una coincidencia de SKU en un canal; verificar presentación y el otro canal."
    else:
        priority = 4
        reason = "Organizar ficha comercial y comprobar el estado de los canales disponibles."
    return {
        "ecomm_id": id_value,
        "sku": sku,
        "product_name": product_name,
        "source_gtin_present": bool(_value(source_gtin)),
        "gtin_source_state": "AVAILABLE_IN_API_CAPTURE"
        if _value(source_gtin)
        else "NOT_AVAILABLE_IN_API_CAPTURE",
        "is_combo": bool(is_combo),
        "captured_at": captured_at,
        "status": status,
        "edit_version": edit.version if saved else 0,
        "proposed_brand": _value(fields.get("brand")),
        "proposed_title": _value(fields.get("title")),
        "source_name_present": bool(_value(product_name)),
        "commercial_edit_started": saved,
        "channel_coverage": coverage
        or {
            "ml": {"status": "UNAVAILABLE"},
            "tn": {"status": "UNAVAILABLE"},
            "combined": "SOURCES_UNAVAILABLE",
            "review_required": False,
        },
        "flags": flags,
        "identity_issue": identity_issue,
        "priority": priority,
        "reason": reason,
        "last_edited_at": _date(edit.updated_at) if saved else None,
    }


def build_queue(
    db,
    *,
    query="",
    filter_name="all",
    page=1,
    limit=25,
    sort="priority",
    selection_ids_only=False,
    export_rows=False,
):
    if sort not in {"priority", "capture"}:
        raise ValueError("Orden de catálogo inválido.")
    filters = filter_parts(filter_name)
    if page < 1 or page > 100000 or limit < 1 or limit > 50 or len(query) > 80:
        raise ValueError("Consulta o paginación fuera de los límites.")
    capture = db.scalar(
        select(CatalogSnapshot).where(CatalogSnapshot.source == STAGE_SOURCE)
    )
    pages = capture.payload if capture else []
    status = stage_status(pages)
    if not status["complete"] or status["quality"].get("duplicate_variant_ids"):
        raise ValueError(
            "La copia API Ecomm está incompleta o contiene IDs de variante duplicados."
        )

    from .editorial_batches.queue_projection import queue_edits, editorial_flags

    editorial_available = (
        get_settings().kiki_editorial_batches_enabled
        and db.bind.dialect.name == "postgresql"
    )
    edits = (
        queue_edits(db)
        if editorial_available
        else {x.ecomm_id: x for x in db.scalars(select(EcommApiProductEdit))}
    )
    editorial = (
        editorial_flags(db, edits, get_settings().kiki_editorial_review_soon_days)
        if editorial_available
        else {}
    )
    channel_matrix = build_channel_coverage(
        db,
        pages,
        api_validation=get_settings().kiki_channel_workspace_enabled,
        edits=edits,
    )
    # Barcode / GTIN lookup hints come solely from the completed API capture.
    research_gtin_candidates = api_candidates_for_pages(pages)
    sku_owners = Counter(
        _value(v.get("sku")).casefold()
        for p in pages
        for parent in p.get("items") or []
        for v in parent.get("variants") or []
        if isinstance(v, dict) and not v.get("invalid") and _value(v.get("sku"))
    )
    tn_api = TiendanubeQueueStatus(db, get_settings())
    # One bounded projection per catalogue, never a query per product.
    sent_versions = {}
    for eid, version in db.execute(select(
            ImportJobRecord.unknown_columns["ecomm_id"].as_string(),
            ImportJobRecord.unknown_columns["workspace_version"].as_integer()).where(
                ImportJobRecord.source == "TN_CONTROLLED", ImportJobRecord.status == "SUCCEEDED",
                ImportJobRecord.unknown_columns["store_id"].as_string() == str(get_settings().tiendanube_store_id))):
        if type(version) is int:
            sent_versions[eid] = max(sent_versions.get(eid, -1), version)
    rows = []
    quality = identity_index(pages)
    counts = Counter()
    term = query.casefold().strip()
    for p in pages:
        for parent in p.get("items") or []:
            if not isinstance(parent, dict):
                continue
            for variant in parent.get("variants") or []:
                if not isinstance(variant, dict) or variant.get("invalid"):
                    continue
                ecomm_id = _value(variant.get("id"))
                sku = _value(variant.get("sku"))
                source = api_variant_row(parent, variant, p.get("captured_at"))
                item = _queue_item(
                    ecomm_id,
                    sku,
                    _value(parent.get("description")),
                    variant.get("gtin") or variant.get("barcode"),
                    variant.get("is_combo") is True or parent.get("is_combo") is True,
                    p.get("captured_at"),
                    edits.get(ecomm_id),
                    bool(sku and sku_owners[sku.casefold()] > 1),
                    channel_matrix["items_by_id"].get(ecomm_id),
                    source["identity_blockers"],
                )
                if (
                    ecomm_id in research_gtin_candidates
                    and not item["identity_issue"]
                    and not item["is_combo"]
                    and item["source_name_present"]
                    and bool(_value(source.get("variant_description")))
                ):
                    # A candidate to research, not an approved GTIN or fiche.
                    item["flags"].append("research_gtin_unique")
                edit = edits.get(ecomm_id)
                if not edit or not _readiness({**blank_fields(), **(edit.fields or {})})["ready"]:
                    item["flags"].append("commercial_pending")
                if edit and ecomm_id in sent_versions and edit.version > sent_versions[ecomm_id]:
                    item["flags"].append("tn_content_changed")
                extra_flags = editorial.get(ecomm_id, [])
                item["flags"].extend(
                    quality_flags(source, edits.get(ecomm_id), quality)
                )
                if not item["channel_coverage"]["ml"].get("confirmed_listing"):
                    item["flags"].append("ml_unconfirmed")
                if not item["channel_coverage"]["tn"].get("confirmed_listing"):
                    item["flags"].append("tn_unconfirmed")
                item["flags"].extend(extra_flags)
                if editorial_available and "evidence_approved" not in extra_flags:
                    item["flags"].append("needs_research")
                api_status = tn_api.classify(sku, sku_owners)
                if api_status is not None:
                    item["tiendanube_api"] = api_status
                    item["flags"].append(api_status["state"])
                item["source"] = source
                for channel in ("ml", "tn"):
                    counts[f"{channel}_ready_without_confirmation"] += int(
                        "ready_for_channels" in item["flags"]
                        and not item["channel_coverage"][channel].get(
                            "confirmed_listing"
                        )
                    )
                counts["total"] += 1
                counts["source_name_present"] += int(item["source_name_present"])
                counts["source_variant_description_present"] += int(bool(_value(source.get("variant_description"))))
                counts["source_name_missing"] += int(not item["source_name_present"])
                counts["editorial_started"] += int(item["commercial_edit_started"])
                counts["editorial_brand_saved"] += int(bool(item["proposed_brand"]))
                counts["editorial_title_saved"] += int(bool(item["proposed_title"]))
                counts["editorial_description_saved"] += int(
                    bool(_value((edits.get(ecomm_id).fields or {}).get("description")))
                    if edits.get(ecomm_id)
                    else False
                )
                counts["gtin_in_api_capture"] += int(item["source_gtin_present"])
                counts["gtin_unavailable_in_api_capture"] += int(
                    not item["source_gtin_present"]
                )
                for flag in item["flags"]:
                    counts[flag] += 1
                if term and not any(
                    term in _value(field).casefold()
                    for field in (
                        ecomm_id,
                        sku,
                        item["product_name"],
                        item["proposed_brand"],
                        item["proposed_title"],
                        source["variant_description"],
                        source["barcode"],
                        source["gtin_raw"],
                    )
                ):
                    continue
                if not all(f in item["flags"] for f in filters):
                    continue
                rows.append(item)
    # Existing triage priorities remain intact; ai_eligible bypasses the
    # initial list of packs and exposes simple variants immediately.
    # Identity safety first; saved drafts next; packs before untouched simples.
    if sort == "priority":
        rows.sort(key=lambda x: (x["priority"], x["sku"].casefold(), x["ecomm_id"]))
    if selection_ids_only:
        return {"selected_ids": [row["ecomm_id"] for row in rows]}
    if export_rows:
        if len(rows) > 10000:
            raise ValueError(
                "La exportación supera 10.000 variantes; acotá la búsqueda."
            )
        return {
            "items": rows,
            "total": len(rows),
            "source": STAGE_SOURCE,
            "sources": channel_matrix["sources"],
        }
    offset = (page - 1) * limit
    visible = rows[offset : offset + limit]
    # The table needs states/metadata, not every row's document-sized review history.
    # Full candidates and history are read once when the selected variant opens Canales.
    for item in visible:
        coverage = item["channel_coverage"]
        item["channel_coverage"] = {
            **{key: value for key, value in coverage.items() if key != "identity"},
            **{
                channel: {
                    key: value
                    for key, value in coverage[channel].items()
                    if key != "candidates"
                }
                | {
                    "matches_preview": [
                        {
                            key: c.get(key)
                            for key in (
                                "id",
                                "slug",
                                "title",
                                "sku",
                                "gtin",
                                "brand",
                                "identity_verified",
                                "match_reasons",
                                "discrepancies",
                                "blockers",
                            )
                        }
                        for c in coverage[channel].get("candidates", [])[:3]
                    ]
                }
                for channel in ("ml", "tn")
            },
        }
    return {
        "source": STAGE_SOURCE,
        "source_snapshot_at": pages[-1].get("captured_at") if pages else None,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "KIKI_INTERNAL_READ_ONLY_TRIAGE",
        "external_writes_enabled": False,
        "total": len(rows),
        "page": page,
        "limit": limit,
        "filter": filter_name,
        "query": query.strip(),
        "sort": sort,
        "summary": {key: counts[key] for key in sorted(FILTERS - {"all"})}
        | {
            "total": counts["total"],
            "ml_ready_without_confirmation": counts["ml_ready_without_confirmation"],
            "tn_ready_without_confirmation": counts["tn_ready_without_confirmation"],
            "source_name_present": counts["source_name_present"],
            "source_variant_description_present": counts["source_variant_description_present"],
            "source_name_missing": counts["source_name_missing"],
            "editorial_started": counts["editorial_started"],
            "editorial_brand_saved": counts["editorial_brand_saved"],
            "editorial_title_saved": counts["editorial_title_saved"],
            "editorial_description_saved": counts["editorial_description_saved"],
            "gtin_in_api_capture": counts["gtin_in_api_capture"],
            "gtin_unavailable_in_api_capture": counts[
                "gtin_unavailable_in_api_capture"
            ],
        },
        "channel_coverage": {
            "api_validation_enabled": channel_matrix["api_validation_enabled"],
            "summary": channel_matrix["summary"],
            "sources": channel_matrix["sources"],
            "policy": channel_matrix["policy"],
        },
        "gtin_data_quality": {
            "gtin_found_in_capture": counts["gtin_in_api_capture"],
            "gtin_unavailable_in_capture": counts["gtin_unavailable_in_api_capture"],
            "status": "NO_GTIN_EXPOSED_BY_CAPTURE"
            if counts["gtin_in_api_capture"] == 0
            else "PARTIAL_OR_COMPLETE_COVERAGE",
            "meaning": (
                "Estos campos NO llegaron en la copia API. No se puede concluir "
                "que los productos carezcan de EAN ni iniciar una corrección masiva."
                if counts["gtin_in_api_capture"] == 0
                else "La presencia de GTIN corresponde a la copia API, no equivale "
                "a validación de códigos originales de producto."
            ),
        },
        "items": visible,
        "policy": (
            "La cola se deriva exclusivamente de la copia Ecomm-App por API y "
            "de fichas guardadas en KIKI PostgreSQL. Un GTIN que no aparece en "
            "la captura NO es evidencia de ausencia de EAN original. "
            "Se cruzan los ID/SKU de Ecomm API con copias ML API y TN CSV. "
            "Los cruces son candidatos, no publicaciones certificadas; un SKU "
            "ausente en un snapshot no equivale a producto no publicado. "
            "Los nombres ya presentes en la API no son títulos faltantes. "
            "Las alertas de marca, título y descripción se refieren SOLO a fichas "
            "que el equipo comenzó a editar y todavía no completó. "
            "La falta de marca en KIKI no prueba falta de marca del fabricante. "
            "Los packs y SKUs ambiguos "
            "requieren revisión. No escribe en Ecomm, ML ni Tiendanube."
        ),
    }
