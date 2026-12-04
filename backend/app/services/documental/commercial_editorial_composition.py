"""Extractive editorial projection from referenced candidates, no new facts/I/O."""

from copy import deepcopy
import re
from . import commercial_claims as claims

POLICY = "extractive-commercial-composition-v2"


def _derived(parts, names):
    bases = [row for _, row in parts]
    fragments = [
        {"text": text, "citations": row.get("citations", []), "verified": False}
        for text, row in parts
    ]
    value = "\n\n".join(text for text, _ in parts)
    return {
        **deepcopy(bases[0]),
        "value": value,
        "clauses": [f["text"] for f in fragments],
        "fragments": fragments,
        "citations": list(
            dict.fromkeys(u for b in bases for u in b.get("citations", []))
        ),
        "evidence_ids": list(
            dict.fromkeys(i for b in bases for i in b.get("evidence_ids", []))
        ),
        "reference_matches": [r for b in bases for r in b.get("reference_matches", [])],
        "derived_from_fields": names,
        "editorial_composition": "DETERMINISTIC_EXTRACTIVE",
        "composition_policy": POLICY,
        "citation_kind": "SEARCH_SOURCE_REFERENCE"
        if any(b.get("citations") for b in bases)
        else "EVIDENCE_REFERENCE" if any(not str(i).startswith("api:") for b in bases for i in b.get("evidence_ids", [])) else "CATALOG_CONTEXT",
        "verified": False,
    }


def compose(fields):
    """Fill each missing function independently; do not overwrite useful copy.

    Complete clauses preserve quantities/negation. No clipping, guessed uses,
    promotional templates or repeated title masquerading as long description.
    """
    from app.services.ecomm_api_product_workspace_service import TEXT_LIMITS
    from .commercial_enrichment import commercial_title

    for key in ("title", "short_title", "seo_title"):
        if key in fields:
            row = fields[key]
            value = commercial_title(
                row["value"],
                None,
                protected_brand=(fields.get("brand") or {}).get("value"),
            )
            if value != row["value"]:
                row.update(
                    original_value=row["value"],
                    value=value,
                    clauses=[value],
                    editorial_formatting="CASE_ONLY",
                )
    title_keys = {
        claims.key(fields[k]["value"])
        for k in ("title", "short_title", "seo_title")
        if k in fields
    }

    def parts(names):
        result, seen = [], set()
        for name in names:
            row = fields.get(name)
            if not row:
                continue
            for fragment in claims.split(row["value"], name):
                normalized = claims.key(fragment)
                if (
                    normalized
                    and normalized not in seen
                    and normalized not in title_keys
                    and not claims.separate(fragment, name, row.get("citations", []))[2]
                ):
                    result.append((fragment, row, name))
                    seen.add(normalized)
        return result

    def install(key, selected, join="\n\n"):
        if not selected:
            return
        value = join.join(p[0] for p in selected)
        limit = min(
            TEXT_LIMITS[key],
            70
            if key == "seo_title"
            else 160
            if key == "seo_description"
            else TEXT_LIMITS[key],
        )
        if not value or len(value) > limit:
            return
        candidate = _derived(
            [(text, row) for text, row, _ in selected],
            list(dict.fromkeys(name for _, _, name in selected)),
        )
        candidate.update(value=value)
        fields[key] = candidate

    if not fields.get("description"):
        passages = parts(("short_description", "details", "presentation"))
        if len(passages) >= 2:
            install("description", passages)
    if not fields.get("short_description"):
        passages = parts(("description", "details"))
        first = next(
            (p for p in passages if len(p[0]) <= TEXT_LIMITS["short_description"]), None
        )
        if first:
            install("short_description", [first], " ")
    if not fields.get("short_title") and fields.get("title"):
        install(
            "short_title", [(fields["title"]["value"], fields["title"], "title")], " "
        )
    if not fields.get("seo_title"):
        for name in ("short_title", "title"):
            row = fields.get(name)
            if row and len(row["value"]) <= 70:
                install("seo_title", [(row["value"], row, name)], " ")
                break
    if not fields.get("seo_description"):
        excluded = {
            claims.key(fields[k]["value"])
            for k in ("short_description", "description")
            if k in fields
        }
        for passage in parts(("details", "description", "presentation")):
            # A bare package size is not a meaningful meta description.
            if re.fullmatch(r"(?:presentaci[oó]n|contenido(?: neto)?|formato|envase)(?:\s+de|\s*:)?\s*\d+(?:[.,]\d+)?\s*(?:g|kg|ml|l)\.?", passage[0], flags=re.I):
                continue
            if (
                len(passage[0].split()) >= 4
                and len(passage[0]) <= 160
                and claims.key(passage[0]) not in excluded
            ):
                selected = [passage]
                short = fields.get("short_description")
                if short:
                    pair = [(short["value"], short, "short_description"), passage]
                    joined = " ".join(p[0] for p in pair)
                    if len(joined) <= 160 and claims.key(joined) not in excluded:
                        selected = pair
                install("seo_description", selected, " ")
                break
    if not fields.get("seo_keywords"):
        selected = [
            (fields[k]["value"], fields[k], k)
            for k in ("brand", "category", "subcategory")
            if k in fields
            and len(fields[k]["value"]) <= 60
            and len(fields[k]["value"].split()) <= 4
            and not claims.separate(fields[k]["value"], "seo_keywords", [])[2]
        ]
        install("seo_keywords", selected, ", ")
    # Composed text is subject to the same safety boundary as its sources.
    claims.filter_candidates(fields, [])
