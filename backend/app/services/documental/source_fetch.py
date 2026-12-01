"""Strictly opt-in *single-source pilot* fetch of public manufacturer HTML.

No search engine, general crawler, credentials, cookies, proxy, redirects,
third-party services, or database changes. DNS is validated and its selected
public IP is pinned to the TLS-verified connection. Every source still requires
manual provenance and fact review before generating commercial copy.

Only call this behind the documentary feature flag, exact domain allowlist
and exact pilot Ecomm ID gate. Tests use injected non-network fakes.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import http.client
import ipaddress
import re
import socket
import ssl
from urllib.parse import urlsplit, unquote
from urllib.robotparser import RobotFileParser

MAX_SOURCE_BYTES = 524_288
MAX_ROBOTS_BYTES = 65_536
MAX_URL = 1000
USER_AGENT = "KIKI-Catalog-Research/0.1"
HOST_PATTERN = re.compile(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?$")
ROBOT_AGENT = "KIKI-Catalog-Research"


class SourceFetchError(ValueError):
    """Safe HTTP outcome: no response body, URL credentials or raw exception."""

    def __init__(self, status, *, request_count, message=None, retry_after=None):
        self.code = f"SOURCE_HTTP_{int(status)}"
        self.retryable = status in {408, 429, 500, 502, 503, 504}
        self.request_count = request_count
        self.retry_after = str(retry_after or "")[:200]
        super().__init__(message or (
            "El fabricante no entregó la página HTML pública. "
            "No se siguen redirecciones ni se eluden restricciones."
        ))


class SourceTransportError(ValueError):
    def __init__(self, message, *, code="SOURCE_NETWORK"):
        self.code = code
        self.retryable = code == "SOURCE_NETWORK"
        # A connect/TLS failure may happen before any HTTP bytes are sent.
        # Report unknown instead of inventing a completed HTTP request.
        self.request_count = None
        super().__init__(message)


def allowed_hosts(csv_value):
    hosts = {v.strip().lower() for v in (csv_value or "").split(",") if v.strip()}
    if any(not HOST_PATTERN.fullmatch(h) or ".." in h for h in hosts):
        raise ValueError("Dominio de fabricante autorizado mal configurado.")
    return frozenset(hosts)


def target(url, hosts):
    """Exact public source URL; only numeric ASPX product IDs allow a query.

    A manufacturer's product identity may live in ``Producto.aspx?id=21``.
    Preserve that literal ID in the HTTP target and provenance; never drop,
    normalize or decode it into the identity of another document. This does
    not enable arbitrary query parameters or general search endpoints.
    """
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        decoded_path=unquote(parsed.path,encoding="utf-8",errors="strict")
        safe_encoding = not re.search(r"%(?![0-9a-fA-F]{2})|%(?:2[fFeE]|5[cC]|25|00)",parsed.path,re.I) and not any(part in {".",".."} for part in decoded_path.split('/')) and not any(ord(c)<32 or ord(c)==127 for c in decoded_path)
        numeric_product_query = (
            parsed.path.lower().endswith(".aspx")
            and re.fullmatch(r"id=[1-9][0-9]{0,9}", parsed.query) is not None
            and parsed.port is None
        )
        if (
            len(url) > MAX_URL
            or parsed.scheme != "https"
            or not HOST_PATTERN.fullmatch(host)
            or ".." in host
            or host not in hosts
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
            or ("?" in url and not numeric_product_query)
            or "#" in url
            or not safe_encoding
            or "\\" in url
            or any(ord(ch) <= 32 or ord(ch) >= 127 for ch in url)
            or not parsed.path.startswith("/")
            or host.replace(".", "").isdigit()
        ):
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError(
            "Fuente rechazada: solo HTTPS y URL exacta de fabricante autorizado, "
            "sin consultas generales, credenciales ni redirecciones."
        ) from None
    return host, parsed.path + ("?" + parsed.query if numeric_product_query else "")


class DNSResolver:
    def resolve(self, hostname):
        infos = socket.getaddrinfo(
            hostname, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
        )
        return sorted({row[4][0] for row in infos})


def vetted_ip(hostname, resolver):
    try:
        addresses = resolver.resolve(hostname)
        if not addresses or len(addresses) > 8:
            raise ValueError
        for address in addresses:
            ip = ipaddress.ip_address(address)
            if not ip.is_global or ip.is_multicast or ip.is_unspecified:
                raise ValueError
            if ip.version == 6 and ip.ipv4_mapped is not None:
                raise ValueError
        return addresses[0]
    except (ValueError, TypeError, OSError, socket.gaierror):
        raise ValueError(
            "DNS del fabricante no confiable o con direcciones privadas; "
            "no se realizó la descarga."
        ) from None


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, ip):
        # SNI + certificate verification use the *original* allowed hostname.
        super().__init__(
            host, 443, timeout=4, context=ssl.create_default_context()
        )
        self._pinned_ip = ip

    def connect(self):
        raw = socket.create_connection((self._pinned_ip, 443), timeout=self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


@dataclass(frozen=True)
class Result:
    status: int
    content_type: str
    body: bytes
    remote_ip: str
    encoding: str = "identity"
    robots_tag: str = ""
    retry_after: str = ""


class HTTPSFetcher:
    def __init__(self,accept="text/html"):
        self.accept=accept

    def get(self, hostname, ip, path, byte_limit):
        connection = _PinnedHTTPSConnection(hostname, ip)
        try:
            # Verify the pinned TCP peer while the verified TLS socket is
            # still attached. http.client.getresponse() may set sock=None
            # as soon as the server sends Connection: close.
            connection.connect()
            remote = connection.sock.getpeername()[0]
            if ipaddress.ip_address(remote) != ipaddress.ip_address(ip):
                raise ValueError("Conexión no corresponde a la IP validada.")
            connection.request(
                "GET", path,
                headers={
                    "Host": hostname,
                    "User-Agent": USER_AGENT,
                    "Accept": "text/html,text/plain" if path == "/robots.txt" else "application/xml,text/xml" if path.lower().endswith(".xml") else self.accept,
                    "Accept-Encoding": "identity",
                    "Connection": "close",
                },
            )
            result = connection.getresponse()
            if result.status != 200:
                return Result(result.status, "", b"", remote, retry_after=result.getheader("Retry-After", "")[:200])
            declared = result.getheader("Content-Length")
            if declared and (not declared.isdigit() or int(declared) > byte_limit):
                raise ValueError("La fuente supera el límite máximo permitido.")
            encoding = result.getheader("Content-Encoding", "identity")
            if encoding.casefold() != "identity":
                raise ValueError("Contenido comprimido o codificado no admitido.")
            body = result.read(byte_limit + 1)
            if not body or len(body) > byte_limit:
                raise ValueError("Respuesta vacía o superior al límite permitido.")
            return Result(
                status=result.status,
                content_type=result.getheader("Content-Type", ""),
                body=body,
                remote_ip=remote,
                encoding=encoding,
                robots_tag=result.getheader("X-Robots-Tag", ""),
            )
        finally:
            connection.close()


def fetch_html(url, configured_hosts, *, resolver=None, transport=None, max_bytes=MAX_SOURCE_BYTES, _document_types=("text/html",)):
    """Fetch only after exact domain, public DNS, robots and TLS checks."""
    # The 4-MiB limit is only for explicitly authorized original HTML
    # documents, and the caller still uses a separate opt-in feature flag.
    if type(max_bytes) is not int or not 1 <= max_bytes <= 4 * 1024 * 1024:
        raise ValueError("Límite de captura HTML no permitido.")
    host, path = target(url, allowed_hosts(configured_hosts))
    resolver = resolver if resolver is not None else DNSResolver()
    transport = transport if transport is not None else HTTPSFetcher(accept=",".join(_document_types))
    ip = vetted_ip(host, resolver)

    try:
        robots = transport.get(host, ip, "/robots.txt", MAX_ROBOTS_BYTES)
    except ssl.SSLError:
        raise SourceTransportError("TLS del fabricante no verificable; no se accedió al producto.", code="SOURCE_TLS_BLOCKED") from None
    except (OSError, http.client.HTTPException):
        raise SourceTransportError(
            "No se pudo consultar robots.txt por HTTPS. No se accedió al producto.",
        ) from None
    if robots.status != 200:
        raise SourceFetchError(robots.status, request_count=1, retry_after=robots.retry_after, message="No se pudo verificar robots.txt; la fuente no se descargó.")
    if (
        robots.status != 200
        or ipaddress.ip_address(robots.remote_ip) != ipaddress.ip_address(ip)
        or len(robots.body) > MAX_ROBOTS_BYTES
        or not robots.body
        or not robots.content_type.lower().startswith("text/plain")
        or robots.encoding.lower() != "identity"
    ):
        raise ValueError(
            "No se pudo verificar robots.txt; la fuente no se descargó. "
            "Usá el archivo original proporcionado por el fabricante."
        )
    try:
        rules = robots.body.decode("utf-8-sig")
        if not re.search(r"(?im)^\s*user-agent\s*:", rules):
            raise ValueError("No se pudo verificar robots.txt: faltan reglas válidas.")
        robot = RobotFileParser()
        robot.parse(rules.splitlines())
        if not robot.can_fetch(ROBOT_AGENT, url):
            raise ValueError("robots.txt no autoriza el acceso a este producto.")
        delay = robot.crawl_delay(ROBOT_AGENT)
        if delay and delay > 0:
            raise ValueError(
                "El fabricante exige una espera entre consultas. "
                "No se realizará una petición inmediata."
            )
    except UnicodeError:
        raise ValueError("robots.txt requiere texto UTF-8 válido.") from None

    try:
        result = transport.get(host, ip, path, max_bytes)
    except ssl.SSLError:
        raise SourceTransportError("TLS del fabricante no verificable; no se archivó contenido.", code="SOURCE_TLS_BLOCKED") from None
    except (OSError, http.client.HTTPException):
        raise SourceTransportError(
            "Consulta HTTPS al fabricante no disponible; no se archivó contenido.",
        ) from None
    if result.status != 200:
        raise SourceFetchError(result.status, request_count=2, retry_after=result.retry_after)
    if (
        ipaddress.ip_address(result.remote_ip) != ipaddress.ip_address(ip)
        or result.encoding.lower() != "identity"
        or result.content_type.lower().split(";",1)[0].strip() not in _document_types
        or not result.body or len(result.body) > max_bytes
        or "noarchive" in result.robots_tag.lower()
        or b"noarchive" in result.body.lower()
    ):
        raise ValueError(
            "Respuesta no permitida: tipo, tamaño, IP o política de archivo."
        )
    try:
        if result.content_type.lower().split(";",1)[0] not in {"application/pdf","image/png","image/jpeg","image/webp"}:
            result.body.decode("utf-8-sig")
    except UnicodeError:
        raise ValueError("Página HTML sin codificación UTF-8 válida.") from None
    return result.body, {
        "requested_url": url,
        "final_url": url,
        "method": "GET",
        "host": host,
        "pinned_public_ip": ip,
        "size": len(result.body),
        "sha256": hashlib.sha256(result.body).hexdigest(),
        "content_type":result.content_type.split(";",1)[0].lower(),
        "robots_checked": True,
        "tls_hostname_verified": True,
        "redirects_followed": 0,
        "simulated": False,
        "network_enabled": True,
        "acquired_at": datetime.now(timezone.utc).isoformat(),
        "mode": "ALLOWLISTED_SINGLE_PILOT",
        "request_count": 2,
    }


def fetch_public_document(url,configured_hosts,**kwargs):
    raw, trace = fetch_html(url,configured_hosts,_document_types=("text/html","application/pdf","application/json"),**kwargs)
    mime=trace.get("content_type","").split(";",1)[0].strip().lower()
    if mime=="application/pdf" and not raw.startswith(b"%PDF-"):
        raise ValueError("La respuesta no contiene un PDF auténtico")
    if mime=="application/json":
        import json
        try:
            if not isinstance(json.loads(raw),(dict,list)): raise ValueError
        except (ValueError,UnicodeError): raise ValueError("La API pública no devolvió un objeto JSON válido") from None
    return raw,trace


def fetch_preview_image(url,configured_hosts,**kwargs):
    """Ephemeral raster identification preview, never a commercial-use licence."""
    import struct
    raw,trace=fetch_html(url,configured_hosts,max_bytes=524288,_document_types=('image/png','image/jpeg','image/webp'),**kwargs)
    mime=trace['content_type'];width=height=0
    if mime=='image/png' and raw.startswith(b'\x89PNG\r\n\x1a\n') and len(raw)>=33 and raw[12:16]==b'IHDR':
        width,height=struct.unpack('!II',raw[16:24])
    elif mime=='image/jpeg' and raw.startswith(b'\xff\xd8'):
        offset=2
        while offset<min(len(raw)-8,65536):
            if raw[offset]!=255:break
            marker=raw[offset+1];offset+=2
            if marker in {0xd8,0xd9}:continue
            size=int.from_bytes(raw[offset:offset+2],'big')
            if size<2:break
            if marker in {0xc0,0xc1,0xc2}:
                height,width=struct.unpack('!HH',raw[offset+3:offset+7]);break
            offset+=size
    elif mime=='image/webp' and len(raw)>=30 and raw[:4]==b'RIFF' and raw[8:12]==b'WEBP':
        if raw[12:16]==b'VP8X':width=1+int.from_bytes(raw[24:27],'little');height=1+int.from_bytes(raw[27:30],'little')
        elif raw[12:16]==b'VP8 ' and raw[23:26]==b'\x9d\x01\x2a':width=int.from_bytes(raw[26:28],'little')&0x3fff;height=int.from_bytes(raw[28:30],'little')&0x3fff
    if not 1<=width<=8192 or not 1<=height<=8192 or width*height>16000000:
        raise ValueError('Imagen de identificación rechazada: firma, dimensiones o formato no verificables')
    return raw,{**trace,'width':width,'height':height,'commercial_permission_granted':False}
