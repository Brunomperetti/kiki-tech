"""Automatic pre-approval copy on disposable storage and offline transports."""
from copy import deepcopy
from datetime import timedelta
from uuid import uuid4
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.database.models import CatalogSnapshot, KikiEcommAiDailySlot
from app.services.documental import automatic_editorial as editorial
from app.services.documental import openai_research_workflow as workflow
from app.services.documental import commercial_claims as claims
from app.services.documental.source_intake_queue import now
from app.services.documental.source_intake_storage import SourceIntakeJob
from app.services.documental.storage import Dossier
from app.services.commercial_flow import CommercialFlow
from app.services.commercial_cards import cards, approve
from app.services.ecomm_api_product_workspace_service import EcommApiProductWorkspace
from test_openai_web_research import engine as _engine, config as _config, execute, IDENT, USER


@pytest.fixture
def engine(tmp_path, monkeypatch):
    yield from _engine.__wrapped__(tmp_path, monkeypatch)


@pytest.fixture
def config(monkeypatch):
    return _config.__wrapped__(monkeypatch)


def start(db):
    flow = CommercialFlow(db, USER)
    job = flow.create(str(uuid4()), [IDENT], background=False, simple=True, research_provider='OPENAI_WEB_SEARCH', editorial_pipeline=True)
    execute(flow, job)
    return flow, flow.detail(job['id'])


def rewrite(candidates, model, key, *, candidate_mode):
    assert candidate_mode and all(c['state'] == 'CANDIDATE' and c['verified'] is False for c in candidates)
    description = next(c for c in candidates if c['field'] == 'product_description')
    title = next(c for c in candidates if c['field'] == 'product_name')
    return {
        'description': {'value': description['value'] + '\n' + title['value'], 'evidence_ids': [description['id'], title['id']]},
        'short_description': {'value': description['value'], 'evidence_ids': [description['id']]},
        'seo_title': {'value': title['value'], 'evidence_ids': [title['id']]},
    }, {'prompt_tokens': 1234, 'completion_tokens': 220, 'model': model}


def test_complete_research_write_review_save_without_prior_approval(engine, config):
    assert not config.kiki_v2_ai_generation_enabled  # Historical approved-facts feature stays off.
    with Session(engine) as db:
        flow, job = start(db)
        assert job['items'][0]['state'] == 'PENDING'
        before = cards(flow, job['id'])['items'][0]
        assert before['blockers'] and not before['approved']
        editorial.step(flow.service, job['id'], job['revision'], client=rewrite)
        after = cards(flow, job['id'])['items'][0]
        assert not after['blockers'] and not after['approved']
        assert after['web_research']['editorial']['state'] == 'COMPLETED'
        assert after['web_research']['editorial']['usage']['prompt_tokens'] == 1234
        assert after['web_research']['usage']['input_tokens'] == 2500
        assert db.scalar(select(func.count()).select_from(KikiEcommAiDailySlot)) == 1
        candidate = after['changes']['description']
        assert candidate['editorial_candidate'] and candidate['citations']
        decision = {'ecomm_id': IDENT, 'expected_fingerprint': after['fingerprint'], 'fields': {'description': candidate['value']}, 'reason': 'SYNTHETIC human review of automatically drafted candidates before saving.'}
        saved = approve(flow, job['id'], [decision])
        assert saved['items'][0]['state'] == 'SAVED_DRAFT', saved
        reopened = cards(flow, job['id'])['items'][0]
        assert reopened['approved'] and not reopened['blockers']
        assert EcommApiProductWorkspace(db).get(IDENT)['fields']['description'] == candidate['value']
        assert not any(f['state'] == 'APPROVED' for f in db.get(Dossier, IDENT).facts)


def test_cache_no_duplicate_call_and_restart(engine, config):
    with Session(engine) as db:
        flow, job = start(db)
        calls = []
        def client(*args, **kwargs):
            calls.append(1)
            with pytest.raises(ValueError, match='curso'):
                current = flow.detail(job['id'])
                editorial.step(flow.service, job['id'], current['revision'], client=rewrite)
            return rewrite(*args, **kwargs)
        editorial.step(flow.service, job['id'], job['revision'], client=client)
        assert calls == [1]
        # A second confirmed lot reuses research and redaction, no new slots.
        other = flow.create(str(uuid4()), [IDENT], background=False, simple=True, research_provider='OPENAI_WEB_SEARCH', editorial_pipeline=True)
        workflow.step(flow.service, other['id'], other['revision'], client=lambda *_: pytest.fail('No paid research'))
        other = flow.detail(other['id'])
        editorial.step(flow.service, other['id'], other['revision'], client=lambda *_: pytest.fail('No paid copy'))
        assert flow.detail(other['id'])['items'][0]['automation']['editorial']['cache_reused']
        assert db.scalar(select(func.count()).select_from(KikiEcommAiDailySlot)) == 1


def test_uncertain_generation_never_retries_after_restart(engine, config):
    with Session(engine) as db:
        flow, job = start(db)
        record = db.get(SourceIntakeJob, job['id'])
        rows = deepcopy(record.items)
        rows[0]['automation']['editorial'] = {'state': 'RUNNING', 'receipt': 'OAICOPY:test-interrupted'}
        rows[0].update(state='RUNNING', claim_until=(now()-timedelta(minutes=1)).isoformat())
        db.add(CatalogSnapshot(source='OAICOPY:test-interrupted', payload=[{'state':'RESERVED'}]))
        flow.service.queue._update(record, rows, 'SYNTHETIC_EDITORIAL_CRASH')
        editorial.step(flow.service, job['id'], record.revision, client=lambda *_: pytest.fail('No paid retry'))
        assert flow.detail(job['id'])['items'][0]['automation']['editorial']['state'] == 'UNCERTAIN'


@pytest.mark.parametrize('text', ['Diseñado para nutrir internamente las articulaciones y huesos.', 'Para la salud de articulaciones y huesos.', 'Presentación de 250 g. Para la salud de articulaciones y huesos.'])
def test_indirect_health_purpose_is_always_pending(text):
    value, _, held = claims.separate(text, 'description', [])
    assert held and 'salud' not in value and 'nutrir' not in value


def test_context_drift_never_applies_paid_copy(engine, config):
    with Session(engine) as db:
        flow, job = start(db)
        def client(*args, **kwargs):
            editor = EcommApiProductWorkspace(db)
            current = editor.get(IDENT)
            fields = deepcopy(current['fields']); fields['note'] = 'SYNTHETIC concurrent operator'
            editor.save(IDENT, fields, 'DRAFT', current['version'], session=USER)
            db.commit()
            return rewrite(*args, **kwargs)
        editorial.step(flow.service, job['id'], job['revision'], client=client)
        assert flow.detail(job['id'])['items'][0]['automation']['editorial']['state'] == 'FAILED'
        assert EcommApiProductWorkspace(db).get(IDENT)['fields']['note'] == 'SYNTHETIC concurrent operator'


def test_editorial_quota_is_shared_and_does_not_trigger_paid_fallback(engine, config):
    with Session(engine) as db:
        for index in range(1,11):
            db.add(KikiEcommAiDailySlot(day_utc=now().date().isoformat(),slot=index,ecomm_id='SYNTHETIC-OTHER',status='COMPLETED'))
        db.commit()
        flow, job = start(db)
        editorial.step(flow.service,job['id'],job['revision'],client=lambda *_ ,**__:pytest.fail('Quota must stop HTTP'))
        outcome=flow.detail(job['id'])['items'][0]['automation']['editorial']
        assert outcome['state']=='FAILED' and outcome['failure_code']=='EDITORIAL_QUOTA_BLOCKED'
        receipt=db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source==outcome['receipt'])).payload[0]
        assert receipt['requests_started']==0


def test_real_taxonomy_root_is_proposed_without_inventing_subcategory(engine, config, monkeypatch):
    with Session(engine) as db:
        flow,job=start(db)
        row=flow.job(job['id']).items[0]
        monkeypatch.setattr(editorial,'option_snapshot',lambda *_:{'captured_at':'SYNTHETIC-CURRENT','categories':[{'id':1,'name':'Semillas','parent':None},{'id':2,'name':'Chía','parent':1}]})
        ctx=editorial.context(flow.service,row,config)
        assert ctx['fields']['category']['value']=='Semillas'
        assert ctx['fields']['category']['taxonomy_validation']['id']==1
        assert not ctx['fields']['category']['taxonomy_validation']['approved']
        assert 'subcategory' not in ctx['fields']


def test_candidate_redaction_http_reuses_transport_without_faking_approval(monkeypatch):
    import json
    from app.services.documental import evidence_ai
    facts=[{'id':'api:name','field':'product_name','value':'Mix de semillas','state':'CANDIDATE','verified':False,'document_id':None,'document_version':None,'quote':'Dato declarado, no original archivado'}]
    class Reply:
        def __enter__(self):return self
        def __exit__(self,*_):pass
        def read(self,_):return json.dumps({'id':'chatcmpl_SYNTHETIC','choices':[{'message':{'content':json.dumps({'fields':{'short_title':{'text':'Mix de semillas','evidence_ids':['api:name']}}})}}],'usage':{'prompt_tokens':1234,'completion_tokens':50}}).encode()
    class Opener:
        def open(self,request,timeout):
            body=json.loads(request.data)
            message=json.loads(body['messages'][1]['content'])
            assert 'candidate_fragments' in message and 'approved_facts' not in message
            assert 'SYNTHETIC-NOT-A-KEY' not in request.data.decode()
            assert request.method=='POST' and request.full_url=='https://api.openai.com/v1/chat/completions'
            assert body['max_tokens']==900 and timeout==22
            return Reply()
    monkeypatch.setattr('urllib.request.build_opener',lambda *_:Opener())
    generated,usage=evidence_ai.call_openai(facts,'SYNTHETIC-MODEL','SYNTHETIC-NOT-A-KEY',candidate_mode=True)
    assert generated['short_title']['value']=='Mix de semillas'
    assert usage['prompt_tokens']==1234 and usage['provider_response_id']=='chatcmpl_SYNTHETIC'


def test_generated_seo_tags_and_recombined_health_claims_are_rechecked():
    c={'id':'title:0','field':'product_name','value':'Semillas Norte para la salud de articulaciones y huesos','state':'CANDIDATE','verified':False,'citations':[],'reference_matches':[]}
    ctx={'candidates':[c], 'research':{'response_id':'resp_synthetic'}}
    generated={'description':{'value':'Para la salud de articulaciones y huesos','evidence_ids':[c['id']]},
               'seo_title':{'value':(c['value']+' ')*2,'evidence_ids':[c['id']]},
               'seo_keywords':{'value':'Semillas, semillas, Norte','evidence_ids':[c['id']]}}
    accepted,held=editorial.validate(generated,ctx,{'product_name':'Semillas Norte','variant_description':'250 g'})
    assert set(accepted)=={'seo_keywords'}
    assert accepted['seo_keywords']['value']=='Semillas, Norte'
    assert {h['field'] for h in held}=={'description','seo_title'}


@pytest.mark.parametrize('case', __import__('test_commercial_content_quality').CASES, ids=lambda c:c['kind'])
def test_representative_editorial_quality_before_human_review(case):
    candidates = [
        {'id':'description:0', 'field':'product_description', 'value':case['safe_description'][0]},
        {'id':'short_description:0','field':'short_description','value':case['fields']['short_description']},
        {'id':'title:0', 'field':'product_name', 'value':case['fields']['title']},
        {'id':'presentation:0','field':'presentation','value':case['source']['variant_description']},
    ]
    for c in candidates:c.update(state='CANDIDATE', verified=False, citations=['https://manufacturer.example.org/product'],reference_matches=[])
    generated={
        'description':{'value':'Descripción\n'+candidates[0]['value']+'\n\nPresentación\n'+candidates[3]['value'],'evidence_ids':[candidates[0]['id'],candidates[3]['id']]},
        'short_description':{'value':candidates[1]['value'],'evidence_ids':[candidates[1]['id']]},
        'seo_title':{'value':candidates[2]['value'],'evidence_ids':[candidates[2]['id']]},
    }
    accepted, held = editorial.validate(generated, {'candidates':candidates,'research':{'response_id':'resp_synthetic'}}, case['source'])
    assert not held
    assert accepted['description']['value'] != accepted['short_description']['value']
    assert len(accepted['seo_title']['value']) <= 70
    assert case['critical'] not in accepted['description']['value']
    assert accepted['description']['input_candidate_ids'] and accepted['description']['citations']
    assert accepted['description']['value'].startswith('Descripción\n')


def test_rewording_cannot_invert_an_ordinary_negative_fact():
    c={'id':'description:0','field':'product_description','value':'No incluye accesorios','state':'CANDIDATE','verified':False,'citations':[],'reference_matches':[]}
    accepted,held=editorial.validate({'description':{'value':'Incluye accesorios','evidence_ids':[c['id']]}},{'candidates':[c],'research':{'response_id':'resp_synthetic'}},{'product_name':'Semillas'})
    assert not accepted and held


def test_catalogue_fallback_cannot_reintroduce_held_health_claim(engine,config,monkeypatch):
    with Session(engine) as db:
        flow,job=start(db)
        from app.services import commercial_cards
        original=commercial_cards.card_proposals
        def fallback(*args,**kwargs):
            proposed,missing=original(*args,**kwargs)
            proposed['short_description']={'value':'Para la salud de articulaciones y huesos.','evidence_ids':['api:fixture'],'clauses':['Para la salud de articulaciones y huesos.']}
            return proposed,missing
        monkeypatch.setattr(commercial_cards,'card_proposals',fallback)
        preview=cards(flow,job['id'])['items'][0]
        assert all('articulaciones' not in f['value'] for f in preview['changes'].values())
        if 'short_description' in preview['changes']:
            assert 'api:fixture' not in preview['changes']['short_description']['evidence_ids']
            assert preview['changes']['short_description']['citations']
        assert any(h['code']=='HEALTH_PURPOSE' for h in preview['web_research']['held_claims'])


@pytest.mark.parametrize('generated, expected', [
    ('No incluye estuche. Incluye accesorios.', False),
    ('Incluye estuche. No incluye accesorios.', False),
    ('No incluye accesorios.', False),
    ('No incluye accesorios ni estuche. Incluye accesorios.', False),
    ('No incluye accesorios ni estuche.', True),
])
def test_editorial_preserves_entire_negative_proposition(generated, expected):
    candidate = {'id': 'description:0', 'field': 'product_description',
                 'value': 'No incluye accesorios ni estuche.', 'state': 'CANDIDATE',
                 'verified': False, 'citations': [], 'reference_matches': []}
    ctx = {'candidates': [candidate], 'research': {'response_id': 'resp_synthetic'}}
    accepted, held = editorial.validate({'description': {'value': generated, 'evidence_ids': [candidate['id']]}}, ctx, {'product_name': 'Semillas'})
    assert ('description' in accepted) is expected
    assert bool(held) is not expected
