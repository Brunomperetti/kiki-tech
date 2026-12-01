"""Passive adapters for supplied/publicly authorized JSON. No endpoint probing.

Selectors delimit one product/variant. No execution, inference of commercial
rights, catalogue inheritance or transformation of search snippets into facts.
"""
from .product_identity import codes


def localized(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict) and isinstance(value.get("es"), str):
        return value["es"]
    return None


def adapt(payload, selector=None):
    selector = selector or {}
    expected = codes(selector.get("ean"))
    root = payload.get("data", payload) if isinstance(payload, dict) else payload
    path = "json/data" if isinstance(payload, dict) and "data" in payload else "json"
    if isinstance(root, dict) and isinstance(root.get("product"), dict):
        root, path = root["product"], path + "/product"
    if isinstance(root, list):
        if len(root) > 20:
            raise ValueError("Catálogo estructurado fuera de límites")
        matches = [i for i, r in enumerate(root) if isinstance(r, dict) and expected and any(
            expected & codes(item.get("ean") or item.get("barcode"))
            for item in r.get("items", []) if isinstance(item, dict))]
        if len(matches) == 1:
            index = matches[0]
        elif len(root) == 1:
            index = 0
        else:
            raise ValueError("La respuesta no delimita un producto exacto")
        root, path = root[index], path + f"/{index}"
    if not isinstance(root, dict):
        return None
    # OFF/ODbL ingestion requires an explicit licence workflow, not an implicit
    # conversion of its crowdsourced dataset into manufacturer evidence.
    if "product_name" in root and ("nutriments" in root or "data_sources" in root):
        raise ValueError("Open Food Facts requiere revisión ODbL y atribución antes de integrar datos")
    platform = "VTEX" if "productName" in root and "items" in root else "SHOPIFY" if "body_html" in root else "TIENDANUBE" if isinstance(root.get("name"), dict) else "WOOCOMMERCE" if "short_description" in root else "CUSTOM_JSON"
    aliases = {"name": ("name", "title", "productName"), "brand": ("brand", "vendor"),
               "description": ("description", "body_html"), "manufacturer": ("manufacturer",),
               "size": ("size",), "ingredients": ("ingredients",), "category": ("category",), "subcategory": ("subcategory",),
               "gtin": ("gtin", "gtin8", "gtin12", "gtin13", "gtin14", "barcode", "ean")}
    result, locations = {}, {}
    for target, keys in aliases.items():
        for key in keys:
            value = root.get(key)
            if key in {"brand", "manufacturer"} and isinstance(value, dict):
                value = value.get("name")
            value = localized(value)
            if value is not None:
                result[target], locations[target] = value, path + "/" + key
                break
    collection_key = "items" if platform == "VTEX" else "variants"
    variants = root.get(collection_key)
    if variants is None and len({code for key in ("gtin", "gtin8", "gtin12", "gtin13", "gtin14", "barcode", "ean") for code in codes(root.get(key))}) > 1:
        raise ValueError("Códigos contradictorios del producto principal")
    if variants is not None:
        if not isinstance(variants, list) or not 1 <= len(variants) <= 100 or any(not isinstance(v, dict) for v in variants):
            raise ValueError("Variantes estructuradas inválidas")
        matches = [i for i, v in enumerate(variants) if expected & codes(v.get("ean") or v.get("barcode") or v.get("gtin"))]
        if len(matches) == 1:
            i = matches[0]
        elif len(variants) == 1:
            i = 0
        else:
            raise ValueError("Variantes ambiguas; no se hereda el EAN del padre")
        variant = variants[i]
        if len({code for key in ("ean", "barcode", "gtin") for code in codes(variant.get(key))}) > 1:
            raise ValueError("Códigos contradictorios de la variante")
        result.pop("gtin", None); locations.pop("gtin", None)
        for key in ("ean", "barcode", "gtin"):
            if isinstance(variant.get(key), str) and variant[key]:
                result["gtin"] = variant[key]
                locations["gtin"] = path + f"/{collection_key}/{i}/" + key
                break
        size = localized(variant.get("size"))
        if size:
            result["size"], locations["size"] = size, path + f"/{collection_key}/{i}/size"
    if not result.get("name"):
        return None
    return {"product": result, "locations": locations, "platform": platform, "automatic_approval": False}
