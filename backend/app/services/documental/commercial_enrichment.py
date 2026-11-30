"""Commercial wording and category proposals; never create factual evidence."""
import re

from .commercial_secondary import tokens, host_of


def normalized_words(value):
    return {w[:-1] if w.endswith("s") and len(w) > 4 else w
            for w in tokens(value) if len(w) >= 4 and w not in {"para", "tipo", "otros", "otras", "producto", "productos", "alimentos", "bebidas"}}


def suggest_categories(name, categories):
    """Use an unambiguous match to an actual leaf and its actual parent."""
    signal = normalized_words(name)
    if signal.intersection({"fideo", "tallarin", "tallarine", "spaghetti", "fettuccini", "fettuccine", "macarrone"}):
        signal.add("pasta")
    if not signal:
        return []
    by_id = {c["id"]: c for c in categories}
    ranked = []
    for c in categories:
        parent = by_id.get(c.get("parent"))
        if not parent or parent.get("parent"):
            continue
        words = normalized_words(c["name"])
        matching = signal & words
        if matching:
            ranked.append((len(matching), len(matching) == len(words), c, parent))
    if not ranked:
        return []
    best = max((a, b) for a, b, _, _ in ranked)
    winners = [(c, p) for a, b, c, p in ranked if (a, b) == best]
    if len(winners) != 1:
        return []
    child, parent = winners[0]
    return [parent, child]


def commercial_title(title, brand):
    """Do not repeat a brand or leave a redundant trailing brand abbreviation."""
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
