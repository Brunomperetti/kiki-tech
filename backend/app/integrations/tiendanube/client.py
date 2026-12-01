"""Official Tiendanube API boundary; no automatic writes or retries."""
import json
from html import escape
import re
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from app.services.tiendanube_consistency import require_hidden, remote_pin, verification


class TiendanubeError(RuntimeError):
    def __init__(self, status_code: int, *, outcome_unknown: bool = False):
        self.status_code = status_code
        self.outcome_unknown = outcome_unknown
        super().__init__(f"Tiendanube: HTTP {status_code}; "
                         + ("resultado incierto; reconciliar antes de repetir"
                            if outcome_unknown else "solicitud no confirmada"))


class TiendanubeVerificationError(TiendanubeError):
    def __init__(self, result, response):
        super().__init__(502, outcome_unknown=False)
        self.verification = result
        self.response = response


class TiendanubePreflightError(ValueError):
    """Failed before provider dispatch; never an uncertain write."""



class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _transport(method, url, *, headers, payload=None, include_total=False):
    body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode()
    request = Request(url, data=body, headers=headers, method=method)
    try:
        with build_opener(NoRedirect()).open(request, timeout=20) as response:
            raw = response.read(4 * 1024 * 1024 + 1)
            if len(raw) > 4 * 1024 * 1024:
                raise ValueError("Respuesta demasiado grande")
            result = json.loads(raw)
            if include_total:
                return result, response.headers.get("x-total-count")
            return result
    except HTTPError as exc:
        code = exc.code
        exc.close()
        raise TiendanubeError(
            code, outcome_unknown=method != "GET" and code >= 500
        ) from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise TiendanubeError(502, outcome_unknown=method != "GET") from None


def _id(value):
    if not re.fullmatch(r"[1-9][0-9]{0,19}", str(value)):
        raise ValueError("Identificador de Tiendanube inválido")
    return str(value)


class TiendanubeClient:
    """One store, fixed HTTPS host, explicit opt-in for hidden creation.

    Creation is a low-level primitive, not a publication workflow.
    The caller must first implement persisted identity and duplicate guards.
    """

    def __init__(self, store_id, access_token, *, user_agent, writes_enabled=False,
                 transport=None):
        self._base = f"https://api.tiendanube.com/2025-03/{_id(store_id)}"
        if not isinstance(access_token, str) or not access_token.strip() or any(
            c.isspace() for c in access_token
        ):
            raise ValueError("Token de Tiendanube inválido o ausente")
        if not isinstance(user_agent, str) or not user_agent.strip() or any(
            c in user_agent for c in "\r\n"
        ):
            raise ValueError("Identificación de aplicación inválida")
        self._headers = {"Authorization": f"Bearer {access_token}",
                         "User-Agent": user_agent,
                         "Content-Type": "application/json",
                         "Accept": "application/json"}
        self._writes_enabled = writes_enabled is True
        self._transport = transport or _transport
        self.expected_product = None
        self.last_verification = None
        self.before_dispatch = None

    def _get(self, path, params=None):
        url = self._base + path
        if params:
            url += "?" + urlencode(params)
        return self._transport("GET", url, headers=self._headers.copy())

    def _before_write(self, product_id):
        try:
            product = self.get_product(product_id)
            require_hidden(product)
            variants = product.get("variants")
            if not isinstance(variants,list) or len(variants)!=1 or not isinstance(variants[0],dict):
                raise ValueError("La identidad remota no corresponde a una única variante")
            _id(variants[0].get("id"))
            if self.expected_product is not None and remote_pin(product) != self.expected_product:
                raise ValueError("El destino cambió desde la vista previa; revisá contenido, tags y visibilidad")
            self.expected_product = remote_pin(product)
            if self.before_dispatch is not None:
                self.before_dispatch()
        except Exception:
            raise TiendanubePreflightError("Bloqueado: destino no oculto, cambiado o no verificable antes de escribir") from None

    def _after_write(self, response, product_id, product=None, variant=None, variant_id=None, image=None):
        try:
            current = self.get_product(product_id)
            image_mismatches = []
            if image is not None:
                resources = self.product_resource(product_id, "images")
                actual_image = next((r for r in resources if str(r.get("id")) == str(response.get("id"))), None)
                from app.services.tiendanube_consistency import equivalent
                if actual_image is None or any(not equivalent(value, actual_image.get(key), key) for key,value in image.items() if key != "src"):
                    image_mismatches.append("image")
                if actual_image is not None and (not isinstance(actual_image.get("src"), str) or not actual_image["src"].startswith("https://") or actual_image.get("src") != response.get("src")):
                    image_mismatches.append("image.src")
        except Exception:
            result = {"state": "PENDING_VERIFICATION", "product_id": str(product_id),
                      "mismatches": [], "conditional_writes_supported": False}
            self.last_verification = result
            raise TiendanubeVerificationError(result, response) from None
        expected_variant = dict(variant or {})
        previous_variants = (self.expected_product or {}).get("variants")
        if isinstance(previous_variants,list) and len(previous_variants)==1 and isinstance(previous_variants[0],dict):
            previous=previous_variants[0]
            variant_id = variant_id or previous.get("id")
            for key in ("sku","barcode"):
                if previous.get(key) and key not in expected_variant:
                    expected_variant[key]=previous[key]
        result = verification(current, {"product": product or {}, "variant": expected_variant}, variant_id)
        if self.before_dispatch is not None:
            try:
                self.before_dispatch()
            except Exception:
                result["state"]="MISMATCH"
                result["mismatches"].append("local_evidence")
        if image_mismatches:
            result["state"] = "MISMATCH"
            result["mismatches"].extend(image_mismatches)
        self.last_verification = result
        if result["state"] != "SUCCEEDED_VERIFIED":
            raise TiendanubeVerificationError(result, response)
        self.expected_product = remote_pin(current)
        return response

    def list_products(self, *, page=1, per_page=30, query=""):
        if type(page) is not int or page < 1 or type(per_page) is not int or not 1 <= per_page <= 100:
            raise ValueError("Paginación inválida")
        params = {"page": page, "per_page": per_page}
        if query:
            params["q"] = query
        result = self._get("/products", params)
        if not isinstance(result, list) or not all(isinstance(row, dict) for row in result):
            raise TiendanubeError(502)
        return result

    def catalog_page(self, page):
        """Sparse product identity data, with the provider's reported total."""
        if type(page) is not int or page < 1:
            raise ValueError("Página inválida")
        params = {"page": page, "per_page": 100,
                  "sort_by": "created-at-ascending",
                  "fields": "id,name,brand,variants,visibility,published"}
        result, total = self._transport(
            "GET", self._base + "/products?" + urlencode(params),
            headers=self._headers.copy(), include_total=True,
        )
        if (not isinstance(result, list) or len(result) > 100
                or not isinstance(total, str)
                or not re.fullmatch(r"[0-9]{1,8}", total)):
            raise TiendanubeError(502)
        return result, int(total)

    def get_product(self, product_id):
        result = self._get("/products/" + _id(product_id))
        if not isinstance(result, dict) or str(result.get("id")) != str(product_id):
            raise TiendanubeError(502)
        return result

    def create_hidden_product(self, *, name, description, sku, brand=""):
        """Never sends prices, stock, media or categories; no live exposure."""
        if not self._writes_enabled:
            raise PermissionError("Escritura Tiendanube deshabilitada")
        if not all(isinstance(value, str) for value in (name, description, sku, brand)):
            raise ValueError("Campos comerciales inválidos")
        if not name.strip() or not description.strip() or not sku.strip():
            raise ValueError("Nombre, descripción y SKU son obligatorios")
        payload = {
            "name": {"es": name.strip()},
            "description": {"es": escape(description.strip()).replace("\n", "<br>")},
            "visibility": "hidden",
            "variants": [{"sku": sku.strip()}],
        }
        if brand.strip():
            payload["brand"] = brand.strip()
        result = self._transport("POST", self._base + "/products",
                                 headers=self._headers.copy(), payload=payload)
        if not isinstance(result, dict):
            raise TiendanubeError(502, outcome_unknown=True)
        try:
            _id(result.get("id"))
        except ValueError:
            raise TiendanubeError(502, outcome_unknown=True) from None
        return self._after_write(result, result["id"], payload, variant_id=(result.get("variants") or [{}])[0].get("id"))


    def create_hidden_product_payload(self, payload):
        """Same product endpoint, explicit manual draft, strict field allowlist."""
        if not self._writes_enabled:
            raise PermissionError("Escritura Tiendanube deshabilitada")
        allowed = {"name", "description", "brand", "seo_title", "seo_description", "visibility", "variants", "categories", "tags", "video_url"}
        if not isinstance(payload, dict) or set(payload) - allowed or payload.get("visibility") != "hidden":
            raise ValueError("Sólo se admite la creación oculta con campos comerciales revisados")
        for key in ("name", "description", "seo_title", "seo_description"):
            if key in payload and (not isinstance(payload[key], dict) or set(payload[key]) != {"es"}
                                   or not isinstance(payload[key]["es"], str)):
                raise ValueError("Texto comercial inválido")
        if not payload.get("name", {}).get("es", "").strip():
            raise ValueError("Nombre obligatorio")
        variants = payload.get("variants")
        if (not isinstance(variants, list) or len(variants) != 1 or not isinstance(variants[0], dict)
                or set(variants[0]) - {"sku", "barcode"} or not isinstance(variants[0].get("sku"), str)
                or not variants[0]["sku"].strip()):
            raise ValueError("Se requiere una única variante con SKU")
        result = self._transport("POST", self._base + "/products", headers=self._headers.copy(), payload=payload)
        if not isinstance(result, dict):
            raise TiendanubeError(502, outcome_unknown=True)
        try:
            _id(result.get("id"))
        except ValueError:
            raise TiendanubeError(502, outcome_unknown=True) from None
        return self._after_write(result, result["id"], payload, variant_id=(result.get("variants") or [{}])[0].get("id"))


    def list_resource(self, resource):
        if resource not in {"categories", "locations"}:
            raise ValueError("Recurso de opciones inválido")
        # Location API documents a single GET /locations returning all locations.
        if resource == "locations":
            result = self._get("/locations")
            if (not isinstance(result, list) or len(result) >= 100
                    or any(not isinstance(row, dict) for row in result)
                    or len(json.dumps(result, ensure_ascii=False).encode()) > 4 * 1024 * 1024):
                raise TiendanubeError(502)
            return result
        rows, size = [], 0
        started = monotonic()
        for page in range(1, 21):
            if monotonic() - started > 45:
                raise ValueError("Tiempo de consulta de opciones agotado")
            result = self._get("/" + resource, {"page": page, "per_page": 100})
            if not isinstance(result, list) or len(result) > 100 or any(not isinstance(r, dict) for r in result):
                raise TiendanubeError(502)
            size += len(json.dumps(result, ensure_ascii=False).encode())
            if size > 4 * 1024 * 1024 or monotonic() - started > 45:
                raise ValueError("Las opciones superan el límite de tamaño o tiempo")
            rows.extend(result)
            if len(result) < 100:
                return rows
        raise ValueError("No se completó la paginación de opciones")

    def product_resource(self, product_id, resource):
        if resource not in {"variants", "images"}:
            raise ValueError("Recurso de producto inválido")
        result = self._get("/products/" + _id(product_id) + "/" + resource)
        if not isinstance(result, list) or len(result) > 1000 or any(not isinstance(r, dict) for r in result):
            raise TiendanubeError(502)
        return result

    def write_resource(self, product_id, kind, payload, *, variant_id=None):
        from app.services.tiendanube_product_fields import PRODUCT, VARIANT
        if not self._writes_enabled:
            raise PermissionError("Escritura Tiendanube deshabilitada")
        path = "/products/" + _id(product_id)
        if kind == "product":
            allowed, method = PRODUCT, "PUT"
        elif kind == "variant":
            allowed, method = VARIANT | {"inventory_levels"}, "PUT"
            path += "/variants/" + _id(variant_id)
        elif kind == "image":
            allowed, method = {"src", "position", "seo"}, "POST"
            path += "/images"
        else:
            raise ValueError("Operación no admitida")
        if not isinstance(payload, dict) or not payload or set(payload) - allowed:
            raise ValueError("Campos fuera del contrato autorizado")
        self._before_write(product_id)
        result = self._transport(method, self._base + path, headers=self._headers.copy(), payload=payload)
        expected = variant_id if kind == "variant" else product_id
        if not isinstance(result, dict):
            raise TiendanubeError(502, outcome_unknown=True)
        try:
            _id(result.get("id"))
        except ValueError:
            raise TiendanubeError(502, outcome_unknown=True) from None
        if kind != "image" and str(result["id"]) != str(expected):
            raise TiendanubeError(502, outcome_unknown=True)
        if kind == "product" and "visibility" in payload and result.get("visibility") != payload["visibility"]:
            raise TiendanubeError(502, outcome_unknown=True)
        return self._after_write(result, product_id, product=payload if kind == "product" else None, variant=payload if kind == "variant" else None, variant_id=variant_id, image=payload if kind == "image" else None)


    def update_product_content(self, product_id, *, name, description, brand=""):
        """Content-only PUT: visibility, variant identity, prices and stock excluded.

        Caller must authorize/pin the exact existing remote product beforehand.
        Errors after dispatch are not automatically retried.
        """
        if not self._writes_enabled:
            raise PermissionError("Escritura Tiendanube deshabilitada")
        ident = _id(product_id)
        if not all(isinstance(value, str) for value in (name, description, brand)):
            raise ValueError("Campos comerciales inválidos")
        if not name.strip() or not description.strip():
            raise ValueError("Nombre y descripción son obligatorios")
        payload = {"name": {"es": name.strip()}, "description": {"es": escape(description.strip()).replace("\n", "<br>")}}
        if brand.strip():
            payload["brand"] = brand.strip()
        self._before_write(ident)
        result = self._transport("PUT", self._base + "/products/" + ident,
                                 headers=self._headers.copy(), payload=payload)
        if not isinstance(result, dict) or str(result.get("id")) != ident:
            raise TiendanubeError(502, outcome_unknown=True)
        return self._after_write(result, ident, payload)
