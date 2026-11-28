"""Store-scoped links only; no external access, credentials or receipt writes."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from app.services.tiendanube_controlled_submission import admin_product_url


@pytest.mark.parametrize("domain,ident", [("kikimarket.mitiendanube.com", "384303454"),
    ("otra-tienda.mitiendanube.com", "12345"), ("tienda-ejemplo.com", "56789")])
def test_configured_store_domain_not_global_route_or_fixed_product(domain, ident):
    cfg = SimpleNamespace(tiendanube_store_id="123", tiendanube_admin_domain=domain)
    audit = {"store_id": "123", "target_product_id": ident}
    before = deepcopy(audit)
    assert admin_product_url(cfg, audit, "SUCCEEDED") == f"https://{domain}/admin/products/{ident}"
    assert audit == before


@pytest.mark.parametrize("domain", ["", "localhost", "127.0.0.1", "169.254.169.254", "2130706433", "0x7f.0.0.1", "https://tienda.com", "user@tienda.com", "tienda.com/path", "tienda.com:443", "tienda.com?token=x", "tienda.com#x", "tienda..com", "-tienda.com", "tienda.local", "tienda.internal", "tienda.com\r\nHost:evil.com", None])
def test_unconfigured_or_unsafe_host_never_creates_navigation_link(domain):
    cfg = SimpleNamespace(tiendanube_store_id="123", tiendanube_admin_domain=domain)
    assert admin_product_url(cfg, {"store_id": "123", "target_product_id": "345"}, "SUCCEEDED") is None


@pytest.mark.parametrize("state,store,ident", [("UNKNOWN", "123", "345"), ("RUNNING", "123", "345"),
    ("FAILED", "123", "345"), ("SUCCEEDED", "other", "345"), ("SUCCEEDED", "123", "None"),
    ("SUCCEEDED", "123", "1/../2"), ("SUCCEEDED", "123", None)])
def test_no_link_for_unconfirmed_foreign_store_or_invalid_id(state, store, ident):
    cfg = SimpleNamespace(tiendanube_store_id="123", tiendanube_admin_domain="tienda.mitiendanube.com")
    assert admin_product_url(cfg, {"store_id": store, "target_product_id": ident}, state) is None
