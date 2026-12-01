"""Bounded internal hints and explainable discovery signals, never fact approval."""

import re
from urllib.parse import urlsplit
from sqlalchemy import select
from app.database.models import EcommApiProductEdit, CatalogSnapshot
from .storage import Dossier
from .explicit_url_intake import is_url_reference


def context(db, eid, source, documents):
    edit = db.scalar(
        select(EcommApiProductEdit).where(EcommApiProductEdit.ecomm_id == eid)
    )
    fields = edit.fields if edit else {}
    case = db.get(Dossier, eid)
    hints = {key: [] for key in ("brand", "manufacturer")}
    references = []

    def hint(key, value, origin):
        if (
            isinstance(value, str)
            and value.strip()
            and len(value) <= 180
            and not any(ord(c) < 32 for c in value)
        ):
            row = {
                "value": value.strip(),
                "origin": origin,
                "verified_for_commercial_use": False,
            }
            if row not in hints[key] and len(hints[key]) < 4:
                hints[key].append(row)

    def reference(url, origin):
        if not isinstance(url, str) or len(url) > 1000:
            return
        try:
            parsed = urlsplit(url)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.port not in (None, 443)
                or parsed.fragment
            ):
                return
        except ValueError:
            return
        if not any(r["url"] == url for r in references) and len(references) < 10:
            references.append(
                {"url": url, "origin": origin, "official_verified": False}
            )

    for key in hints:
        hint(key, source.get(key), "API_CAPTURE")
        hint(key, fields.get(key), "SAVED_EDITOR")
    for doc in documents:
        body = doc.body
        if body.get("source", {}).get("review_state") in {"REVOKED", "REJECTED"}:
            continue
        hint(
            "manufacturer",
            body.get("source", {}).get("declared_manufacturer"),
            "DOCUMENT_DECLARATION",
        )
        if is_url_reference(doc):
            reference(body["source"].get("reference_url"), "REGISTERED_URL_REFERENCE")
    for row in fields.get("sources", []):
        reference(row.get("url"), "EDITOR_SOURCE")
    for row in fields.get("media", []):
        reference(row.get("source_url"), "MEDIA_SOURCE")
    for fact in case.facts if case else []:
        if fact.get("state") == "APPROVED" and fact.get("field") in hints:
            hint(
                fact["field"],
                fact.get("value"),
                "PREVIOUS_FACT_REQUIRES_CURRENT_VALIDATION",
            )
    # Only snapshots already attached to this exact Ecomm ID. No provider reads.
    from app.core.config import get_settings

    store = str(getattr(get_settings(), "tiendanube_store_id", ""))
    brands = db.scalars(
        select(CatalogSnapshot.payload[0]["product"]["brand"].as_string())
        .where(
            CatalogSnapshot.source.startswith("TN_DETAIL:" + store + ":"),
            CatalogSnapshot.payload[0]["ecomm_id"].as_string() == eid,
        )
        .limit(2)
    )
    for brand in brands:
        hint("brand", brand, "LINKED_CHANNEL_CAPTURE")
    return {"hints": hints, "references": references, "automatic_approvals": 0}


def score(identity, candidate):
    from app.services.ecomm_api_product_workspace_service import _gtin_check_digit_valid
    from app.services.tiendanube_assisted_match_service import variant_conflict
    from app.services.ecomm_api_channel_evidence import quantity

    text = " ".join(str(candidate.get(k) or "") for k in ("url", "title", "snippet"))
    expected = {
        str(identity[k]).zfill(14) for k in ("gtin", "barcode") if identity.get(k)
    }
    codes = {
        c.zfill(14)
        for c in re.findall(r"(?<!\d)\d{8,14}(?!\d)", text)
        if _gtin_check_digit_valid(c)
    }
    reasons, blockers, points = [], [], 0
    from document_reader.product_measures import relation
    if relation(str(identity.get("name") or "")+" "+str(identity.get("presentation") or ""),candidate.get("title") or "")=="CONFLICT":
        blockers.append("Medida o cantidad comercial incompatible en la fuente candidata")
    if expected and codes:
        if codes - expected:
            blockers.append(
                "Código GTIN de otra variante en el resultado; no se descarga automáticamente"
            )
        if codes & expected:
            points += 60
            reasons.append("EAN exacto presente en la referencia")
    if (
        variant_conflict(
            str(identity.get("name") or "")
            + " "
            + str(identity.get("presentation") or ""),
            "",
            candidate.get("title") or "",
            "",
        )
        or (quantity(candidate.get("title") or "") or 1)
        != (quantity(str(identity.get("name") or "")) or 1)
        or re.search(r"\b(?:pack|combo)\b", candidate.get("title") or "", re.I)
    ):
        blockers.append("Presentación o cantidad incompatible en el título candidato")
    for key, weight in (("manufacturer", 20), ("brand", 15)):
        for hint in identity.get("research_context", {}).get("hints", {}).get(key, []):
            if hint["value"].casefold() in text.casefold():
                points += weight
                reasons.append("Coincidencia de " + key + " declarado")
                break
    if identity.get("presentation") and str(identity["presentation"]).casefold() in text.casefold():
        points += 5
        reasons.append("Presentación mencionada")
    from .commercial_enrichment import normalized_words
    names = normalized_words(identity.get("name") or identity.get("product_name"))
    matched = names & normalized_words(candidate.get("title"))
    if names and matched:
        points += min(20, 5 * len(matched))
        reasons.append("Términos del producto coincidentes: " + ", ".join(sorted(matched)))
    return {
        "score": min(points, 100),
        "identity_signals": reasons,
        "identity_blockers": blockers,
        "score_is_identity_proof": False,
    }


def source_role(identity,candidate):
    """Discovery label only: brand-like hostname is never official verification."""
    from .commercial_secondary import tokens
    host=(urlsplit(candidate.get("url","")).hostname or "").replace("www.","")
    hints=identity.get("research_context",{}).get("hints",{})
    brands=[str(h.get("value", "")) for key in ("brand","manufacturer") for h in hints.get(key,[])]
    if any(all(word in host.replace("-","").replace(".","") for word in tokens(brand) if len(word)>=4) and any(len(word)>=4 for word in tokens(brand)) for brand in brands):
        return "MANUFACTURER_CANDIDATE"
    text=(str(candidate.get("title") or "")+" "+str(candidate.get("snippet") or "")).casefold()
    if re.search(r"distribuidor|mayorista",text):return "DISTRIBUTOR_CANDIDATE"
    if re.search(r"diet[eé]tica|tienda|shop|store",text):return "SPECIALTY_RETAIL_CANDIDATE"
    return "PUBLIC_REFERENCE"


def source_priority(candidate):
    return {"MANUFACTURER_CANDIDATE":0,"DISTRIBUTOR_CANDIDATE":1,"SPECIALTY_RETAIL_CANDIDATE":2}.get(candidate.get("source_role"),3)
