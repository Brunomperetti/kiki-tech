"""Fail-closed hidden-only policy and exact, inspectable channel consistency."""

from copy import deepcopy
from html import unescape
from html.parser import HTMLParser
import re
import unicodedata


def hidden(product):
    # published=false alone cannot distinguish unlisted from hidden.
    return (
        isinstance(product, dict)
        and product.get("visibility") == "hidden"
        and product.get("published") is not True
    )


def require_hidden(product):
    if not hidden(product):
        raise ValueError(
            "Bloqueado: producto visible, no listado o visibilidad desconocida"
        )


def merge_tags(existing, proposed):
    if not isinstance(existing, str) or not isinstance(proposed, str):
        raise ValueError("Tags remotos o propuestos no verificables")
    result, seen = [], set()
    for raw in (existing + "," + proposed).split(","):
        value = " ".join(raw.split())
        key = unicodedata.normalize("NFKC", value).casefold()
        if value and key not in seen:
            result.append(value)
            seen.add(key)
    combined = ", ".join(result)
    if len(combined) > 1000:
        raise ValueError("Tags combinados exceden el límite editorial; revisalos")
    return combined


def remote_pin(product):
    # Keep identity, all commercial content and concurrency markers. Unselected
    # inventory values are not copied into a write, but changes invalidate review.
    return {
        k: deepcopy(product.get(k))
        for k in (
            "id",
            "variants",
            "images",
            "visibility",
            "published",
            "name",
            "description",
            "brand",
            "categories",
            "tags",
            "seo_title",
            "seo_description",
            "video_url",
            "updated_at",
        )
        if k in product
    }


def project_plan(plan, remote):
    result = deepcopy(plan)
    if "tags" in result["product"]:
        if not isinstance(remote.get("tags"), str):
            proposed = result["product"].pop("tags")
            result["missing_optional"] = sorted(
                set([*result.get("missing_optional", []), "tags"])
            )
            result["tag_review"] = {
                "state": "REMOTE_TAGS_UNAVAILABLE",
                "proposed": proposed,
            }
        else:
            result["product"]["tags"] = merge_tags(
                remote["tags"], result["product"]["tags"]
            )
    return result


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.unsafe = False

    def handle_starttag(self, tag, attrs):
        if tag in {
            "script",
            "style",
            "iframe",
            "img",
            "video",
            "svg",
            "object",
            "form",
            "input",
            "link",
            "meta",
        } or any(
            k.lower().startswith("on")
            or (
                k in {"href", "src"}
                and str(v).strip().lower().startswith("javascript:")
            )
            for k, v in attrs
        ):
            self.unsafe = True
        if tag in {"br", "p", "div", "li"}:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in {"p", "div", "li"}:
            self.parts.append(" ")

    def handle_data(self, data):
        self.parts.append(data)


def equivalent(expected, actual, key):
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            equivalent(v, actual.get(k), key) for k, v in expected.items()
        )
    if key == "description" and isinstance(expected, str) and isinstance(actual, str):

        def text(value):
            parser = _Text()
            parser.feed(value)
            return (
                None
                if parser.unsafe
                else " ".join(unescape("".join(parser.parts)).split())
            )

        left, right = text(expected), text(actual)
        return left is not None and right is not None and left == right
    if key == "categories":

        def ids(value):
            return (
                sorted(
                    str(v.get("id")) if isinstance(v, dict) else str(v) for v in value
                )
                if isinstance(value, list)
                else None
            )

        return ids(expected) == ids(actual)
    if key == "tags":
        return (
            isinstance(actual, str)
            and merge_tags("", expected).casefold() == merge_tags("", actual).casefold()
        )
    if key in {"price", "promotional_price", "weight", "width", "height", "depth"}:
        from decimal import Decimal, InvalidOperation

        try:
            return Decimal(str(expected)) == Decimal(str(actual))
        except InvalidOperation:
            return False
    if isinstance(expected, str) and isinstance(actual, str):
        return (
            re.sub(r"\s+", " ", expected).strip() == re.sub(r"\s+", " ", actual).strip()
        )
    return expected == actual


def verification(product, plan, variant_id=None):
    mismatches, missing = [], []
    if not hidden(product):
        if (
            product.get("visibility") in {"visible", "unlisted"}
            or product.get("published") is True
        ):
            mismatches.append("visibility")
        else:
            missing.append("visibility")

    def compare_value(key, expected, actual, prefix=""):
        label = prefix + key
        if key not in actual or (
            isinstance(expected, dict)
            and isinstance(actual.get(key), dict)
            and set(expected) - set(actual[key])
        ):
            missing.append(label)
        elif not equivalent(expected, actual[key], key):
            mismatches.append(label)

    for key, value in plan["product"].items():
        if key not in {"published", "visibility", "variants"}:
            compare_value(key, value, product)
    expected_variant = {
        **((plan["product"].get("variants") or [{}])[0]),
        **plan.get("variant", {}),
    }
    variants = product.get("variants")
    variant = (
        next(
            (
                v
                for v in variants
                if isinstance(v, dict) and str(v.get("id")) == str(variant_id)
            ),
            None,
        )
        if isinstance(variants, list)
        else None
    )
    if expected_variant or variant_id is not None:
        if not isinstance(variants, list) or any(
            not isinstance(v, dict) for v in variants
        ):
            missing.append("variant")
        elif variant is None or len(variants) != 1:
            mismatches.append("variant")
        else:
            for key, value in expected_variant.items():
                compare_value(key, value, variant, "variant.")
    return {
        "state": "MISMATCH"
        if mismatches
        else "PENDING_VERIFICATION"
        if missing
        else "SUCCEEDED_VERIFIED",
        "mismatches": mismatches,
        "missing_fields": missing,
        "product_id": str(product.get("id")),
        "visibility": product.get("visibility"),
        "actual": remote_pin(product),
        "conditional_writes_supported": False,
    }


def projection_gaps(fields):
    """Explain omissions; never append unselected facts during dispatch."""
    text = " ".join(
        (str(fields.get("title") or "") + " " + str(fields.get("description") or ""))
        .casefold()
        .split()
    )
    result = []
    rows = [("Presentación", fields.get("presentation", ""))]
    rows.extend(
        ("Detalle", line) for line in str(fields.get("details") or "").splitlines()
    )
    rows.extend(
        (str(a.get("name", "Atributo")), str(a.get("value", "")))
        for a in fields.get("attributes", [])
        if isinstance(a, dict)
    )
    seen = set()
    for label, value in rows:
        value = str(value).strip()
        token = " ".join(value.rstrip(".").casefold().split())
        if token and token not in text and token not in seen:
            result.append(
                {
                    "field": label,
                    "value": value,
                    "reason": "No incluido en el título ni en la descripción aprobada; no se agregará durante el envío",
                }
            )
            seen.add(token)
    return result
