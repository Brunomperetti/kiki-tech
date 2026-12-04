"""Commercial acceptance, deterministic fixtures; no live provider or approvals."""
from copy import deepcopy
import json
from pathlib import Path
import pytest

from app.services.documental import commercial_claims as claims
from app.services.documental import openai_web_research as web
from test_openai_web_research import response, valid, URL, IDENTITY

CASES = json.loads((Path(__file__).parent / "fixtures/commercial-content-quality.json").read_text())["cases"]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["kind"])
@pytest.mark.parametrize("native", [False, True])
def test_commercial_quality_across_catalogue(case, native):
    url = "https://manufacturer.example.org/products/" + case["kind"] + "-" + case["source"]["variant_description"].replace(" ", "-")
    fields = {k: {"text": v, "citations": [url]} for k, v in case["fields"].items()}
    raw = response(case["source"], fields=fields)
    raw["output"][0]["action"]["sources"] = [{"url": url}]
    if not native:
        raw["output"][1]["content"][0]["annotations"] = []
    result = valid(raw, case["source"])
    assert len(result["fields"]) >= 12, result["held_fields"]
    description = result["fields"]["description"]
    assert description["value"] == " ".join(case["safe_description"])
    assert case["critical"] not in description["value"]
    # Editorial quality: distinct purpose, specific presentation, complete
    # exact sourced sentences; never paraphrase a blocked health statement.
    assert case["source"]["variant_description"] in result["fields"]["title"]["value"]
    assert len(description["value"]) > len(result["fields"]["short_title"]["value"])
    assert len({result["fields"][k]["value"] for k in ("title", "short_description", "description", "seo_description")}) == 4
    assert all(f["citations"] == [url] and not f["verified"] for f in description["fragments"])
    assert all(f["text"] in fields["description"]["text"] for f in description["fragments"])
    assert any(h["text"] == case["critical"] and not h["approvable_as_web_content"] for h in result["held_claims"])
    assert not result["identity_validation"]["model_ean_is_independent_verification"]
    assert not result["facts_verified"]


@pytest.mark.parametrize("text", ["Contiene 6 unidades.", "La caja ayuda a organizar la despensa.", "La marca Articulaciones presenta este envase.", "El sistema mejora la presentación del catálogo."])
def test_context_not_isolated_words(text):
    value, fragments, held = claims.separate(text, "description", [URL])
    assert value == text and fragments and not held


@pytest.mark.parametrize("text", ["Este formato alivia el dolor y se presenta en bolsa.", "No hay evidencia de que reduzca el colesterol.", "Puede contener trazas de maní, con envase individual.", "Contiene 6 unidades y vitamina C.", "Reduce el colesterol, pero esto no fue verificado.", "La marca recomienda consumir 2 cápsulas por día.", "Sin soja.", "Libre de maní.", "Efecto antioxidante.", "Contiene 250 g de colágeno.", "Contiene 6 unidades de vitamina C.", "Acción antiinflamatoria.", "Propiedades antiinflamatorias.", "Propiedades antioxidantes.", "Acción analgésica."])
def test_do_not_launder_mixed_or_negated_claim(text):
    value, fragments, held = claims.separate(text, "description", [URL])
    assert not value and not fragments and held
    assert held[0]["text"] == text


def test_decimal_measure_and_claim_scope_are_preserved():
    text = "Peso de la presentación: 0.5 kg. Puede contener trazas de maní; Envase individual."
    value, fragments, held = claims.separate(text, "description", [URL])
    assert value == "Peso de la presentación: 0.5 kg. Envase individual."
    assert len(fragments) == 2 and len(held) == 1


def test_dependent_claim_cannot_survive_its_unverified_premise():
    value, _, held = claims.separate("Ayuda a las articulaciones. Por eso es ideal para deportistas. Envase de 250 g.", "description", [URL])
    assert value == "Envase de 250 g."
    assert len(held) == 2


def test_technical_candidates_are_not_commercial_proposals():
    raw = response(technical_candidates={"allergens": {"text": "Puede contener maní.", "citations": [URL]}, "nutrition": {"text": "25 kcal", "citations": ["https://invented.example.org/"]}})
    result = valid(raw)
    assert len(result["held_claims"]) == 2
    assert result["held_claims"][0]["references_matched"]
    assert not result["held_claims"][1]["references_matched"]
    assert result["held_claims"][1]["citations"] == []
    assert not {"nutrition", "allergens"} & result["fields"].keys()


def test_repeated_copy_is_not_reused_for_every_field():
    fields = {k: {"text": "Mix de semillas 250 g", "citations": [URL]} for k in ("title", "short_title", "short_description", "description", "seo_description")}
    result = valid(response(fields=fields))
    assert set(result["fields"]) == {"title", "short_title"}
    assert all(r["code"] == "REPEATED_COPY" for r in result["held_fields"])


def test_saved_research_recovers_held_fragments_without_refresh_or_network(monkeypatch):
    raw = response(fields={"description": {"text": "Mix de semillas para ensaladas. Ayuda a las articulaciones. Envase de 250 g.", "citations": [URL]}})
    stored = valid(raw)
    stored.pop("content_policy")
    stored["fields"] = {}  # previous whole-field rejection
    stored["researched_at"] = "2026-11-01T00:00:00+00:00"
    stored["cost"] = {"usd": "0.01"}
    original = deepcopy(stored)
    monkeypatch.setattr(web, "call", lambda *_: pytest.fail("No paid call permitted"))
    recovered = web.revalidate_content(stored, IDENTITY)
    assert recovered["fields"]["description"]["value"] == "Mix de semillas para ensaladas. Envase de 250 g."
    assert recovered["researched_at"] == original["researched_at"] and recovered["cost"] == original["cost"]
    assert recovered["usage"] == original["usage"] and stored == original


def test_taxonomy_needs_unique_real_name_and_parent_in_current_capture():
    options = {"captured_at": "SYNTHETIC-CURRENT", "categories": [{"id": 1, "name": "Bebidas", "parent": None}, {"id": 2, "name": "Agua", "parent": 1}, {"id": 3, "name": "Agua", "parent": 99}]}
    def candidates(child="Agua"):
        return {"category": {"value": "Bebidas"}, "subcategory": {"value": child}}
    fields = candidates()
    info = {"field_references": deepcopy(fields), "held_fields": []}
    claims.taxonomy_candidates(fields, info, options)
    assert fields["subcategory"]["taxonomy_validation"]["id"] == 2
    assert not fields["subcategory"]["taxonomy_validation"]["approved"]
    for opts, child in [({"categories": []}, "Agua"), (options, "Categoría inventada"), ({**options, "categories": [*options["categories"], options["categories"][1]]}, "Agua")]:
        fields = candidates(child)
        info = {"field_references": deepcopy(fields), "held_fields": []}
        claims.taxonomy_candidates(fields, info, opts)
        assert "subcategory" not in fields and info["held_fields"]


def test_unconsulted_sources_and_wrong_pack_do_not_become_safe_by_splitting():
    raw = response(fields={"description": {"text": "Mix de semillas. Envase de 250 g.", "citations": ["https://invented.example.org/"]}})
    assert not valid(raw)["fields"]
    raw = response(fields={"description": {"text": "Mix de semillas. Pack x6 de 250 g.", "citations": [URL]}})
    assert not valid(raw)["fields"]


def test_prompt_distinguishes_copy_roles_technical_candidates_and_taxonomy():
    prompt = web.prompt(IDENTITY)
    for text in ("technical_candidates", "fabricante", "contrasten", "Tiendanube", "No inventes", "oraciones completas", "Descripción larga", "SEO"):
        assert text in prompt if text != "contrasten" else "Contrastá" in prompt


@pytest.mark.parametrize("text", ["Contiene 250 g de colágeno.", "Acción antiinflamatoria.", "Propiedades antiinflamatorias."])
def test_quantity_and_grammatical_health_claims_are_held_by_validator(text):
    raw = response(fields={"description": {"text": text, "citations": [URL]}})
    result = valid(raw)
    assert "description" not in result["fields"]
    assert any(h["text"] == text for h in result["held_claims"])


def test_saved_research_preserves_sources_beyond_first_group():
    url = "https://zz-source.example.org/products/mix-250g"
    raw = response(fields={"description": {"text": "Mix de semillas para ensaladas.", "citations": [url]}})
    raw["output"][0]["action"]["sources"] = [{"url": f"https://a{i:03d}.example.org/products/mix-250g"} for i in range(80)]
    raw["output"].insert(1, {"type": "web_search_call", "status": "completed", "action": {"type": "search", "sources": [{"url": url}]}})
    stored = valid(raw)
    assert len(stored["sources_consulted"]) == 81 and stored["fields"]["description"]["citations"] == [url]
    stored.pop("content_policy")
    original = deepcopy(stored)
    recovered = web.revalidate_content(stored, IDENTITY)
    assert recovered["fields"]["description"] == original["fields"]["description"]
    assert recovered["usage"] == original["usage"] and stored == original
