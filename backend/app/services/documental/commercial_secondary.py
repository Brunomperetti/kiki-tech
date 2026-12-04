"""Conservative secondary product hints from already retrieved search references.

These are not archived originals, certified facts, or permission to copy media.
Only corroborated brand labels are proposed for a human commercial decision.
"""
from datetime import datetime, timedelta, timezone
import ipaddress
import re
import unicodedata
from urllib.parse import urlsplit

from .research_strategy import score
from .storage import digest

STOP = {"de", "del", "la", "el", "los", "las", "y", "con", "sin", "barra",
        "tableta", "producto", "productos", "chocolate", "chocolates", "marca",
        "brand", "apto", "apta", "vegano", "veganos", "azucar", "keto", "gramos"}


def tokens(value):
    plain = unicodedata.normalize("NFKD", str(value or "").casefold())
    return re.findall(r"[a-z0-9]+", "".join(c for c in plain if not unicodedata.combining(c)))


def host_of(url):
    try:
        p = urlsplit(url)
        h = (p.hostname or "").lower().removeprefix("www.")
        if (p.scheme != "https" or not h or p.username or p.password
                or p.port not in (None, 443) or p.fragment or "." not in h
                or h.endswith((".local", ".internal", ".localhost", ".invalid"))):
            return ""
        try:
            ipaddress.ip_address(h)
            return ""
        except ValueError:
            # Treat subdomains as one source. Common country-code commercial
            # suffixes need three labels; a shared parent never counts twice.
            parts = h.rstrip(".").split(".")
            depth = 3 if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in {"com", "net", "org", "co", "gob", "gov", "edu"} else 2
            return ".".join(parts[-depth:])
    except (TypeError, ValueError):
        return ""


def matching_references(source, results):
    identity = {
        **source,
        "name": source.get("product_name") or source.get("name"),
        "presentation": source.get("variant_description") or source.get("presentation"),
    }
    if not (identity.get("gtin") or identity.get("barcode")):
        return []
    name = identity["name"] or ""
    core = {w for w in tokens(name) if len(w) >= 4 and w not in STOP}
    if not core:
        core = {w for w in tokens(name) if len(w) >= 4}
    percentages = set(re.findall(r"(\d+)\s*%", name))
    output = []
    for candidate in results[:10]:
        if not isinstance(candidate, dict) or candidate.get("identity_blockers"):
            continue
        from .openai_response_contract import excluded_source
        if excluded_source(candidate.get("url", "")):
            continue
        host = host_of(candidate.get("url", ""))
        title = re.split(r"\s[-–—|]\s", candidate.get("title") or "", maxsplit=1)[0]
        words = tokens(title)
        signals = score(identity, candidate)
        if (not host or signals["identity_blockers"]
                or "EAN exacto presente en la referencia" not in signals["identity_signals"]
                or not core.intersection(words)
                or (percentages and percentages != set(re.findall(r"(\d+)\s*%", title)))):
            continue
        output.append((host, words, candidate))
    return output


def secondary_brand(source, results):
    """Require a labelled brand plus corroboration in independent product titles."""
    matches = matching_references(source, results)
    if len({h for h, _, _ in matches}) < 2:
        return None
    name_words = set(tokens(source.get("product_name") or source.get("name")))
    choices = {}
    labels = []
    for _, _, candidate in matches:
        snippet = " ".join(tokens(candidate.get("snippet")))
        label = re.search(r"\b(?:marca|brand)\s+(.{1,100})", snippet)
        if not label:
            continue
        parts = label.group(1).split()[:4]
        if not parts:
            continue
        labels.append(parts[0])
        for size in range(1, len(parts) + 1):
            words = parts[:size]
            if (any(w.isdigit() or w in STOP for w in words)
                    or not any(len(w) >= 4 and w not in name_words for w in words)):
                continue
            phrase = " ".join(words)
            supporting = [
                c for _, title, c in matches
                if (" " + phrase + " ") in (" " + " ".join(title) + " ")
            ]
            if len({host_of(c["url"]) for c in supporting}) >= 2:
                choices[phrase] = supporting
    if not choices or len(set(labels)) != 1:
        return None
    longest = max(choices, key=lambda x: (len(x.split()), len(x)))
    if any(not longest.startswith(k) for k in choices):
        return None
    refs = [
        {"url": c["url"], "title": c["title"], "snippet": c.get("snippet", "")}
        for c in choices[longest]
    ][:5]
    return {
        "id": "secondary:" + digest({"identity": source.get("ecomm_id"), "refs": refs, "brand": longest}),
        "field": "brand",
        "value": longest.title(),
        "unit": None,
        "references": refs,
        "origin": "SECONDARY_EAN_CANDIDATE",
    }


def search_references(row):
    """Reuse the actual recorded result, never perform another provider request."""
    meta = row.get("automation", {})
    all_refs = {}
    current_internal = {
        r.get("url") for r in (meta.get("internal_context") or {}).get("references", [])
        if isinstance(r, dict) and host_of(r.get("url"))
    }
    for result in [meta.get("search"), *reversed(meta.get("search_history") or [])]:
        if not isinstance(result, dict):
            continue
        internal = result.get("provider") == "INTERNAL_REFERENCES"
        # Internal references, including historical entries, must still belong
        # to the current context. Only the current internal search is exempt
        # from the timestamp requirement for compatibility with older jobs.
        if not (internal and result is meta.get("search")):
            try:
                observed = datetime.fromisoformat(result.get("queried_at", ""))
                if observed.tzinfo is None or not timedelta(0) <= datetime.now(timezone.utc) - observed <= timedelta(days=30):
                    continue
            except (TypeError, ValueError):
                continue
        for ref in result.get("results") or []:
            if isinstance(ref, dict) and ref.get("url"):
                if internal:
                    if ref["url"] not in current_internal:
                        continue
                    ref = {**ref, "access_review_required": ref.get("domain_authorized") is not True}
                previous = all_refs.get(ref["url"])
                # A later manufacturer query may return the same page without
                # the EAN in its snippet. Keep the stronger exact-code lead.
                if previous is None or (
                    "EAN exacto presente en la referencia" in (ref.get("identity_signals") or [])
                    and "EAN exacto presente en la referencia" not in (previous.get("identity_signals") or [])
                ):
                    # Preserve access-review metadata when replacing a weaker
                    # saved lead with a stronger search result for the same URL.
                    all_refs[ref["url"]] = {**ref, **({"access_review_required": True} if previous and previous.get("access_review_required") else {})}
    return list(all_refs.values())[:10]
