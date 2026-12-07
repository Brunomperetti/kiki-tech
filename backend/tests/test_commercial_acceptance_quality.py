"""Authentic exported values + clearly labelled projections, never raw API receipts."""

import json
from copy import deepcopy
from pathlib import Path
import pytest
from app.services.documental import commercial_claims as claims
from app.services.documental.commercial_editorial_composition import compose, assess
from app.services.documental.openai_web_research import cited_tag_candidates, project_retained
from app.services.documental.research_diagnostics import reference_statistics

PATH = (
    Path(__file__).parent
    / "fixtures/commercial_quality/turron-diagnostics-authentic-post261.json"
)


def diagnostic_projection():
    actual = json.loads(PATH.read_text())["items"][0]
    refs = actual["field_references"]
    fields = {
        k: {
            "value": v["value"],
            "citations": list(dict.fromkeys(u["url"] for u in v["references"])),
            "reference_matches": v["references"],
            "fragments": v["fragments"],
            "evidence_ids": ["diagnostic-projection:" + k],
            "citation_kind": v["kind"],
        }
        for k, v in refs.items()
    }
    # The export does NOT contain the eleven other provider URLs or the raw
    # response. Do not fabricate either. Only the recorded exact URL is usable.
    urls = list(dict.fromkeys(u for f in fields.values() for u in f["citations"]))
    result = {
        "response_id": "resp_DIAGNOSTIC_PROJECTION_NOT_ORIGINAL",
        "fields": fields,
        "sources_consulted": urls,
        "held_claims": actual["held_claims"],
        "held_fields": actual["held_fields"],
        "contradictions": [],
        "researched_at": actual["researched_at"],
        "usage": actual["web_usage"],
        "cost": actual["web_cost"],
    }
    return actual, result


def test_authentic_export_exposes_one_url_not_twelve_corroborating_sources():
    actual, result = diagnostic_projection()
    assert (
        actual["web_sources_consulted"] == 12
        and actual["commercial_fields_recovered"] == 11
    )
    stats = reference_statistics(result, result["fields"])["source_accounting"]
    assert (
        stats["claim_associated_unique_urls"] == 1
        and stats["verified_web_sources"] == 0
    )
    assert not stats["independent_corroboration_established"]
    assert not result.get("generated_content")


def test_authentic_retained_text_yields_safe_candidates_not_an_authentic_raw_replay():
    actual, result = diagnostic_projection()
    before = deepcopy(result)
    result = project_retained(result, actual["identity"])
    fields = result["fields"]
    held = deepcopy(result["held_claims"])
    compose(fields, held)
    assert "consistencia dura" in fields["description"]["value"].lower()
    assert "consistencia dura" in fields["details"]["value"].lower()
    assert len(fields["details"]["value"]) < len(fields["description"]["value"])
    assert fields["seo_description"]["value"] != fields["short_description"]["value"]
    assert len(fields["seo_description"]["value"]) <= 160
    assert "almendra" not in fields["seo_keywords"]["value"].lower()
    assert "miel" not in fields["seo_keywords"]["value"].lower()
    assert "manufacturer" not in fields and "brand" not in fields
    assert all(
        "60%" not in f["value"] and "10%" not in f["value"] for f in fields.values()
    )
    assert (
        result["usage"] == before["usage"]
        and result["researched_at"] == before["researched_at"]
    )
    assert result["cost"] == before["cost"] and before == diagnostic_projection()[1]
    assert assess(fields, held)["state"] == "PARTIAL"
    assert not assess(fields, held)["automatically_approved"]
    assert any(
        "original_text" in p for f in fields.values() for p in f.get("fragments", [])
    )


@pytest.mark.parametrize(
    "text",
    [
        "No es de consistencia dura, elaborado con 60% de almendras.",
        "Si se conserva en frío es firme, elaborado con 60% de almendras.",
        "Puede ser suave, elaborado con 60% de almendras.",
        "Sin almendras, contiene miel.",
        "Contribuye a la salud de los huesos, contiene calcio.",
    "Turrón de consistencia dura, elaborado con 60% de almendras sólo si se conserva en frío.",
    "Limpiador de textura suave, formulado con 5% de extracto aunque depende de la temperatura.",
    ],
)
def test_dependent_or_negative_assertions_are_not_salvaged_by_deleting_qualifiers(text):
    value, _, held = claims.separate(
        text, "description", ["https://maker.example.org/exact"]
    )
    assert not value and held


@pytest.mark.parametrize(
    "name,attribute,technical",
    [
        (
            "Turrón",
            "consistencia dura",
            "elaborado con un 60% de almendras y un 10% de miel",
        ),
        ("Crema corporal", "textura suave", "formulada con un 5% de extracto"),
        ("Limpiador", "formato líquido", "contiene cloro"),
        ("Suplemento", "envase individual", "contiene vitamina C"),
        ("Pack x2 de bebidas 250 ml", "envase individual", "contiene 10% de azúcar"),
    ],
)
def test_independent_prefix_keeps_exact_context_and_citation(
    name, attribute, technical
):
    text = f"{name} de {attribute}, {technical}."
    value, fragments, held = claims.separate(
        text, "description", ["https://maker.example.org/exact"]
    )
    assert value == f"{name} de {attribute}." and held
    assert fragments[0]["original_text"] == text
    assert text[slice(*fragments[0]["span"])] == fragments[0]["text"]
    assert held[0]["text"] == technical + "."
    assert fragments[0]["citations"] == held[0]["citations"]


@pytest.mark.parametrize(
    "field",
    [
        "title",
        "short_title",
        "description",
        "short_description",
        "details",
        "seo_title",
        "seo_description",
        "seo_keywords",
    ],
)
def test_isolated_retained_ingredients_cannot_reappear_anywhere_or_depend_on_field_order(
    field,
):
    fields = {
        field: {"value": "Almendras y miel", "citations": []},
        "ingredients": {"value": "Contiene almendra, miel.", "citations": []},
    }
    claims.filter_candidates(fields, [])
    assert field not in fields
    tags = {
        "seo_keywords": {"value": "Turrón, almendras, miel, Alicante", "citations": []}
    }
    claims.filter_candidates(
        tags,
        [{"field": "ingredients", "code": "COMPOSITION", "text": "Almendra, miel."}],
    )
    assert tags["seo_keywords"]["value"] == "Turrón, Alicante"


def test_same_field_can_have_a_safe_candidate_and_retained_assertions_without_being_complete():
    fields = {"description": {"value": "Turrón de consistencia dura.", "citations": []}}
    quality = assess(
        fields, [{"field": "description", "text": "Contiene 60% de almendras"}]
    )
    assert quality["fields"]["description"]["status"] == "PARTIAL"
    assert quality["fields"]["description"]["has_candidate"]


def test_generic_paraphrases_are_not_mistaken_for_rich_complete_copy():
    fields = {
        "description": {"value": "Ideal para regalo y festividades.", "citations": []},
        "short_description": {
            "value": "Una opción ideal para las festividades o como regalo.",
            "citations": [],
        },
    }
    assert assess(fields)["state"] == "PARTIAL"
    assert assess(fields)["fields"]["description"]["reasons"]


def test_projection_is_idempotent_and_rejects_unregistered_or_wrong_variant_urls():
    actual, result = diagnostic_projection()
    first = project_retained(result, actual["identity"])
    assert project_retained(first, actual["identity"]) == first
    for url in [
        "https://invented.example.org/product",
        "https://newgarden.com.ar/turron-de-alicante-x-250-g-el-antiguo.html",
    ]:
        altered = deepcopy(result)
        for claim in altered["held_claims"]:
            claim["citations"] = [url]
        if "250-g" in url:
            altered["sources_consulted"] = [url]
        blocked = project_retained(altered, actual["identity"])
        assert blocked["fields"] == result["fields"]
        assert not blocked.get("retained_fragments_projected")


def test_composition_preserves_specific_existing_attributes_instead_of_overwriting_them():
    fields = {
        "description": {
            "value": "Turrón de consistencia dura. Presentación de 150 g.",
            "citations": [],
        },
        "details": {"value": "Envase de cartón reciclable.", "citations": []},
    }
    compose(fields)
    assert fields["details"]["value"] == "Envase de cartón reciclable."


@pytest.mark.parametrize(("mixed", "commercial"), [
    ("Presentado en una tableta de 150 gramos, es libre de gluten y tiene certificación de origen.",
     "Presentado en una tableta de 150 gramos."),
    ("Galleta con 60% de avena, libre de gluten, presentada en caja de 125,5 g.",
     "Presentada en caja de 125,5 g."),
    ("Presentación individual de 250 ml, sin gluten.", "Presentación individual de 250 ml."),
])
def test_recover_explicit_presentation_with_exact_trace(mixed, commercial):
    urls = ["https://product.example.org/regular"]
    value, fragments, held = claims.separate(mixed, "short_description", urls)
    assert value == commercial
    assert len(fragments) == len(held) == 1
    for trace in [*fragments, *held]:
        assert trace["original_text"] == mixed
        assert mixed[slice(*trace["span"])] == trace["text"]
        assert trace["citations"] == urls
    assert not held[0]["approvable_as_web_content"]


@pytest.mark.parametrize("mixed", [
    "Presentado en una tableta de 150 gramos, es libre de gluten sólo si permanece cerrado.",
    "No se presenta en una tableta de 150 gramos, es libre de gluten.",
    "Libre de gluten, presentado en tableta de 150 gramos cuando se exporta.",
    "Libre de gluten, a menos que esté presentado en caja de 500 g.",
    "Exclusivamente para la variante sin gluten, presentado en tableta de 150 gramos.",
])
def test_presentation_requires_independence_from_restrictions(mixed):
    value, fragments, held = claims.separate(mixed, "description", [])
    assert not value and not fragments and held[0]["text"] == mixed


@pytest.mark.parametrize("qualified_source", [
    "Textura cremosa al calentarse.",
    "Tampoco tiene textura cremosa.",
    "Textura cremosa bajo refrigeración.",
    "Textura cremosa solamente en caliente.",
])
def test_uncited_tag_has_its_own_reference_and_requires_an_independent_phrase(qualified_source):
    def source(text, url):
        return {"value": text, "citations": [url], "reference_matches": [{"url": url}],
                "fragments": [{"text": text, "citations": [url]}]}

    fields = {
        "title": source("Kit de limpieza Delta 500 ml", "https://product.example.org/a"),
        "details": source(qualified_source, "https://product.example.org/b"),
        "presentation": source("Envase individual de 500 ml", "https://product.example.org/c"),
    }
    tags = cited_tag_candidates(["Delta", "500 ml", "envase individual", "Kit Delta", "textura cremosa", "delta"], fields)
    assert tags["value"] == "Delta, 500 ml, envase individual"
    assert {f["text"]: f["citations"] for f in tags["fragments"]} == {
        "Delta": ["https://product.example.org/a"],
        "500 ml": ["https://product.example.org/a"],
        "envase individual": ["https://product.example.org/c"],
    }
    claims.filter_candidates({"seo_keywords": tags}, [{"text": "Delta", "field": "ingredients", "code": "COMPOSITION"}])
    assert tags["value"] == "500 ml, envase individual"
    assert tags["fragments"][-1]["citations"] == ["https://product.example.org/c"]


def test_independent_cited_packaging_allows_short_summary_and_developed_copy():
    fields = {
        "description": {"value": "Jabón de textura suave al calentarse.", "citations": ["https://product.example.org/detail"]},
        "presentation": {"value": "Envase de 250 ml.", "citations": ["https://product.example.org/format"]},
    }
    compose(fields)
    assert fields["short_description"]["value"] == "Jabón de textura suave al calentarse."
    assert fields["description"]["value"] == "Jabón de textura suave al calentarse.\n\nEnvase de 250 ml."
    assert [p["citations"] for p in fields["description"]["fragments"]] == [
        ["https://product.example.org/detail"], ["https://product.example.org/format"],
    ]
    first = deepcopy(fields)
    compose(fields)
    assert fields == first


def test_editorial_tags_keep_sources_by_term_after_saved_copy_is_validated():
    from app.services.documental.automatic_editorial import validate

    urls = ["https://product.example.org/name", "https://product.example.org/format"]
    candidates = [
        {"id": str(i), "value": text, "field": field, "state": "CANDIDATE", "verified": False,
         "citations": [url], "reference_matches": [{"url": url}], "quote": text}
        for i, (text, field, url) in enumerate(zip(["Jabón Delta", "250 ml"], ["product_name", "presentation"], urls))
    ]
    fields, held = validate({"seo_keywords": {"value": "Delta, 250 ml", "evidence_ids": ["0", "1"]}},
                            {"candidates": candidates, "research": {"response_id": "resp_synthetic"}},
                            {"product_name": "Jabón Delta x 250 ml"})
    assert not held
    assert [(f["text"], f["citations"]) for f in fields["seo_keywords"]["fragments"]] == [
        ("Delta", [urls[0]]), ("250 ml", [urls[1]]),
    ]


@pytest.mark.parametrize('label,expected', [
 ('Turrón de Alicante X 150 Grs', None),
 ('Bebida x500ml', None),
 ('Pack x2 de bebidas de 500 ml', 2),
 ('Combo x6 de turrones 150 g', 6),
 ('Producto x2 unidades', 2),
 ('Pack x2 X 150 Grs', 2),
 ('2 x150 g', 2),
 ('2x150g', 2),
])
def test_presentation_mass_is_not_a_pack_quantity(label,expected):
    from app.services.ecomm_api_channel_evidence import quantity
    assert quantity(label)==expected


@pytest.mark.parametrize('qualified,condition',[
 ('Adquiere una textura cremosa al calentarse.', 'al calentarse'),
 ('Al calentarse, adquiere una textura cremosa.', 'al calentarse'),
 ('Tiene textura cremosa durante la preparación.', 'durante la preparación'),
 ('Presenta consistencia firme bajo refrigeración.', 'bajo refrigeración'),
])
def test_extracted_attributes_never_drop_qualifiers_across_details_or_seo(qualified,condition):
    value=qualified+' Presentación de 150 g.'
    fields={k:{'value':value,'citations':['https://maker.example.org/exact']} for k in ['description','details']}
    compose(fields)
    for row in fields.values():
        if 'textura cremosa' in row['value'].lower() or 'consistencia firme' in row['value'].lower():
            assert condition in row['value'].lower()


@pytest.mark.parametrize('generated,expected',[
 ('Textura cremosa.',False),
 ('Adquiere una textura cremosa.',False),
 ('Adquiere una textura cremosa al calentarse.',True),
 ('Adquiere una textura cremosa al calentarse. Presentación de 150 g.',True),
])
def test_ai_copy_cannot_remove_a_condition_even_when_all_words_are_cited(generated,expected):
    from app.services.documental.automatic_editorial import validate
    candidate={'id':'web:conditional:0','field':'product_description','value':'Adquiere una textura cremosa al calentarse. Presentación de 150 g.', 'state':'CANDIDATE','verified':False,'citations':['https://maker.example.org/exact'],'reference_matches':[]}
    ctx={'candidates':[candidate],'research':{'response_id':'resp_synthetic'}}
    accepted,_=validate({'description':{'value':generated,'evidence_ids':[candidate['id']]}},ctx,{'product_name':'Crema','variant_description':'150 g'})
    assert ('description' in accepted)==expected
