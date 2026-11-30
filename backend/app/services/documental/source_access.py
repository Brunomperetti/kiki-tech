"""Versioned public-source access decisions in the existing snapshot store.

Access review is neither official-source verification nor a multimedia licence.
Unknown domains are discovery candidates, never implicit fetch authorizations.
"""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from app.database.models import CatalogSnapshot
from .storage import Control, digest
from .source_fetch import allowed_hosts, target

KEY = "DOCUMENT_SOURCE_ACCESS"
MAX_POLICIES = 100


def registry(db, *, lock=False):
    if lock:
        if db.scalar(select(Control).where(Control.id == 1).with_for_update()) is None:
            raise ValueError(
                "Falta control documental; no se puede habilitar una fuente"
            )
    row = db.scalar(
        select(CatalogSnapshot)
        .where(CatalogSnapshot.source == KEY)
        .execution_options(populate_existing=True)
    )
    payload = row.payload if row else []
    if not isinstance(payload, list) or len(payload) > MAX_POLICIES:
        raise ValueError("Registro de acceso fuera de límites")
    return row, deepcopy(payload)


def active(policy, instant=None):
    try:
        expires = datetime.fromisoformat(policy["expires_at"])
        return (
            policy["state"] == "APPROVED"
            and expires.tzinfo is not None
            and (instant or datetime.now(timezone.utc)) < expires
        )
    except (ValueError, KeyError, TypeError):
        return False


def effective_hosts(db, configured):
    _, policies = registry(db)
    return frozenset(
        set(allowed_hosts(configured)) | {p["host"] for p in policies if active(p)}
    )


def permit(db, url, configured):
    host, path = target(url, effective_hosts(db, configured))
    if host in allowed_hosts(configured):
        return None
    _, policies = registry(db)
    policy = next((p for p in policies if p["host"] == host and active(p)), None)
    if not policy or not any(
        path.split("?", 1)[0].startswith(prefix) for prefix in policy["path_prefixes"]
    ):
        raise ValueError("La política no autoriza esta ruta pública")
    return {"host": host, "version": policy["version"], "fingerprint": digest(policy)}


def recheck(db, url, configured, pin):
    if permit(db, url, configured) != pin:
        raise ValueError(
            "Cambió o venció la autorización de acceso durante la adquisición"
        )


def decide(
    db,
    session,
    *,
    host,
    expected_version,
    decision,
    terms_url,
    reason,
    path_prefixes,
    days=30,
):
    if not isinstance(host, str) or not host:
        raise ValueError("Dominio de fuente inválido")
    target("https://" + host + "/", {host})
    # Attested terms are auditable references, never a claim of automated legal verification.
    target(terms_url, {host})
    if (
        decision not in {"APPROVED", "REVOKED"}
        or not 30 <= len(reason.strip()) <= 600
        or not 1 <= days <= 30
    ):
        raise ValueError("Decisión o justificación de acceso inválida")
    if (
        not path_prefixes
        or len(path_prefixes) > 10
        or any(
            len(p) > 500
            or any(ord(c) < 32 or ord(c) == 127 for c in p)
            or not p.startswith("/")
            or "?" in p
            or "#" in p
            or ".." in p
            or "%" in p
            or "\\" in p
            for p in path_prefixes
        )
    ):
        raise ValueError(
            "Las rutas públicas autorizadas requieren prefijos explícitos seguros"
        )
    record, policies = registry(db, lock=True)
    old = next((p for p in policies if p["host"] == host), None)
    if (old["version"] if old else 0) != expected_version:
        raise ValueError("La política cambió; revisá su versión")
    if old and len(old.get("history", [])) >= 32:
        raise ValueError(
            "Historial de política agotado; requiere revisión administrativa"
        )
    if not old and len(policies) >= MAX_POLICIES:
        raise ValueError("Límite de fuentes autorizadas alcanzado")
    now = datetime.now(timezone.utc)
    event = {
        "version": expected_version + 1,
        "state": decision,
        "actor": str(session.id),
        "reviewed_at": now.isoformat(),
        "terms_url": terms_url,
        "reason": reason.strip(),
        "path_prefixes": list(dict.fromkeys(path_prefixes)),
        "expires_at": (now + timedelta(days=days)).isoformat(),
        "terms_verified_automatically": False,
        "official_source_verified": False,
        "media_rights_granted": False,
    }
    policy = {
        **event,
        "host": host,
        "history": [*((old or {}).get("history", [])), deepcopy(event)],
    }
    policies = [p for p in policies if p["host"] != host] + [policy]
    if record:
        record.payload = policies
        record.updated_at = now
    else:
        db.add(CatalogSnapshot(source=KEY, payload=policies))
    db.commit()
    return policy
