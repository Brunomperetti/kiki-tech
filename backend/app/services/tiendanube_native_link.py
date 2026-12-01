"""Reuse the existing linkage-decision table for exact API-capture attestations.

A candidate is never a link. Current capture/identity pins plus human checks are
required; the dispatch service still rereads and validates the remote variant.
"""

from copy import deepcopy
from datetime import datetime, timezone
from sqlalchemy import select
from app.database.models import TiendanubeMatchDecision
from app.services.documental.storage import digest

PROFILE = "TN_API_VARIANT_REVIEW_V1"
CHECKS = {"name", "brand", "presentation", "quantity", "sale_type", "codes"}


def _state(db, settings, eid):
    from .tiendanube_controlled_submission import (
        _capture,
        _manual_review,
        _matches,
        _target_conflicts,
    )

    store = str(settings.tiendanube_store_id)
    capture = _capture(db, store)
    # No approval or provider request. The same strict source identity and
    # duplicate-code checks as actual sending are used for candidate review.
    item = _manual_review(db, None, eid)["items"][0]
    matches = _matches(
        capture["rows"],
        item["sku"],
        item.get("gtin_original"),
        item["commercial_fields"].get("title"),
    )
    rows = []
    for row in matches[:10]:
        problems = [*item["blockers"], *_target_conflicts(item, row)]
        if (
            item.get("source_is_combo") is not False
            or item.get("source_parent_is_combo") is not False
        ):
            problems.append(
                "Se necesita condición de unidad individual explícita en la variante API; pack o tipo desconocido pendiente de revisión"
            )
        if (
            len(matches) != 1
            or sum(r["product_id"] == row["product_id"] for r in capture["rows"]) != 1
        ):
            problems.append(
                "Varios candidatos o un producto con varias variantes requieren conciliación específica"
            )
        if row["sku"].strip().casefold() != item["sku"].strip().casefold():
            problems.append("SKU distinto; no se vincula solamente por EAN o título")
        from .ecomm_api_product_workspace_service import EcommApiProductWorkspace

        source = EcommApiProductWorkspace(db).get(eid)["source"]
        identity = {
            key: source.get(key)
            for key in (
                "ecomm_id",
                "sku",
                "gtin_raw",
                "barcode",
                "is_combo",
                "parent_is_combo",
                "product_name",
                "variant_description",
            )
        }
        identity["brand"] = item["commercial_fields"].get("brand")
        pin = digest(
            {
                "source": identity,
                "row": row,
                "captured_at": capture["captured_at"],
                "store": store,
            }
        )
        rows.append(
            {
                "product_id": str(row["product_id"]),
                "variant_id": str(row["variant_id"]),
                "evidence": deepcopy(row),
                "captured_at": capture["captured_at"],
                "fingerprint": pin,
                "blockers": problems,
                "can_review": not problems,
            }
        )
    return rows


def native_candidates(db, settings, eid):
    try:
        return {
            "items": _state(db, settings, eid),
            "publication_currently_confirmed": False,
        }
    except ValueError as exc:
        return {
            "items": [],
            "reason": str(exc),
            "publication_currently_confirmed": False,
        }


def approve_link(db, session, settings, eid, pid, vid, fingerprint, checks, reason):
    if (
        type(getattr(session, "id", None)) is not int
        or len(reason.strip()) < 20
        or set(checks) != CHECKS
    ):
        raise ValueError("Revisión humana completa de identidad y motivo requeridos")
    from app.database.models import CatalogSnapshot

    # Lock the existing capture row, including the first decision whose row does
    # not yet exist. No documentary tables needed for a manual API attestation.
    db.scalar(
        select(CatalogSnapshot)
        .where(CatalogSnapshot.source == "TIENDANUBE_API")
        .with_for_update()
    )
    candidate = next(
        (
            c
            for c in _state(db, settings, eid)
            if c["product_id"] == pid and c["variant_id"] == vid
        ),
        None,
    )
    if (
        not candidate
        or candidate["fingerprint"] != fingerprint
        or not candidate["can_review"]
    ):
        raise ValueError(
            "Cambió la captura o existe ambigüedad; no se vinculó el producto"
        )
    key = f"{PROFILE}:{settings.tiendanube_store_id}:{pid}:{vid}"
    row = db.scalar(
        select(TiendanubeMatchDecision)
        .where(TiendanubeMatchDecision.source_key == key)
        .with_for_update()
    )
    if row and row.target_ecomm_id != eid:
        raise ValueError("El destino ya fue revisado para otra variante")
    event = {
        "decision": "APPROVED",
        "actor": f"session:{session.id}",
        "reason": reason.strip(),
        "checks": sorted(checks),
        "at": datetime.now(timezone.utc).isoformat(),
        "fingerprint": fingerprint,
    }
    if row is None:
        row = TiendanubeMatchDecision(source_key=key, history=[])
        db.add(row)
    row.status, row.target_ecomm_id = "APPROVED", eid
    row.source_snapshot = {
        "profile": PROFILE,
        "store_id": str(settings.tiendanube_store_id),
        "fingerprint": fingerprint,
        **candidate,
    }
    row.target_snapshot = {"ecomm_id": eid, "product_id": pid, "variant_id": vid}
    row.note = reason.strip()
    row.history = [*(row.history or []), event]
    db.commit()
    return candidate


def verified_native_links(db, store, eid):
    from types import SimpleNamespace

    settings = SimpleNamespace(tiendanube_store_id=store)
    candidates = native_candidates(db, settings, eid)["items"]
    if not candidates:
        return []
    records = db.scalars(
        select(TiendanubeMatchDecision).where(
            TiendanubeMatchDecision.target_ecomm_id == eid,
            TiendanubeMatchDecision.status == "APPROVED",
            TiendanubeMatchDecision.source_key.like(PROFILE + ":" + store + ":%"),
        )
    )
    links = []
    for row in records:
        for candidate in candidates:
            if (
                candidate["can_review"]
                and candidate["fingerprint"] == row.source_snapshot.get("fingerprint")
                and row.source_snapshot.get("profile") == PROFILE
                and row.source_snapshot.get("store_id") == store
                and row.target_snapshot
                == {
                    "ecomm_id": eid,
                    "product_id": candidate["product_id"],
                    "variant_id": candidate["variant_id"],
                }
            ):
                links.append(
                    {
                        "product_id": candidate["product_id"],
                        "variant_id": candidate["variant_id"],
                    }
                )
    return links


def capture_product_detail(db, session, settings, eid, *, transport=None):
    from .tiendanube_product_fields import linked_products
    from .tiendanube_controlled_submission import _read_enabled, TiendanubeClient
    store = _read_enabled(settings)
    targets = linked_products(db, store, eid)
    if len(targets) != 1:
        raise ValueError(
            "Se necesita un vínculo único verificado antes de consultar el destino"
        )
    target = targets[0]
    client = TiendanubeClient(
        store,
        settings.tiendanube_access_token.get_secret_value(),
        user_agent=settings.tiendanube_user_agent,
        transport=transport,
    )
    remote = client.get_product(target["product_id"])
    return _store_product_detail(db,store,eid,target["product_id"],remote)


def _store_product_detail(db,store,eid,product_id,remote,*,commit=True,submission_id=None):
    """Same bounded detail cache, also reusable for an already verified readback."""
    from app.database.models import CatalogSnapshot
    from app.integrations.tiendanube.client import _id
    product_id=_id(product_id)
    if not isinstance(remote,dict) or str(remote.get("id"))!=product_id:
        raise ValueError("La lectura no corresponde al destino exacto")
    allowed = {
        "id",
        "name",
        "description",
        "brand",
        "categories",
        "tags",
        "seo_title",
        "seo_description",
        "video_url",
        "published",
        "visibility",
        "variants",
        "images",
    }
    product = {k: deepcopy(v) for k, v in remote.items() if k in allowed}
    # No arbitrary provider body retained; only the established product contract.
    if "variants" in product:
        keys = {
            "id",
            "sku",
            "barcode",
            "price",
            "promotional_price",
            "stock",
            "inventory_levels",
            "weight",
            "width",
            "height",
            "depth",
        }
        if not isinstance(product["variants"],list) or len(product["variants"])>100 or any(not isinstance(r,dict) for r in product["variants"]):
            raise ValueError("Variantes de la lectura no verificables")
        product["variants"] = [
            {k: v for k, v in r.items() if k in keys} for r in product["variants"][:100]
        ]
    import json

    if len(json.dumps(product).encode()) > 1024 * 1024:
        raise ValueError("Producto remoto excede el límite de comparación")
    source = "TN_DETAIL:" + store + ":" + product_id
    row = db.scalar(
        select(CatalogSnapshot)
        .where(CatalogSnapshot.source == source)
        .with_for_update()
    )
    data = {
        "store_id": store,
        "ecomm_id": eid,
        "product": product,
        "captured_at": datetime.now(timezone.utc).isoformat(),
    }
    if submission_id is not None:
        data.update(verified_submission_id=submission_id,independent_manufacturer_evidence=False)
    if row and row.payload and str(row.payload[0].get("ecomm_id"))!=str(eid):
        raise ValueError("La captura de detalle pertenece a otra identidad")
    if row:
        row.payload = [data]
    else:
        db.add(CatalogSnapshot(source=source, payload=[data]))
    if commit:
        db.commit()
    return data
