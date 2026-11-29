"""Tiendanube 2025-03 contracts supplied/verified externally by the operator.

Channel-only values remain in the existing editor JSON/version history.
No prices/stock are inferred from a stale master capture. No new persistence.
"""
from decimal import Decimal, InvalidOperation
from copy import deepcopy
from datetime import datetime, timezone, timedelta
from sqlalchemy import select
from app.database.models import CatalogSnapshot, ImportJobRecord
from app.integrations.tiendanube.client import TiendanubeError, _id

PRODUCT = {"name", "description", "brand", "categories", "tags", "seo_title", "seo_description", "video_url"}
VARIANT = {"sku", "barcode", "price", "promotional_price", "stock", "weight", "width", "height", "depth"}
CHOICES = PRODUCT | VARIANT | {"images", "visibility"}
OPTION_SOURCE = "TN_PRODUCT_OPTIONS"


def attributes(fields):
    return deepcopy(fields.get("tiendanube", {}))


def number(value, key, *, positive=False):
    try:
        if not isinstance(value, str) or len(value) > 20:
            raise ValueError
        parsed = Decimal(value)
        if not parsed.is_finite() or parsed < 0 or parsed > 100000000 or (positive and parsed == 0):
            raise ValueError
        if parsed.as_tuple().exponent < -3:
            raise ValueError
    except (InvalidOperation, ValueError):
        raise ValueError(f"{key}: indicá un valor decimal válido, sin unidades ni separadores de miles") from None
    return format(parsed, "f")


def option_snapshot(db, store):
    row = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == OPTION_SOURCE))
    data = row.payload[0] if row and row.payload else None
    if not data or data.get("store_id") != store:
        raise ValueError("Consultá las categorías y depósitos reales de esta tienda desde la ficha")
    at = datetime.fromisoformat(data["captured_at"])
    if not timedelta(0) <= datetime.now(timezone.utc) - at <= timedelta(hours=24):
        raise ValueError("Las categorías y depósitos consultados vencieron; actualizalos explícitamente")
    return data


def read_options(client):
    categories = client.list_resource("categories")
    normalized = []
    for row in categories:
        ident = int(_id(row.get("id")))
        name = row.get("name")
        name = name.get("es") if isinstance(name, dict) else name
        parent = row.get("parent")
        if isinstance(parent, dict):
            parent = parent.get("id")
        if not isinstance(name, str) or not name.strip() or len(name) > 500:
            raise ValueError("Categoría sin nombre verificable")
        normalized.append({"id": ident, "name": name, "parent": int(_id(parent)) if parent else None})
    if len({x["id"] for x in normalized}) != len(normalized):
        raise ValueError("Categorías repetidas entre páginas; no se guardó la consulta")
    locations, error = [], None
    try:
        locations = client.list_resource("locations")
        normalized_locations = []
        for row in locations:
            ident = row.get("id")
            if not isinstance(ident, (str, int)) or isinstance(ident, bool) or not str(ident).strip():
                raise ValueError("Identidad de depósito inválida")
            name = row.get("name")
            if isinstance(name, dict):
                name = next((name[key] for key in ("es_AR", "es", "pt_BR", "en_US")
                             if isinstance(name.get(key), str) and name[key].strip()), None)
            normalized_locations.append({"id": str(ident), "name": (name if isinstance(name, str) and name.strip() else str(ident))[:180]})
        locations = normalized_locations
        if not locations or any(len(x["id"]) > 120 for x in locations) or len({x["id"] for x in locations}) != len(locations):
            raise ValueError("Lista de depósitos vacía o incompatible")
    except TiendanubeError as exc:
        locations, error = [], f"Tiendanube respondió HTTP {exc.status_code} al consultar depósitos. Stock bloqueado; las categorías siguen disponibles."
        if exc.status_code in (401, 403):
            error += " Revisá la autorización de lectura de depósitos (read_locations)."
    except (ValueError, TypeError, KeyError):
        locations, error = [], "La lista de depósitos recibida no es verificable. Stock bloqueado; las categorías siguen disponibles."
    return {"categories": normalized, "locations": locations, "locations_error": error}


def refresh_options(db, settings, transport=None):
    from app.services.tiendanube_controlled_submission import _read_enabled, TiendanubeClient
    store = _read_enabled(settings)
    if not settings.kiki_v2_writes_enabled:
        raise PermissionError("Actualización interna de opciones deshabilitada")
    client = TiendanubeClient(store, settings.tiendanube_access_token.get_secret_value(),
        user_agent=settings.tiendanube_user_agent, transport=transport)
    data = {**read_options(client), "store_id": store, "captured_at": datetime.now(timezone.utc).isoformat()}
    row = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == OPTION_SOURCE).with_for_update())
    if row:
        row.payload = [data]
    else:
        db.add(CatalogSnapshot(source=OPTION_SOURCE, payload=[data]))
    db.commit()
    return data


def linked_products(db, store, ident):
    rows = db.scalars(select(ImportJobRecord).where(ImportJobRecord.source == "TN_CONTROLLED",
        ImportJobRecord.unknown_columns["store_id"].as_string() == store,
        ImportJobRecord.unknown_columns["ecomm_id"].as_string() == ident,
        ImportJobRecord.status.in_(["SUCCEEDED", "PARTIAL"])).order_by(ImportJobRecord.id.desc()).limit(100))
    result = {}
    for row in rows:
        data = row.diagnostics
        if data.get("target_product_id") and data.get("target_variant_id"):
            result.setdefault(data["target_product_id"], {"product_id": data["target_product_id"], "variant_id": data["target_variant_id"]})
    from .tiendanube_native_link import verified_native_links
    for link in verified_native_links(db, store, ident):
        result.setdefault(link["product_id"], link)
    return list(result.values())


def media_plan(db, session, item, selected):
    resources = item["commercial_fields"].get("media", [])
    chosen = [r for r in resources if (r["kind"] == "IMAGE" and "images" in selected) or (r["kind"] == "VIDEO" and "video_url" in selected)]
    if not chosen:
        return [], None, []
    from sqlalchemy import inspect
    from app.services.documental.storage import Control, Dossier, Document
    schema = inspect(db.get_bind())
    if any(not schema.has_table(model.__tablename__) for model in (Control, Dossier, Document)):
        raise ValueError("No está disponible la persistencia de permisos multimedia; desmarcá recursos o solicitá habilitación")
    if db.get(Dossier, item["ecomm_id"]) is None:
        raise ValueError("Falta un permiso multimedia registrado para esta variante")
    from app.services.documental.research import Research
    from app.services.documental.media_rights import media_grant_current, latest_media_rights
    try:
        research = Research(db, session)
        dossier = research.dossier(item["ecomm_id"])
    except (ValueError, RuntimeError):
        raise ValueError("No se pudo comprobar el permiso multimedia de esta variante; revisá sus evidencias o desmarcá multimedia") from None
    images, video, rights = [], None, []
    for resource in chosen:
        if not media_grant_current(research, dossier, resource):
            raise ValueError("Un recurso seleccionado carece de permiso vigente para esta variante; revisá permisos o desmarcá multimedia")
        rights.append(deepcopy(latest_media_rights(dossier, resource["kind"], resource["url"])))
        if resource["kind"] == "IMAGE":
            if len(images) >= 10 or any(i["src"] == resource["url"] for i in images):
                raise ValueError("Seleccioná hasta 10 imágenes únicas autorizadas")
            images.append({"src": resource["url"], "position": len(images) + 1, "seo": {"es": {"alt": resource["alt"]}}})
        elif video is not None:
            raise ValueError("La API admite un video externo: conservá un único video autorizado para este envío")
        else:
            video = resource["url"]
    return images, video, rights


def build_plan(db, session, settings, item, operation, selected, base_payload):
    if not isinstance(selected, list) or not selected or len(selected) != len(set(selected)) or set(selected) - CHOICES:
        raise ValueError("Seleccioná campos compatibles para el envío, sin repeticiones")
    fields = item["commercial_fields"]
    extra = attributes(fields)
    product = {k: deepcopy(v) for k, v in base_payload.items() if k in selected and k in PRODUCT}
    variant = {}
    if "sku" in selected:
        variant["sku"] = item["sku"]
    if "barcode" in selected and item.get("gtin_original"):
        variant["barcode"] = item["gtin_original"]
    for key in ("price", "promotional_price", "weight", "width", "height", "depth"):
        if key in selected and extra.get(key):
            variant[key] = number(extra[key], key, positive=key in {"price", "promotional_price"})
    if any(k in variant for k in ("price", "promotional_price")) and len(extra.get("price_authority", "")) < 20:
        raise ValueError("Precio: registrá la fuente autorizada y confirmá que no lo administra otra integración (mínimo 20 caracteres)")
    if "promotional_price" in variant and ("price" not in variant or Decimal(variant["promotional_price"]) >= Decimal(variant["price"])):
        raise ValueError("El precio promocional requiere precio de venta explícito y debe ser menor")
    options = None
    if "categories" in selected and extra.get("categories"):
        ids = [int(_id(v.strip())) for v in extra["categories"].split(",")]
        if len(ids) > 10 or len(ids) != len(set(ids)):
            raise ValueError("Seleccioná hasta 10 categorías distintas")
        options = option_snapshot(db, str(settings.tiendanube_store_id))
        if set(ids) - {x["id"] for x in options["categories"]}:
            raise ValueError("La categoría no pertenece a las opciones reales consultadas")
        product["categories"] = ids
    if "categories" in selected and not extra.get("categories") and extra.get("clear_categories") == "SI" and operation == "UPDATE_CONTENT":
        product["categories"] = []
    # Otherwise empty categories are omitted; no accidental replacement.
    if "tags" in selected and extra.get("tags"):
        product["tags"] = extra["tags"]
    if "seo_title" in product and len(product["seo_title"]["es"]) > 70:
        raise ValueError("Tiendanube admite como máximo 70 caracteres de título SEO")
    if "stock" in selected and extra.get("stock"):
        value = extra["stock"]
        if not value.isascii() or not value.isdigit() or len(value) > 8 or len(extra.get("stock_authority", "")) < 20:
            raise ValueError("Stock: cantidad entera y fuente/autorización explícita son obligatorias; no se usa stock infinito ni capturas como autorización")
        options = option_snapshot(db, str(settings.tiendanube_store_id))
        if options.get("locations_error") or not options["locations"]:
            raise ValueError("Stock bloqueado hasta verificar depósitos reales")
        if len(options["locations"]) > 1:
            location = extra.get("location_id")
            if location not in {x["id"] for x in options["locations"]}:
                raise ValueError("Seleccioná el depósito real autorizado para este stock")
            variant["inventory_levels"] = [{"location_id": location, "stock": int(value)}]
        else:
            variant["stock"] = int(value)
    images, video, rights = media_plan(db, session, item, selected)
    if video:
        product["video_url"] = video
    visibility = None
    if operation == "CREATE_HIDDEN":
        product["name"] = deepcopy(base_payload["name"])
        product["published"] = False
        # Creation retains its proven variant identity primitive. Additional
        # variant data go through the exact individual-variant endpoint later.
        product["variants"] = [{"sku": item["sku"]}]
        if "barcode" in selected and item.get("gtin_original"):
            product["variants"][0]["barcode"] = item["gtin_original"]
        variant.pop("sku", None)
        variant.pop("barcode", None)
    elif "visibility" in selected and extra.get("visibility"):
        visibility = extra["visibility"]
        if visibility not in {"hidden", "unlisted", "visible"}:
            raise ValueError("Visibilidad inválida")
        if visibility == "visible" and ("price" not in variant or not any(k in variant for k in ("stock", "inventory_levels")) or int(extra["stock"]) <= 0):
            raise ValueError("Publicar requiere precio positivo y stock positivo autorizados en este envío")
    return {"product": product, "variant": variant, "images": images, "visibility": visibility,
            "references": {"categories": [x for x in (options or {}).get("categories", []) if x["id"] in product.get("categories", [])],
                           "locations": (options or {}).get("locations", [])},
            "options": options, "rights": rights,
            "authority": {k: extra.get(k) for k in ("price_authority", "stock_authority")},
            "missing_optional": sorted(k for k in selected if k not in product and k not in variant and k not in {"images", "visibility"} and not (operation == "CREATE_HIDDEN" and k in {"sku", "barcode"} and (k == "sku" or item.get("gtin_original"))) and not (k == "stock" and "inventory_levels" in variant))}
