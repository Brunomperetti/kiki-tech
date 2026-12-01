"""Passive product context for heterogeneous manufacturer HTML.

No domain selectors, scripts, network, official-source inference or approvals.
A single product heading, contextual corroboration and a bounded content area
are mandatory. Adjacent product cards and hidden/modal prose are excluded.
"""

import re
from .product_measures import words, MEASURE

HEADS = re.compile(r"^h[1-6]$")
LABELS = {
    "ingredientes": "Ingredientes",
    "alergenos": "Alérgenos",
    "puede contener": "Alérgenos",
    "marca": "Marca",
    "fabricante": "Fabricante",
    "presentacion": "Presentación",
    "contenido neto": "Contenido neto",
    "caracteristicas": "Características",
    "detalles": "Características",
    "conservacion": "Conservación",
    "categoria": "Categoría",
    "subcategoria": "Subcategoría",
    "peso neto": "Contenido neto",
    "ancho": "Ancho",
    "alto": "Alto",
    "profundidad": "Profundidad",
}
SECTIONS = set(LABELS) | {
    "descripcion",
    "informacion nutricional",
    "nutricion",
    "productos",
    "relacionados",
}
RELATED = re.compile(
    r"related|recommend|relacionad|recomendad|otros.?productos|productos.?similares|cross.sell|upsell|(?:carousel|slider).*products|product.card|product.item|breadcrumb|newsletter|social|banner|icon|logo",
    re.I,
)


def text(node):
    return " ".join(node.get_text(" ", strip=True).split())


def excluded(node, *, modal=False):
    for parent in [node, *list(node.parents)]:
        if getattr(parent, "name", None) in {
            "head",
            "nav",
            "footer",
            "aside",
            "script",
            "style",
            "template",
            "noscript",
            "form",
            "svg",
        }:
            return True
        if getattr(parent, "name", None) == "header" and not parent.find_parent(
            ["main", "article"]
        ):
            return True
        attrs = getattr(parent, "attrs", None) or {}
        if set(attrs.get("class", [])) & {
            "hidden",
            "d-none",
            "sr-only",
            "visually-hidden",
            "screen-reader-text",
        }:
            return True
        identity = " ".join(attrs.get("class", [])) + " " + str(attrs.get("id", ""))
        if RELATED.search(identity):
            return True
        hidden = (
            "hidden" in attrs
            or str(attrs.get("aria-hidden", "")).lower() == "true"
            or re.search(
                r"display\s*:\s*none|visibility\s*:\s*hidden",
                str(attrs.get("style", "")),
                re.I,
            )
        )
        if hidden and not (
            modal and (attrs.get("role") == "dialog" or "modal" in identity.lower())
        ):
            return True
    return False


def navigation_text(node):
    """Reject controls and link-only prose, without excluding inline references."""
    if node.find_parent(["a", "button"]) or node.get("role") in {"navigation", "button"}:
        return True
    value = words(text(node)).strip(" .:!¡?¿")
    if re.match(
        r"^(?:volver (?:al|a la|a los|a las)|regresar (?:al|a la)|(?:back|return) to|"
        r"ver (?:todos|todas|mas productos|el catalogo)|(?:agregar|anadir) al carrito|"
        r"add to cart|comprar ahora|buy now)\b", value
    ):
        return True
    controls = node.find_all(["a", "button"], limit=30)
    return bool(controls and value == words(" ".join(text(c) for c in controls)).strip(" .:!¡?¿"))


def tokens(value):
    return set(re.findall(r"[a-z0-9]+", words(value))) - {
        "de",
        "con",
        "el",
        "la",
        "los",
        "las",
        "y",
        "en",
        "producto",
        "productos",
        "tienda",
    }


def extract(soup):
    areas = [n for n in soup.find_all(["main", "article"], limit=30) if not excluded(n)]
    # Multiple unrelated article cards cannot establish a unique product area.
    areas = [n for n in areas if not any(p in areas for p in n.parents)]
    if len(areas) != 1:
        return None
    area = areas[0]
    if area.find(class_=re.compile("woocommerce-product-attributes")):
        return None  # legacy scoped reader remains authoritative
    heads = [
        n
        for n in area.find_all(HEADS, limit=100)
        if not excluded(n)
        and 3 <= len(text(n)) <= 180
        and words(text(n)).strip(" :") not in SECTIONS
    ]
    evidence = []
    if soup.title:
        evidence.append(text(soup.title))
    for meta in soup.find_all("meta", limit=100):
        if meta.get("property") == "og:title":
            evidence.append(str(meta.get("content", "")))
    candidates = []
    for h in heads:
        title = text(h)
        match = MEASURE.search(words(title))
        agreement = any(
            len(tokens(title) & tokens(e)) >= 2
            and len(tokens(title) & tokens(e)) / max(1, len(tokens(e))) >= 0.5
            for e in evidence
        )
        # A unique heading alone is insufficient; visible description/gallery
        # or labelled product data must independently support its context.
        body = [
            n
            for n in area.find_all(["p", "div", "li"], limit=600)
            if not excluded(n)
            and not navigation_text(n)
            and not n.find(["p", "div", "li"])
            and 20 <= len(text(n)) <= 1500
        ]
        from .product_structured import commercial_sentences

        safe_body = [
            n for n in body if ":" not in text(n) and commercial_sentences(text(n))
        ]
        labelled = any(
            ":" in text(n) and words(text(n).split(":", 1)[0]) in LABELS for n in body
        )
        gallery = any(
            not excluded(n)
            and re.search(
                r"gallery|galeria|product.photos|product.images|swiper|slider|fotorama|slick|imagenes|fotos",
                " ".join(n.get("class", [])) + " " + str(n.get("id", "")),
                re.I,
            )
            for n in area.find_all(["div", "section", "figure"], limit=300)
        )
        if (match and (safe_body or gallery or labelled)) or (agreement and labelled):
            candidates.append((h, 3 * int(bool(match)) + 2 * int(agreement)))
    if not candidates:
        return None
    best = max(score for _, score in candidates)
    selected = [h for h, score in candidates if score == best]
    if len(selected) != 1:
        return None
    head = selected[0]
    # Other plausible product headings make this a listing/mixed page.
    if any(h is not head and MEASURE.search(words(text(h))) for h in heads):
        return None
    title = text(head)
    paragraphs = []
    sections = {}
    claims = []
    from .product_measures import relation

    for index, page_title in enumerate(evidence):
        context_loc = f"web/semantic/context-title/{index}"
        sections[context_loc] = page_title
        claims.append(("Contexto de página", page_title, context_loc, page_title))
        if relation(title, page_title) == "CONFLICT":
            measure = MEASURE.search(words(page_title))
            if measure:
                claims.append(
                    (
                        "Presentación",
                        page_title[measure.start() : measure.end()],
                        context_loc,
                        page_title,
                    )
                )
    path = "web/semantic/" + head.name + "/product-title"
    sections[path] = title
    claims.append(("Nombre", title, path, title))
    measures = list(MEASURE.finditer(words(title)))
    if measures:
        literal = title[measures[0].start() : measures[0].end()]
        claims.append(("Presentación", literal, path, title))
    following = {id(n) for n in head.find_all_next(["p", "div", "li", "dt"], limit=2000)}
    for i, node in enumerate(area.find_all(["p", "div", "li", "dt"], limit=1000)):
        if excluded(node) or navigation_text(node) or node.find(["p", "div", "li", "table", HEADS]):
            continue
        value = text(node)
        if not 1 <= len(value) <= 1500:
            continue
        loc = f"web/semantic/{node.name}/{i}"
        if node.name == "dt":
            dd = node.find_next_sibling("dd")
            label = LABELS.get(words(value).strip(" :"))
            if label and dd and not excluded(dd) and 0 < len(text(dd)) <= 750:
                quote = value + ": " + text(dd)
                sections[loc] = quote
                claims.append((label, text(dd), loc, quote))
            continue
        label, sep, rest = value.partition(":")
        known = LABELS.get(words(label).strip(" :"))
        if known and sep and rest.strip() and len(rest.strip()) <= 750:
            sections[loc] = value
            claims.append(
                (
                    known,
                    value if words(label) == "puede contener" else rest.strip(),
                    loc,
                    value,
                )
            )
            continue
        # A section label may precede a plain DIV/UL rather than a paragraph.
        previous = (
            node.parent.find_previous_sibling()
            if node.name == "li" and node.parent.name in {"ul", "ol"}
            else node.find_previous_sibling()
        )
        section_label = (
            LABELS.get(words(text(previous)).strip(" :"))
            if previous
            and HEADS.fullmatch(previous.name or "")
            and not excluded(previous)
            else None
        )
        if section_label and len(value) <= 750:
            sections[loc] = value
            claims.append((section_label, value, loc, value))
            continue
        if len(value) >= 20 and not sep and node.name in {"p", "div", "li"} and id(node) in following:
            # Prefer the text within the heading's nearest product container.
            # The main area can include a breadcrumb or unrelated introductory copy.
            ancestors = {id(p) for p in node.parents}
            distance = next((n for n, p in enumerate(head.parents) if id(p) in ancestors), 100)
            paragraphs.append((distance, value, loc))
    # Lists and tables stay within the selected area, never an arbitrary modal.
    for i, row in enumerate(area.find_all("tr", limit=100)):
        if excluded(row):
            continue
        cells = row.find_all(["td", "th"], recursive=False)
        if len(cells) != 2 or any(excluded(c) for c in cells):
            continue
        label = LABELS.get(words(text(cells[0])).strip(" :"))
        if label and 0 < len(text(cells[1])) <= 750:
            loc = f"web/semantic/table/{i}"
            quote = text(row)
            sections[loc] = quote
            claims.append((label, text(cells[1]), loc, quote))
    media = {"image": [], "video": []}
    for group in area.find_all(["div", "section", "figure"], limit=300):
        if excluded(group):
            continue
        gallery = bool(
            re.search(
                r"gallery|galeria|product.photos|product.images|swiper|slider|fotorama|slick|imagenes|fotos",
                " ".join(group.get("class", [])) + " " + str(group.get("id", "")),
                re.I,
            )
        )
        if not gallery and group.name != "figure":
            continue
        for image in group.find_all("img", limit=12):
            if excluded(image):
                continue
            src = image.get("src") or image.get("data-src")
            alt = str(image.get("alt", ""))
            if not src or RELATED.search(src + " " + alt):
                continue
            if image.get("width", "").isdigit() and int(image["width"]) < 80:
                continue
            if src not in media["image"]:
                media["image"].append(src)
    for video in area.find_all(["video", "source", "iframe"], limit=10):
        if not excluded(video) and video.get("src"):
            media["video"].append(video["src"])
    nutrition(soup, area, claims, sections)
    return {
        "title": title,
        "claims": claims,
        "paragraphs": [(value, loc) for _, value, loc in sorted(paragraphs, key=lambda p: p[0])[:8]],
        "media": media,
        "sections": sections,
        "area": area,
    }


def nutrition(soup, area, claims, sections):
    """Only an explicit per-portion/per-100g table, scoped or uniquely linked."""
    tables = [t for t in area.find_all("table", limit=30) if not excluded(t)]
    for trigger in area.find_all(["button", "a"], limit=100):
        if excluded(trigger) or "nutricional" not in words(text(trigger)):
            continue
        ref = (
            trigger.get("data-bs-target")
            or trigger.get("data-target")
            or trigger.get("href")
        )
        if not isinstance(ref, str) or not re.fullmatch(
            r"#[A-Za-z][A-Za-z0-9_-]{0,79}", ref
        ):
            continue
        targets = soup.find_all(id=ref[1:], limit=2)
        if len(targets) != 1:
            continue
        modal = targets[0]
        if not (
            modal.get("role") == "dialog"
            or "modal" in " ".join(modal.get("class", [])).lower()
        ):
            continue
        if excluded(modal, modal=True):
            continue
        linked = [
            t for t in modal.find_all("table", limit=5) if not excluded(t, modal=True)
        ]
        if len(linked) != 1:
            continue  # multi-product or multi-basis dialogs need explicit review
        tables.extend(linked)
    labels = {
        "valor energetico": "Energía",
        "energia": "Energía",
        "proteinas": "Proteínas",
        "carbohidratos": "Hidratos de carbono",
        "hidratos de carbono": "Hidratos de carbono",
        "azucares": "Azúcares",
        "grasas totales": "Grasas totales",
        "grasas saturadas": "Grasas saturadas",
        "fibra alimentaria": "Fibra alimentaria",
        "sodio": "Sodio",
    }
    for index, table in enumerate(tables[:10]):
        context = (
            table.parent
            if table.parent and table.parent.name not in {"body", "main"}
            else table
        )
        original = text(context)
        bases = list(re.finditer(
            r"(?:por\s*100\s*(?:g|ml)\b|porci[oó]n\s*:?\s*\d+(?:[.,]\d+)?\s*(?:g|ml)\b)",
            original,
            re.I,
        ))
        # A shared context can describe several different reference bases.
        # Do not select a numeric column until the basis is unambiguous.
        if len({words(b[0]).replace(" ", "").replace(":", "") for b in bases}) != 1:
            continue
        base = bases[0]
        rows = table.find_all("tr", limit=51)
        if len(rows) > 50 or any(
            c.has_attr("rowspan") or c.has_attr("colspan")
            for r in rows for c in r.find_all(["td", "th"], recursive=False)
        ):
            continue
        header = rows[0].find_all(["td", "th"], recursive=False) if rows else []
        # Only a single quantitative column is supported. An additional
        # percentage-of-daily-value column is not a second measurement basis.
        if any(len(r.find_all(["td", "th"], recursive=False)) > 2 for r in rows):
            if len(header) != 3 or not all(c.name == "th" for c in header):
                continue
            if not re.fullmatch(r"%\s*(?:vd|valor diario)", words(text(header[2])).strip()):
                continue
        if len(header) >= 2:
            column = words(text(header[1]))
            if "porcion" in column and "porcion" not in words(base[0]):
                continue
            if re.search(r"\b100\s*(?:g|ml)\b", column) and "porcion" in words(base[0]):
                continue
        for n, row in enumerate(rows):
            if excluded(row, modal=True):
                continue
            cells = row.find_all(["td", "th"], recursive=False)
            if len(cells) not in {2, 3} or any(excluded(c, modal=True) for c in cells):
                continue
            label = labels.get(words(text(cells[0])).strip(" :"))
            value = text(cells[1])
            measure = re.fullmatch(
                r"(\d+(?:[.,]\d+)?)\s*(kcal|kj|g|mg|µg)", value, re.I
            )
            if not label or not measure:
                continue
            if (label == "Energía") != (measure[2].lower() in {"kcal", "kj"}):
                continue
            quote = base[0] + " · " + text(row)
            loc = f"web/semantic/nutrition/{index}/{n}"
            sections[loc] = quote
            claims.append((label, value, loc, quote))
