"""Commercial wording and category proposals; never create factual evidence."""
import re

from .commercial_secondary import tokens, host_of


def normalized_words(value):
    return {w[:-2] if w.endswith("ones") and len(w) > 5 else w[:-1] if w.endswith("s") and len(w) > 4 else w
            for w in tokens(value) if len(w) >= 4 and w not in {"para", "tipo", "otros", "otras", "producto", "productos", "alimentos", "bebidas"}}


def suggest_categories(name, categories):
    """Use an unambiguous match to an actual leaf and its actual parent."""
    signal = normalized_words(name)
    core = re.split(r"\b(?:para|con|sabor|ideal)\b", str(name or ""), maxsplit=1, flags=re.I)[0]
    direct = normalized_words(core)
    if "turrone" in signal or "turron" in signal:
        signal.update({"turron", "turrone", "dulce", "golosina"})
    if signal.intersection({"fideo", "tallarin", "tallarine", "spaghetti", "fettuccini", "fettuccine", "macarrone"}):
        signal.add("pasta")
    if not signal:
        return []
    by_id = {c["id"]: c for c in categories}
    ranked = []
    generic = {"barra", "barrita", "caja", "tableta", "paquete", "bolsa", "frasco", "botella", "envase", "unidad"}
    # Commercial families are semantic evidence, not manufacturer assertions.
    families = [({"turron", "caramelo", "bombon", "chocolate", "dulce", "golosina"}, ("dulce", "chocolate", "golosina")),
                ({"fideo", "spaghetti", "tallarin", "pasta"}, ("pasta", "fideo")),
                ({"shampoo", "champu", "acondicionador"}, ("capilar", "higiene", "cosmetica")),
                ({"jabon"}, ("higiene",))]
    family_priority = {label: len(labels) - index for types, labels in families if direct & types for index, label in enumerate(labels)}
    if "jabon" in direct and re.search(r"\bjab[oó]n(?:\s+(?:s[oó]lido|l[ií]quido))?\s+(?:capilar|para\s+(?:el\s+)?(?:cabello|pelo))\b", str(name or ""), re.I):
        family_priority.update(capilar=3, higiene=1)
    semantic = set(family_priority)
    if "crema" in direct and direct & {"facial", "corporal", "piel", "mano", "hidratante"}:
        semantic.update({"cosmetica", "higiene"})
        family_priority.update(cosmetica=3, higiene=1)
    for c in categories:
        parent = by_id.get(c.get("parent"))
        if not parent or parent.get("parent") or normalized_words(parent["name"]) & {"marca", "brand", "fabricante"}:
            continue
        words = normalized_words(c["name"])
        matching = signal & words
        family = semantic & words
        primary = len((direct & words) - generic)
        if not primary and not family:
            continue
        # Shared terms in unrelated families must not win merely because
        # their label contains a secondary ingredient, format or use.
        family_score = 0 if primary else sum(family_priority.get(w, 1) for w in family)
        specificity = sum(1 if word in generic else 6 if word in direct else 3 for word in matching)
        ranked.append(((bool(primary), family_score, primary, specificity, len(matching) == len(words)), c, parent))
    if not ranked:
        return []
    best = max(score for score, _, _ in ranked)
    winners = [(c, p) for score, c, p in ranked if score == best]
    if len(winners) != 1:
        return []
    child, parent = winners[0]
    return [parent, child]


def commercial_title(title, brand, *, protected_brand=None):
    """Do not repeat a brand or leave a redundant trailing brand abbreviation."""
    protected = protected_brand or brand
    if protected:
        sections = re.split("(" + re.escape(protected) + ")", title, flags=re.I)
        title = "".join(protected if part.casefold() == protected.casefold() else re.sub(r"\b(?:De|Del|Con|Y|En|Para)\b", lambda m: m.group().lower(), part) for part in sections)
        title = title[:1].upper() + title[1:]
    else:
        title = re.sub(r"\b(?:De|Del|Con|Y|En|Para)\b", lambda m: m.group().lower() if m.start() else m.group(), title)
    if not brand:
        return title
    name_tokens, brand_tokens = tokens(title), tokens(brand)
    if not brand_tokens:
        return title
    if " ".join(brand_tokens) in " ".join(name_tokens):
        return title
    if len(brand_tokens) > 1 and name_tokens and name_tokens[-1] == brand_tokens[0] and len(name_tokens[-1]) <= 3:
        title = title.rsplit(maxsplit=1)[0]
    return title + " · " + brand


def usage_clause(name):
    words = normalized_words(name)
    if "chocolate" in words and words.intersection({"barra", "tableta"}):
        return "Disfrutalo en porciones o incorporalo a tus recetas y postres."
    if words.intersection({"fideo", "spaghetti", "fettuccini", "fettuccine", "tallarin", "tallarine"}):
        return "Prepará tus platos de pasta y combinalos con tus salsas favoritas."
    return ""


def reference_links(source, results, brand=None):
    """Additional research links only, not facts or automatically fetched URLs."""
    name = normalized_words(source.get("product_name"))
    brand_words = set(tokens(brand))
    rows = []
    for r in results:
        if not host_of(r.get("url")) or r.get("identity_blockers"):
            continue
        title = set(tokens(r.get("title")))
        if not name.intersection(normalized_words(r.get("title"))):
            continue
        if not (r.get("score", 0) >= 60 or (brand_words and brand_words.issubset(title))):
            continue
        rows.append({"url": r["url"], "title": str(r.get("title", ""))[:300],
                     "kind": "Referencia por EAN" if r.get("score", 0) >= 60 else "Posible fuente de marca; identidad pendiente"})
    return rows[:6]


def explicit_presentation(name):
    """A declared net size in the catalogue name, not an inferred shipping weight."""
    text = str(name or "").casefold()
    if re.search(r"\b(?:pack|combo|caja|display|lote|surtido)\b|\b\d+\s*[x×]\s*\d", text):
        return None
    pattern = r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(kilogramos?|kg|gramos?|grs?|g|mililitros?|ml|litros?|lts?|l)\b"
    units = {"kilogramo": "kg", "kilogramos": "kg", "kg": "kg", "gramo": "g", "gramos": "g", "gr": "g", "grs": "g", "g": "g", "mililitro": "ml", "mililitros": "ml", "ml": "ml", "litro": "l", "litros": "l", "lt": "l", "lts": "l", "l": "l"}
    matches = {(number.replace(",", "."), units[unit]) for number, unit in re.findall(pattern, text)}
    if len(matches) != 1:
        return None
    number, unit = next(iter(matches))
    if not 0 < float(number) <= 100000:
        return None
    return number.replace(".", ",") + " " + unit


def suggested_tags(fields):
    """Use only the displayed editorial identity, not unrelated search terms."""
    title = str(fields.get("title") or "").strip()
    brand = str(fields.get("brand") or "").strip()
    if not title:
        return ""
    values = [*title.split(" · "), brand]
    # SEO keywords may be longer than channel limits or include compound
    # punctuation; take only the title components and brand already shown.
    result = []
    seen = set()
    for value in values:
        value = " ".join(value.split()).lower().replace(",", " ")
        value = " ".join(value.split())
        key = tuple(tokens(value))
        # Indexing suggestions stay neutral. Documentary/clinical claims may
        # appear in separately reviewed copy, never as automatic SEO tags.
        regulated = r"\b(?:sin\s+(?:gluten|tacc|az[uú]car)|libre\s+de|org[aá]nic\w*|ecol[oó]gic\w*|certific\w*|salud\w*|cur[ae]\w*|diab[eé]t\w*|hipertens\w*|medicin\w*|adelgaz\w*|alto\s+en|bajo\s+en|fuente\s+de|rico\s+en|vegan\w*)\b"
        if not key or key in seen or len(value) > 100 or re.search(regulated,value):
            continue
        if len(", ".join([*result, value])) > 450:
            break
        seen.add(key)
        result.append(value)
    return ", ".join(result)


def commercial_value(value):
    """Remove non-factual advertising tails; originals/citations are immutable."""
    text = str(value)
    text = re.sub(r"[,;]?\s*[¡!]?y mucho amor[!.¡]*", "", text, flags=re.I)
    return "\n".join(line.rstrip(" .!¡") + "." for line in text.splitlines() if line.strip())


def neutral_title(value, certified=False):
    if certified:
        return value
    # A catalogue name is identity context, not proof of a regulated claim.
    return " ".join(re.sub(r"\bsin\s+(?:gluten|tacc)\b|\b(?:cura|previene)\s+enfermedades\b", "", str(value), flags=re.I).split())


def composition_profile(name):
    text = " ".join(tokens(name))
    if re.search(r"\b(?:suelta|suelto|granel|fraccionad\w*)\b", text):
        return "BULK"
    if re.search(r"\b(?:suplemento|capsulas?|caps|comprimidos?|omega)\b", text):
        return "SUPPLEMENT"
    if re.search(r"\b(?:bebida|jugo|leche|agua|infusion)\b", text):
        return "BEVERAGE"
    return "FOOD"


def commercial_layout(name, lines):
    """Family-specific order of documented content, never generic usage claims."""
    if not lines:
        return lines
    profile = composition_profile(name)
    priorities = {
        "SUPPLEMENT": ("Ingredientes:", "Alérgenos:", "Presentación:", "Conservación:"),
        "BEVERAGE": ("Presentación:", "Ingredientes:", "Alérgenos:", "Conservación:"),
        "BULK": ("Presentación:", "Modalidad de venta:", "Conservación:", "Ingredientes:", "Alérgenos:"),
        "FOOD": ("Ingredientes:", "Alérgenos:", "Presentación:", "Conservación:"),
    }[profile]
    return [lines[0], *sorted(lines[1:], key=lambda line: next((i for i, prefix in enumerate(priorities) if line.startswith(prefix)), len(priorities)))]
