"""Final acceptance gaps, reconstructed inputs; no genuine live research calls."""

# ruff: noqa: F811
from copy import deepcopy
import pytest
from sqlalchemy.orm import Session
from app.services.documental.commercial_editorial_composition import compose
from app.services.documental.commercial_enrichment import suggest_categories
from app.services.documental.catalog_media import variant_resources, source_candidates
from app.services.documental.research_diagnostics import summarize
from test_openai_web_research import engine, config, new_flow, execute, IDENT  # noqa: F401
from app.services.documental.source_intake_storage import SourceIntakeJob


def candidate(text):
    return {
        "value": text,
        "citations": ["https://manufacturer.example.org/product"],
        "evidence_ids": ["synthetic:source"],
        "clauses": [text],
    }


def test_existing_long_description_does_not_prevent_short_copy_seo_and_tags():
    fields = {
        "title": candidate("Turrón De Alicante El Antiguo 150 g"),
        "description": candidate(
            "Turrón de Alicante de textura dura. Envase individual identificado de 150 g."
        ),
        "details": candidate("Envase individual identificado de 150 g."),
        "brand": candidate("El Antiguo"),
    }
    before = fields["description"]["value"]
    compose(fields)
    assert fields["description"]["value"] == before
    assert fields["short_description"]["value"] == "Turrón de Alicante de textura dura."
    assert (
        fields["seo_description"]["value"] == "Envase individual identificado de 150 g. Textura dura."
    )
    assert (
        len(fields["seo_title"]["value"]) <= 70
        and len(fields["seo_description"]["value"]) <= 160
    )
    assert fields["seo_keywords"]["value"] == "El Antiguo"
    assert all(not f.get("verified") for f in fields.values())
    saved = deepcopy(fields)
    compose(fields)
    assert fields == saved


def test_brand_case_and_critical_clauses_are_not_changed_or_reintroduced():
    fields = {
        "brand": candidate("De Cecco"),
        "title": candidate("Fideos De Cecco Para Sopa"),
        "description": candidate("Presentación de 500 g. Contiene 60% de almendras."),
    }
    compose(fields)
    assert "De Cecco" in fields["title"]["value"]
    assert all("60%" not in f["value"] for f in fields.values())
    assert not fields.get("manufacturer")


@pytest.mark.parametrize(
    "name,expected",
    [
        ("Turrón de Alicante El Antiguo 150 g", "dulces"),
        ("Harina para chocolate 1 kg", "harinas"),
        ("Shampoo sólido 80 g", "capilar"),
        ("Jabón líquido para manos 500 ml", "higiene"),
        ("Jabón corporal 100 g", "higiene"),
        ("Jabón líquido para manos · Marca Capilar 500 ml", "higiene"),
        ("Jabón para cabello 80 g", "capilar"),
        ("Pack x2 de fideos 250 g", "pastas"),
        ("Crema facial 200 ml", "cosmetica"),
    ],
)
def test_nature_and_real_hierarchy_outweigh_formats_or_secondary_uses(name, expected):
    cats = [
        {"id": "food", "name": "Alimentos y Bebidas", "parent": None},
        {"id": "beauty", "name": "Cuidado Personal", "parent": None},
        {"id": "dulces", "name": "Dulces y Chocolates", "parent": "food"},
        {"id": "harinas", "name": "Harinas", "parent": "food"},
        {"id": "pastas", "name": "Pastas", "parent": "food"},
        {"id": "capilar", "name": "Cuidado Capilar", "parent": "beauty"},
        {"id": "cosmetica", "name": "Cosmética", "parent": "beauty"},
        {"id": "higiene", "name": "Higiene", "parent": "beauty"},
    ]
    chosen = suggest_categories(name, cats)
    assert (
        len(chosen) == 2
        and chosen[1]["id"] == expected
        and chosen[1]["parent"] == chosen[0]["id"]
    )
    assert not suggest_categories(name, [*cats, {**chosen[1], "id": "ambiguous"}])


def test_variant_resources_are_bounded_public_and_never_implicitly_licensed():
    resources = variant_resources(
        {
            "images": [
                "https://maker.example.org/a.jpg",
                {"url": "https://maker.example.org/b.jpg"},
                "http://private.local/a.jpg",
                "https://maker.example.org/a.jpg",
                "https://maker.example.org/private.jpg?access_token=private",
            ],
            "video_url": "https://maker.example.org/video",
        }
    )
    assert len(resources) == 3 and [r["kind"] for r in resources] == [
        "IMAGE",
        "IMAGE",
        "VIDEO",
    ]
    rows = source_candidates(
        {"product_name": "Pack x2", "catalog_media": resources}, "123"
    )
    assert all(
        r["ecomm_id"] == "123"
        and r["authorization"] == "PENDING_PERMISSION"
        and not r["document_id"]
        for r in rows
    )
    assert not source_candidates({"product_name": "Unit without variant media"}, "124")


def test_malformed_secondary_media_does_not_break_the_catalogue():
    assert source_candidates({"catalog_media": None}, "123") == []
    assert (
        source_candidates(
            {
                "catalog_media": [
                    None,
                    {"kind": "SCRIPT", "url": "https://maker.example.org/a.jpg"},
                ]
            },
            "123",
        )
        == []
    )


def test_diagnostics_distinguish_acknowledgement_from_validity_and_include_media(
    engine, config
):
    with Session(engine) as db:
        flow, job = new_flow(db)
        execute(flow, job)
        report = summarize(db, db.get(SourceIntakeJob, job["id"]).items)["items"][0]
        assert report["researched_at"]
        assert (
            report["approval"]["state"] == "PENDING"
            and report["approval"]["current_validity_recomputed_on_review"]
        )
        assert (
            report["sending"]["state"] == "NOT_REQUESTED"
            and report["sending"]["visibility_policy"] == "HIDDEN_ONLY"
        )
        assert report["multimedia"]["permissions_granted_by_export"] is False
        assert report["multimedia"]["resources"] == []


def test_tn_capture_candidates_require_exact_product_and_variant(
    engine, config, monkeypatch
):
    from types import SimpleNamespace
    from app.database.models import CatalogSnapshot
    from app.services.documental.catalog_media import captured_candidates
    import app.core.config as settings
    import app.services.tiendanube_product_fields as fields

    monkeypatch.setattr(
        settings, "get_settings", lambda: SimpleNamespace(tiendanube_store_id="123")
    )
    monkeypatch.setattr(
        fields, "linked_products", lambda *_: [{"product_id": "10", "variant_id": "20"}]
    )
    with Session(engine) as db:
        record = CatalogSnapshot(
            source="TN_DETAIL:123:10",
            payload=[
                {
                    "ecomm_id": IDENT,
                    "product": {
                        "id": 10,
                        "variants": [{"id": 20}],
                        "images": [{"src": "https://maker.example.org/known.jpg"}],
                    },
                }
            ],
        )
        db.add(record)
        db.commit()
        case = SimpleNamespace(ecomm_id=IDENT)
        rows = captured_candidates(db, case, {"product_name": "Synthetic unit"})
        assert len(rows) == 1 and rows[0]["origin"] == "TN_VERIFIED_LINK_CAPTURE"
        assert rows[0]["authorization"] == "PENDING_PERMISSION"
        record.payload = [
            {
                "ecomm_id": IDENT,
                "product": {
                    "id": 10,
                    "variants": [{"id": 21}],
                    "images": [{"src": "https://maker.example.org/known.jpg"}],
                },
            }
        ]
        db.commit()
        assert not captured_candidates(db, case, {"product_name": "Synthetic unit"})


def test_exact_variant_capture_resource_can_be_selected_without_granting_rights(
    engine, config
):
    from app.database.models import CatalogSnapshot
    from sqlalchemy import select
    from app.services.commercial_enrichment_operations import media_context, add_media
    from app.services.ecomm_api_product_workspace_service import (
        EcommApiProductWorkspace,
    )

    with Session(engine) as db:
        stage = db.scalar(
            select(CatalogSnapshot).where(
                CatalogSnapshot.source == "ECOMM_APP_API_STAGE"
            )
        )
        pages = deepcopy(stage.payload)
        for page in pages:
            for parent in page["items"]:
                for variant in parent["variants"]:
                    if str(variant["id"]) == IDENT:
                        variant["catalog_media"] = [
                            {
                                "url": "https://maker.example.org/unit.jpg",
                                "kind": "IMAGE",
                                "source_field": "variant.images",
                            }
                        ]
        stage.payload = pages
        db.commit()
        flow, job = new_flow(db)
        data = media_context(flow, job["id"], IDENT)
        selected = next(
            r for r in data["candidates"] if r.get("origin") == "ECOMM_VARIANT_CAPTURE"
        )
        updated = add_media(
            flow,
            job["id"],
            IDENT,
            data["workspace_version"],
            selected["url"],
            "IMAGE",
            None,
            None,
        )
        assert any(
            r["url"] == selected["url"] and not r["preview_allowed"]
            for r in updated["entries"]
        )
        assert (
            EcommApiProductWorkspace(db).get(IDENT)["fields"]["media"][0]["url"]
            == selected["url"]
        )
        with pytest.raises(ValueError):
            add_media(
                flow,
                job["id"],
                IDENT,
                updated["workspace_version"],
                "https://other.example.org/wrong.jpg",
                "IMAGE",
                None,
                None,
            )


def test_stage_preserves_variant_resources_but_not_parent_images():
    from test_ecomm_app_catalog_stage import fake_page
    from app.integrations.ecomm_app.catalog_stage import _source_page as validate_page

    raw = fake_page(1, total=2)
    # Public API fixture envelope: capture is synthetic, not a provider sample.
    body = raw.get("data", raw)
    body["items"][0]["images"] = ["https://maker.example.org/parent.jpg"]
    body["items"][0]["variants"][0]["images"] = ["https://maker.example.org/unit.jpg"]
    page = validate_page(raw, 1, None)
    assert page["items"][0]["variants"][0]["catalog_media"][0]["url"].endswith(
        "/unit.jpg"
    )
    assert page["items"][1]["variants"][0]["catalog_media"] == []


@pytest.mark.parametrize(
    "name,size,critical",
    [
        ("Turrón sintético", "150 g", "Con 60% de almendras."),
        ("Suplemento sintético", "30 cápsulas", "Ayuda a las articulaciones."),
        ("Bebida sintética", "500 ml", "Sin lactosa."),
        ("Harina sintética", "1 kg", "Aporta proteínas."),
        ("Shampoo sintético", "80 g", "Dermatológicamente testado."),
        ("Pack x2 de legumbres sintéticas", "250 g", "Producto orgánico."),
    ],
)
def test_all_commercial_families_preserve_identity_safe_copy_and_held_assertions(
    name, size, critical
):
    from test_openai_web_research import response, valid

    source = {
        "ecomm_id": "123",
        "product_name": name,
        "variant_description": size,
        "is_combo": "Pack" in name,
        "parent_is_combo": False,
        "gtin": None,
        "barcode": None,
    }
    url = (
        "https://maker.example.org/exact-product-pack-x2-250g"
        if "Pack" in name
        else "https://maker.example.org/exact-product"
    )
    safe = (
        "Pack x2 de " + size + "."
        if "Pack" in name
        else "Presentación comercial identificada de " + size + "."
    ) + " No incluye accesorios."
    raw = response(
        source,
        fields={
            "title": {"text": name + " " + size, "citations": [url]},
            "description": {"text": safe + " " + critical, "citations": [url]},
        },
    )
    raw["output"][0]["action"]["sources"] = [{"url": url}]
    result = valid(raw, source)
    assert result["fields"]["description"]["value"] == safe
    assert critical not in str(result["fields"]) and result["held_claims"]
    assert (
        not result["automatic_approvals"]
        and not result["identity_validation"]["model_ean_is_independent_verification"]
    )
    assert result["fields"]["description"]["citations"] == [url]


def test_monthly_tasks_identify_specific_gaps_without_editing_or_confirming(
    tmp_path, monkeypatch
):
    from test_periodic_review_policy import database as fixture
    from app.services.monthly_catalog_reports import preview_periodic_review

    generator = fixture.__wrapped__(tmp_path, monkeypatch)
    db_engine = next(generator)
    try:
        with Session(db_engine) as db:
            first = preview_periodic_review(db)
            assert first["items"]
            reasons = set(first["items"][0]["reasons"])
            assert {
                "CATEGORY_REVIEW",
                "SEO_REVIEW",
                "IMAGE_REVIEW",
                "APPROVAL_REVIEW",
            } <= reasons
            assert all(row["automatic_changes"] == 0 for row in first["items"])
            assert (
                first["source_changes_scope"]
                == "ARCHIVED_DOCUMENT_VERSIONS_NOT_LIVE_WEB"
            )
    finally:
        try:
            next(generator)
        except StopIteration:
            pass


def test_complete_extractive_copy_skips_paid_editorial_slot(
    engine, config, monkeypatch
):
    from app.services.documental import automatic_editorial as editorial
    from test_automatic_editorial import start
    from app.database.models import KikiEcommAiDailySlot
    from sqlalchemy import select, func

    with Session(engine) as db:
        flow, job = start(db)
        context = editorial.context(flow.service, flow.job(job["id"]).items[0], config)
        full = {
            "title": "Mix Ensaladas y Sopas 250 g",
            "short_title": "Mix para ensaladas 250 g",
            "short_description": "Mix de semillas para ensaladas.",
            "description": "Mix de semillas para ensaladas. Presentación de 250 g.",
            "details": "Envase individual identificado.",
            "seo_title": "Mix para ensaladas y sopas",
            "seo_description": "Envase individual de semillas para ensaladas y sopas de 250 g.",
            "seo_keywords": "Mix, semillas, ensaladas",
        }
        from app.services.documental import evidence_ai

        scope = {
            "title": "product_name",
            "short_title": "product_name",
            "description": "product_description",
        }
        context["fields"] = {k: candidate(v) for k, v in full.items()}
        context["candidates"] = [
            {
                "id": k,
                "field": scope.get(k, k),
                "value": v,
                "state": "CANDIDATE",
                "verified": False,
                "citations": candidate(v)["citations"],
                "reference_matches": [],
            }
            for k, v in full.items()
        ]
        monkeypatch.setattr(editorial, "context", lambda *_: context)
        monkeypatch.setattr(
            evidence_ai,
            "call_openai",
            lambda *_a, **_k: pytest.fail("No paid redaction needed"),
        )
        result = editorial.step(flow.service, job["id"], job["revision"])
        meta = result["items"][0]["automation"]["editorial"]
        assert (
            meta["method"] == "DETERMINISTIC_NO_PROVIDER"
            and meta["state"] == "COMPLETED"
        )
        assert db.scalar(select(func.count()).select_from(KikiEcommAiDailySlot)) == 0
        assert not result["items"][0]["automation"]["commercial_flow"].get(
            "card_approval"
        )


def test_exports_redact_private_urls_without_changing_original_or_product_parameters():
    from app.services.documental.diagnostic_security import redact

    original = {
        "commercial_values": {
            "description": "Ver https://maker.example.org/product?sku=001&access_token=SYNTHETIC_PRIVATE"
        },
        "references": [
            "https://example.org/product?variant=20&sig=SYNTHETIC_SIGNATURE"
        ],
        "authorization": "SYNTHETIC_PRIVATE",
    }
    result = redact(original)
    import json

    assert "SYNTHETIC_PRIVATE" not in json.dumps(
        result
    ) and "SYNTHETIC_SIGNATURE" not in json.dumps(result)
    assert (
        "sku=001" in result["commercial_values"]["description"]
        and "variant=20" in result["references"][0]
    )
    assert "SYNTHETIC_PRIVATE" in original["commercial_values"]["description"]


def test_duplicate_short_copy_does_not_discard_the_supported_long_description():
    from app.services.documental.commercial_claims import avoid_repetition

    fields = {
        "description": candidate("Texto comercial respaldado y específico."),
        "short_description": candidate("Texto comercial respaldado y específico."),
    }
    held = avoid_repetition(fields)
    assert fields["description"]["value"] == "Texto comercial respaldado y específico."
    assert "short_description" not in fields
    assert held[0]["field"] == "short_description"


def test_not_applicable_is_reviewable_and_not_counted_as_a_critical_claim(
    engine, config
):
    import json
    from test_openai_web_research import response
    from app.services.documental.openai_research_workflow import proposals

    with Session(engine) as db:
        flow, job = new_flow(db)

        def synthetic(identity, _cfg):
            raw = response(identity)
            text = raw["output"][1]["content"][0]
            body = json.loads(text["text"])
            body["technical_candidates"] = {
                "dosage": {
                    "text": "No aplica",
                    "citations": [raw["output"][0]["action"]["sources"][0]["url"]],
                }
            }
            text["text"] = json.dumps(body)
            text["annotations"] = []
            return raw

        execute(flow, job, synthetic)
        row = db.get(SourceIntakeJob, job["id"]).items[0]
        _, info = proposals(row, row["expected_identity_v2"])
        assert any(
            c.get("status") == "DECLARED_NOT_APPLICABLE_UNVERIFIED"
            for c in info["held_claims"]
        )
        item = summarize(db, [row])["items"][0]
        assert item["not_applicable_count"] == 1
        assert all(c["text"] != "No aplica" for c in item["held_claims"])


def test_bare_package_size_is_not_used_as_an_seo_description():
    fields={'description':candidate('Fideos de arroz de corte ancho. Presentación de 350 g.')}
    compose(fields)
    assert 'seo_description' not in fields
    assert fields['short_description']['value']=='Fideos de arroz de corte ancho.'
