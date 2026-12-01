"""Offline acceptance: persistent editor and stateful remote double, never KIKI data."""

from copy import deepcopy
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.integrations.tiendanube.client import (
    TiendanubeClient,
    TiendanubeVerificationError,
)
from app.services.tiendanube_consistency import (
    hidden,
    merge_tags,
    verification,
    remote_pin,
)
from app.services.commercial_incremental import compare_fields, decision_record
from app.services.commercial_cards import cards, approve
from app.services.commercial_flow import CommercialFlow
from app.services.ecomm_api_product_workspace_service import EcommApiProductWorkspace
from app.services import tiendanube_controlled_submission as submissions
from test_commercial_three_step import engine as _engine, factory as _factory, decision
from test_documental_complete_draft_flow import IDENT
from test_stage3_pipeline import USER
from test_tiendanube_controlled_submission import settings
from test_tiendanube_complete_product import Provider
from test_tiendanube_manual_submission import case as _manual_case
from test_tiendanube_complete_product import prepare as prepare_fields
from test_tiendanube_manual_submission import send as send_fields


@pytest.fixture
def engine(tmp_path, monkeypatch):
    yield from _engine.__wrapped__(tmp_path, monkeypatch)


@pytest.fixture
def factory(monkeypatch):
    return _factory.__wrapped__(monkeypatch)


case = _manual_case


@pytest.mark.parametrize(
    "visibility,published,allowed",
    [
        ("hidden", False, True),
        ("hidden", True, False),
        ("visible", True, False),
        ("unlisted", False, False),
        (None, False, False),
        ("", False, False),
    ],
)
def test_visibility_is_independent_from_published_boolean(
    visibility, published, allowed
):
    assert hidden({"visibility": visibility, "published": published}) is allowed


@pytest.mark.parametrize(
    "kind,payload",
    [
        ("product", {"description": {"es": "Nuevo"}}),
        ("image", {"src": "https://example.invalid/image.jpg"}),
        ("variant", {"stock": 5}),
        ("variant", {"price": "1500.00"}),
    ],
)
@pytest.mark.parametrize("visibility", ["visible", "unlisted", None])
def test_every_client_update_path_blocks_unsafe_visibility(kind, payload, visibility):
    calls = []

    def transport(method, url, **kwargs):
        calls.append(method)
        assert method == "GET", "Unsafe destination must never receive a write"
        return {"id": 876, "visibility": visibility, "published": False}

    client = TiendanubeClient(
        "123", "SYNTHETIC", user_agent="test", writes_enabled=True, transport=transport
    )
    with pytest.raises(ValueError, match="Bloqueado"):
        client.write_resource("876", kind, payload, variant_id="8761")
    assert calls == ["GET"]


def test_unknown_origin_requires_review_and_discard_is_preserved():
    old = {"description": "Texto humano anterior"}
    proposal = {
        "description": {
            "value": "Ingredientes: semillas.",
            "evidence_ids": ["fact:1"],
            "clauses": ["Ingredientes: semillas."],
        }
    }
    rows = compare_fields(old, proposal)
    assert rows["description"]["operation"] == "REVISAR"
    assert rows["description"]["requires_explicit_choice"]
    retained = decision_record(old, {}, proposal, rows)
    assert (
        compare_fields(old, proposal, {"field_decisions": retained})["description"][
            "operation"
        ]
        == "CONSERVAR"
    )
    assert retained["description"]["evidence_ids"] == []


def test_tags_merge_preserves_remote_terms_and_never_fabricates_attributes():
    assert (
        merge_tags("Dietética, Semillas", "semillas, 250 g")
        == "Dietética, Semillas, 250 g"
    )
    with pytest.raises(ValueError):
        merge_tags(None, "semillas")


def test_http_200_wrong_content_is_mismatch_and_html_equivalence_is_limited():
    product = {
        "id": 876,
        "visibility": "hidden",
        "description": {"es": "<p>Ingredientes: semillas.</p>"},
    }
    plan = {
        "product": {"description": {"es": "Ingredientes: semillas."}},
        "variant": {},
    }
    assert verification(product, plan)["state"] == "SUCCEEDED_VERIFIED"
    product["description"]["es"] = "Descripción provisional"
    assert verification(product, plan)["mismatches"] == ["description"]


@pytest.mark.parametrize("outcome", ["mismatch", "read-failure"])
def test_confirmed_write_with_failed_readback_is_never_reported_verified(outcome):
    provider = Provider()

    def transport(method, url, **kw):
        if method == "GET" and url.endswith("/products/876"):
            if outcome == "read-failure":
                raise TimeoutError("Synthetic read failure")
            result = deepcopy(provider.product)
            result["description"] = {"es": "Texto remoto incorrecto"}
            return result
        return provider(method, url, **kw)

    client = TiendanubeClient(
        "123", "SYNTHETIC", user_agent="test", writes_enabled=True, transport=transport
    )
    with pytest.raises(TiendanubeVerificationError) as exc:
        client.create_hidden_product_payload(
            {
                "name": {"es": "Producto sintético"},
                "description": {"es": "Texto aprobado"},
                "visibility": "hidden",
                "variants": [{"sku": "fixture"}],
            }
        )
    assert exc.value.verification["state"] == (
        "MISMATCH" if outcome == "mismatch" else "PENDING_VERIFICATION"
    )
    assert sum(c[0] == "POST" for c in provider.calls) == 1


def test_existing_provisional_description_is_enriched_saved_sent_and_read_back(
    engine, factory, monkeypatch
):
    provider = Provider()
    cfg = settings(True)
    cfg.kiki_editorial_executor_enabled = False
    cfg.kiki_document_workspace_enabled = True
    cfg.kiki_document_resumable_intake_enabled = True
    monkeypatch.setattr("app.services.commercial_flow.get_settings", lambda: cfg)
    with Session(engine) as db:
        editor = EcommApiProductWorkspace(db)
        initial = editor.get(IDENT)
        baseline = deepcopy(initial["fields"])
        baseline.update(
            title="Ficha provisional de prueba",
            description="Descripción provisional de KIKI",
        )
        editor.save(IDENT, baseline, "DRAFT", initial["version"], session=USER)
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        assert row["current"]["description"] == "Descripción provisional de KIKI"
        assert "description" in row["changes"]
        assert (
            row["fields"]["description"] == "Descripción provisional de KIKI"
        )  # No automatic overwrite.
        result = approve(flow, job["id"], [decision(row)])
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        approved = editor.get(IDENT)
        assert approved["fields"]["description"] != "Descripción provisional de KIKI"
        assert row["changes"]["details"]["value"] in approved["fields"]["description"]

        def prepare(target=None):
            return submissions.prepare_submission(
                db,
                USER,
                cfg,
                request_key=str(uuid4()),
                ecomm_id=IDENT,
                operation="UPDATE_CONTENT" if target else "CREATE_HIDDEN",
                review_mode="MANUAL",
                selected_fields=[
                    "name",
                    "description",
                    "brand",
                    "sku",
                    "barcode",
                    "seo_title",
                    "seo_description",
                ],
                target_product_id="876" if target else None,
                target_variant_id="8761" if target else None,
                identity_checks=sorted(submissions.CHECKS),
                reason="Revisión humana de la ficha sintética y el contenido exacto enviado.",
                transport=provider,
            )

        def send(receipt):
            return submissions.send_submission(
                db,
                USER,
                cfg,
                receipt["id"],
                expected_revision=receipt["revision"],
                expected_preview_fingerprint=receipt["preview_fingerprint"],
                confirm=True,
                transport=provider,
            )

        created = send(prepare())
        assert created["result_state"] == "SUCCEEDED_VERIFIED", created
        pid = created["target_product_id"]
        # Simulate the existing remote product's provisional description; next
        # explicit update must project the approved editor, not the old text.
        provider.product["description"] = {"es": "Descripción provisional de KIKI"}
        provider.product["tags"] = "Categoría humana existente"
        preview = prepare(target=True)
        assert (
            "Descripción provisional"
            not in preview["payload_preview"]["description"]["es"]
        )
        completed = send(preview)
        assert completed["result_state"] == "SUCCEEDED_VERIFIED", completed
        assert completed["catalog_detail_updated"] is True
        from sqlalchemy import select
        from app.database.models import CatalogSnapshot

        detail = db.scalar(
            select(CatalogSnapshot).where(
                CatalogSnapshot.source == "TN_DETAIL:123:" + pid
            )
        )
        assert (
            detail.payload[0]["product"]["description"]
            == preview["payload_preview"]["description"]
        )
        assert detail.payload[0]["ecomm_id"] == IDENT
        assert completed["target_product_id"] == pid
        assert provider.product["visibility"] == "hidden"
        assert (
            completed["verification"]["actual"]["description"]
            == preview["payload_preview"]["description"]
        )
        assert provider.product["tags"] == "Categoría humana existente"
        assert all(
            "price" not in (payload or {}) and "stock" not in (payload or {})
            for method, _, payload in provider.calls
            if method != "GET"
        )
        assert editor.get(IDENT)["version"] == approved["version"]
        before = len(provider.calls)
        assert send(preview)["result_state"] == "SUCCEEDED_VERIFIED"
        assert len(provider.calls) == before


def test_target_pin_detects_tags_and_visibility_change():
    old = {"id": 876, "visibility": "hidden", "tags": "Semillas"}
    assert remote_pin(old) != remote_pin({**old, "tags": "Otro término humano"})
    assert remote_pin(old) != remote_pin({**old, "visibility": "unlisted"})


@pytest.mark.parametrize("change", ["tags", "visible", "unlisted", "unknown"])
def test_changed_live_target_blocks_update_without_a_write(case, change):
    provider = Provider()
    with Session(case) as db:
        first = send_fields(
            db, prepare_fields(db, ["name", "description", "sku", "barcode"]), provider
        )
        assert first["result_state"] == "SUCCEEDED_VERIFIED"
        preview = prepare_fields(db, ["description"], target="876")
        if change == "tags":
            provider.product["tags"] = "Nueva decisión externa"
        else:
            provider.product["visibility"] = {
                "visible": "visible",
                "unlisted": "unlisted",
                "unknown": None,
            }[change]
        writes = sum(c[0] != "GET" for c in provider.calls)
        result = send_fields(db, preview, provider)
        assert result["state"] == "BLOCKED", result
        assert sum(c[0] != "GET" for c in provider.calls) == writes


def test_existing_remote_tags_are_added_and_verified_without_erasing_terms(case):
    provider = Provider()
    with Session(case) as db:
        assert (
            send_fields(db, prepare_fields(db, ["name"]), provider)["result_state"]
            == "SUCCEEDED_VERIFIED"
        )
        provider.product["tags"] = "Término humano, Semillas"
        editor = EcommApiProductWorkspace(db)
        old = editor.get("101")
        fields = deepcopy(old["fields"])
        fields["tiendanube"] = {
            **fields.get("tiendanube", {}),
            "tags": "semillas, 30 cápsulas",
        }
        editor.save("101", fields, "DRAFT", old["version"], session=USER)
        preview = prepare_fields(db, ["tags"], target="876")
        assert (
            preview["payload_preview"]["tags"]
            == "Término humano, Semillas, 30 cápsulas"
        )
        result = send_fields(db, preview, provider)
        assert result["result_state"] == "SUCCEEDED_VERIFIED", result
        assert provider.product["tags"] == preview["payload_preview"]["tags"]


@pytest.mark.parametrize("failure", ["robots", "format", "network"])
def test_failed_thumbnail_is_persisted_and_repeated_click_does_not_spend_another_request(
    engine, factory, monkeypatch, failure
):
    from types import SimpleNamespace
    from test_semantic_product_recovery import archived_case, action
    from app.services.commercial_enrichment_operations import (
        media_context,
        preview_resource,
    )
    from app.services.documental import source_fetch

    calls = []

    def blocked(*args, **kwargs):
        calls.append(True)
        if failure == "robots":
            raise source_fetch.SourceTransportError(
                "robots bloquea lectura", code="SOURCE_ROBOTS_BLOCKED"
            )
        if failure == "format":
            raise ValueError(
                "Imagen de identificación rechazada: firma, dimensiones o formato"
            )
        raise source_fetch.SourceTransportError("Red de ensayo no disponible")

    monkeypatch.setattr(source_fetch, "fetch_preview_image", blocked)
    with Session(engine) as db:
        document, _ = archived_case(db, monkeypatch)
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        action(flow, job, document, "REPARSE")
        action(flow, job, document, "REVIEW_IDENTITY", version=2)
        image = media_context(flow, job["id"], IDENT)["candidates"][0]
        request = SimpleNamespace(
            url=image["url"],
            document_id=image["document_id"],
            document_version=image["document_version"],
        )
        for _ in range(2):
            with pytest.raises(ValueError, match="Miniatura"):
                preview_resource(flow, job["id"], IDENT, request)
        assert len(calls) == 1
        current = flow.service._job(job["id"])
        assert current.items[0]["automation"]["image_previews"]["count"] == 1
        assert not EcommApiProductWorkspace(db).get(IDENT)["fields"]["media"]


@pytest.mark.parametrize(
    "claim",
    ["Sin gluten", "Apto diabéticos", "Alto en proteínas", "Orgánico certificado"],
)
def test_automatic_tags_do_not_promote_regulated_title_claims(claim):
    from app.services.documental.commercial_enrichment import suggested_tags

    value = suggested_tags(
        {
            "title": "Chocolate " + claim + " · Marca de ensayo · 50 g",
            "brand": "Marca de ensayo",
        }
    )
    assert claim.casefold() not in value
    assert "marca de ensayo" in value and "50 g" in value


def test_tags_do_not_approve_unselected_proposed_identity(engine, factory):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        assert row["tag_suggestion"]
        result = approve(
            flow, job["id"], [decision(row, fields={}, include_suggested_tags=True)]
        )
        assert result["items"][0]["state"] == "CONFLICT"
        assert EcommApiProductWorkspace(db).get(IDENT)["version"] == 0


def test_missing_readback_field_is_pending_not_a_verified_absence():
    product = {"id": 876, "visibility": "hidden"}
    plan = {"product": {"seo_title": {"es": "SEO aprobado"}}, "variant": {}}
    result = verification(product, plan)
    assert result["state"] == "PENDING_VERIFICATION"
    assert result["missing_fields"] == ["seo_title"]
    product["seo_title"] = {"es": "Texto remoto diferente"}
    assert verification(product, plan)["state"] == "MISMATCH"


@pytest.mark.parametrize("variants", [None, [], [{"id": 1}, {"id": 2}]])
def test_hidden_destination_with_unknown_or_multiple_variants_is_blocked_before_write(
    variants,
):
    calls = []

    def transport(method, url, **kw):
        calls.append(method)
        return {"id": 876, "visibility": "hidden", "variants": variants}

    client = TiendanubeClient(
        "123", "SYNTHETIC", user_agent="test", writes_enabled=True, transport=transport
    )
    with pytest.raises(ValueError, match="Bloqueado"):
        client.write_resource("876", "product", {"description": {"es": "Texto"}})
    assert calls == ["GET"]


def test_local_evidence_changed_during_confirmed_write_is_not_reported_verified():
    provider = Provider()
    client = TiendanubeClient(
        "123", "SYNTHETIC", user_agent="test", writes_enabled=True, transport=provider
    )

    def changed():
        raise ValueError("La evidencia fue revocada durante la respuesta simulada")

    client.before_dispatch = changed
    with pytest.raises(TiendanubeVerificationError) as exc:
        client.create_hidden_product_payload(
            {
                "name": {"es": "Producto sintético"},
                "visibility": "hidden",
                "variants": [{"sku": "fixture"}],
            }
        )
    assert exc.value.verification["state"] == "MISMATCH"
    assert "local_evidence" in exc.value.verification["mismatches"]
    assert sum(c[0] == "POST" for c in provider.calls) == 1


@pytest.mark.parametrize("human_classification", [False, True])
def test_explicit_unchanged_remote_categories_fill_missing_internal_labels_only(
    engine, factory, monkeypatch, human_classification
):
    monkeypatch.setattr(
        "app.services.commercial_cards.option_snapshot",
        lambda *args: {
            "categories": [
                {"id": 10, "name": "Dietética de prueba", "parent": None},
                {"id": 11, "name": "Semillas de prueba", "parent": 10},
            ],
            "captured_at": "synthetic",
        },
    )
    with Session(engine) as db:
        editor = EcommApiProductWorkspace(db)
        original = editor.get(IDENT)
        fields = deepcopy(original["fields"])
        fields["tiendanube"] = {"categories": "10,11"}
        if human_classification:
            fields["category"] = "Clasificación humana preservada"
            fields["subcategory"] = "Subcategoría humana preservada"
        editor.save(IDENT, fields, "DRAFT", original["version"], session=USER)
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        result = approve(flow, job["id"], [decision(row, category_ids=[10, 11])])
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        saved = editor.get(IDENT)["fields"]
        assert saved["category"] == (
            "Clasificación humana preservada"
            if human_classification
            else "Dietética de prueba"
        )
        assert saved["subcategory"] == (
            "Subcategoría humana preservada"
            if human_classification
            else "Semillas de prueba"
        )


def test_real_leaf_category_resolves_its_known_parent_without_adding_remote_ids():
    from app.services.commercial_cards import fill_internal_classification

    root = {"id": 10, "name": "Dietética", "parent": None}
    leaf = {"id": 11, "name": "Semillas", "parent": 10}
    fields = {"category": "", "subcategory": "", "tiendanube": {"categories": "11"}}
    fill_internal_classification(fields, [leaf], [root, leaf])
    assert fields["category"] == "Dietética" and fields["subcategory"] == "Semillas"
    assert fields["tiendanube"]["categories"] == "11"


@pytest.mark.parametrize("remote", [{"tags": None}, {}])
def test_unknown_remote_tags_are_omitted_without_blocking_other_approved_fields(remote):
    from app.services.tiendanube_consistency import project_plan

    plan = {
        "product": {"description": {"es": "Texto aprobado"}, "tags": "nuevo"},
        "missing_optional": [],
    }
    result = project_plan(plan, remote)
    assert result["product"] == {"description": {"es": "Texto aprobado"}}
    assert result["tag_review"]["state"] == "REMOTE_TAGS_UNAVAILABLE"
    assert "tags" in result["missing_optional"]
    assert "tags" not in remote or remote["tags"] is None


def test_incremental_approval_preserves_rejection_and_accepted_provenance():
    current = {"description": "Texto humano anterior", "title": "Título anterior", "brand": ""}
    proposals = {
        "description": {"value": "Descripción propuesta", "evidence_ids": ["fact:d"]},
        "title": {"value": "Título documentado", "evidence_ids": ["fact:t"]},
    }
    values = {"title": "Título documentado"}
    first = decision_record(current, values, proposals, compare_fields(current, proposals))
    saved = {**current, **values}
    later = {"brand": {"value": "Marca de prueba", "evidence_ids": ["fact:b"]}}
    second = decision_record(
        saved, {"brand": "Marca de prueba", "title": saved["title"]}, later,
        compare_fields(saved, later), prior_approval={"field_decisions": first},
    )
    assert second["description"] == first["description"]
    assert second["title"] == first["title"]
    assert compare_fields(saved, proposals, {"field_decisions": second})["description"]["rejected"]
    # A changed proposal must be reviewed, not silently suppressed.
    newer = {"description": {**proposals["description"], "evidence_ids": ["fact:new"]}}
    assert not compare_fields(saved, newer, {"field_decisions": second})["description"]["rejected"]
    # A different stored value invalidates its prior provenance.
    third = decision_record(saved, {}, {}, {}, prior_approval={"field_decisions": second},
                            saved_fields={**saved, "title": "Edición posterior"})
    assert "title" not in third


def test_second_card_approval_retains_unchanged_field_decisions(engine, factory):
    with Session(engine) as db:
        editor = EcommApiProductWorkspace(db)
        initial = editor.get(IDENT)
        baseline = {**initial["fields"], "description": "Texto humano anterior"}
        editor.save(IDENT, baseline, "DRAFT", initial["version"], session=USER)
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        values = {k: v["value"] for k, v in row["changes"].items() if k != "description"}
        assert "description" in row["changes"] and "title" in values
        result = approve(flow, job["id"], [decision(row, fields=values)])
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        first = deepcopy(flow.service._job(job["id"]).items[0]["automation"]["commercial_flow"]["card_approval"]["field_decisions"])
        row = cards(flow, job["id"])["items"][0]
        assert row["current"]["description"] == baseline["description"]
        assert "description" not in row["changes"]
        result = approve(flow, job["id"], [decision(row, fields={"title": row["current"]["title"]})])
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        second = flow.service._job(job["id"]).items[0]["automation"]["commercial_flow"]["card_approval"]["field_decisions"]
        assert second["description"] == first["description"]
        assert second["title"] == first["title"]
        assert "description" not in cards(flow, job["id"])["items"][0]["changes"]
