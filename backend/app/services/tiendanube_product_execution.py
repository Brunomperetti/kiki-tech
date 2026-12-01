"""Execute selected fields in the SAME durable TN_CONTROLLED receipt.

Each write has a committed intent and result. An interrupted/uncertain operation
is never resumed automatically. Known partial success retains IDs and asset IDs.
"""
from copy import deepcopy
from time import monotonic
from sqlalchemy import select, update
from app.database.models import ImportJobRecord
from app.integrations.tiendanube.client import TiendanubeError, TiendanubeVerificationError, TiendanubePreflightError, _id
from app.services.tiendanube_consistency import project_plan, verification
from app.services.tiendanube_product_fields import build_plan, read_options


def execute_plan(db, session, settings, ident, audit, item, client, *, calls):
    from app.services.tiendanube_controlled_submission import (
        _row, _finish, _manual_payload, _manual_review, fingerprint, now,
    )
    pid, vid = audit.get("target_product_id"), audit.get("target_variant_id")
    completed, in_flight = False, False
    started = monotonic()

    def checkpoint(step=None, result=None):
        nonlocal pid, vid
        row = _row(db, ident)
        body = deepcopy(row.diagnostics)
        if step:
            body.setdefault("steps", []).append({**step, "at": now().isoformat()})
        if result:
            body["steps"][-1].update(result)
        if pid:
            body["target_product_id"], body["target_variant_id"] = pid, vid
        changed = db.execute(update(ImportJobRecord).where(ImportJobRecord.id == ident,
            ImportJobRecord.status == "RUNNING", ImportJobRecord.processed == row.processed)
            .values(processed=row.processed + 1, unknown_columns=body))
        if changed.rowcount != 1:
            raise ValueError("El registro cambió; no repetir escrituras")
        db.commit()

    def validate_local():
        if monotonic() - started > 90:
            raise ValueError("Tiempo de envío agotado; revisar pasos completados antes de continuar")
        db.expire_all()
        review = _manual_review(db, session, audit["ecomm_id"])
        if review["blocked"] or review["preview_fingerprint"] != audit["commercial_fingerprint"]:
            raise ValueError("LOCAL_EVIDENCE_CHANGED")
        plan = build_plan(db, session, settings, review["items"][0], audit["operation"],
                          audit["selected_fields"], _manual_payload(review["items"][0]))
        if audit.get("target_snapshot") is not None:
            plan = project_plan(plan, audit["target_snapshot"])
        if fingerprint(plan) != audit["plan_fingerprint"]:
            raise ValueError("LOCAL_EVIDENCE_CHANGED")
        db.rollback()
        return plan

    def write(kind, payload, function):
        nonlocal completed, in_flight
        validate_local()
        checkpoint({"kind": kind, "payload": deepcopy(payload), "state": "SENDING"})
        in_flight = True
        result = function()
        # Any lost DB acknowledgement after this point remains uncertain; no retry.
        completed = True
        return result

    client.before_dispatch = validate_local
    try:
        plan = validate_local()
        if plan["options"]:
            live = read_options(client)
            if any(live[k] != plan["options"][k] for k in ("categories", "locations", "locations_error")):
                raise ValueError("Las categorías o depósitos cambiaron; consultá nuevamente las opciones")
        existing_images = client.product_resource(pid, "images") if pid and plan["images"] else []
        # Uploaded source URLs -> remote IDs, from the same store/identity/target.
        uploaded = {}
        if pid and plan["images"]:
            records = db.scalars(select(ImportJobRecord).where(ImportJobRecord.source == "TN_CONTROLLED",
                ImportJobRecord.unknown_columns["store_id"].as_string() == audit["store_id"],
                ImportJobRecord.unknown_columns["ecomm_id"].as_string() == audit["ecomm_id"],
                ImportJobRecord.unknown_columns["target_product_id"].as_string() == pid).limit(500))
            for record in records:
                for step in record.diagnostics.get("steps", []):
                    if step["kind"] == "image" and step["state"] == "SUCCEEDED":
                        uploaded[step["payload"]["src"]] = step["remote_id"]
        if audit["operation"] == "CREATE_HIDDEN":
            response = write("create", plan["product"], lambda: client.create_hidden_product_payload(plan["product"]))
            variants = response.get("variants")
            if not isinstance(variants, list) or len(variants) != 1 or variants[0].get("sku") != item["sku"]:
                raise TiendanubeError(502, outcome_unknown=True)
            pid, vid = _id(response["id"]), _id(variants[0].get("id"))
            checkpoint(result={"state": "SUCCEEDED", "remote_id": pid})
            in_flight = False
        elif plan["product"]:
            response = write("product", plan["product"], lambda: client.write_resource(pid, "product", plan["product"]))
            checkpoint(result={"state": "SUCCEEDED", "remote_id": str(response["id"])})
            in_flight = False
        if plan["variant"]:
            # Product is restricted to one exact variant by the earlier identity preflight.
            remote_variants = client.product_resource(pid, "variants")
            if len(remote_variants) != 1 or str(remote_variants[0].get("id")) != vid or remote_variants[0].get("sku") != item["sku"]:
                raise ValueError("La variante remota cambió; no se modificó inventario")
            response = write("variant", plan["variant"], lambda: client.write_resource(pid, "variant", plan["variant"], variant_id=vid))
            checkpoint(result={"state": "SUCCEEDED", "remote_id": str(response["id"])})
            in_flight = False
        for image in plan["images"]:
            known = uploaded.get(image["src"])
            if known:
                if not any(str(row.get("id")) == known for row in existing_images):
                    raise ValueError("Una imagen enviada anteriormente ya no está: revisá la tienda antes de volver a cargarla")
                checkpoint({"kind": "image", "payload": image, "state": "SKIPPED_ALREADY_PRESENT", "remote_id": known})
                continue
            same = next((row for row in existing_images if row.get("src") == image["src"]), None)
            if same:
                checkpoint({"kind": "image", "payload": image, "state": "SKIPPED_ALREADY_PRESENT", "remote_id": _id(same["id"])})
                continue
            # Append; never reorder or remove previous images.
            payload = {**image, "position": len(existing_images) + 1}
            response = write("image", payload, lambda: client.write_resource(pid, "image", payload))
            checkpoint(result={"state": "SUCCEEDED", "remote_id": str(response["id"])})
            in_flight = False
            existing_images.append(response)
        try:
            current = client.get_product(pid)
            checked = verification(current, plan, vid)
            try:
                validate_local()
            except ValueError:
                checked["state"]="MISMATCH"
                checked["mismatches"].append("local_evidence")
        except Exception:
            checked = {"state": "PENDING_VERIFICATION", "product_id": pid,
                       "mismatches": [], "conditional_writes_supported": False}
        return _finish(db, ident, "SUCCEEDED", calls=calls(), verification=checked)
    except Exception as exc:
        db.rollback()
        if isinstance(exc, TiendanubePreflightError):
            if in_flight:
                checkpoint(result={"state":"BLOCKED"})
            return _finish(db, ident, "PARTIAL" if completed else "BLOCKED",
                           error_code="REMOTE_PREFLIGHT_CHANGED", calls=calls())
        if isinstance(exc, TiendanubeVerificationError):
            if audit["operation"] == "CREATE_HIDDEN" and not pid:
                pid = _id(exc.response.get("id"))
                variants = exc.response.get("variants") or []
                vid = _id(variants[0].get("id")) if len(variants) == 1 else None
            checkpoint(result={"state": "SUCCEEDED", "verification": exc.verification["state"], "remote_id": str(exc.response["id"])})
            return _finish(db, ident, "PARTIAL", error_code=exc.verification["state"],
                           calls=calls(), verification=exc.verification)
        unknown = in_flight and (not isinstance(exc, TiendanubeError) or exc.outcome_unknown or exc.status_code >= 500)
        state = "UNKNOWN" if unknown else "PARTIAL" if completed else "FAILED" if in_flight else "BLOCKED"
        if in_flight:
            try:
                checkpoint(result={"state": "UNKNOWN" if unknown else "FAILED"})
            except Exception:
                db.rollback()  # A durable SENDING intent still prevents automatic replay.
        code = ("PROVIDER_OUTCOME_UNKNOWN" if unknown else f"PROVIDER_HTTP_{exc.status_code}"
                if isinstance(exc, TiendanubeError) else "SELECTED_FIELDS_REVIEW_REQUIRED")
        return _finish(db, ident, state, error_code=code, calls=calls())
