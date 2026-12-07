"""Bounded structural normalization only; never creates facts or references."""
from urllib.parse import urlsplit

POLICY = "commercial-response-normalization-v1"
ALIASES = {"long_description": "description", "description_long": "description",
           "description_short": "short_description", "tags": "seo_keywords"}
# Explicit excluded retailers. Unknown domains remain unverified, not official.
SUPERMARKETS = frozenset({"carrefour.com", "carrefour.com.ar", "carrefour.es", "coto.com.ar",
    "cotodigital.com.ar", "jumbo.com.ar", "disco.com.ar", "vea.com.ar", "diaonline.supermercadosdia.com.ar",
    "supermercadosdia.com.ar", "walmart.com", "walmart.com.ar", "masionline.com.ar",
    "laanonima.com.ar", "mercadona.es", "alcampo.es", "eroski.es", "lider.cl"})


def excluded_source(url):
    host = (urlsplit(url).hostname or "").lower()
    return any(word in host for word in ("supermercado", "supermarket")) or any(host == domain or host.endswith("." + domain) for domain in SUPERMARKETS)


def missing(value):
    """A model's missing-field hints are diagnostics, never evidence."""
    if value is None:
        return [], []
    warning = [] if isinstance(value, list) else ["missing: formato alternativo normalizado; no constituye evidencia"]
    if isinstance(value, dict):
        rows = [f"{key}: {reason}" if isinstance(reason, str) else str(key) for key, reason in list(value.items())[:30]]
    elif isinstance(value, list):
        rows = value[:30]
    elif isinstance(value, str):
        rows = [value]
    else:
        rows = []
    return [row[:300] for row in rows if isinstance(row, str) and row.strip()], warning


def contradictions(value):
    if value is None:
        return []
    if isinstance(value, dict):
        value = [{"field": key, "reason": reason} for key, reason in value.items()]
    if not isinstance(value, list) or len(value) > 20 or any(
        not isinstance(c, dict) or not isinstance(c.get("field"), str) or not c["field"].strip()
        or not isinstance(c.get("reason"), str) or not c["reason"].strip() or len(c["reason"]) > 1000 for c in value
    ):
        raise ValueError("Contradicciones sin estructura verificable")
    return value


def field(key, value):
    """Only explicit aliases and cited values; caller validates original spans."""
    canonical = ALIASES.get(key, key)
    if isinstance(value, dict):
        value = dict(value)
        if canonical == "seo_keywords" and isinstance(value.get("text"), list):
            tags = value["text"]
            if len(tags) <= 30 and all(isinstance(t, str) and t.strip() and len(t) <= 60 and "," not in t for t in tags):
                value["text"] = ", ".join(dict.fromkeys(t.strip() for t in tags))
    return canonical, value
