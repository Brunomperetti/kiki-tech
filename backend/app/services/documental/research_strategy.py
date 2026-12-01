"""Bounded internal hints and explainable discovery signals, never fact approval."""

import re
from urllib.parse import urlsplit
from sqlalchemy import select
from app.database.models import EcommApiProductEdit, CatalogSnapshot
from .storage import Dossier, Document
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
    from .source_access import registry, active
    from document_reader.product_identity import tokens
    _, policies = registry(db)
    brands = {frozenset(tokens(h["value"])) for h in hints["brand"] if tokens(h["value"])}
    known, aliases = [], []
    for policy in policies:
        names = [policy.get("organization", ""), *policy.get("aliases", [])]
        if active(policy) and any(frozenset(tokens(name)) in brands for name in names if tokens(name)):
            known.append(policy["host"])
            aliases.extend(names)
    # Only source locations are reusable. No claims, originals or approval
    # decisions are transferred from another variant of the same brand.
    if brands:
        declarations = [h["value"] for h in hints["brand"]]
        stored = db.execute(select(
            Document.body["source"]["reference_url"].as_string(),
        ).where(Document.body["source"]["review_state"].as_string() == "REVIEWED",
                Document.body["identity"]["brand"].as_string().in_(declarations)).limit(20))
        for (url,) in stored:
            host = urlsplit(url or "").hostname
            if host and host not in known:
                known.append(host)
    return {"hints": hints, "references": references, "known_source_hosts": known[:8], "brand_aliases": list(dict.fromkeys(aliases))[:12], "automatic_approvals": 0}


def score(identity, candidate):
    from document_reader.product_identity import compare
    return compare(identity, candidate)


def source_role(identity,candidate):
    """Discovery label only: brand-like hostname is never official verification."""
    from .commercial_secondary import tokens
    try:
        host=(urlsplit(candidate.get("url","")).hostname or "").replace("www.","")
    except ValueError:
        return "PUBLIC_REFERENCE"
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
