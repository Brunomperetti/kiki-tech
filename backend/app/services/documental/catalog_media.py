"""Bounded discovery from existing exact-variant captures; never fetch/grant."""

from urllib.parse import urlsplit, parse_qsl
from .media_rights import safe_media_url


def public_resource(value):
    if not safe_media_url(value):
        return False
    # Signed/private resource references must not leak through diagnostics/UI.
    return not any(
        k.casefold()
        in {
            "token",
            "access_token",
            "api_key",
            "apikey",
            "signature",
            "authorization",
            "password",
            "sig",
            "auth",
            "key",
            "x-amz-signature",
            "x-amz-credential",
            "x-amz-security-token",
        }
        for k, _ in parse_qsl(urlsplit(value).query)
        + parse_qsl(urlsplit(value).fragment)
    )


def variant_resources(variant):
    """Only explicit variant fields, never inherit a parent's image for packs."""
    result = []
    images = variant.get("images")
    for image in images[:20] if isinstance(images, list) else []:
        url = (
            image
            if isinstance(image, str)
            else image.get("url") or image.get("src")
            if isinstance(image, dict)
            else None
        )
        if public_resource(url) and not any(r["url"] == url for r in result):
            result.append(
                {
                    "url": url,
                    "kind": "IMAGE",
                    "source_field": "variant.images",
                    "authorization": "PENDING_PERMISSION",
                }
            )
    video = variant.get("video_url")
    if public_resource(video):
        result.append(
            {
                "url": video,
                "kind": "VIDEO",
                "source_field": "variant.video_url",
                "authorization": "PENDING_PERMISSION",
            }
        )
    return result


def captured_candidates(db, case, source=None):
    from app.services.tiendanube_product_fields import linked_products
    from app.core.config import get_settings
    from app.database.models import CatalogSnapshot
    from sqlalchemy import select

    source = source or {}
    rows = source_candidates(source, case.ecomm_id)
    store = str(getattr(get_settings(), "tiendanube_store_id", "") or "")
    links = linked_products(db, store, case.ecomm_id) if store else []
    for link in links[:5]:
        capture = db.scalar(
            select(CatalogSnapshot).where(
                CatalogSnapshot.source == f"TN_DETAIL:{store}:{link['product_id']}"
            )
        )
        data = capture.payload[0] if capture and capture.payload else {}
        product = data.get("product", {})
        variants = product.get("variants", [])
        if (
            data.get("ecomm_id") != case.ecomm_id
            or str(product.get("id")) != str(link["product_id"])
            or len(variants) != 1
            or str(variants[0].get("id")) != str(link["variant_id"])
        ):
            continue
        for media in variant_resources(
            {"images": product.get("images"), "video_url": product.get("video_url")}
        ):
            rows.append(
                {
                    **media,
                    "ecomm_id": case.ecomm_id,
                    "origin": "TN_VERIFIED_LINK_CAPTURE",
                    "source_url": f"https://api.tiendanube.com/2025-03/{store}/products/{link['product_id']}",
                    "alt": source.get("product_name", ""),
                    "presentation": source.get("variant_description"),
                    "captured_at": data.get("captured_at"),
                }
            )
    return [
        {
            **r,
            "authorization": "PENDING_PERMISSION",
            "document_id": None,
            "document_version": None,
            "identity_status": "EXACT_VARIANT_CAPTURE_NOT_MANUFACTURER_VERIFICATION",
            "blockers": [
                "Recurso de captura vinculada; falta autorización comercial documentada y vigente"
            ],
        }
        for r in rows
    ][:30]


def source_candidates(source, eid):
    resources = source.get("catalog_media")
    resources = resources if isinstance(resources, list) else []
    return [
        {
            **media,
            "ecomm_id": eid,
            "origin": "ECOMM_VARIANT_CAPTURE",
            "source_url": "https://admin.ecomm-app.com/api/v3/public/inventario/productos",
            "alt": source.get("product_name", ""),
            "presentation": source.get("variant_description"),
            "captured_at": source.get("captured_at"),
            "document_id": None,
            "document_version": None,
            "authorization": "PENDING_PERMISSION",
            "identity_status": "EXACT_VARIANT_CAPTURE_NOT_MANUFACTURER_VERIFICATION",
            "blockers": [
                "Falta autorización comercial documentada para el recurso de esta variante"
            ],
        }
        for media in resources[:20]
        if isinstance(media, dict)
        and media.get("kind") in {"IMAGE", "VIDEO"}
        and public_resource(media.get("url"))
    ]
