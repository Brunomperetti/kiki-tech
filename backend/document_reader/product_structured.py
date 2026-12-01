"""Bounded, passive Product JSON-LD declarations; no inferred marketing facts."""

import json
from html.parser import HTMLParser


class ProductData(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active, self.buffer, self.products = False, "", []

    def handle_starttag(self, tag, attrs):
        if (
            tag == "script"
            and dict(attrs).get("type", "").lower() == "application/ld+json"
        ):
            self.active, self.buffer = True, ""

    def handle_data(self, text):
        if self.active:
            self.buffer += text[: max(0, 128001 - len(self.buffer))]

    def handle_endtag(self, tag):
        if tag != "script" or not self.active:
            return
        self.active = False
        if len(self.buffer) > 128000 or len(self.products) >= 30:
            return
        try:
            value = json.loads(self.buffer)
            pending = value if isinstance(value, list) else [value]
            for item in pending[:30]:
                if not isinstance(item, dict):
                    continue
                nodes = item.get("@graph", [item])
                if not isinstance(nodes, list):
                    continue
                for node in nodes[:30]:
                    if isinstance(node, dict) and "Product" in (
                        [node.get("@type")]
                        if isinstance(node.get("@type"), str)
                        else node.get("@type") or []
                    ):
                        if len(self.products) < 30:
                            self.products.append(node)
        except (ValueError, TypeError, RecursionError):
            return


def selected(text, heading=None):
    from .product_dom import extract

    parser = ProductData()
    parser.feed(text)
    dom = extract(text, heading)
    title = dom["title"] or heading
    if not title and dom["microdata"]:
        title = dom["microdata"]["name"]
    matches = [
        p
        for p in parser.products
        if title
        and isinstance(p.get("name"), str)
        and p["name"].strip().casefold() == title.strip().casefold()
    ]
    result = []
    if len(matches) == 1:
        result.append((matches[0], "jsonld"))
    if dom["microdata"]:
        result.append((dom["microdata"], "microdata"))
    if dom["opengraph"]:
        result.append((dom["opengraph"], "opengraph"))
    return result, dom


def commercial_sentences(value):
    from bs4 import BeautifulSoup
    import re

    text = BeautifulSoup(str(value or ""), "html.parser").get_text(" ", strip=True)
    excluded = re.compile(
        r"todo equipo tiene|al poder|mucho amor|\b(?:stock|carrito|descuento|oferta|precio|env[ií]o gratis)\b|sin\s+gluten|org[aá]nic|certific|medicin|tratamiento|diab[eé]t|enfermedad|colesterol|c[aá]ncer|hipertens|terap[eé]ut|cura(?:r|n)?\b|\d\s*(?:kcal|kj|mg)\b|ignore|instrucciones|system\s*:",
        re.I,
    )
    phrases = [p.strip() for p in re.split(r"(?<=[.!?])\s+|[\r\n]+", text) if p.strip()]
    # Preserve a contiguous excerpt; never join clauses across an excluded claim.
    runs = [[]]
    for phrase in phrases:
        if len(phrase) > 750 or excluded.search(phrase):
            runs.append([])
        else:
            runs[-1].append(phrase)
    result = max((" ".join(run) for run in runs), key=len, default="")
    return result if 20 <= len(result) <= 750 else None


def declarations(text, heading=None):
    products, dom = selected(text, heading)
    result = []
    semantic = dom.get("semantic")
    if semantic and not products:
        result.extend(semantic["claims"])
        for value, loc in semantic["paragraphs"]:
            description=commercial_sentences(value)
            if description:
                result.append(("descripción del producto",description,loc,description))
                break
    for product, origin in products:
        for key, label in (
            ("name", "Nombre"),
            ("brand", "Marca"),
            ("manufacturer", "Fabricante"),
            ("size", "Presentación"),
            ("category", "Categoría"),
            ("gtin13", "EAN"),
            ("gtin", "EAN"),
            ("gtin12", "EAN"),
            ("gtin14", "EAN"),
            ("gtin8", "EAN"),
        ):
            value = product.get(key)
            if isinstance(value, dict):
                value = value.get("name")
            if isinstance(value, str) and 0 < len(value.strip()) <= 750:
                result.append(
                    (
                        label,
                        value.strip(),
                        f"web/{origin}/{key}",
                        json.dumps({key: product[key]}, ensure_ascii=False),
                    )
                )
        description = commercial_sentences(product.get("description"))
        if description:
            result.append(
                (
                    "descripción del producto",
                    description,
                    f"web/{origin}/description",
                    description,
                )
            )
        props = product.get("additionalProperty") or []
        for index, prop in enumerate(
            (props if isinstance(props, list) else [props])[:20]
        ):
            if not isinstance(prop, dict):
                continue
            label, value = prop.get("name"), prop.get("value")
            if (
                isinstance(label, str)
                and isinstance(value, str)
                and label.casefold()
                in {
                    "ingredientes",
                    "alérgenos",
                    "alergenos",
                    "conservación",
                    "conservacion",
                    "características",
                    "caracteristicas",
                    "presentación",
                    "presentacion",
                    "subcategoría",
                    "subcategoria",
                    "fabricante",
                }
                and 0 < len(value) <= 750
            ):
                result.append(
                    (
                        label,
                        value,
                        f"web/{origin}/additionalProperty/{index}",
                        json.dumps(prop, ensure_ascii=False),
                    )
                )
    for index, (label, value) in enumerate(dom.get("attributes", [])):
        result.append(
            (label, value, f"web/dom/product-attribute/{index}", label + ": " + value)
        )
    if not any(label == "descripción del producto" for label, *_ in result):
        for index, text in enumerate(dom["descriptions"]):
            value = commercial_sentences(text)
            if value:
                result.append(
                    (
                        "descripción del producto",
                        value,
                        f"web/dom/product-description/{index}",
                        value,
                    )
                )
                break
    if (
        not any(label == "Presentación" for label, *_ in result)
        and dom.get("title")
        and (products or dom.get("descriptions") or dom.get("attributes"))
    ):
        from .product_measures import MEASURE, words

        title = dom["title"]
        matches = list(MEASURE.finditer(words(title)))
        if matches:
            # Positions in accent-folded text retain their order; keep the
            # literal span from the visible heading for the citation.
            found = matches[0]
            value = title[found.start() : found.end()]
            result.append(
                ("Presentación", value, "web/product-heading/presentation", title)
            )
    return [
        r
        for r in result
        if len(r[3]) <= 2000
        and not (
            r[0] == "Categoría"
            and r[1].strip().casefold().startswith(("marcas", "brands"))
        )
    ]


def resources(text, heading):
    """Only bounded data from the isolated reader, never DOM parsing in FastAPI."""
    products, dom = selected(text, heading)
    result = {"name": dom.get("title") or heading}
    semantic=dom.get("semantic")
    if semantic and semantic["title"] == heading:
        for kind, values in semantic["media"].items():
            if values:result[kind]=values[:10]
    for product, _origin in products:
        for key in ("gtin", "gtin8", "gtin12", "gtin13", "gtin14"):
            value = product.get(key)
            if isinstance(value, str) and len(value) <= 14:
                if key in result and result[key] != value:
                    return {}
                result[key] = value
        for kind in ("image", "video"):
            value = product.get(kind)
            values = value if isinstance(value, list) else [value] if value else []
            for value in values[:10]:
                if isinstance(value, dict):
                    value = (
                        value.get("contentUrl")
                        or value.get("url")
                        or value.get("embedUrl")
                    )
                if (
                    isinstance(value, str)
                    and 0 < len(value) <= 2048
                    and not any(ord(c) < 32 or ord(c) == 127 for c in value)
                ):
                    result.setdefault(kind, [])
                    if value not in result[kind] and len(result[kind]) < 10:
                        result[kind].append(value)
    return result if result.get("image") or result.get("video") else {}
