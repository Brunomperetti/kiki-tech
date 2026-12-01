"""Bounded native-layout catalogue row selection; never copy adjacent products.

A selector chooses candidates, not an Ecomm identity or an approval. EAN and
DUN remain distinct. Original bytes and literal cell coordinates are retained.
"""

import re


def checked_selector(selector):
    if selector is None:
        return None
    if (
        not isinstance(selector, dict)
        or not selector
        or set(selector) - {"ean", "name", "brand", "presentation"}
    ):
        raise ValueError("Selector documental no permitido")
    if any(
        not isinstance(v, str) or len(v) > 300 or any(ord(c) < 32 for c in v)
        for v in selector.values()
    ):
        raise ValueError("Selector documental fuera de límites")
    code = selector.get("ean", "")
    if code and (
        not re.fullmatch(r"\d{8}|\d{12,14}", code)
        or (
            10
            - sum(
                int(d) * (3 if i % 2 == 0 else 1)
                for i, d in enumerate(reversed(code[:-1]))
            )
            % 10
        )
        % 10
        != int(code[-1])
    ):
        raise ValueError("EAN del selector inválido")
    return selector


def pdf_product(pages, selector):
    checked_selector(selector)
    code = selector.get("ean", "")
    matches = []
    for page_number, page in enumerate(pages, 1):
        cells = []

        def visitor(text, cm, tm, font, size):
            value = text.strip()
            if not value:
                return
            if len(value) > 2000 or len(cells) >= 10000:
                raise ValueError("Demasiadas celdas PDF")
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            cells.append((x, y, value))

        page.extract_text(visitor_text=visitor)
        # An independent DUN/logistical column is required before interpreting
        # a manufacturer case multiplier as something other than a retail pack.
        has_columns = any("EAN" in c[2] and "DUN" in c[2] for c in cells)
        if not has_columns:
            continue
        for x, y, value in cells:
            if code and value != code:
                continue
            if not code and not re.fullmatch(r"[0-9]{13}", value):
                continue
            row = sorted([c for c in cells if abs(c[1] - y) <= 1.2], key=lambda c: c[0])
            left = [
                c for c in row if c[0] < x - 5 and re.search("[A-Za-zÁÉÍÓÚáéíóú]", c[2])
            ]
            right = [c for c in row if c[0] > x + 5 and re.fullmatch(r"\d{14}", c[2])]
            # A product cell and a family cell may both precede EAN. Only the
            # leftmost descriptive cell is its name; every raw cell is cited.
            if not left:
                continue
            product = left[0]
            item = re.fullmatch(r"(.+?)\s+(\d+)\s*x\s*(.+)", product[2], re.I)
            if not item:
                continue
            name, logistic, presentation = item.groups()
            if not code:
                from .product_measures import words, relation

                actual = set(words(name).split())
                expected = set(words(selector.get("name", "")).split())
                if (
                    not selector.get("brand")
                    or words(selector["brand"]) not in words(name)
                    or not actual.issubset(expected)
                    or relation(selector.get("presentation", ""), presentation)
                    != "EQUIVALENT"
                ):
                    continue
            if not re.fullmatch(
                r"\d+(?:[.,]\d+)?\s*(?:sobres?|g|gr|kg|ml|cc|l|unidades?)",
                presentation,
                re.I,
            ):
                continue
            sections = {}

            def location(label, cell):
                cx, cy, quote = cell
                key = f"pagina/{page_number}/tabla/producto/columna/{label}/x{cx:.2f}/y{cy:.2f}"
                sections[key] = quote
                return key

            product_loc = location("producto", product)
            ean_loc = location("EAN", (x, y, value))
            identity = {
                "name": name,
                "ean": value,
                "presentation": presentation,
                "brand": None,
                "manufacturer": None,
                "is_combo": None,
            }
            if selector.get("brand") and re.search(
                r"(?<!\w)" + re.escape(selector["brand"]) + r"(?!\w)", name, re.I
            ):
                identity["brand"] = selector["brand"]
            claims = []

            def claim(field, value, loc):
                claims.append(
                    {
                        "field": field,
                        "value": value,
                        "unit": None,
                        "quote": sections[loc],
                        "location": loc,
                        "presentation": presentation,
                        "commercial_field": field
                        if field in {"brand", "presentation"}
                        else "attributes",
                    }
                )

            claim("product_name", name, product_loc)
            claim("presentation", presentation, product_loc)
            claim("logistic_units", logistic, product_loc)
            if identity["brand"]:
                claim("brand", identity["brand"], product_loc)
            if len(right) == 1:
                loc = location("DUN", right[0])
                claim("logistic_dun", right[0][2], loc)
            identity_evidence = {
                key: {
                    "value": value,
                    "location": ean_loc if key == "ean" else product_loc,
                    "quote": sections[ean_loc if key == "ean" else product_loc],
                }
                for key, value in identity.items()
                if value is not None and key != "is_combo"
            }
            matches.append(
                {
                    "sections": sections,
                    "identity": identity,
                    "identity_evidence": identity_evidence,
                    "claims": claims,
                    "parser_warnings": [],
                    "parser_blockers": [],
                    "parse_status": "TEXT_EXTRACTED",
                    "extraction_method": "NATIVE_EAN_DUN_TABLE_ROW",
                    "logistic_interpretation_requires_review": True,
                }
            )
    if len(matches) > 1:
        raise ValueError(
            "EAN con más de una fila documental; no se elige automáticamente"
        )
    return matches[0] if matches else None


def json_product(payload, selector=None, metadata=None):
    from .product_structured import commercial_sentences

    checked_selector(selector)
    from .product_adapters import adapt
    adapted = adapt(payload, selector)
    if not adapted:
        return None
    root, locations = adapted["product"], adapted["locations"]
    if metadata is not None:
        metadata.update(platform=adapted["platform"], mode="PASSIVE_PRODUCT_JSON", platform_is_verified=False)
    values = []
    for key, label in [
        ("name", "Nombre"),
        ("brand", "Marca"),
        ("manufacturer", "Fabricante"),
        ("size", "Presentación"),
        ("category", "Categoría"),
        ("subcategory", "Subcategoría"),
        ("gtin13", "EAN"),
        ("gtin", "EAN"),
        ("ingredients", "Ingredientes"),
    ]:
        value = root.get(key)
        if isinstance(value, dict):
            value = value.get("name")
        if isinstance(value, str) and 0 < len(value) <= 750:
            loc = locations.get(key, "json/product/" + key)
            values.append((label, value, None, loc, label + ": " + value))
    description = commercial_sentences(root.get("description"))
    if description:
        values.append(
            (
                "descripción del producto",
                description,
                None,
                locations.get("description", "json/product/description"),
                description,
            )
        )
    return values
