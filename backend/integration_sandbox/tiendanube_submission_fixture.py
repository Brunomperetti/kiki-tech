"""Explicit offline TN double for the existing private PG18 browser profile."""
from copy import deepcopy
from urllib.parse import urlsplit


def install(application, settings):
    from .stage4_fixtures import _guard
    from app.api.routes import tiendanube_controlled_submission as routes
    from app.services import tiendanube_controlled_submission as service
    from app.integrations.tiendanube.client import TiendanubeClient
    from app.database.session import SessionLocal
    with SessionLocal() as db:
        _guard(db)
    # Only these routes receive fake credentials/opt-ins; production config is
    # unchanged. Network:none + socket guard make provider fallback impossible.
    cfg = settings.model_copy(update={
        "kiki_tiendanube_read_enabled": True, "kiki_tiendanube_writes_enabled": True,
        "tiendanube_store_id": "123",
        "tiendanube_admin_domain": "tienda-sintetica.mitiendanube.com",
    })
    from pydantic import SecretStr
    cfg.tiendanube_access_token = SecretStr("SYNTHETIC-TN-NOT-A-CREDENTIAL")
    routes.get_settings = lambda: cfg
    service.get_settings = lambda: cfg
    from app.services import commercial_flow
    from app.api.routes import commercial_flow as commercial_routes
    from app.services import commercial_cards
    commercial_cards.get_settings = lambda: cfg
    commercial_flow.get_settings = lambda: cfg
    commercial_routes.get_settings = lambda: cfg
    products = []
    calls = []
    images = {}
    def transport(method, url, **kwargs):
        path = urlsplit(url).path
        calls.append(method)
        root = "/2025-03/123"
        if method == "GET" and path == root + "/categories":
            return [{"id": 10, "name": {"es": "Dietética de prueba"}, "parent": None}, {"id": 11, "name": {"es": "Semillas de prueba"}, "parent": 10}]
        if method == "GET" and path == root + "/locations":
            return [{"id": "loc-a", "name": "Depósito sintético A"}, {"id": "loc-b", "name": "Depósito sintético B"}]
        if path.startswith(root + "/products/"):
            parts = path.removeprefix(root + "/products/").split("/")
            product = next((p for p in products if str(p["id"]) == parts[0]), None)
            if not product:
                raise AssertionError("Unknown synthetic product")
            pid = product["id"]
            if method == "GET" and len(parts) == 1:
                return deepcopy(product)
            if method == "GET" and parts[1:] == ["variants"]:
                return deepcopy(product["variants"])
            if method == "GET" and parts[1:] == ["images"]:
                return deepcopy(images.get(pid, []))
            if method == "PUT":
                if parts[1:] == ["variants", str(pid * 10)]:
                    product["variants"][0].update(kwargs["payload"])
                    return deepcopy(product["variants"][0])
                if len(parts) == 1 and not ({"variants", "images"} & set(kwargs["payload"])):
                    product.update(kwargs["payload"])
                    return deepcopy(product)
            if method == "POST" and parts[1:] == ["images"]:
                image = {**deepcopy(kwargs["payload"]), "id": 70000 + sum(map(len, images.values()))}
                images.setdefault(pid, []).append(image)
                return deepcopy(image)
            raise AssertionError("Unsupported synthetic product operation")
        if path != root + "/products":
            raise AssertionError("Only the synthetic store is allowed")
        if method == "GET":
            duplicate = [{"id": 990, "name": {"es": "Producto sintético ya existente"},
                          "variants": [{"id": 9901, "sku": "E4-SYNTHETIC-9104009"},
                                       {"id": 9902, "sku": "E4-SYNTHETIC-9104010"}]}]
            result = deepcopy(products + duplicate)
            return result, str(len(result))
        if method != "POST" or kwargs["payload"].get("published") is not False:
            raise AssertionError("Only hidden creation is allowed")
        payload = kwargs["payload"]
        if payload["variants"][0]["sku"] in {"E4-SYNTHETIC-9104011", "E4-SYNTHETIC-9104012"}:
            raise TimeoutError("Synthetic uncertain outcome")
        ident = 5000 + len(products)
        product = {**deepcopy(payload), "id": ident,
                   "variants": [{**payload["variants"][0], "id": ident * 10}]}
        products.append(product)
        return deepcopy(product)
    def client(*args, **kwargs):
        kwargs["transport"] = transport
        return TiendanubeClient(*args, **kwargs)
    service.TiendanubeClient = client
    application.state.synthetic_tn_calls = calls
