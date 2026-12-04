"""Authentic diagnostic assertions + explicitly reconstructed commercial fixtures."""
# ruff: noqa: F811
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import pytest
from sqlalchemy.orm import Session
from app.services.documental import commercial_claims as claims
from app.services.documental.commercial_editorial_composition import compose
from app.services.documental.commercial_enrichment import suggest_categories
from app.services.commercial_cards import cards
from app.services.documental.research_diagnostics import summarize
from test_openai_web_research import engine, config, new_flow, execute, response, valid, URL, OTHER, IDENT, web, workflow  # noqa: F401

FIXTURE = Path(__file__).parent / 'fixtures/commercial_quality/turron-diagnostics-authentic.json'


def test_authentic_diagnostic_is_preserved_and_does_not_contain_original_descriptions():
    raw = FIXTURE.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == 'bf43967de8ac5cea0cdc3be503f26acd565ee9d28bd9b88bcc5968326e4d9319'
    item = json.loads(raw)['items'][0]
    assert item['ecomm_id'] == '6708540' and not item['synthetic_research']
    assert item['commercial_fields_recovered'] == 7 and len(item['cited_web_fields']) == 8
    assert any('60%' in r['text'] and r['code'] == 'COMPOSITION' for r in item['held_claims'])
    assert 'commercial_values' not in item  # Cannot fabricate absent authentic descriptions.


@pytest.mark.parametrize('field', ['title', 'short_title', 'description', 'short_description', 'details', 'presentation', 'seo_title', 'seo_description', 'seo_keywords'])
@pytest.mark.parametrize('text', ['Turrón con 60% de almendras.', 'Turrón con 60 % de almendras.', 'Turrón con sesenta por ciento de almendras.', 'Turrón con 60,5% de almendras.'])
def test_composition_percentage_is_held_transversally(field, text):
    safe, _, held = claims.separate(text, field, [URL])
    assert not safe and held and all(r['code'] == 'COMPOSITION' for r in held)


@pytest.mark.parametrize('kind,ordinary,critical', [
    ('alimento', 'Turrón de Alicante en envase de 150 g.', 'Con 60% de almendras.'),
    ('suplemento', 'Presentación de 30 cápsulas.', 'Ayuda a las articulaciones.'),
    ('bebida', 'Botella de bebida de 500 ml.', 'Fuente de vitaminas.'),
    ('almacén', 'Harina en bolsa de 1 kg.', 'Producto sin gluten.'),
    ('pack', 'Pack x2 de 250 g.', 'Elaborado con 60% de almendras.'),
])
def test_safe_fragments_survive_and_never_reintroduce_critical_copy(kind, ordinary, critical):
    proposals = {field: {'value': ordinary + ' ' + critical, 'citations': [URL], 'evidence_ids': ['synthetic:' + kind]} for field in ('description','short_description','details','seo_description')}
    held = []
    claims.filter_candidates(proposals, held)
    assert held and all(critical not in f['value'] for f in proposals.values())
    assert all(ordinary in f['value'] for f in proposals.values())
    proposals.pop('description')
    compose(proposals)
    assert all(critical not in f['value'] for f in proposals.values())


def test_tags_are_reviewed_individually_and_decimal_scope_is_kept():
    value, fragments, held = claims.separate('Turrón de Alicante, El Antiguo, 150 gramos, libre de gluten, 60,5% almendras', 'seo_keywords', [URL])
    assert value == 'Turrón de Alicante, El Antiguo, 150 gramos'
    assert len(fragments) == 3 and len(held) == 2
    assert all(r['citations'] == [URL] for r in [*fragments,*held])


def test_generic_and_distributor_references_do_not_become_exact_manufacturer_facts():
    raw = response(fields={'manufacturer': {'text': 'Distribuidor New Garden', 'citations': [URL]}, 'description': {'text': 'Mix de semillas para ensaladas.', 'citations': ['https://manufacturer.example.org/']}})
    raw['output'][0]['action']['sources'].append({'url': 'https://manufacturer.example.org/'})
    raw['output'][1]['content'][0]['annotations'] = []
    result = valid(raw)
    assert not result['fields'] and len(result['held_fields']) == 2


def test_deterministic_composition_is_extractive_and_preserves_scope_and_provenance():
    fields = {'short_description': {'value': 'Mix para ensaladas.', 'citations': [URL], 'evidence_ids': ['web:short']},
              'details': {'value': 'No incluye accesorios.', 'citations': [OTHER], 'evidence_ids': ['web:detail']},
              'presentation': {'value': 'Pack x2 de 250 g.', 'citations': [URL], 'evidence_ids': ['web:size']}}
    compose(fields)
    assert fields['description']['value'] == 'Mix para ensaladas.\n\nNo incluye accesorios.\n\nPack x2 de 250 g.'
    assert fields['description']['citations'] == [URL, OTHER]
    assert not fields['description']['verified']
    assert fields['description']['citation_kind'] == 'SEARCH_SOURCE_REFERENCE'
    assert fields['description']['editorial_composition'] == 'DETERMINISTIC_EXTRACTIVE'
    original = deepcopy(fields)
    compose(fields)
    assert fields == original


def test_classification_uses_captured_hierarchy_without_external_literal_citation():
    taxonomy = [{'id':'1','name':'Golosinas','parent':None}, {'id':'2','name':'Turrones','parent':'1'}, {'id':'3','name':'Dulces','parent':'1'}]
    assert [c['id'] for c in suggest_categories('Turrón de Alicante El Antiguo 150 g', taxonomy)] == ['1','2']
    assert not suggest_categories('Turrón', [*taxonomy, {'id':'4','name':'Turrones','parent':'1'}])
    assert not suggest_categories('Producto desconocido', taxonomy)


def test_legacy_cache_and_fallbacks_receive_current_safety_even_without_editorial_phase(engine, config, monkeypatch):
    from app.services.documental.source_intake_storage import SourceIntakeJob
    with Session(engine) as db:
        flow, job = new_flow(db)
        execute(flow, job)
        stored = db.get(SourceIntakeJob, job['id'])
        rows = deepcopy(stored.items)
        result = rows[0]['automation']['openai_research']
        result.pop('generated_content')  # Older receipts without original text still get final guard.
        result['fields']['manufacturer'] = {**result['fields']['description'], 'value':'Importadora New Garden'}
        result['fields']['short_description'] = {**result['fields']['description'], 'value':'Mix para ensaladas.', 'citations':['https://manufacturer.example.org/']}
        result['sources_consulted'].append('https://manufacturer.example.org/')
        result['fields']['description']['value'] = 'Mix de semillas con 60% de almendras.'
        result['fields']['seo_keywords'] = {**result['fields']['description'], 'value':'Semillas, sin gluten, ensaladas'}
        flow.service.queue._update(stored, rows, 'SYNTHETIC_OLD_CACHE')
        monkeypatch.setattr(web, 'call', lambda *_: pytest.fail('No paid request'))
        card = cards(flow, job['id'])['items'][0]
        assert not card['approved']
        assert 'manufacturer' not in card['web_proposals'] and 'short_description' not in card['web_proposals']
        assert all('60%' not in str(f['value']) and 'sin gluten' not in str(f['value']) for f in card['changes'].values())
        diagnostic = summarize(db, db.get(SourceIntakeJob, job['id']).items)['items'][0]
        assert diagnostic['commercial_fields_recovered'] == len(diagnostic['cited_web_fields']) == len(diagnostic['commercial_values'])
        assert diagnostic['stored_cited_web_fields'] != diagnostic['cited_web_fields']
        assert diagnostic['held_claims'] and diagnostic['field_references']
        assert diagnostic['web_usage'] == result['usage']


def test_generated_tags_retain_supported_atoms_without_critical_or_invented_terms():
    from app.services.documental import evidence_ai
    candidate = {'id':'tags:0', 'field':'seo_keywords', 'value':'Turrón, El Antiguo, almendras', 'state':'CANDIDATE', 'verified':False}
    result = evidence_ai.validate_candidates({'seo_keywords': {'text':'Turrón, sin gluten, El Antiguo, inventado', 'evidence_ids':['tags:0']}}, [candidate])
    assert result['seo_keywords']['value'] == 'Turrón, El Antiguo'
    assert result['seo_keywords']['evidence_ids'] == ['tags:0']
    with pytest.raises(ValueError):
        evidence_ai.validate_candidates({'seo_keywords': {'text':'Turrón', 'evidence_ids':['foreign']}}, [candidate])


def test_editorial_case_changes_no_facts_and_does_not_fill_missing_manufacturer():
    fields = {'title': {'value':'Turrón De Alicante El Antiguo', 'citations':[URL], 'evidence_ids':['web:title']}}
    compose(fields)
    assert fields['title']['value'] == 'Turrón de Alicante El Antiguo'
    assert not {'manufacturer','brand','description'} & fields.keys()


def test_retained_ingredient_fragment_cannot_migrate_or_recombine_in_other_fields():
    held = [{'field':'ingredients', 'code':'COMPOSITION', 'text':'Almendra repelada y tostada, azúcar, miel.', 'citations':[URL]}]
    fields = {'description': {'value':'Tostada, almendra repelada. Por eso ofrece beneficios. Envase de 150 g.', 'citations':[URL]},
              'title': {'value':'Turrón de Alicante El Antiguo', 'citations':[URL]},
              'seo_keywords': {'value':'almendra repelada y tostada, Turrón', 'citations':[URL]}}
    claims.filter_candidates(fields, held)
    assert fields['description']['value'] == 'Envase de 150 g.'
    assert fields['seo_keywords']['value'] == 'Turrón'
    assert fields['title']['value'] == 'Turrón de Alicante El Antiguo'
    assert sum(c['code'] == 'COMPOSITION' for c in held) == 3
    assert any(c['code'] == 'UNCERTAIN' and 'Por eso' in c['text'] for c in held)



def test_new_non_applicable_declaration_reaches_export_without_becoming_approved(engine, config):
    from app.services.documental.source_intake_storage import SourceIntakeJob
    with Session(engine) as db:
        flow, job = new_flow(db)
        execute(flow, job, lambda identity, _: response(identity, fields={"title":{"text":identity["product_name"],"citations":[URL]}, "manufacturer":{"text":"No aplica","citations":[URL]}}, technical_candidates={"nutrition": {"text":"No aplica", "citations":[URL]}}))
        row = db.get(SourceIntakeJob, job["id"]).items[0]
        declaration = next(c for c in row["automation"]["openai_research"]["held_claims"] if c["field"] == "nutrition")
        assert declaration["status"] == "DECLARED_NOT_APPLICABLE_UNVERIFIED"
        assert declaration["citations"] == [URL] and declaration["references_matched"]
        assert not declaration["verified"] and not declaration["approvable_as_web_content"]
        exported = summarize(db, [row])["items"][0]
        assert exported["not_applicable_count"] == 1
        assert exported["not_applicable_candidates"] == [declaration]
        assert "nutrition" not in exported["pending_fields"]
        assert "nutrition" not in exported["commercial_values"]
        assert "manufacturer" not in exported["commercial_values"]
        assert not any(c["field"] == "nutrition" for c in exported["held_claims"])
