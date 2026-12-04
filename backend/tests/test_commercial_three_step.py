"""Three commercial actions, real editor/document rules, synthetic transport."""

from copy import deepcopy
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.services.commercial_flow import CommercialFlow
from app.services.commercial_cards import cards, approve
from app.services.documental.storage import Document, Dossier
from app.services.ecomm_api_product_workspace_service import EcommApiProductWorkspace
from test_commercial_flow import engine as _engine, factory as _factory
from test_documental_complete_draft_flow import IDENT
from test_stage3_pipeline import USER


@pytest.fixture
def engine(tmp_path, monkeypatch):
    yield from _engine.__wrapped__(tmp_path, monkeypatch)


@pytest.fixture
def factory(monkeypatch):
    return _factory.__wrapped__(monkeypatch)


def decision(row, **changes):
    return {
        "ecomm_id": row["ecomm_id"],
        "expected_fingerprint": row["fingerprint"],
        "fields": {k: v["value"] for k, v in row["changes"].items()},
        "reason": "Revisé identidad, fuentes y citas de esta ficha y acepto sus datos para el borrador.",
        **changes,
    }


def test_complete_approve_and_recover_same_editor_without_technical_approvals(
    engine, factory
):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        done = flow.step(job["id"], job["revision"])
        doc_id = done["items"][0]["document_id"]
        before = cards(flow, job["id"])["items"][0]
        assert before["changes"] and before["citations"]
        assert not before["approved"]
        assert all(f["state"] == "PENDING" for f in db.get(Dossier, IDENT).facts)

        assert db.get(Document, doc_id).body["source"]["review_state"] == "PENDING"
        result = approve(flow, job["id"], [decision(before)])
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        saved = EcommApiProductWorkspace(db).get(IDENT)
        assert saved["fields"]["title"] and saved["fields"]["description"]
        assert db.get(Document, doc_id).body["source"]["review_state"] == "REVIEWED"
        assert any(f["state"] == "APPROVED" for f in db.get(Dossier, IDENT).facts)
    with Session(engine) as db:
        row = cards(CommercialFlow(db, USER), job["id"])["items"][0]
        assert row["approved"] and row["fields"] == saved["fields"]
        assert row["missing_fields"]  # partial does not block editorial approval
    assert len(factory[0].calls) == 1


def test_late_validation_failure_rolls_back_source_facts_and_editor(engine, factory):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        done = flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        result = approve(flow, job["id"], [decision(row, category_ids=[999999])])
        assert result["items"][0]["state"] == "CONFLICT"
        db.expire_all()
        assert db.get(Document, done["items"][0]["document_id"]).body["source"]["review_state"] == "PENDING"
        assert all(f["state"] == "PENDING" for f in db.get(Dossier, IDENT).facts)
        assert EcommApiProductWorkspace(db).get(IDENT)["version"] == 0


def test_existing_approved_fiche_can_be_edited_and_saved_without_new_content(engine, factory):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        assert approve(flow, job["id"], [decision(row)])["items"][0]["state"] == "SAVED_DRAFT"
        current = cards(flow, job["id"])["items"][0]
        shorter = current["fields"]["description"].splitlines()[0]
        change = decision(current, fields={"description": shorter})
        assert approve(flow, job["id"], [change])["items"][0]["state"] == "SAVED_DRAFT"
        saved = EcommApiProductWorkspace(db).get(IDENT)
        assert saved["fields"]["description"] == shorter
        assert cards(flow, job["id"])["items"][0]["approved"]
        # Lost-response replay never creates an additional editor version.
        assert approve(flow, job["id"], [change])["items"][0]["state"] == "CONFLICT"
        assert EcommApiProductWorkspace(db).get(IDENT)["version"] == saved["version"]


def test_partial_card_uses_captured_identity_when_documentation_unavailable(
    engine, factory
):
    search, _ = factory
    search.results = []
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        assert row["research_error"] and row["fields"]["title"]
        assert not row["citations"] and not row["blockers"]
        result = approve(flow, job["id"], [decision(row)])
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        assert not db.get(Dossier, IDENT).facts


def test_stale_review_and_invented_claim_do_not_approve_source_or_save(engine, factory):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        done = flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        forged = decision(row)
        forged["fields"]["description"] = "Cura enfermedades. Sin gluten."
        result = approve(flow, job["id"], [forged])
        assert result["items"][0]["state"] == "CONFLICT"
        assert all(f["state"] == "PENDING" for f in db.get(Dossier, IDENT).facts)
        assert (
            db.get(Document, done["items"][0]["document_id"]).body["source"][
                "review_state"
            ]
            == "PENDING"
        )
        editor = EcommApiProductWorkspace(db)
        saved = editor.get(IDENT)
        fields = deepcopy(saved["fields"])
        fields["note"] = "Cambio de otro operador"
        editor.save(IDENT, fields, "DRAFT", saved["version"], session=USER)
        assert (
            approve(flow, job["id"], [decision(row)])["items"][0]["state"] == "CONFLICT"
        )
        assert editor.get(IDENT)["fields"]["note"] == "Cambio de otro operador"


def test_unrelated_identity_and_duplicate_decisions_rejected(engine, factory):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        row = cards(flow, job["id"])["items"][0]
        with pytest.raises(ValueError):
            approve(flow, job["id"], [decision(row), decision(row)])
        assert (
            approve(flow, job["id"], [decision(row, ecomm_id="999999999")])["items"][0][
                "state"
            ]
            == "CONFLICT"
        )


def test_denied_source_uses_another_authorized_reference_without_resetting_limits(
    engine, factory, monkeypatch
):
    from urllib.parse import urlsplit
    from test_commercial_research_optimization import reference
    from test_documental_manufacturer_batch_intake import FIRST, SECOND
    from app.services.documental.source_fetch import Result

    search, http = factory
    original = http.get

    def route(host, ip, path, limit):
        if path == urlsplit(FIRST).path:
            http.requests.append((host, ip, path, limit))
            return Result(403, "text/html", b"Access denied", ip)
        return original(
            host,
            ip,
            urlsplit(FIRST).path if path == urlsplit(SECOND).path else path,
            limit,
        )

    monkeypatch.setattr(http, "get", route)
    with Session(engine) as db:
        reference(db, FIRST)
        second = reference(db, SECOND).id
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        assert job["items"][0]["url"] == FIRST
        rejected = flow.step(job["id"], job["revision"])
        assert rejected["items"][0]["url"] == SECOND
        assert rejected["items"][0]["state"] == "PENDING"
        assert rejected["items"][0]["attempts"] == 1
        done = flow.step(job["id"], rejected["revision"])
        assert done["items"][0]["document_id"] == second
        assert done["items"][0]["attempts"] == 2
        assert done["search_requests"] == 0 and not search.calls
        assert all(f["state"] == "PENDING" for f in db.get(Dossier, IDENT).facts)


def test_unchanged_master_recapture_preserves_human_fiche_approval(engine, factory):
    from sqlalchemy import select
    from app.database.models import CatalogSnapshot
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        assert approve(flow, job["id"], [decision(row)])["items"][0]["state"] == "SAVED_DRAFT"
        snapshot = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == "ECOMM_APP_API_STAGE"))
        payload = deepcopy(snapshot.payload)
        payload[0]["captured_at"] = "2026-11-30T12:00:00+00:00"
        snapshot.payload = payload
        db.commit()
        assert cards(flow, job["id"])["items"][0]["approved"]


def test_existing_multi_category_selection_is_not_reinterpreted_as_one_family(engine, factory):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        editor = EcommApiProductWorkspace(db)
        saved = editor.get(IDENT)
        fields = deepcopy(saved["fields"])
        fields["tiendanube"] = {"categories": "1,2,3"}
        editor.save(IDENT, fields, "DRAFT", saved["version"], session=USER)
        row = cards(flow, job["id"])["items"][0]
        result = approve(flow, job["id"], [decision(row)])
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        assert editor.get(IDENT)["fields"]["tiendanube"]["categories"] == "1,2,3"
        # Missing/stale optional categories cannot block a partial hidden send.
        final = cards(flow, job["id"])["items"][0]
        assert "categories" not in final["send_fields"]
        assert final["pending_send"]


def test_optional_seo_over_channel_limit_remains_in_editor_but_not_partial_send(engine, factory):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        editor = EcommApiProductWorkspace(db)
        saved = editor.get(IDENT)
        fields = deepcopy(saved["fields"])
        fields["seo_title"] = "Título comercial de prueba " * 4
        editor.save(IDENT, fields, "DRAFT", saved["version"], session=USER)
        row = cards(flow, job["id"])["items"][0]
        assert "name" in row["send_fields"] and "seo_title" not in row["send_fields"]
        assert row["fields"]["seo_title"] == fields["seo_title"].strip() and row["pending_send"]


def test_explicit_empty_categories_clear_only_local_selection(engine, factory):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        editor = EcommApiProductWorkspace(db)
        saved = editor.get(IDENT)
        fields = deepcopy(saved["fields"])
        fields["tiendanube"] = {"categories": "1,2,3", "clear_categories": "SI", "tags": "conservar"}
        editor.save(IDENT, fields, "DRAFT", saved["version"], session=USER)
        row = cards(flow, job["id"])["items"][0]
        result = approve(flow, job["id"], [decision(row, category_ids=[])])
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        final = cards(flow, job["id"])["items"][0]
        assert final["approved"]
        assert editor.get(IDENT)["fields"]["tiendanube"] == {"tags": "conservar"}
        assert "categories" not in final["send_fields"]


def test_duplicate_api_presentation_is_not_a_second_title():
    from app.services.commercial_cards import captured_facts, card_proposals

    source = {"ecomm_id": "1", "product_name": "BARRA DE CHOCOLATE 80 % DR",
              "variant_description": "BARRA DE CHOCOLATE 80 % DR"}
    proposed, _ = card_proposals(captured_facts(source, []))
    assert proposed["title"]["value"] == "Barra de chocolate 80 % DR"
    assert proposed["description"]["value"] == "Barra de chocolate 80 % DR."
    assert "presentation" not in proposed


def test_secondary_ean_brand_needs_label_and_two_matching_domains():
    from app.services.documental.commercial_secondary import secondary_brand

    source = {"ecomm_id": "9439526", "product_name": "BARRA DE CHOCOLATE 80 % DR",
              "variant_description": "BARRA DE CHOCOLATE 80 % DR", "barcode": "606110439800"}
    refs = [
        {"url": "https://shop.example.com/barra", "title": "CHOCOLATE 80% 50G DR CACAO - Shop",
         "snippet": "SKU: 606110439800 Brand DR CACAO Apto Veganos"},
        {"url": "https://store.example.org/producto", "title": "Chocolate DR Cacao 80% - Store",
         "snippet": "Código 606110439800"},
        {"url": "https://other.example.org/tableta", "title": "DR. CACAO TABLETA 80% - Other",
         "snippet": "606110439800"},
    ]
    candidate = secondary_brand(source, refs)
    assert candidate and candidate["value"] == "Dr Cacao"
    assert candidate["origin"] == "SECONDARY_EAN_CANDIDATE"
    # The third reference lacks the product-name token (chocolate);
    # conservatively do not use it as support even with the exact barcode.
    assert len(candidate["references"]) == 2
    assert {ref["url"] for ref in candidate["references"]} == {refs[0]["url"], refs[1]["url"]}
    assert secondary_brand(source, refs[:1]) is None
    wrong = {**refs[1], "title": "Chocolate DR Cacao 100% - Store"}
    assert secondary_brand(source, [refs[0], wrong]) is None
    conflict = {**refs[1], "snippet": "606110439800 Marca OTRA MARCA"}
    assert secondary_brand(source, [refs[0], conflict]) is None
    same_domain = {**refs[1], "url": "https://shop.example.com/otro"}
    assert secondary_brand(source, [refs[0], same_domain]) is None
    sibling = {**refs[1], "url": "https://catalog.example.com/otro"}
    assert secondary_brand(source, [refs[0], sibling]) is None


def test_secondary_candidate_approval_is_editorial_not_official(engine, factory):
    from sqlalchemy import select
    from app.database.models import CatalogSnapshot

    search, http = factory
    with Session(engine) as db:
        snapshot = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == "ECOMM_APP_API_STAGE"))
        payload = deepcopy(snapshot.payload)
        for page in payload:
            for parent in page["items"]:
                for variant in parent["variants"]:
                    if str(variant["id"]) == IDENT:
                        parent["description"] = "BARRA DE CHOCOLATE 80 % DR"
                        variant["variant_description"] = "BARRA DE CHOCOLATE 80 % DR"
                        variant["gtin"] = "606110439800"
                        variant["barcode"] = "606110439800"
        snapshot.payload = payload
        db.commit()
        search.results = [
            {"url": "https://shop.example.com/barra", "title": "Chocolate 80% DR CACAO",
             "snippet": "606110439800 Brand DR CACAO", "source_kind": "SECONDARY"},
            {"url": "https://shop.example.org/barra", "title": "DR CACAO Chocolate 80%",
             "snippet": "EAN 606110439800", "source_kind": "SECONDARY"},
        ]
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        assert row["fields"]["brand"] == "Dr Cacao", row
        assert not row["approved"]
        assert len(row["citations"]) == 2
        assert not db.get(Dossier, IDENT).facts
        assert len(search.calls) == 2
        assert search.calls[1]["search_stage"] == "MANUFACTURER_PRODUCT"
        assert search.calls[1]["research_context"]["secondary_brand_discovery"] == "Dr Cacao"
        assert not http.requests
        result = approve(flow, job["id"], [decision(row)])
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        saved = EcommApiProductWorkspace(db).get(IDENT)
        assert saved["fields"]["brand"] == "Dr Cacao"
        assert len(saved["fields"]["sources"]) == 2
        assert all(not r["verified"] for r in saved["fields"]["sources"])
        assert not db.get(Dossier, IDENT).facts
        assert not saved["fields"]["media"]
        assert cards(flow, job["id"])["items"][0]["approved"]


def test_editorial_category_and_title_are_suggestions_only():
    from app.services.documental.commercial_enrichment import suggest_categories, commercial_title, usage_clause
    options = [
        {"id": 10, "name": "Alimentos y Bebidas", "parent": None},
        {"id": 20, "name": "Dulces y Chocolates", "parent": 10},
        {"id": 30, "name": "Pastas", "parent": 10},
    ]
    assert [c["id"] for c in suggest_categories("BARRA DE CHOCOLATE 80 % DR", options)] == [10, 20]
    assert [c["id"] for c in suggest_categories("FIDEOS DE ARROZ FETTUCCINI X", options)] == [10, 30]
    assert not suggest_categories("BARRA DE CHOCOLATE 80 % DR", options + [{"id": 40, "name": "Chocolates y Golosinas", "parent": 10}])
    assert not suggest_categories("BARRA DE CHOCOLATE 80 % DR", [])
    assert commercial_title("Barra de chocolate 80 % DR", "Dr Cacao") == "Barra de chocolate 80 % · Dr Cacao"
    assert commercial_title("Chocolate Dr Cacao", "Dr Cacao") == "Chocolate Dr Cacao"
    assert usage_clause("BARRA DE CHOCOLATE 80 % DR")
    assert not usage_clause("Desconocido")


def test_enhanced_copy_cites_brand_and_does_not_invent_composition():
    from app.services.commercial_cards import card_proposals
    facts = [
        {"id": "api:1:product_name", "field": "product_name", "value": "BARRA DE CHOCOLATE 80 % DR", "unit": None},
        {"id": "secondary:abc", "field": "brand", "value": "Dr Cacao", "unit": None},
    ]
    proposals, _ = card_proposals(facts, enhanced=True)
    assert proposals["title"]["value"] == "Barra de chocolate 80 % · Dr Cacao"
    assert "secondary:abc" in proposals["title"]["evidence_ids"]
    assert "recetas y postres" not in proposals["description"]["value"]  # No uncited promotional filler.
    assert "sin azúcar" not in proposals["description"]["value"]
    assert "presentation" not in proposals
    assert "manufacturer" not in proposals


def test_explicit_catalog_size_without_guessing_shipping_weight():
    from app.services.commercial_cards import captured_facts, card_proposals
    from app.services.documental.commercial_enrichment import explicit_presentation
    assert explicit_presentation("VALERIANA X 50 GRS") == "50 g"
    assert explicit_presentation("ACEITE 1,5 L") == "1,5 l"
    assert explicit_presentation("CHOCOLATE 80%") is None
    assert explicit_presentation("CAJA 12 x 50 g") is None
    assert explicit_presentation("50 g o 100 g") is None
    source = {"ecomm_id": "1", "product_name": "VALERIANA X 50 GRS", "variant_description": "VALERIANA X 50 GRS", "is_combo": False}
    facts = captured_facts(source, [], enhanced=True)
    assert next(f["value"] for f in facts if f["field"] == "presentation") == "50 g"
    p, _ = card_proposals(facts, enhanced=True)
    assert p["presentation"]["value"] == "50 g"
    assert p["title"]["value"].lower().count("50") == 1
    assert "weight" not in p
    assert p["seo_keywords"]["value"]


def test_followup_research_preserves_exact_ean_snippet_for_same_url():
    from datetime import datetime, timezone
    from app.services.documental.commercial_secondary import search_references
    timestamp = datetime.now(timezone.utc).isoformat()
    exact = {"url": "https://example.com/product", "title": "Chocolate", "snippet": "606110439800 Brand Dr Cacao", "identity_signals": ["EAN exacto presente en la referencia"]}
    followup = {**exact, "snippet": "Chocolate", "identity_signals": []}
    row = {"automation": {"search": {"queried_at": timestamp, "results": [followup]}, "search_history": [{"queried_at": timestamp, "results": [exact]}]}}
    assert search_references(row) == [exact]


def test_specific_product_type_beats_generic_format_category():
    from app.services.documental.commercial_enrichment import suggest_categories, suggested_tags
    options = [
        {"id": 10, "name": "Alimentos y Bebidas", "parent": None},
        {"id": 20, "name": "Dulces y Chocolates", "parent": 10},
        {"id": 30, "name": "Cereales y Barras", "parent": 10},
    ]
    assert [r["id"] for r in suggest_categories("BARRA DE CHOCOLATE 80 % DR", options)] == [10, 20]
    assert suggested_tags({"title": "Barra de chocolate 80 % · Dr Cacao", "brand": "Dr Cacao"}) == "barra de chocolate 80 %, dr cacao"


def test_tags_opt_in_saved_on_new_product_only(engine, factory):
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        assert row["tag_suggestion"] and not row["existing_channel_link"]
        result = approve(flow, job["id"], [decision(row, include_suggested_tags=True)])
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        saved = EcommApiProductWorkspace(db).get(IDENT)
        assert saved["fields"]["tiendanube"]["tags"] == row["tag_suggestion"]
        assert cards(flow, job["id"])["items"][0]["approved"]


def test_internal_taxonomy_does_not_mix_existing_families():
    from app.services.commercial_cards import fill_internal_classification
    selected = [{"name": "Alimentos y Bebidas"}, {"name": "Dulces y Chocolates"}]
    fields = {"category": "Pastas", "subcategory": ""}
    fill_internal_classification(fields, selected)
    assert fields == {"category": "Pastas", "subcategory": ""}
    fields = {"category": "Alimentos y Bebidas", "subcategory": ""}
    fill_internal_classification(fields, selected)
    assert fields["subcategory"] == "Dulces y Chocolates"
    fields = {}
    fill_internal_classification(fields, selected)
    assert fields == {"category": "Alimentos y Bebidas", "subcategory": "Dulces y Chocolates"}


def test_simplified_tags_remain_eligible_for_explicit_additive_update_after_linking(engine, factory, monkeypatch):
    from app.services import tiendanube_product_fields
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        assert approve(flow, job["id"], [decision(row, include_suggested_tags=True)])["items"][0]["state"] == "SAVED_DRAFT"
        assert "tags" in cards(flow, job["id"])["items"][0]["send_fields"]
        monkeypatch.setattr(tiendanube_product_fields, "linked_products", lambda *a: [{"product_id": "123", "variant_id": "456"}])
        after = cards(flow, job["id"])["items"][0]
        assert after["approved"]
        assert "tags" in after["send_fields"]
        assert after["fields"]["tiendanube"]["tags"]


def test_documentary_cards_also_separate_repeated_copy_from_useful_descriptions(engine, factory):
    from app.services.documental.commercial_claims import key
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job['id'], job['revision'])
        card = cards(flow, job['id'])['items'][0]
        assert card['fields']['description']
        seen = {key(card['fields']['title'])}
        for name in ('description', 'short_description', 'seo_description'):
            candidate = card['changes'].get(name)
            if candidate:
                assert key(candidate['value']) not in seen
                seen.add(key(candidate['value']))
        assert all(f['state'] == 'PENDING' for f in db.get(Dossier, IDENT).facts)
        assert 'editorial_warnings' in card
