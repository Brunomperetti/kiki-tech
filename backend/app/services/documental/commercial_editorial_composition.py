"""Extractive editorial projection from referenced candidates, no new facts/I/O."""

from copy import deepcopy
import re
from . import commercial_claims as claims

POLICY = "extractive-commercial-composition-v4"


def derive_field(parts, names):
    bases = [row for _, row in parts]
    fragments = [{"text": text, "citations": row.get("citations", []), "verified": False} for text, row in parts]
    for fragment, (_, row) in zip(fragments, parts):
        claims.preserve_traces([fragment], row.get("fragments", []))
    citations = list(dict.fromkeys(u for f in fragments for u in f["citations"]))
    value = "\n\n".join(text for text, _ in parts)
    return {
        **deepcopy(bases[0]),
        "value": value,
        "clauses": [f["text"] for f in fragments],
        "fragments": fragments,
        "citations": citations,
        "evidence_ids": list(
            dict.fromkeys(i for b in bases for i in b.get("evidence_ids", []))
        ),
        "reference_matches": list(
            {
                (r.get("normalized_url") or r.get("url"), r.get("kind")): r
                for b in bases
                for r in b.get("reference_matches", [])
                if r.get("url") in citations
            }.values()
        ),
        "derived_from_fields": names,
        "editorial_composition": "DETERMINISTIC_EXTRACTIVE",
        "composition_policy": POLICY,
        "citation_kind": "SEARCH_SOURCE_REFERENCE"
        if citations
        else "EVIDENCE_REFERENCE"
        if any(
            not str(i).startswith("api:")
            for b in bases
            for i in b.get("evidence_ids", [])
        )
        else "CATALOG_CONTEXT",
        "verified": False,
    }


def compose(fields, held_claims=None):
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
    warnings = rebalance(fields, held_claims or [])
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
        candidate = derive_field(
            [(text, row) for text, row, _ in selected],
            list(dict.fromkeys(name for _, _, name in selected)),
        )
        candidate.update(value=value)
        fields[key] = candidate

    if not fields.get("description"):
        passages = parts(("short_description", "details", "presentation"))
        if len(passages) >= 2:
            install("description", passages)
    else:
        long = parts(("description",))
        short = fields.get("short_description")
        if len(long) == 1 and (not short or redundant(long[0][0], short["value"])):
            # A short summary and a developed description can share a claim
            # when the latter adds an independently backed statement.
            extra = next((p for p in parts(("details", "presentation"))
                          if not signature(p[0]) <= signature(long[0][0])
                          and not weak(p[0]) and len(p[0].split()) >= 3), None)
            if extra and len(long[0][0]) + len(extra[0]) + 2 <= TEXT_LIMITS["description"]:
                install("description", [long[0], extra])
                if not short:
                    install("short_description", long)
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
            if re.fullmatch(
                r"(?:presentaci[oó]n|contenido(?: neto)?|formato|envase)(?:\s+de|\s*:)?\s*\d+(?:[.,]\d+)?\s*(?:g|kg|ml|l)\.?",
                passage[0],
                flags=re.I,
            ):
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
    claims.filter_candidates(fields, held_claims if held_claims is not None else [])
    warnings.extend(claims.avoid_repetition(fields))
    return warnings


# Content comparison never changes a statement: quantities and negations are
# deliberately retained. These small equivalences are editorial, not evidence.
STOP = {
    "el",
    "la",
    "los",
    "las",
    "un",
    "una",
    "de",
    "del",
    "en",
    "se",
    "es",
    "este",
    "esta",
    "para",
    "y",
    "su",
    "sus",
    "como",
}


def signature(text):
    words = claims.key(text).split()
    units = {
        "gramos": "g",
        "gramo": "g",
        "grs": "g",
        "mililitros": "ml",
        "presenta": "presentacion",
    }
    return {claims.stem(units.get(w, w)) for w in words if w not in STOP}


def redundant(a, b):
    sa, sb = signature(a), signature(b)

    def protected(v):
        return set(
            re.findall(
                r"\b(?:no|sin|con|excepto|salvo|puede|solo|si)\b|\d+(?:[.,]\d+)?",
                claims.key(v),
            )
        )

    return bool(
        sa
        and sb
        and protected(a) == protected(b)
        and len(sa & sb) / max(len(sa | sb), 1) >= 0.85
    )


def weak(text):
    # A size/gifting/storage boilerplate alone is not a description of a
    # specific product. Keep it as candidate context, never fake completeness.
    return bool(
        re.search(
            r"ideal para|como regalo|festividades|mantener su calidad y sabor",
            text,
            re.I,
        )
    ) or not signature(text)


def properties(text):
    if re.search(r"\b(?:no|sin|si|salvo|excepto|puede|seg[uú]n|depende|al|cuando|durante|tras|antes|despu[eé]s|hasta|mientras|adquiere|vuelve|parece|aparenta|solamente|s[oó]lo)\b", text, re.I):
        return []
    return [
        m.group()
        for m in re.finditer(
            r"\b(?:consistencia|textura)\s+(?:dura|blanda|suave|firme|l[ií]quida|cremosa|crujiente)|\benvase\s+individual\b",
            text,
            re.I,
        )
        # A following qualifier belongs to the attribute; do not drop it.
        if not text[m.end():].strip(" .!?;\r\n")
    ]


def rebalance(fields, held):
    """Redistribute existing independent text by function; no external wording.

    All extracted spans retain their source sentence, field and references.
    Insufficient data remains partial instead of manufacturing eleven copies.
    """
    claims.filter_candidates(fields, held)
    warnings, pool = [], []
    identity_words = set().union(
        *(
            signature(fields[k]["value"])
            for k in ("title", "short_title")
            if k in fields
        )
    )
    identity_words = {
        w
        for w in identity_words
        if not w.isdigit()
        and w not in {"no", "sin", "con", "puede", "si", "excepto", "solo"}
    }
    for name in ("description", "short_description", "details"):
        row = fields.get(name)
        if not row:
            continue
        for text in claims.split(row["value"], name):
            source_text = text
            # A complete assertion before an optional promotional aside is
            # independent; conditional/negative asides are never truncated.
            pieces = re.split(r",\s*(?=ideal para\b)", text, maxsplit=1, flags=re.I)
            if len(pieces) == 2 and not re.search(
                r"\b(?:no|sin|si|solo|salvo|excepto|puede)\b", text, re.I
            ):
                text = pieces[0]
            if not re.search(r"\b(?:no|sin|si|solo|salvo|excepto|puede)\b", text, re.I):
                text = re.split(
                    r"\s+para mantener su calidad y sabor\b",
                    text,
                    maxsplit=1,
                    flags=re.I,
                )[0].strip()
            core = signature(text) - identity_words
            repeated = any(
                redundant(text, p[0])
                or bool(core and core <= signature(p[0]) - identity_words)
                for p in pool
            )
            if not weak(text) and not repeated:
                origin = row
                if text != source_text:
                    origin = deepcopy(row)
                    origin["fragments"] = [
                        {
                            "text": text,
                            "source_quote": text,
                            "original_text": source_text,
                            "span": [0, len(text)],
                            "citations": row.get("citations", []),
                            "source_field": name,
                            "verified": False,
                        }
                    ]
                pool.append((text, origin, name))
    attrs = []
    for text, row, name in pool:
        for prop in properties(text):
            if claims.key(prop) not in {claims.key(p[0]) for p in attrs}:
                derived = deepcopy(row)
                derived["fragments"] = [
                    {
                        "text": prop,
                        "citations": row.get("citations", []),
                        "original_text": text,
                        "span": [text.index(prop), text.index(prop) + len(prop)],
                        "verified": False,
                    }
                ]
                attrs.append((prop, derived, name))

    def set_field(name, parts, delimiter=" "):
        value = delimiter.join(p[0][:1].upper() + p[0][1:].rstrip(". ") + "." for p in parts)
        from app.services.ecomm_api_product_workspace_service import TEXT_LIMITS

        if value and len(value) <= min(
            TEXT_LIMITS[name], 160 if name == "seo_description" else TEXT_LIMITS[name]
        ):
            fields[name] = derive_field(
                [(p[0], p[1]) for p in parts], list(dict.fromkeys(p[2] for p in parts))
            )
            fields[name]["value"] = value

    if (
        attrs
        and fields.get("details")
        and (
            weak(fields["details"]["value"])
            or fields.get("description")
            and redundant(fields["details"]["value"], fields["description"]["value"])
        )
    ):
        set_field("details", attrs, "\n")
    if pool and fields.get("description") and weak(fields["description"]["value"]):
        set_field("description", pool, "\n\n")
    if (
        pool
        and fields.get("short_description")
        and (
            weak(fields["short_description"]["value"])
            or any(
                signature(fields["short_description"]["value"])
                <= signature(fields[k]["value"])
                for k in ("title", "short_title")
                if k in fields
            )
        )
    ):
        # Prefer a specific type/attribute claim over a size/gifting template.
        specific = next((p for p in pool if properties(p[0])), None)
        if specific:
            set_field("short_description", [specific])
    seo = fields.get("seo_description")
    if seo and (
        weak(seo["value"])
        or any(
            redundant(seo["value"], fields[k]["value"])
            for k in ("description", "short_description")
            if k in fields
        )
    ):
        old = fields.pop("seo_description")
        warnings.append(
            {
                "field": "seo_description",
                "code": "EDITORIAL_REVIEW",
                "text": old["value"],
                "reason": "SEO genérico o redundante; se reconstruye sólo con afirmaciones independientes disponibles",
            }
        )
    if not fields.get("seo_description") and attrs:
        # Format/nature plus a concrete attribute, not storage/gifting filler.
        specific = next(
            (
                p
                for p in pool
                if not properties(p[0])
                and not re.search(r"conservar|almacenar|mantener", p[0], re.I)
            ),
            None,
        )
        if specific:
            proposed = [specific, attrs[0]]
            value = " ".join(p[0].rstrip(". ") + "." for p in proposed)
            if not any(
                redundant(value, fields[k]["value"])
                for k in ("description", "short_description")
                if k in fields
            ):
                set_field("seo_description", proposed)
    return warnings


def assess(fields, held=(), warnings=()):
    """Orthogonal field coverage and evidence review, never an approval."""
    from app.services.ecomm_api_product_workspace_service import TEXT_LIMITS

    def canonical(name):
        return "details" if name == "characteristics" else name

    partial = {
        canonical(r.get("field"))
        for r in [*held, *warnings]
        if not claims.no_applicable(r.get("text", ""))
    }
    states = {}
    for name in dict.fromkeys(
        [*TEXT_LIMITS, *[canonical(r.get("field")) for r in held if r.get("field")]]
    ):
        value = (fields.get(name) or {}).get("value")
        reasons = []
        if (
            value
            and weak(value)
            and name
            in {"short_description", "description", "details", "seo_description"}
        ):
            reasons.append(
                "Contenido genérico: falta información específica para la función del campo"
            )
        if value and name in {
            "description",
            "details",
            "seo_description",
            "short_description",
        }:
            for other in ("description", "short_description", "details"):
                if (
                    other != name
                    and other in fields
                    and redundant(value, fields[other]["value"])
                ):
                    reasons.append("Información equivalente a " + other)
        applicable = [r for r in held if canonical(r.get("field")) == name]
        status = (
            "PARTIAL"
            if value and (name in partial or reasons)
            else "CANDIDATE"
            if value
            else "NOT_APPLICABLE_UNVERIFIED"
            if applicable
            and all(claims.no_applicable(r.get("text", "")) for r in applicable)
            else "HELD"
            if applicable
            else "PENDING"
        )
        states[name] = {
            "status": status,
            "has_candidate": bool(value),
            "reasons": list(dict.fromkeys(reasons)),
            "requires_human_review": True,
        }
    return {
        "state": "PARTIAL"
        if any(
            states[k]["status"] != "CANDIDATE"
            for k in (
                "description",
                "short_description",
                "details",
                "brand",
                "manufacturer",
                "seo_description",
            )
        )
        else "REVIEW_REQUIRED",
        "fields": states,
        "counts": {
            s: sum(v["status"] == s for v in states.values())
            for s in (
                "CANDIDATE",
                "PARTIAL",
                "HELD",
                "PENDING",
                "NOT_APPLICABLE_UNVERIFIED",
            )
        },
        "automatically_approved": False,
    }
