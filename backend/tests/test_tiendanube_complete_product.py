"""Same editor/receipt, scoped provider doubles. No real tokens or provider I/O."""
from copy import deepcopy
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import CatalogSnapshot, ImportJobRecord
from app.services import tiendanube_controlled_submission as service
from app.services import tiendanube_product_fields as fields
from app.services.ecomm_api_product_workspace_service import EcommApiProductWorkspace
from app.integrations.tiendanube.client import TiendanubeError
from test_tiendanube_manual_submission import send, case as _case_fixture
from test_stage4_channel_preparation import database as _media_fixture

from test_tiendanube_controlled_submission import settings, USER

case = _case_fixture
database = _media_fixture

CATEGORIES = [{"id": 10, "name": {"es": "Dietética"}, "parent": None},
              {"id": 11, "name": {"es": "Suplementos"}, "parent": 10}]
LOCATIONS = [{"id": "loc-a", "name": "Depósito A"}, {"id": "loc-b", "name": "Depósito B"}]


def saved(db, **values):
    editor = EcommApiProductWorkspace(db)
    item = editor.get("101")
    body = deepcopy(item["fields"])
    body["tiendanube"] = values
    return editor.save("101", body, "DRAFT", item["version"], session=USER)


def prepare(db, selected, target=None):
    return service.prepare_submission(db, USER, settings(), request_key=str(uuid4()), ecomm_id="101",
        operation="UPDATE_CONTENT" if target else "CREATE_HIDDEN", review_mode="MANUAL",
        identity_checks=sorted(service.CHECKS), reason="Revisé los campos y la autorización comercial explícita del operador.",
        selected_fields=selected, target_product_id=target, target_variant_id="8761" if target else None, transport=getattr(Provider, "current", None))


class Provider:
    def __init__(self):
        Provider.current = self
        self.calls, self.images = [], []
        self.product = None
        self.failure = None
    def __call__(self, method, url, **kw):
        from urllib.parse import urlsplit
        path = urlsplit(url).path
        payload = deepcopy(kw.get("payload"))
        self.calls.append((method, path, payload))
        if method == "GET":
            if path.endswith("/categories"):
                return deepcopy(CATEGORIES)
            if path.endswith("/locations"):
                return deepcopy(LOCATIONS)
            if path.endswith("/variants"):
                return deepcopy(self.product["variants"])
            if path.endswith("/images"):
                return deepcopy(self.images)
            if path.endswith("/products/876"):
                return deepcopy(self.product)
            assert kw["include_total"]
            return ([deepcopy(self.product)] if self.product else []), "1" if self.product else "0"
        if self.failure and self.failure(method, path):
            raise TiendanubeError(422)
        if method == "POST" and path.endswith("/products"):
            assert payload["visibility"] == "hidden" and "published" not in payload
            self.product = {**payload, "tags":payload.get("tags",""), "id": 876, "variants": [{**payload["variants"][0], "id": 8761}],
                            "untouched": "preserve"}
            return deepcopy(self.product)
        if method == "POST" and path.endswith("/images"):
            image = {**payload, "id": 990 + len(self.images), "src": "https://cdn.example.com/" + str(len(self.images))}
            self.images.append(image)
            return deepcopy(image)
        assert method == "PUT"
        if path.endswith("/variants/8761"):
            self.product["variants"][0].update(payload)
            return deepcopy(self.product["variants"][0])
        assert path.endswith("/products/876") and not (set(payload) & {"variants", "images"})
        self.product.update(payload)
        return deepcopy(self.product)


def options(db, provider):
    return fields.refresh_options(db, settings(), transport=provider)


def test_complete_hidden_create_and_selected_update_preserve_unselected_data(case):
    provider = Provider()
    with Session(case) as db:
        option = options(db, provider)
        assert len(option["categories"]) == 2 and len(option["locations"]) == 2
        saved(db, price="1500.00", promotional_price="1300.00", stock="12", location_id="loc-b",
              weight="0.500", width="10.00", height="20.00", depth="5.00", categories="10,11", tags="dietética,prueba",
              price_authority="TEST: autorización manual del responsable; no administrado por otra integración.",
              stock_authority="TEST: conteo autorizado del depósito B, sin otra integración administradora.")
        before = EcommApiProductWorkspace(db).get("101")
        item = prepare(db, ["name", "description", "brand", "sku", "barcode", "price", "promotional_price", "stock", "weight", "width", "height", "depth", "categories", "tags", "seo_title"])
        assert item["field_plan"]["variant"]["inventory_levels"] == [{"location_id": "loc-b", "stock": 12}]
        result = send(db, item, provider)
        assert result["state"] == "SUCCEEDED", result
        assert [s["kind"] for s in result["steps"]] == ["create", "variant"]
        assert provider.product["visibility"] == "hidden"
        assert provider.product["categories"] == [10, 11] and provider.product["variants"][0]["weight"] == "0.500"
        assert provider.product["variants"][0]["barcode"] == "7794940000796"
        assert EcommApiProductWorkspace(db).get("101") == before
    with Session(case) as db:
        edit = EcommApiProductWorkspace(db).get("101")
        body = deepcopy(edit["fields"])
        body["description"] = "Descripción revisada manualmente"
        EcommApiProductWorkspace(db).save("101", body, "DRAFT", edit["version"], session=USER)
        item = prepare(db, ["description"], target="876")
        assert set(item["field_plan"]["product"]) == {"description"}
        old = deepcopy(provider.product)
        result = send(db, item, provider)
        assert result["state"] == "SUCCEEDED", result
        assert provider.product["description"] != old["description"]
        assert {k: v for k, v in provider.product.items() if k != "description"} == {k: v for k, v in old.items() if k != "description"}
        calls = len(provider.calls)
        assert send(db, item, provider)["state"] == "SUCCEEDED" and len(provider.calls) == calls


@pytest.mark.parametrize("key,value", [("price", "0"), ("price", "NaN"), ("weight", "-1"), ("stock", "-2"), ("stock", "infinite")])
def test_invalid_economics_or_measurement_block_without_provider_calls(case, key, value):
    with Session(case) as db:
        saved(db, **{key: value})
        with pytest.raises(ValueError):
            prepare(db, ["name", key])


def test_prices_require_authorized_source_not_capture_stock(case):
    with Session(case) as db:
        saved(db, price="1500", stock="12")
        with pytest.raises(ValueError, match="fuente autorizada"):
            prepare(db, ["name", "price"])
        with pytest.raises(ValueError, match="autorización"):
            prepare(db, ["name", "stock"])


def test_category_ids_require_current_store_options_and_no_silent_empty_replace(case):
    with Session(case) as db:
        saved(db, categories="10")
        with pytest.raises(ValueError, match="categorías"):
            prepare(db, ["name", "categories"])
        provider = Provider()
        options(db, provider)
        saved(db, categories="999")
        with pytest.raises(ValueError, match="categoría"):
            prepare(db, ["categories"])
        saved(db)
        item = prepare(db, ["name", "categories"])
        assert "categories" not in item["payload_preview"]


def test_update_requires_exact_persisted_remote_link_not_typed_id(case):
    with Session(case) as db, pytest.raises(ValueError, match="registrado"):
        prepare(db, ["name"], target="876")


def test_media_without_current_permission_is_blocked_only_when_selected(case):
    with Session(case) as db:
        editor = EcommApiProductWorkspace(db)
        current = editor.get("101")
        body = deepcopy(current["fields"])
        body["media"] = [{"kind": "IMAGE", "url": "https://example.com/image.jpg", "alt": "Prueba", "source_url": "https://example.com/product"}]
        editor.save("101", body, "DRAFT", current["version"], session=USER)
        assert prepare(db, ["name"])["state"] == "PREVIEW"
        with pytest.raises(ValueError, match="permiso"):
            prepare(db, ["name", "images"])


def test_known_partial_success_retains_product_id_and_no_automatic_resend(case):
    provider = Provider()
    provider.failure = lambda method, path: path.endswith("/variants/8761")
    with Session(case) as db:
        saved(db, weight="0.500")
        item = prepare(db, ["name", "weight"])
        result = send(db, item, provider)
        assert result["state"] == "PARTIAL" and result["target_product_id"] == "876"
        assert [s["state"] for s in result["steps"]] == ["SUCCEEDED", "FAILED"]
        calls = len(provider.calls)
        assert send(db, item, provider)["state"] == "PARTIAL" and len(provider.calls) == calls
        assert fields.linked_products(db, "123", "101") == [{"product_id": "876", "variant_id": "8761"}]
        assert fields.linked_products(db, "other", "101") == []


def test_timeout_after_write_retains_durable_unknown_intent(case):
    provider = Provider()
    def transport(method, url, **kw):
        if method == "PUT":
            raise TimeoutError("sensitive provider output must not be logged")
        return provider(method, url, **kw)
    with Session(case) as db:
        saved(db, weight="0.500")
        result = send(db, prepare(db, ["name", "weight"]), transport)
        assert result["state"] == "UNKNOWN" and result["target_product_id"] == "876"
        assert result["steps"][-1]["state"] == "UNKNOWN"
        assert "sensitive provider" not in str(db.scalar(select(ImportJobRecord)).diagnostics)


def test_monthly_editor_and_ledger_survive_reload_without_touching_master(case):
    with Session(case) as db:
        before = deepcopy(db.scalar(select(CatalogSnapshot)).payload)
        saved(db, weight="0.500", tags="prueba")
    with Session(case) as db:
        assert fields.attributes(EcommApiProductWorkspace(db).get("101")["fields"])["weight"] == "0.500"
        assert db.scalar(select(CatalogSnapshot)).payload == before


def test_actual_documented_image_permission_upload_and_replay_without_duplicate(database):
    from test_stage4_channel_preparation import bind_media, IDENT
    provider = Provider()
    with Session(database) as db:
        bind_media(db)
        item = service.prepare_submission(db, USER, settings(), request_key=str(uuid4()), ecomm_id=IDENT,
            operation="CREATE_HIDDEN", review_mode="MANUAL", selected_fields=["name", "description", "images"],
            identity_checks=sorted(service.CHECKS), reason="Revisión explícita del permiso de la imagen y de esta variante sintética.")
        assert len(item["field_plan"]["images"]) == 1
        result = send(db, item, provider)
        assert result["state"] == "SUCCEEDED", result
        assert [s["kind"] for s in result["steps"]] == ["create", "image"]
        assert len(provider.images) == 1
        # Same immutable URL/rights, new human-confirmed update: read the remote
        # images and persisted source->ID mapping; do not upload the CDN copy twice.
        again = service.prepare_submission(db, USER, settings(), request_key=str(uuid4()), ecomm_id=IDENT,
            operation="UPDATE_CONTENT", review_mode="MANUAL", selected_fields=["images"],
            target_product_id="876", target_variant_id="8761", identity_checks=sorted(service.CHECKS),
            reason="Revisión humana de la misma imagen previamente enviada, sin duplicarla.", transport=provider)
        result = send(db, again, provider)
        assert result["state"] == "SUCCEEDED", result
        assert result["steps"] == [] or result["steps"][0]["state"] == "SKIPPED_ALREADY_PRESENT"
        assert len(provider.images) == 1


def test_permission_revocation_after_preview_blocks_all_provider_writes(database):
    from test_stage4_channel_preparation import bind_media, IDENT
    from app.services.documental.storage import Dossier
    with Session(database) as db:
        bind_media(db)
        item = service.prepare_submission(db, USER, settings(), request_key=str(uuid4()), ecomm_id=IDENT,
            operation="CREATE_HIDDEN", review_mode="MANUAL", selected_fields=["name", "images"],
            identity_checks=sorted(service.CHECKS), reason="Revisión humana del permiso de uso de la imagen de prueba.")
        row = db.get(Dossier, IDENT)
        history = deepcopy(row.history)
        next(e for e in reversed(history) if e["action"] == "MEDIA_RIGHTS_REVIEW")["detail"]["decision"] = "REVOKED"
        row.history = history
        db.commit()
        provider = Provider()
        result = send(db, item, provider)
        assert result["state"] == "BLOCKED"
        assert not any(m != "GET" for m, _, _ in provider.calls)


def test_external_video_is_sent_only_with_current_existing_media_permission(case, monkeypatch):
    # Permissions themselves have actual-document coverage above. This boundary
    # verifies the provider contract: one external URL, no native-video upload.
    monkeypatch.setattr(fields, "media_plan", lambda *args: ([], "https://licensed.example.com/video", [{"fixture_permission": True}]))
    provider = Provider()
    with Session(case) as db:
        item = prepare(db, ["name", "video_url"])
        assert item["field_plan"]["product"]["video_url"] == "https://licensed.example.com/video"
        assert send(db, item, provider)["state"] == "SUCCEEDED"
        assert not any("video" in path for _, path, _ in provider.calls)


def test_visibility_writes_are_always_blocked_even_with_authorized_economics(case):
    provider = Provider()
    with Session(case) as db:
        assert send(db, prepare(db, ["name"]), provider)["state"] == "SUCCEEDED"
        saved(db, visibility="visible", price="1500", stock="12",
              price_authority="TEST responsable autoriza precio de ensayo.",
              stock_authority="TEST responsable autoriza stock de ensayo.")
        before = len(provider.calls)
        for value in ("visible", "unlisted", "hidden"):
            saved(db, visibility=value)
            with pytest.raises(ValueError, match="campos compatibles"):
                prepare(db, ["visibility"], target="876")
        assert len(provider.calls) == before
        assert provider.product["visibility"] == "hidden"


def test_explicit_category_removal_only_in_update(case):
    provider = Provider()
    with Session(case) as db:
        options(db, provider)
        saved(db, categories="10")
        assert send(db, prepare(db, ["name", "categories"]), provider)["state"] == "SUCCEEDED"
        saved(db)
        assert "categories" not in prepare(db, ["categories"], target="876")["field_plan"]["product"]
        saved(db, clear_categories="SI")
        item = prepare(db, ["categories"], target="876")
        assert item["field_plan"]["product"] == {"categories": []}
        assert send(db, item, provider)["state"] == "SUCCEEDED"
        assert provider.product["categories"] == []


def test_scope_and_pagination_resource_allowlist_have_no_destructive_routes():
    from app.integrations.tiendanube.client import TiendanubeClient
    calls = []
    def response(method, url, **kw):
        calls.append((method, url))
        return [{"id": n + 1} for n in range(100)] if "page=1&" in url else []
    client = TiendanubeClient("123", "synthetic-only", user_agent="isolated fixture", transport=response)
    assert len(client.list_resource("categories")) == 100
    assert len(calls) == 2 and all(m == "GET" for m, _ in calls)
    with pytest.raises(ValueError):
        client.list_resource("tokens")
    with pytest.raises(PermissionError):
        client.write_resource("876", "variant", {"stock": 1}, variant_id="8761")
    assert len(calls) == 2


def test_new_option_and_submission_routes_require_session_and_csrf(case):
    from app.api.routes import tiendanube_controlled_submission as routes
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from unittest.mock import patch
    app = FastAPI()
    app.include_router(routes.router)
    cfg = settings()
    cfg.kiki_v2_enabled = cfg.kiki_channel_workspace_enabled = True
    def db_factory():
        with Session(case) as db:
            yield db
    app.dependency_overrides[routes.get_db] = db_factory
    with patch.object(routes, "get_settings", lambda: cfg), TestClient(app) as client:
        base = "/api/ecomm-app/workspace/channels/tn/submissions"
        assert client.get(base + "/options/current").status_code == 401
        assert client.post(base + "/options/refresh").status_code == 401
        app.dependency_overrides[routes.require_session] = lambda: USER
        assert client.post(base + "/options/refresh").status_code == 403


def test_channel_metadata_is_versioned_and_preserved_by_legacy_editor_without_polluting_attributes(case):
    with Session(case) as db:
        current = saved(db, weight="0.500", tags="ensayo")
        assert current["fields"]["tiendanube"]["weight"] == "0.500"
        assert not any(row["name"].startswith("Tiendanube:") for row in current["fields"]["attributes"])
        legacy = deepcopy(current["fields"])
        del legacy["tiendanube"]
        legacy["description"] = "Edición desde el contrato anterior"
        updated = EcommApiProductWorkspace(db).save("101", legacy, "DRAFT", current["version"], session=USER)
        assert updated["fields"]["tiendanube"] == current["fields"]["tiendanube"]
        with pytest.raises(ValueError, match="otra sesión"):
            EcommApiProductWorkspace(db).save("101", legacy, "DRAFT", current["version"], session=USER)
        body = deepcopy(updated["fields"])
        body["tiendanube"] = {}
        cleared = EcommApiProductWorkspace(db).save("101", body, "DRAFT", updated["version"], session=USER)
        assert cleared["fields"]["tiendanube"] == {}
        assert "tiendanube" in cleared["history"][-1]["changes"]


@pytest.mark.parametrize("value", [{"stock": 12}, {"price": "x" * 451}, {"unrecognized": "field"}, []])
def test_channel_editor_metadata_has_a_bounded_allowlist(case, value):
    with Session(case) as db:
        item = EcommApiProductWorkspace(db).get("101")
        body = deepcopy(item["fields"])
        body["tiendanube"] = value
        with pytest.raises(ValueError, match="Tiendanube"):
            EcommApiProductWorkspace(db).save("101", body, "DRAFT", item["version"], session=USER)


def test_second_image_rejection_records_first_image_and_pending_image_without_repeating(case, monkeypatch):
    images = [{"src": f"https://licensed.example.com/{n}.jpg", "position": n, "seo": {"es": {"alt": f"Foto {n}"}}} for n in (1, 2)]
    # Boundary orchestration only; actual original/permission integration is
    # exercised independently by test_actual_documented_image_permission_*.
    monkeypatch.setattr(fields, "media_plan", lambda *args: (images, None, [{"synthetic_permission": True}]))
    provider = Provider()
    provider.failure = lambda method, path: path.endswith("/images") and len(provider.images) == 1
    with Session(case) as db:
        item = prepare(db, ["name", "images"])
        result = send(db, item, provider)
        assert result["state"] == "PARTIAL" and result["target_product_id"] == "876"
        assert [s["state"] for s in result["steps"]] == ["SUCCEEDED", "SUCCEEDED", "FAILED"]
        assert result["pending_operations"] == [{"operation": "image", "fields": [images[1]["src"]]}]
        calls = len(provider.calls)
        assert send(db, item, provider)["state"] == "PARTIAL" and len(provider.calls) == calls


def test_unselected_optional_barcode_is_not_sent_but_creation_keeps_required_identity(case):
    with Session(case) as db:
        without_code = prepare(db, ["name"])
        assert without_code["payload_preview"]["variants"] == [{"sku": "2500"}]
        with_code = prepare(db, ["name", "barcode"])
        assert with_code["payload_preview"]["variants"] == [{"sku": "2500", "barcode": "7794940000796"}]


def test_actual_editor_api_dto_accepts_channel_metadata_and_keeps_legacy_proposal_shape():
    from app.api.routes.ecomm_api_workspace import SaveProductEdit
    legacy = SaveProductEdit(expected_version=1, status="DRAFT", fields={"title": "Prueba"})
    assert "tiendanube" not in legacy.fields.model_dump()
    extended = SaveProductEdit(expected_version=1, status="DRAFT", fields={"title": "Prueba", "tiendanube": {"weight": "0.500"}})
    assert extended.fields.model_dump()["tiendanube"] == {"weight": "0.500"}
    assert extended.model_dump()["fields"]["tiendanube"] == {"weight": "0.500"}


def test_confirmed_partial_image_recovery_skips_sent_assets_across_repeated_equal_plans(case, monkeypatch):
    images = [{"src": f"https://licensed.example.com/{n}.jpg", "position": n, "seo": {"es": {"alt": f"Foto {n}"}}} for n in (1, 2, 3)]
    monkeypatch.setattr(fields, "media_plan", lambda _db, _actor, _item, selected: (images, None, [{"synthetic_permission": True}]) if "images" in selected else ([], None, []))
    provider = Provider()
    with Session(case) as db:
        assert send(db, prepare(db, ["name"]), provider)["state"] == "SUCCEEDED"
        provider.failure = lambda method, path: path.endswith("/images") and len(provider.images) == 1
        first = send(db, prepare(db, ["images"], target="876"), provider)
        assert first["state"] == "PARTIAL" and len(provider.images) == 1
        # Same image-only field plan, explicitly confirmed again. First CDN
        # image is recognized by its persisted remote ID, not its changed src.
        provider.failure = lambda method, path: path.endswith("/images") and len(provider.images) == 2
        second = send(db, prepare(db, ["images"], target="876"), provider)
        assert second["state"] == "PARTIAL" and len(provider.images) == 2
        assert [s["state"] for s in second["steps"]] == ["SKIPPED_ALREADY_PRESENT", "SUCCEEDED", "FAILED"]
        provider.failure = None
        recovered = send(db, prepare(db, ["images"], target="876"), provider)
        assert recovered["state"] == "SUCCEEDED" and len(provider.images) == 3
        assert [s["state"] for s in recovered["steps"]] == ["SKIPPED_ALREADY_PRESENT", "SKIPPED_ALREADY_PRESENT", "SUCCEEDED"]
        assert recovered["pending_operations"] == []
        calls = len(provider.calls)
        assert send(db, recovered, provider)["state"] == "SUCCEEDED" and len(provider.calls) == calls


@pytest.mark.parametrize("uncertain_state", ["UNKNOWN", "RUNNING", "SENDING"])
def test_uncertain_images_remain_blocked_even_when_other_images_were_successful(case, monkeypatch, uncertain_state):
    images = [{"src": f"https://licensed.example.com/{n}.jpg", "position": n, "seo": {"es": {"alt": f"Foto {n}"}}} for n in (1, 2)]
    monkeypatch.setattr(fields, "media_plan", lambda _db, _actor, _item, selected: (images, None, [{"synthetic_permission": True}]) if "images" in selected else ([], None, []))
    provider = Provider()
    with Session(case) as db:
        assert send(db, prepare(db, ["name"]), provider)["state"] == "SUCCEEDED"
        provider.failure = lambda method, path: path.endswith("/images") and len(provider.images) == 1
        partial = send(db, prepare(db, ["images"], target="876"), provider)
        row = db.get(ImportJobRecord, partial["id"])
        data = deepcopy(row.diagnostics)
        data["steps"][-1]["state"] = "SENDING" if uncertain_state == "RUNNING" else uncertain_state
        row.unknown_columns = data
        row.status = "PARTIAL" if uncertain_state == "SENDING" else uncertain_state
        db.commit()
        if uncertain_state == "SENDING":
            # Changing the plan must not bypass an unresolved write intent.
            images.append({"src": "https://licensed.example.com/3.jpg", "position": 3, "seo": {"es": {"alt": "Foto 3"}}})
        retry = prepare(db, ["images"], target="876")
        calls = len(provider.calls)
        with pytest.raises(ValueError, match="envío previo"):
            send(db, retry, provider)
        assert len(provider.calls) == calls and len(provider.images) == 1

def test_locations_documented_get_and_localized_names():
    from urllib.parse import urlsplit
    from app.integrations.tiendanube.client import TiendanubeClient

    def transport(method, url, **kwargs):
        parsed = urlsplit(url)
        assert method == "GET"
        if parsed.path.endswith("/locations"):
            assert parsed.query == ""
            return [{"id": "01HTMFDH09VC6E2Q8KGTGP44D3", "name": {"es_AR": "Depósito central"}}]
        assert parsed.path.endswith("/categories")
        return deepcopy(CATEGORIES)

    client = TiendanubeClient("123", "synthetic-token", user_agent="test", transport=transport)
    result = fields.read_options(client)
    assert result["locations"] == [{"id": "01HTMFDH09VC6E2Q8KGTGP44D3", "name": "Depósito central"}]
    assert result["locations_error"] is None


@pytest.mark.parametrize("status", [401, 403, 404, 429, 502])
def test_locations_error_retains_categories_and_blocks_stock(status):
    class Client:
        def list_resource(self, resource):
            if resource == "locations":
                raise TiendanubeError(status)
            return deepcopy(CATEGORIES)

    result = fields.read_options(Client())
    assert len(result["categories"]) == 2
    assert result["locations"] == []
    assert f"HTTP {status}" in result["locations_error"]
    assert "Stock bloqueado" in result["locations_error"]
