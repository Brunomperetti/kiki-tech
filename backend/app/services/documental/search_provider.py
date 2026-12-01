"""Bounded official-source discovery. Search snippets are never evidence.

Disabled unless an operator configures the existing deployment explicitly.
No environment files, DB, logging of credentials, redirects or automatic retry.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import ipaddress
import json
from urllib.parse import urlencode, urlsplit

from .source_fetch import DNSResolver, vetted_ip, _PinnedHTTPSConnection, Result

HOST = "api.search.brave.com"
TAVILY_HOST = "api.tavily.com"
LIMIT = 262144


@dataclass(frozen=True)
class SearchConfig:
    enabled: bool = False
    provider: str = "BRAVE"
    api_key: str = field(default="", repr=False)
    max_requests: int = 20
    timeout_seconds: int = 8
    max_results: int = 5
    official_hosts: tuple[str, ...] = ()


class SearchTransport:
    def get(self, host, ip, path, *, token, timeout):
        if host != HOST:
            raise ValueError("Destino de búsqueda no permitido.")
        return self._request(host, ip, "GET", path, token=token, timeout=timeout)

    def post(self, host, ip, path, *, token, timeout, payload):
        if host != TAVILY_HOST or path != "/search":
            raise ValueError("Destino de búsqueda no permitido.")
        return self._request(host, ip, "POST", path, token=token, timeout=timeout,
                             body=json.dumps(payload).encode("utf-8"))

    def _request(self, host, ip, method, path, *, token, timeout, body=None):
        connection = _PinnedHTTPSConnection(host, ip)
        connection.timeout = timeout
        try:
            connection.connect()
            remote = connection.sock.getpeername()[0]
            if ipaddress.ip_address(remote) != ipaddress.ip_address(ip):
                raise ValueError("El destino de búsqueda no corresponde al DNS validado.")
            headers = {"Host": host, "Accept": "application/json",
                       "Accept-Encoding": "identity", "Connection": "close"}
            if host == TAVILY_HOST:
                headers.update({"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
            else:
                headers["X-Subscription-Token"] = token
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            if response.status != 200:
                # Do not expose body, query, key, Location or exception details.
                return Result(response.status, "", b"", remote)
            size = response.getheader("Content-Length")
            encoding = response.getheader("Content-Encoding", "identity")
            if (size and (not size.isdigit() or int(size) > LIMIT)) or encoding != "identity":
                raise ValueError("Respuesta de búsqueda fuera de límites.")
            return Result(200, response.getheader("Content-Type", ""), response.read(LIMIT+1), remote)
        finally:
            connection.close()


class SearchIdentityError(ValueError):
    """Safe operator-facing missing-public-identity explanation."""


class SearchProvider:
    def __init__(self, config, *, resolver=None, transport=None):
        self.config = config
        self.resolver = resolver or DNSResolver()
        self.transport = transport or SearchTransport()
        self.requests = 0
        if (config.provider not in {"BRAVE", "TAVILY"} or type(config.max_requests) is not int
                or not 1 <= config.max_requests <= 20 or not 1 <= config.max_results <= 10
                or not 1 <= config.timeout_seconds <= 15):
            raise ValueError("Configuración de búsqueda no admitida.")

    def search(self, identity):
        config = self.config
        if not config.enabled or not config.api_key.strip():
            raise ValueError("Búsqueda externa deshabilitada o proveedor sin configurar; no se consultó Internet.")
        if self.requests >= config.max_requests:
            raise ValueError("Límite de consultas alcanzado; se requiere una nueva operación autorizada.")
        from app.integrations.ecomm_app.api_catalog_browser import valid_variant_id
        if (not isinstance(identity.get("ecomm_id"), str)
                or not valid_variant_id(identity["ecomm_id"])
                or identity.get("identity_blockers")):
            raise ValueError("Identidad incompleta o contradictoria; búsqueda bloqueada.")
        from app.services.ecomm_api_product_workspace_service import (
            _gtin_check_digit_valid,
        )

        raw_codes = [identity[key] for key in ("barcode", "gtin") if identity.get(key)]
        if any(
            not isinstance(code, str) or not _gtin_check_digit_valid(code)
            for code in raw_codes
        ):
            raise ValueError("Código API inválido; revisar antes de buscar")
        codes = {raw_codes[0]} if raw_codes else set()
        if len({code.zfill(14) for code in raw_codes}) > 1:
            raise ValueError("Los códigos de la variante se contradicen.")
        name = identity.get("name") or identity.get("product_name")
        presentation = identity.get("presentation") or identity.get("variant_description")
        if not isinstance(name, str) or not name.strip() or not presentation:
            raise ValueError("Falta nombre y presentación de la variante API.")
        stage = identity.get("search_stage", "EAN_EXACT")
        hints = identity.get("research_context", {}).get("hints", {})
        public_hints = [
            str(h["value"])
            for key in ("manufacturer", "brand")
            for h in hints.get(key, [])[:2]
        ]
        from document_reader.product_measures import dimensions
        specific_name = len([w for w in name.split() if len(w)>=3])>=3 and bool(dimensions(name + " " + str(presentation)))
        if not codes and not public_hints and not specific_name:
            raise SearchIdentityError(
                "Falta EAN/GTIN válido o marca/fabricante candidato. Completá la identidad o registrá una URL de producto; no se ejecuta una búsqueda genérica por nombre incompleto."
            )
        if stage not in {"EAN_EXACT", "EAN_NAME", "NOMINAL_PRODUCT", "MANUFACTURER_PRODUCT", "SPECIALIST_PRODUCT"}:
            raise ValueError("Etapa de búsqueda inválida")
        # One paid request per call. The queue reserves quota before each stage.
        if stage == "EAN_EXACT" and codes:
            terms = ['"' + code + '"' for code in sorted(codes)]
        elif stage == "EAN_NAME":
            terms = [*['"' + code + '"' for code in sorted(codes)], name, str(presentation)]
        elif stage == "NOMINAL_PRODUCT":
            terms = [name, str(presentation), *public_hints, "Argentina producto"]
        elif stage == "SPECIALIST_PRODUCT":
            terms = [name, str(presentation), *public_hints, "dietética distribuidor ficha"]
        elif stage == "MANUFACTURER_PRODUCT" and identity.get("research_context", {}).get("secondary_brand_discovery"):
            # Manufacturer pages frequently omit barcodes. This is discovery
            # only; the documentary intake still independently checks identity.
            brand = str(identity["research_context"]["secondary_brand_discovery"])
            terms = [brand, name, "producto fabricante sitio oficial"]
        else:
            terms = [
                *public_hints,
                identity.get("research_context", {}).get("search_reference_title", ""),
                name,
                str(presentation),
                "fabricante sitio oficial producto",
            ]
        if stage == "MANUFACTURER_PRODUCT":
            known = identity.get("research_context", {}).get("known_source_hosts", [])
            from .source_fetch import HOST_PATTERN
            vetted = [h for h in known[:8] if isinstance(h, str) and HOST_PATTERN.fullmatch(h)]
            if vetted:
                terms.append("(" + " OR ".join("site:" + h for h in vetted[:2]) + ")")
        query = " ".join(" ".join(terms).split())[:500]
        if any(ord(c) < 32 for c in query):
            raise ValueError("Consulta inválida.")
        host = TAVILY_HOST if config.provider == "TAVILY" else HOST
        ip = vetted_ip(host, self.resolver)
        self.requests += 1  # attempt counts even when transport fails
        try:
            if config.provider == "TAVILY":
                result = self.transport.post(host, ip, "/search", token=config.api_key,
                    timeout=config.timeout_seconds, payload={
                        "query": query, "search_depth": "basic", "topic": "general",
                        "max_results": config.max_results, "auto_parameters": False,
                        "include_answer": False, "include_raw_content": False,
                        "include_images": False, "include_usage": True,
                    })
            else:
                result = self.transport.get(host, ip, "/res/v1/web/search?"+urlencode({"q": query, "count": config.max_results}), token=config.api_key, timeout=config.timeout_seconds)
        except Exception:
            raise ValueError("La búsqueda no pudo completarse; sin reintentos automáticos.") from None
        if result.status != 200:
            raise ValueError(f"Proveedor de búsqueda HTTP {result.status}; redirecciones y reintentos deshabilitados.")
        if (ipaddress.ip_address(result.remote_ip) != ipaddress.ip_address(ip)
                or result.content_type.split(";", 1)[0].strip().lower() != "application/json"
                or not 0 < len(result.body) <= LIMIT or result.encoding != "identity"):
            raise ValueError("Respuesta de búsqueda inválida.")
        try:
            payload = json.loads(result.body)
            if config.provider == "TAVILY":
                rows = payload["results"]
            else:
                rows = payload.get("web", {}).get("results", [])
        except (ValueError, TypeError, AttributeError, KeyError):
            raise ValueError("Formato de búsqueda inválido.") from None
        if not isinstance(rows, list) or len(rows) > 100:
            raise ValueError("Resultados de búsqueda fuera de límites.")
        output, seen = [], set()
        for row in rows[:config.max_results]:
            if not isinstance(row, dict):
                continue
            url = row.get("url")
            if not isinstance(url, str) or len(url) > 1000:
                continue
            try:
                parsed = urlsplit(url)
                if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.port not in (None,443) or parsed.fragment:
                    continue
                try:
                    ipaddress.ip_address(parsed.hostname)
                    continue
                except ValueError:
                    pass
            except ValueError:
                continue
            if url in seen:
                continue
            seen.add(url)
            output.append({"url": url, "title": str(row.get("title") or "")[:300],
                           "snippet": str(row.get("content" if config.provider == "TAVILY" else "description") or "")[:1000],
                           "source_kind": "OFFICIAL_CANDIDATE" if parsed.hostname in config.official_hosts else "SECONDARY",
                           "official_verified": False, "evidence_approved": False})
        return {"query": query, "queried_at": datetime.now(timezone.utc).isoformat(),
                "results": output, "requests": 1, "cost_known": False,
                "usage": {k: payload["usage"][k] for k in ("credits",) if type(payload.get("usage", {}).get(k)) in (int, float)} if isinstance(payload.get("usage"), dict) else {},
                "provider": config.provider, "automatic_approvals": 0}
