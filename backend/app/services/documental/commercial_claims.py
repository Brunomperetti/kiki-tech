"""Conservative claim separation with traceable, independent commercial spans."""
import re
import unicodedata

POLICY = "commercial-claims-v8"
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
PRESENTATION_PREFIX = re.compile(
    r"\b(?:presentaci[oó]n|presentad[oa]s?\s+en|se\s+presenta\s+en|formato|envase|"
    r"contenido(?:\s+neto)?|peso\s+neto)\b.{0,60}\b\d+(?:[.,]\d+)?\s*"
    r"(?:kg|mg|g|grs?|gramos?|ml|l|litros?|mililitros?)\b\.?$",
    re.I,
)
ALLERGEN_BOUNDARY = re.compile(
    r",\s*(?=(?:(?:y|es)\s+)?(?:sin\s+gluten|libre\s+de\s+gluten|(?:no\s+)?"
    r"(?:contiene|apto\s+para)\s+(?:gluten|cel[ií]ac[oa]s?))\b)"
    r"|\s+y\s+(?=(?:es\s+)?(?:apto\s+para\s+cel[ií]ac[oa]s?|libre\s+de\s+gluten)\b)",
    re.I,
)
AFTER_GLUTEN = re.compile(
    r"\b(?:libre\s+de|sin)\s+gluten,\s*(?=presentad[oa]s?\s+en\b)", re.I
)
NEGATION = re.compile(
    r"\b(?:no|sin|excepto|ni|nunca|tampoco|salvo|excluye|excluidos?|excluidas?)\b", re.I
)
CONDITION = re.compile(
    r"\b(?:si|cuando|mientras|salvo|excepto|seg[uú]n|depende|durante|bajo|solamente|s[oó]lo)\b"
    r"|\bal\s+\w+(?:ar|er|ir)(?:se)?\b|\b(?:antes|despu[eé]s)\s+de\b",
    re.I,
)
DEPENDENCY = re.compile(
    r"\b(?:si|aunque|salvo|excepto|solo|s[oó]lo|siempre|nunca|puede|podr[ií]a|"
    r"seg[uú]n|gracias|debido|porque|pero|ni|cuando|mientras|hasta|depende|[uú]nicamente|exclusivamente)\b"
    r"|\ba\s+condici[oó]n\b|\b(?:en\s+caso\s+de|\ba\s+menos\s+que)\b",
    re.I,
)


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


def independent_parts(part):
    """Recover unconditional commercial spans at explicit technical boundaries.

    Keep the complete technical tail (including its qualifiers) for review.
    Never split a denial, condition, causal claim, allergen list or dosage.
    Offsets/parent text make each extraction auditable; this is not verification.
    """
    if DEPENDENCY.search(part):
        return [(part, 0, len(part))]
    boundary = ALLERGEN_BOUNDARY.search(part)
    if boundary:
        prefix = part[:boundary.start()].strip()
        tail_start = boundary.end()
        if (
            PRESENTATION_PREFIX.search(prefix)
            and not re.search(r"\b(?:no|sin)\b", prefix, re.I)
            and not any(rule.search(prefix) for _, rule in COMPILED)
        ):
            return [(prefix, 0, len(prefix)), (part[tail_start:], tail_start, len(part))]
    boundary = AFTER_GLUTEN.search(part)
    if boundary and not re.search(r"\bno\b", part, re.I):
        tail = part[boundary.end():]
        if PRESENTATION_PREFIX.fullmatch(tail) and not any(rule.search(tail) for _, rule in COMPILED):
            end = part.index(",", boundary.start(), boundary.end())
            return [(part[:end], 0, end), (tail, boundary.end(), len(part))]
    boundary = re.search(r"(?<!\d),\s*(?=(?:elaborad[oa]|formulad[oa])\s+con\b|(?:que\s+)?contiene\b|(?:con\s+)?(?:un\s+)?\d+(?:[.,]\d+)?\s*%)", part, re.I)
    if not boundary or re.search(r"\b(?:no|sin)\b", part, re.I):
        return [(part, 0, len(part))]
    prefix = part[:boundary.start()].strip()
    if any(rule.search(prefix) for _, rule in COMPILED) or not re.search(r"[a-záéíóúñ]{3}", prefix, re.I):
        return [(part, 0, len(part))]
    tail_start = boundary.end()
    return [(prefix, 0, len(prefix)), (part[tail_start:], tail_start, len(part))]


def separate(text, field, citations):
    safe, held = [], []
    for sentence in split(text, field):
        for part, start, end in independent_parts(sentence):
            risk = next((code for code, rule in COMPILED if rule.search(part)), None)
            if not risk and held and re.match(r"(?:por eso|por ello|por lo tanto|gracias a (?:eso|ello)|estos beneficios|este efecto|esta propiedad|esto permite)\b", part, re.I):
                risk = "UNCERTAIN"
            trace = {"original_text": sentence, "span": [start, end]} if part != sentence else {}
            if risk:
                held.append({"field": field, "text": part, "code": risk,
                             "reason": "Afirmación candidata que requiere evidencia reforzada",
                             "required_evidence": REQUIRED[risk], "citations": list(citations),
                             "verified": False, "approvable_as_web_content": False, **trace})
            else:
                safe.append({"text": part, "citations": list(citations), "verified": False, **trace})
    delimiter = ", " if field == "seo_keywords" else " · " if field in {"title", "short_title", "seo_title"} else "\n"
    if not held and field != "seo_keywords":
        return re.sub(r"cite.*?", "", text).strip(), safe, held
    if field in {"description", "short_description", "seo_description"}:
        delimiter = " "
    # A recovered prefix ended at a comma before a held technical tail.
    # End its independent assertion explicitly instead of gluing it to the
    # following sentence. Original quoted text and offsets remain unchanged.
    def rendered(p):
        value = p["text"]
        if p.get("original_text") and field in {"description", "short_description", "seo_description", "details", "characteristics"}:
            value = value[:1].upper() + value[1:]
            if not value.endswith((".", "!", "?")):
                value += "."
        return value
    return delimiter.join(rendered(p) for p in safe), safe, held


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



def stem(word):
    return word[:-2] if word.endswith("es") and len(word) > 5 else word[:-1] if word.endswith("s") and len(word) > 4 else word


def restricted_terms(claims):
    """Ingredient/allergen terms are restricted even as isolated SEO tags.

    Lexical anchors come from this variant's retained data, never a global food
    blacklist. Preserve multiword ingredients; single listed ingredients and
    explicit percentage ingredients cannot evade controls through pluralisation.
    """
    anchors = []
    for claim in claims:
        text = claim.get("text", "")
        if no_applicable(text):
            continue
        values = []
        if claim.get("field") in {"ingredients", "allergens"} and claim.get("code") in {"COMPOSITION", "ALLERGENS"}:
            text = re.sub(r"\b(?:puede contener|contiene|ingredientes?|al[eé]rgenos?)\s*:?", ",", text, flags=re.I)
            values = re.split(r"[,;().]|\s+y\s+", text)
        if claim.get("code") == "COMPOSITION":
            values += re.findall(r"\d+(?:[.,]\d+)?\s*%\s*(?:de\s+)?([a-záéíóúñ]+)", text, re.I)
        for value in values:
            words = {stem(w) for w in key(value).split() if w not in {"de", "del", "la", "el", "y", "con", "sin", "trazas", "puede", "contener"} and not w.isdigit()}
            if words and len(words) <= 8:
                anchors.append(words)
    return anchors


def filter_candidates(fields, held_claims):
    """Final projection for every web proposal/fallback; immutable saved fiche."""
    # Precollect all retained claims: dictionary field order cannot change safety.
    all_held = [*held_claims]
    for name, row in fields.items():
        if isinstance(row.get("value"), str):
            all_held.extend(separate(row["value"], name, row.get("citations", []))[2])
    for field in list(fields):
        candidate = fields[field]
        if not isinstance(candidate.get("value"), str):
            continue
        value, fragments, held = separate(candidate["value"], field, candidate.get("citations", []))
        preserve_traces(fragments, candidate.get("fragments", []))
        preserve_traces(held, candidate.get("fragments", []))
        # A retained technical ingredient cannot migrate into ordinary copy by
        # removing its heading or rearranging its descriptive content words.
        anchors = restricted_terms(all_held)
        kept = []
        anchor_blocked = False
        for fragment in fragments:
            words = {stem(w) for w in key(fragment["text"]).split()}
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
            if anchor_blocked:
                value = (", " if field == "seo_keywords" else "\n").join(f["text"] for f in kept)
            candidate.update(value=value, clauses=[f["text"] for f in kept], fragments=kept)
            candidate["citations"] = list(dict.fromkeys(u for f in kept for u in f["citations"]))
            if "reference_matches" in candidate:
                candidate["reference_matches"] = [r for r in candidate["reference_matches"] if r.get("url") in candidate["citations"]]



def no_applicable(text):
    return key(text).strip() in {"no aplica", "no aplicable", "not applicable", "n a"}


def preserve_traces(fragments, prior):
    for fragment in fragments:
        source=next((p for p in prior if key(p.get('text',''))==key(fragment['text'])),None)
        if source:
            fragment.update({k: source[k] for k in ('original_text', 'span', 'source_quote', 'source_field', 'citations') if k in source})
            if source.get('original_text'):
                fragment.setdefault('source_quote', source['text'])
    return fragments
