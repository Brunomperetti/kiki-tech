"""Conservative, deterministic claim separation; never rewrite unsupported facts.

Boundaries are complete sentences/list items, never individual trigger words.
Mixed sentences remain held: removing a qualifier or negation could change truth.
This classifies risk, not factual correctness or manufacturer/rights status.
"""
import re
import unicodedata

POLICY = "commercial-claims-v4"
RULES = (
    ("UNCERTAIN", r"no hay evidencia|no (?:fue|est[aá]) verificad|sin respaldo|sin declarar|datos pendientes"),
    ("COMPOSITION", r"(?:\d+(?:[.,]\d+)?\s*%|\b\w+(?:\s+y\s+\w+)?\s+por ciento\b)|\b(?:ingredientes?|composici[oó]n|f[oó]rmula)\b|\b(?:elaborad[oa]|formulad[oa])\s+con\b|\ba base de\b|\bcontiene\s+(?!\d+(?:[.,]\d+)?\s*(?:unidades?|envases?|sobres?|c[aá]psulas?|comprimidos?|g|kg|ml|litros?)\s*[.!?]?\s*$)"),
    ("ALLERGENS", r"al[eé]rgen|\btrazas de\b|\bpuede contener\b|sin\s+(?:gluten|tacc|lactosa|soja|soya|man[ií]|huevo|leche|trigo|frutos secos)|libre de\s+(?:gluten|tacc|lactosa|soja|soya|man[ií]|huevo|leche|trigo|frutos secos)|gluten.?free|cel[ií]ac"),
    ("NUTRITION", r"\b(?:kcal|calor[ií]as|prote[ií]nas?|carbohidratos?|sodio|grasas|fibra|vitaminas?|minerales?)\b|\b(?:sin|bajo en|fuente de|rico en)\s+az[uú]car|\b(?:valor|informaci[oó]n|tabla|aporte)\s+nutricional"),
    ("CERTIFICATION", r"\b(?:hipoalerg[eé]nic[oa]|dermatol[oó]gicamente (?:testad[oa]|probad[oa])|cl[ií]nicamente probad[oa]|SPF|FPS)\b|certifica|\b(?:org[aá]nic[oa]s?|vegan[oa]s?|kosher|halal)\b"),
    ("DOSAGE", r"\b(?:dosis|posolog[ií]a|contraindicaciones?)\b|\b(?:tomar|consumir|ingerir)\s+\d|\b\d+\s*(?:veces|c[aá]psulas?|cucharadas?|gotas|comprimidos?)\s+(?:al|por|cada)\b"),
    ("HEALTH_PURPOSE", r"(?:para\s+(?:la\s+)?salud\b)|(?:nutr(?:ir|e|ici[oó]n)|diseñad[oa]\s+para|destinad[oa]\s+a|orientad[oa]\s+a).{0,100}\b(?:articulaciones|huesos|organismo|salud|musculos|m[uú]sculos|inmunidad|defensas)\b"),
    ("HEALTH", r"\b(?:cura|curar|previene|prevenir|trata|tratamiento|medicinal|antiinflamatori[oa]s?|antioxidantes?|analg[eé]sic[oa]s?|terap[eé]utic[oa]s?|diab[eé]tic[oa]s?)\b|beneficio\s+(?:sanitario|para la salud)|\b(?:reduce|disminuye|mejora|fortalece|alivia|contribuye|ayuda|protege|favorece|promueve|regula|estimula|refuerza|apoya|mantiene)\b.{0,90}\b(?:salud|dolor|articulacion|articulaciones|colesterol|inmun|digesti[oó]n|muscular|m[uú]sculos|huesos|defensas|organismo|glucosa|presi[oó]n|coraz[oó]n|bienestar|absorci[oó]n|circulaci[oó]n)\w*"),
)
COMPILED = [(code, re.compile(pattern, re.I)) for code, pattern in RULES]
REQUIRED = {
    "UNCERTAIN": "Información comprobable específica; no usar la incertidumbre como descripción comercial",
    "COMPOSITION": "Composición específica del fabricante para esta variante",
    "ALLERGENS": "Declaración vigente de alérgenos para esta variante",
    "NUTRITION": "Tabla o información nutricional específica y vigente",
    "CERTIFICATION": "Certificado vigente y alcance del producto",
    "DOSAGE": "Instrucciones de uso y dosis oficiales para esta presentación",
    "HEALTH_PURPOSE": "Respaldo específico de finalidad sanitaria y revisión humana",
    "HEALTH": "Respaldo específico de la afirmación sanitaria y revisión humana",
}


def key(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKD", text.casefold()).encode("ascii", "ignore").decode()))


def split(text, field):
    text = re.sub(r"cite.*?", "", text).strip()
    # Decimal numbers are not sentence boundaries. Commas and conjunctions
    # stay intact to preserve scope/negation/dependencies.
    boundary = r"(?:\r?\n)+|\s*;\s*|(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÑ¿¡])"
    if field == "seo_keywords":
        boundary += r"|,\s*(?!\d)|(?<!\d),\s*"
    if field in {"title", "short_title", "seo_title", "seo_keywords"}:
        boundary += r"|\s+[·|]\s+"
    return [p.strip() for p in re.split(boundary, text) if p.strip()]


def separate(text, field, citations):
    safe, held = [], []
    for part in split(text, field):
        risk = next((code for code, rule in COMPILED if rule.search(part)), None)
        if not risk and held and re.match(r"(?:por eso|por ello|por lo tanto|gracias a (?:eso|ello)|estos beneficios|este efecto|esta propiedad|esto permite)\b", part, re.I):
            risk = "UNCERTAIN"
        if risk:
            held.append({"field": field, "text": part, "code": risk,
                         "reason": "Afirmación candidata que requiere evidencia reforzada",
                         "required_evidence": REQUIRED[risk], "citations": list(citations),
                         "verified": False, "approvable_as_web_content": False})
        else:
            safe.append({"text": part, "citations": list(citations), "verified": False})
    delimiter = ", " if field == "seo_keywords" else " · " if field in {"title", "short_title", "seo_title", "seo_keywords"} else "\n"
    if not held and field != "seo_keywords":
        return re.sub(r"cite.*?", "", text).strip(), safe, held
    if field in {"description", "short_description", "seo_description"}:
        delimiter = " "
    return delimiter.join(p["text"] for p in safe), safe, held


def avoid_repetition(fields):
    """Never fill missing copy with templates or a repeated title."""
    held = []
    seen = {key(fields[k]["value"]) for k in ("title", "short_title") if k in fields}
    for field in ("description", "short_description", "seo_description"):
        if field not in fields:
            continue
        text = key(fields[field]["value"])
        if text in seen:
            value = fields.pop(field)
            held.append({"field": field, "text": value["value"], "code": "REPEATED_COPY",
                         "reason": "Repite otro campo; falta contenido específico para esta función comercial",
                         "citations": value.get("citations", [])})
        else:
            seen.add(text)
    return held


def taxonomy_candidates(fields, info, options):
    """Only exact unique names in an existing current TN capture, no writes.

    Matching a taxonomy label proposes classification, never approves identity
    or assigns remote category IDs. The existing human selector stays in charge.
    """
    categories = options.get("categories", [])
    selected = None
    for field, is_child in (("category", False), ("subcategory", True)):
        candidate = fields.get(field)
        if not candidate:
            continue
        matches = [c for c in categories if bool(c.get("parent")) == is_child
                   and key(c["name"]) == key(candidate["value"])
                   and (not is_child or selected and c.get("parent") == selected["id"])]
        if len(matches) == 1:
            if not is_child:
                selected = matches[0]
            candidate["taxonomy_validation"] = {"state": "CANDIDATE_IN_CAPTURE", "id": matches[0]["id"], "captured_at": options.get("captured_at"), "approved": False}
        else:
            fields.pop(field)
            info["field_references"].pop(field, None)
            info["held_fields"].append({"field": field, "text": candidate["value"], "code": "TAXONOMY_REVIEW", "reason": "Sin coincidencia única de categoría y jerarquía en una captura vigente de Tiendanube; elegir clasificación real"})



def filter_candidates(fields, held_claims):
    """Final projection for every web proposal/fallback; immutable saved fiche."""
    for field in list(fields):
        candidate = fields[field]
        if not isinstance(candidate.get("value"), str):
            continue
        value, fragments, held = separate(candidate["value"], field, candidate.get("citations", []))
        # A retained technical ingredient cannot migrate into ordinary copy by
        # removing its heading or rearranging its descriptive content words.
        anchors = []
        stop = {"de", "del", "la", "el", "y", "con", "sin", "contiene", "puede"}
        for claim in held_claims:
            if claim.get("field") != "ingredients" or claim.get("code") != "COMPOSITION":
                continue
            for item in re.split(r"[,;.]", claim.get("text", "")):
                words = set(key(item).split()) - stop
                if len(words) >= 3:
                    anchors.append(words)
        kept = []
        anchor_blocked = False
        for fragment in fragments:
            words = set(key(fragment["text"]).split())
            if any(anchor <= words for anchor in anchors):
                anchor_blocked = True
                held.append({"field": field, "text": fragment["text"], "code": "COMPOSITION", "reason": "Reutiliza composición técnica retenida en otro campo", "required_evidence": REQUIRED["COMPOSITION"], "citations": fragment["citations"], "verified": False, "approvable_as_web_content": False})
            elif anchor_blocked and re.match(r"(?:por eso|por ello|por lo tanto|gracias a (?:eso|ello)|estos beneficios|este efecto|esta propiedad|esto permite)\b", fragment["text"], re.I):
                held.append({"field": field, "text": fragment["text"], "code": "UNCERTAIN", "reason": "Depende de una afirmación técnica retenida", "required_evidence": REQUIRED["UNCERTAIN"], "citations": fragment["citations"], "verified": False, "approvable_as_web_content": False})
            else:
                kept.append(fragment)
        held_claims.extend(held)
        if not kept:
            fields.pop(field)
        elif held:
            value = (", " if field == "seo_keywords" else "\n").join(f["text"] for f in kept)
            candidate.update(value=value, clauses=[f["text"] for f in kept], fragments=kept)



def no_applicable(text):
    return key(text).strip() in {"no aplica", "no aplicable", "not applicable", "n a"}
