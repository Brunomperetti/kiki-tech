"""Literal retail measures: compatibility is not proof of product identity."""

import re
import unicodedata
from decimal import Decimal


def words(value):
    return (
        unicodedata.normalize("NFKD", str(value or "").replace("×", "x"))
        .encode("ascii", "ignore")
        .decode()
        .casefold()
    )


MEASURE = re.compile(
    r"(?<![\w.,])(\d{1,6}(?:[.,]\d{1,3})?)\s*(kilogramos?|kg|gramos?|grs?|g|mililitros?|ml|cc|litros?|lts?|l|sobres?|capsulas?|caps?|comprimidos?|tabletas?|unidades?)\b"
)


def dimensions(value):
    result = {}
    for number, unit in MEASURE.findall(words(value)):
        quantity = Decimal(number.replace(",", "."))
        if quantity <= 0:
            continue
        if unit in {"kg", "kilogramo", "kilogramos"}:
            kind, scale = "mass", 1000
        elif unit in {"g", "gr", "grs", "gramo", "gramos"}:
            kind, scale = "mass", 1
        elif unit in {"l", "lt", "lts", "litro", "litros"}:
            kind, scale = "volume", 1000
        elif unit in {"ml", "cc", "mililitro", "mililitros"}:
            kind, scale = "volume", 1
        else:
            kind = "count:" + ("capsula" if unit.startswith("cap") else unit.rstrip("s"))
            scale = 1
        result.setdefault(kind, set()).add(quantity * scale)
    return result


def sale_quantities(value):
    text = words(value)
    # Bag in Box is a container, never a multipack merely because of "box".
    found = re.findall(
        r"\b(?:pack|combo|kit)\s*(?:de\s*)?x?\s*(\d+)\b|(?<![\w.,])(\d+)\s*x\s*\d+(?:[.,]\d+)?\s*(?:kilogramos?|kg|gramos?|grs?|g|mililitros?|ml|cc|litros?|lts?|l|sobres?|capsulas?|comprimidos?|tabletas?|unidades?)\b",
        text,
    )
    return {int(a or b) for a, b in found if int(a or b) > 1}


def sale_quantity(value):
    values = sale_quantities(value)
    return next(iter(values)) if len(values) == 1 else None


def relation(left, right):
    if words(left).strip() == words(right).strip():
        return "EQUIVALENT"
    a, b = dimensions(left), dimensions(right)
    qa, qb = sale_quantities(left), sale_quantities(right)
    if len(qa) > 1 or len(qb) > 1 or qa != qb:
        return "CONFLICT"
    shared = set(a) & set(b)
    if any(a[k] != b[k] for k in shared):
        return "CONFLICT"
    if a and b and all(len(v) == 1 for v in [*a.values(), *b.values()]):
        return "EQUIVALENT" if shared and set(a) == set(b) else "COMPLEMENTARY"
    return "UNKNOWN"


def compatible(field, a, b):
    if field.startswith("nutrition.") and a.get("basis") != b.get("basis"):
        return False
    if (a["value"], a.get("unit")) == (b["value"], b.get("unit")):
        return True
    if field not in {"presentation", "net_weight"}:
        return False
    left = str(a["value"]) + " " + str(a.get("unit") or "")
    right = str(b["value"]) + " " + str(b.get("unit") or "")
    return relation(left, right) in {"EQUIVALENT", "COMPLEMENTARY"}
