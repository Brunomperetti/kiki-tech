"""Explainable candidate comparison; similarity never authorizes association.

Only primary product fields may establish or contradict an identity. Search
snippets with undelimited extra codes remain uncertain, not documentary facts.
"""
import re
from .product_measures import words, relation, sale_quantities


def tokens(value):
    return set(re.findall(r"[a-z0-9]+", words(value))) - {
        "de", "del", "la", "el", "los", "las", "con", "por", "para", "x", "en",
        "producto", "productos", "y", "gr", "grs", "gramos", "g", "ml", "litro", "litros",
    }


def codes(value):
    def valid(c):
        return len(c) in {8, 12, 13, 14} and (10 - sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(c[:-1]))) % 10) % 10 == int(c[-1])
    return {c.zfill(14) for c in re.findall(r"(?<!\d)\d{8,14}(?!\d)", str(value or "")) if valid(c)}


def compare(identity, candidate):
    name = identity.get("name") or identity.get("product_name") or ""
    presentation = identity.get("presentation") or identity.get("variant_description") or ""
    title = str(candidate.get("title") or candidate.get("name") or "")
    expected = codes(" ".join(str(identity.get(k) or "") for k in ("barcode", "gtin")))
    primary = codes(title + " " + str(candidate.get("url") or ""))
    primary |= codes(candidate.get("primary_gtin") or "")
    snippet = str(candidate.get("snippet") or "")
    # Explicit related-product boundaries are excluded. Without a boundary,
    # extra snippet codes are a review warning, never a confident identity.
    scoped = re.split(r"\b(?:productos? relacionados?|otros productos|related products|recomendados)\b", snippet, flags=re.I)[0]
    extra = codes(scoped) - expected
    reasons, blockers, warnings = [], [], []
    safety_notice = bool(re.search(r"alerta (?:alimentaria|sanitaria)|retiro del mercado|prohibici[oó]n|producto prohibido", title + " " + scoped, re.I))
    if safety_notice:
        warnings.append("Referencia de alerta pendiente de contraste oficial; no acredita ni invalida por sí sola una certificación")
    if expected and primary and primary - expected:
        blockers.append("GTIN contradictorio del producto principal")
    if expected and extra:
        if not primary & expected:
            blockers.append("GTIN distinto o contexto de códigos insuficiente")
        else:
            warnings.append("Otros códigos sin contexto suficiente en el fragmento; revisar el original")
    from urllib.parse import urlsplit, unquote
    try:
        path = unquote(urlsplit(str(candidate.get("url") or "")).path).replace("-", " ")
    except ValueError:
        path = ""
        blockers.append("URL candidata inválida")
    measure = relation(str(name) + " " + str(presentation), title)
    url_measure = relation(str(name) + " " + str(presentation), path)
    if candidate.get("url") and url_measure == "CONFLICT":
        blockers.append("Contenido o cantidad incompatible en la URL candidata")
    if measure == "CONFLICT":
        blockers.append("Presentación o cantidad comercial incompatible")
    elif measure == "EQUIVALENT":
        reasons.append("Contenido y unidades equivalentes")
    left, right = words(name), words(title)
    for a, b in ((r"sin azucar(?: agregada)?", r"con azucar"), (r"vainilla", r"chocolate"), (r"sin sabor", r"sabor (?:vainilla|chocolate|frutilla)")):
        if (re.search(a, left) and re.search(b, right) and not re.search(a, right)) or (re.search(b, left) and re.search(a, right) and not re.search(b, right)):
            blockers.append("Sabor o formulación diferente")
    hints = identity.get("research_context", {}).get("hints", {})
    brand = identity.get("brand") or next((h["value"] for h in hints.get("brand", []) if h.get("value")), "")
    aliases = [brand, *identity.get("research_context", {}).get("brand_aliases", [])]
    if brand and candidate.get("brand") and not any(tokens(alias) == tokens(candidate["brand"]) for alias in aliases):
        blockers.append("Marca declarada diferente")
    overlap = tokens(name) & tokens(title)
    exact_code = bool(expected & (primary | codes(scoped)))
    if exact_code:
        reasons.append("EAN exacto presente en la referencia")
    if overlap:
        reasons.append("Términos coincidentes: " + ", ".join(sorted(overlap)))
    score = min(100, (60 if exact_code else 0) + min(25, len(overlap) * 5) + (10 if measure == "EQUIVALENT" else 0))
    state = "CONTRADICTION" if blockers else "INCOMPLETE" if warnings else "EXACT_CANDIDATE" if exact_code and overlap and measure == "EQUIVALENT" else "STRONG_CANDIDATE" if len(overlap) >= 2 and measure == "EQUIVALENT" else "PROBABLE_CANDIDATE" if overlap else "DIFFERENT_PRODUCT"
    if not overlap and not exact_code:
        blockers.append("Sin términos ni código del producto buscado")
    if identity.get("is_combo") is True or identity.get("parent_is_combo") is True:
        warnings.append("Combo investigable; asociación, aprobación y envío requieren revisión de identidad")
    return {"score": score, "identity_state": state, "identity_signals": reasons,
            "identity_blockers": list(dict.fromkeys(blockers)), "identity_warnings": warnings,
            "measure_relation": measure, "sale_quantities": sorted(sale_quantities(title)),
            "score_is_identity_proof": False, "automatic_identity_assignment": False, "safety_review_required": safety_notice}
