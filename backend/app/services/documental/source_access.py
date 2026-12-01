"""Versioned public-source access decisions in the existing snapshot store.

Access review is neither official-source verification nor a multimedia licence.
Unknown domains are discovery candidates, never implicit fetch authorizations.
"""

import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from app.database.models import CatalogSnapshot
from .storage import Control, digest
from .source_fetch import allowed_hosts, target

KEY = "DOCUMENT_SOURCE_ACCESS"
MAX_POLICIES = 1000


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
    reviewed = {p["host"] for p in policies}
    return frozenset((set(allowed_hosts(configured)) - reviewed) | {p["host"] for p in policies if active(p)})


def permit(db, url, configured):
    host, path = target(url, effective_hosts(db, configured))
    _, policies = registry(db)
    policy = next((p for p in policies if p["host"] == host and active(p)), None)
    if host in allowed_hosts(configured) and not any(p["host"] == host for p in policies):
        _, usage = configured_usage(db, host)
        after = (usage.get("last_result") or {}).get("retry_after")
        if after and datetime.now(timezone.utc) < datetime.fromisoformat(after):
            raise ValueError("La fuente requiere esperar el plazo de acceso indicado")
        return None
    if not policy or not any(
        path.split("?", 1)[0].startswith(prefix) for prefix in policy["path_prefixes"]
    ):
        raise ValueError("La política no autoriza esta ruta pública")
    retry_after = (policy.get("last_result") or {}).get("retry_after")
    if retry_after and datetime.now(timezone.utc) < datetime.fromisoformat(retry_after):
        raise ValueError("La fuente requiere esperar el plazo de acceso indicado")
    return {"host": host, "version": policy["version"], "fingerprint": digest({k: v for k, v in policy.items() if k not in {"usage", "last_result"}})}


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
    organization=None,
    source_type=None,
    platform=None,
    aliases=None,
    request_limit=None,
    commit=True,
):
    if not isinstance(host, str) or not host:
        raise ValueError("Dominio de fuente inválido")
    target("https://" + host + "/", {host})
    if decision == "APPROVED" and (host == "openfoodfacts.org" or host.endswith(".openfoodfacts.org")):
        raise ValueError("Open Food Facts sigue deshabilitado: revisar ODbL, atribución y combinación de datos antes de habilitar su integración")
    # Attested terms are auditable references, never a claim of automated legal verification.
    target(terms_url, {host})
    if (
        decision not in {"APPROVED", "REVOKED"}
        or not 30 <= len(reason.strip()) <= 600
        or not 1 <= days <= 365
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
    if not old and len(policies) >= MAX_POLICIES:
        raise ValueError("Límite de fuentes autorizadas alcanzado")
    organization = organization if organization is not None else (old or {}).get("organization", "")
    source_type = source_type if source_type is not None else (old or {}).get("source_type", "UNCLASSIFIED")
    platform = platform if platform is not None else (old or {}).get("platform", "CUSTOM")
    aliases = aliases if aliases is not None else (old or {}).get("aliases", [])
    request_limit = request_limit if request_limit is not None else (old or {}).get("request_limit", 20)
    if (not isinstance(organization, str) or len(organization) > 160
            or source_type not in {"UNCLASSIFIED", "MANUFACTURER", "DISTRIBUTOR", "SPECIALIST", "OPEN_DATABASE"}
            or platform not in {"CUSTOM", "WOOCOMMERCE", "SHOPIFY", "VTEX", "TIENDANUBE", "CATALOGUE"}
            or type(request_limit) is not int or not 1 <= request_limit <= 200
            or not isinstance(aliases, (list, tuple)) or len(aliases) > 8
            or any(not isinstance(v, str) or not 1 <= len(v.strip()) <= 120 for v in aliases)):
        raise ValueError("Metadatos o límite de fuente inválidos")
    now = datetime.now(timezone.utc)
    event = {
        "host": host,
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
        "organization": organization.strip(), "source_type": source_type,
        "platform": platform, "aliases": list(dict.fromkeys(aliases)),
        "method": "PUBLIC_HTTPS", "request_limit": request_limit,
    }
    policy = {
        **event,
        "host": host,
        "history": [*((old or {}).get("history", [])), deepcopy(event)][-4:],
        "history_archived": max(0, expected_version + 1 - 4),
        "usage": deepcopy((old or {}).get("usage", {})),
        "last_result": deepcopy((old or {}).get("last_result")),
    }
    policies = [p for p in policies if p["host"] != host] + [policy]
    if len(json.dumps(policies, ensure_ascii=False).encode()) > 16 * 1024 * 1024:
        raise ValueError("El inventario de fuentes supera el límite operativo; archivá revisiones antiguas")
    if record:
        record.payload = policies
        record.updated_at = now
    else:
        db.add(CatalogSnapshot(source=KEY, payload=policies))
    # Immutable audit per revision; rolling inventory never destroys decisions.
    db.add(CatalogSnapshot(source="DSAH:" + digest([host, expected_version + 1])[:24], payload=[deepcopy(event)]))
    if commit:
        db.commit()
    else:
        db.flush()
    return policy


def decide_many(db, session, decisions):
    """One atomic human review; each domain has its own terms and CAS version."""
    if not 1 <= len(decisions) <= 20 or len({r["host"] for r in decisions}) != len(decisions):
        raise ValueError("Revisá entre uno y veinte dominios distintos")
    try:
        result = [decide(db, session, **row, commit=False) for row in decisions]
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


def reserve(db, url, configured, actor):
    """Durable per-domain free-HTTPS ceiling, separate from paid search quota."""
    pin = permit(db, url, configured)
    if pin is None:
        from urllib.parse import urlsplit
        record, usage = configured_usage(db, urlsplit(url).hostname, lock=True)
        recheck(db, url, configured, pin)
        day = datetime.now(timezone.utc).date().isoformat()
        count = usage.get("count", 0) if usage.get("day") == day else 0
        if count >= 20:
            from .source_intake_pipeline import PipelineError
            db.rollback()
            raise PipelineError("SOURCE_DOMAIN_LIMIT", "Límite diario de recuperación del dominio alcanzado")
        usage.update(day=day, count=count + 1, actor=str(actor))
        if record:
            record.payload = [usage]
        else:
            db.add(CatalogSnapshot(source="DSAU:" + digest(usage["host"])[:24], payload=[usage]))
        db.commit()
        return
    record, policies = registry(db, lock=True)
    recheck(db, url, configured, pin)
    policy = next(p for p in policies if p["host"] == pin["host"])
    instant = datetime.now(timezone.utc)
    last = policy.get("last_result") or {}
    if last.get("retry_after") and instant < datetime.fromisoformat(last["retry_after"]):
        db.rollback()
        from .source_intake_pipeline import PipelineError
        raise PipelineError("SOURCE_COOLDOWN", "Fuente en espera por rechazo o límite HTTP; se conserva el candidato")
    day = instant.date().isoformat()
    usage = policy.get("usage") or {}
    count = usage.get("count", 0) if usage.get("day") == day else 0
    if count >= policy.get("request_limit", 20):
        db.rollback()
        from .source_intake_pipeline import PipelineError
        raise PipelineError("SOURCE_DOMAIN_LIMIT", "Límite diario de recuperación del dominio alcanzado")
    policy["usage"] = {"day": day, "count": count + 1, "reserved_at": instant.isoformat(), "actor": str(actor)}
    record.payload = policies
    db.commit()


def note_result(db, url, code, retry_after=None, platform_hint=None):
    from urllib.parse import urlsplit
    record, policies = registry(db, lock=True)
    policy = next((p for p in policies if p["host"] == urlsplit(url).hostname), None)
    if not policy:
        host = urlsplit(url).hostname
        record, usage = configured_usage(db, host, lock=True)
        usage["last_result"] = result_event(code, retry_after, platform_hint)
        if record:
            record.payload = [usage]
        else:
            db.add(CatalogSnapshot(source="DSAU:" + digest(host)[:24], payload=[usage]))
        db.commit()
        return
    policy["last_result"] = result_event(code, retry_after, platform_hint)
    record.payload = policies
    db.commit()


def result_event(code, retry_after=None, platform_hint=None):
    instant = datetime.now(timezone.utc)
    deadline = instant + timedelta(days=1)
    if retry_after:
        from email.utils import parsedate_to_datetime
        try:
            requested = instant + timedelta(seconds=int(retry_after)) if str(retry_after).isdigit() else parsedate_to_datetime(retry_after)
            if requested.tzinfo is not None:
                deadline = max(deadline, requested)
        except (ValueError, TypeError, OverflowError):
            pass
    return {"code": str(code)[:80], "at": instant.isoformat(),
        "platform_hint": platform_hint if platform_hint in {"CUSTOM_JSON", "WOOCOMMERCE", "SHOPIFY", "VTEX", "TIENDANUBE"} else None, "platform_is_verified": False,
        "retry_after": deadline.isoformat() if str(code) == "SOURCE_HTTP_429" else None}


def configured_usage(db, host, *, lock=False):
    """Operational counters only; this record never grants an authorization."""
    if lock:
        if db.scalar(select(Control.id).where(Control.id == 1).with_for_update()) is None:
            raise ValueError("Falta control documental")
    record = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == "DSAU:" + digest(host)[:24]).execution_options(populate_existing=True))
    return record, deepcopy(record.payload[0]) if record else {"host": host, "origin": "CONFIGURED_ALLOWLIST", "authorization_granted_by_record": False}
