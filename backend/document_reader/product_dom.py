"""Passive, bounded Schema.org microdata/OpenGraph/product DOM via BeautifulSoup.

This module never follows URLs, executes scripts or treats public media as a
licence. Hidden/related products are excluded before selecting one identity.
"""

import re
from bs4 import BeautifulSoup

MAX_NODES = 16000
PROPS = {
    "name",
    "brand",
    "manufacturer",
    "size",
    "gtin",
    "gtin8",
    "gtin12",
    "gtin13",
    "gtin14",
    "description",
    "category",
    "image",
    "video",
    "additionalProperty",
}
EXCLUDED = re.compile(
    r"related|recommend|cross.sell|upsell|widget|carousel|menu|breadcrumb", re.I
)


def hidden(node):
    for parent in [node, *list(node.parents)]:
        if getattr(parent, "name", None) in {
            "nav",
            "footer",
            "aside",
            "template",
            "noscript",
        }:
            return True
        attrs = getattr(parent, "attrs", None) or {}
        if "hidden" in attrs or str(attrs.get("aria-hidden", "")).lower() == "true":
            return True
        style = re.sub(r"\s+", "", str(attrs.get("style", "")).lower())
        if "display:none" in style or "visibility:hidden" in style:
            return True
        if EXCLUDED.search(
            " ".join(attrs.get("class", [])) + " " + str(attrs.get("id", ""))
        ):
            return True
    return False


def literal(node):
    value = (
        node.get("content")
        or node.get("href")
        or node.get("src")
        or node.get_text(" ", strip=True)
    )
    return " ".join(str(value).split())[:2000]


def extract(text, heading=None):
    soup = BeautifulSoup(text, "html.parser")
    if len(soup.find_all(True, limit=MAX_NODES + 1)) > MAX_NODES:
        raise ValueError("HTML demasiado complejo para extracción documental")
    from .product_semantic import extract as semantic_extract
    semantic = semantic_extract(soup)
    visible = [
        h.get_text(" ", strip=True) for h in soup.find_all("h1") if not hidden(h)
    ]
    title = (semantic["title"] if semantic else None) or heading or (visible[0] if len(visible) == 1 else None)
    products = []
    product_roots = []
    for root in soup.find_all(attrs={"itemscope": True})[:100]:
        types = str(root.get("itemtype", "")).split()
        if not any(t.rstrip("/").endswith("/Product") for t in types) or hidden(root):
            continue
        product_roots.append(root)
        product = {"@type": "Product"}
        for node in root.find_all(attrs={"itemprop": True}, limit=250):
            if hidden(node) or node.find_parent(attrs={"itemscope": True}) is not root:
                continue
            for key in str(node.get("itemprop", "")).split():
                if key not in PROPS:
                    continue
                if key in {"brand", "manufacturer"} and node.has_attr("itemscope"):
                    child = node.find(attrs={"itemprop": "name"})
                    value = literal(child) if child else literal(node)
                else:
                    value = literal(node)
                if key in {"image", "video"}:
                    product.setdefault(key, []).append(value)
                elif value:
                    product[key] = value
        if product.get("name"):
            products.append((root, product))
    matches = [
        (root, p)
        for root, p in products
        if not title or str(p["name"]).strip().casefold() == title.strip().casefold()
    ]
    selected_root, micro = matches[0] if len(matches) == 1 else (None, None)
    # If explicit product scopes exist, never attribute a neighboring scope's
    # visible text to the selected product. Without a unique selection, fail
    # closed for unstructured claims instead of guessing from a page heading.
    def product_scope(node):
        for parent in [node, *list(node.parents)]:
            if any(parent is candidate for candidate in product_roots):
                return parent
        return None

    def scoped(node):
        if hidden(node) or product_scope(node) is not selected_root:
            return False
        # Text of a wrapper can also contain a different nested product.
        return not any(
            candidate is not selected_root
            and any(parent is node for parent in candidate.parents)
            for candidate in product_roots
        )

    area = selected_root
    if area is None and not product_roots and len(visible) == 1:
        h1 = next(h for h in soup.find_all("h1") if not hidden(h))
        area = h1.find_parent(["main", "article"]) or soup.body
    meta = {}
    for tag in soup.find_all("meta", limit=300):
        key = str(tag.get("property") or tag.get("name") or "").lower()
        if key.startswith(("og:", "product:")):
            value = str(tag.get("content") or "").strip()
            if value:
                meta.setdefault(key, []).append(value[:2000])

    def one(key):
        values = set(meta.get(key, []))
        return next(iter(values)) if len(values) == 1 else None

    og = None
    if (
        one("og:type") in {"product", "product.item"}
        and title
        and one("og:title")
        and one("og:title").casefold() == title.casefold()
    ):
        og = {"@type": "Product", "name": title}
        for key, target in [
            ("product:brand", "brand"),
            ("product:manufacturer", "manufacturer"),
            ("product:ean", "gtin13"),
            ("product:gtin", "gtin"),
            ("product:size", "size"),
            ("og:description", "description"),
        ]:
            if one(key):
                og[target] = one(key)
        og["image"] = meta.get("og:image:secure_url") or meta.get("og:image", [])[:10]
        og["video"] = meta.get("og:video:secure_url") or meta.get("og:video", [])[:5]
    # Generic visible product descriptions: scoped main/article and stable
    # semantic itemprop/product-description, never arbitrary site-wide prose.
    paragraphs = []
    if title and area is not None:
        for node in area.find_all(["p", "li", "div"], limit=1000):
            attrs = " ".join(node.get("class", [])) + " " + str(node.get("id", ""))
            if not scoped(node) or not re.search(
                r"(?:product[-_ ]?(?:description|details)|description[-_ ]?product)",
                attrs,
                re.I,
            ):
                continue
            value = literal(node)
            if 20 <= len(value) <= 750 and value not in paragraphs:
                paragraphs.append(value)
    attributes = []
    labels = {
        "marca": "Marca",
        "fabricante": "Fabricante",
        "ingredientes": "Ingredientes",
        "alergenos": "Alérgenos",
        "conservacion": "Conservación",
        "contenido neto": "Contenido neto",
        "presentacion": "Presentación",
        "caracteristicas": "Características",
        "categoria": "Categoría",
        "subcategoria": "Subcategoría",
    }
    from .product_measures import words

    if title and (len(visible) == 1 or micro):
        if area is not None:
            for row in area.find_all("tr", limit=150):
                if not scoped(row):
                    continue
                cells = row.find_all(["th", "td"], recursive=False)
                if len(cells) != 2 or any(not scoped(cell) for cell in cells):
                    continue
                label = labels.get(words(literal(cells[0])).strip(" :"))
                value = literal(cells[1])
                if label and 0 < len(value) <= 750:
                    attributes.append((label, value))
            for dt in area.find_all("dt", limit=100):
                dd = dt.find_next_sibling("dd")
                label = labels.get(words(literal(dt)).strip(" :"))
                if (
                    label
                    and dd
                    and scoped(dt)
                    and scoped(dd)
                    and 0 < len(literal(dd)) <= 750
                ):
                    attributes.append((label, literal(dd)))
            for head in area.find_all(["h2", "h3"], limit=100):
                label = labels.get(words(literal(head)).strip(" :"))
                paragraph = head.find_next_sibling()
                if (
                    label
                    and paragraph
                    and paragraph.name in {"p", "ul"}
                    and scoped(head)
                    and scoped(paragraph)
                    and 0 < len(literal(paragraph)) <= 750
                ):
                    attributes.append((label, literal(paragraph)))
    return {
        "semantic": semantic,
        "title": title,
        "microdata": micro,
        "opengraph": og,
        "descriptions": paragraphs[:4],
        "attributes": attributes[:30],
    }
