"""Explainable nominal correspondence candidates; human decision is mandatory."""

import re
from document_reader.product_measures import (
    words,
    relation,
    MEASURE,
    sale_quantity,
    dimensions,
)


def candidate(reference, body):
    actual = body.get("identity", {})
    if reference.get("is_combo") is not False or actual.get("is_combo") is True:
        return None
    expected_code = str(reference.get("ean") or "")
    actual_code = str(actual.get("ean") or "")
    if (
        expected_code
        and actual_code
        and expected_code.zfill(14) != actual_code.zfill(14)
    ):
        return None
    measure = relation(reference.get("presentation"), actual.get("presentation"))
    if measure not in {"EQUIVALENT", "COMPLEMENTARY"}:
        return None
    exact_code = bool(
        expected_code
        and actual_code
        and expected_code.zfill(14) == actual_code.zfill(14)
    )
    if measure == "COMPLEMENTARY" and not exact_code:
        return None
    brand = actual.get("brand") or reference.get("brand")
    if not brand:
        return None
    brand_words = set(words(brand).split())

    def core(name):
        text = MEASURE.sub(" ", words(name))
        text = re.sub(r"\bbag\s+in\s+box\b", " ", text)
        generic = {
            "de",
            "del",
            "con",
            "para",
            "por",
            "en",
            "x",
            "barra",
            "tableta",
            "envase",
            "botella",
            "bolsa",
            "edulcorante",
        }
        if "volume" in dimensions(reference.get("presentation")):
            generic.update({"liquido", "liquida"})
        return set(re.findall(r"[a-z0-9]+", text)) - brand_words - generic

    expected, found = core(reference.get("name")), core(actual.get("name"))
    if not expected or expected != found:
        return None
    if sale_quantity(reference.get("name")) or sale_quantity(actual.get("name")):
        return None
    return {
        "document_id": body.get("id"),
        "document_version": body.get("version"),
        "source_name": reference.get("name"),
        "document_name": actual.get("name"),
        "source_presentation": reference.get("presentation"),
        "document_presentation": actual.get("presentation"),
        "ean_coincides": exact_code,
        "measure_relation": measure,
        "automatic_approval": False,
        "reason": "Nombre y presentación nominales distintos; coincidencias literales para revisión humana, sin vincular por EAN solamente.",
    }
