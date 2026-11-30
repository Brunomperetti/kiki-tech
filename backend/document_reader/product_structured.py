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


def declarations(text, heading):
    parser = ProductData()
    parser.feed(text)
    matches = [
        p
        for p in parser.products
        if isinstance(p.get("name"), str)
        and p["name"].strip().casefold() == heading.strip().casefold()
    ]
    if len(matches) != 1:
        return []
    product, result = matches[0], []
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
                    "web/jsonld/" + key,
                    json.dumps({key: product[key]}, ensure_ascii=False),
                )
            )
    properties = product.get("additionalProperty") or []
    if not isinstance(properties, list):
        properties = [properties]
    for index, prop in enumerate(properties[:20]):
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
                    f"web/jsonld/additionalProperty/{index}",
                    json.dumps(prop, ensure_ascii=False),
                )
            )
    return [r for r in result if len(r[3]) <= 2000]
