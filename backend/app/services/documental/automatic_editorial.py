"""Pre-review editorial phase of the existing commercial queue, never an approval.

Reuses evidence_ai's OpenAI transport/lexical guard, Ecomm's daily slots, search
receipts and the versioned editor. No new DB, provider, scheduler or credentials.
"""
from copy import deepcopy
from datetime import timedelta, datetime
import json
import re
from uuid import uuid4
from sqlalchemy import select
from app.database.models import CatalogSnapshot, KikiEcommAiDailySlot
from app.services.ecomm_ai_editor_service import EcommAiEditor
from app.services.ecomm_api_product_workspace_service import EcommApiProductWorkspace
from app.services.editorial_batches.context import AtomicSession
from app.services.tiendanube_product_fields import option_snapshot
from . import evidence_ai, commercial_claims as claims
from .storage import digest
from .source_intake_queue import now, _processing

POLICY = "pre-review-editorial-v1"


def context(service, row, config):
    from . import openai_research_workflow as webflow
    webflow._same_identity(service.db, row)
    result = row['automation'].get('openai_research')
    if not result:
        raise ValueError('No hay investigación guardada para redactar')
    result = webflow.web.revalidate_content(result, row['expected_identity_v2'])
    age = now() - datetime.fromisoformat(result['researched_at'])
    if not timedelta(0) <= age <= timedelta(hours=config.kiki_openai_research_cache_hours):
        raise ValueError('La investigación venció; no se renueva con una redacción')
    saved = EcommApiProductWorkspace(AtomicSession(service.db)).get(row['ecomm_id'])
    try:
        options = option_snapshot(service.db, str(config.tiendanube_store_id))
    except ValueError:
        options = {'categories': [], 'captured_at': None}
    fields = deepcopy(result['fields'])
    claims.filter_candidates(fields, deepcopy(result.get("held_claims", [])))
    refs = {'held_fields': [], 'field_references': {k: {} for k in fields}}
    claims.taxonomy_candidates(fields, refs, options)
    # A classification proposal is editorial, not a manufacturer fact. Reuse
    # the existing conservative matcher, only over names in the current capture.
    from .commercial_enrichment import suggest_categories, normalized_words
    commercial_text = ' '.join([row['expected_identity_v2'].get('product_name') or '', *[f['value'] for f in fields.values()]])
    chosen = suggest_categories(commercial_text, options['categories'])
    # The shared matcher already excludes packaging-only and ambiguous matches.
    # Requiring a literal label here would discard valid commercial families.
    if not chosen:
        roots = [c for c in options['categories'] if not c.get('parent') and normalized_words(c['name']) and normalized_words(c['name']) <= normalized_words(commercial_text)]
        chosen = roots if len(roots) == 1 else []
    if chosen and not fields.get('category') and not fields.get('subcategory'):
        basis = next((f for k, f in fields.items() if k in {'title', 'description', 'details'}), None)
        if basis:
            for item in chosen:
                key = 'subcategory' if item.get('parent') else 'category'
                fields[key] = {**deepcopy(basis), 'value': item['name'], 'clauses': [item['name']], 'classification_candidate': True,
                               'taxonomy_validation': {'id': item['id'], 'approved': False, 'captured_at': options['captured_at']}}
    from .commercial_editorial_composition import compose
    compose(fields, deepcopy(result.get('held_claims', [])))
    candidates = []
    for key, f in fields.items():
        # None of these candidates is upgraded to an approved documentary fact.
        scope = {'title': 'product_name', 'short_title': 'product_name', 'description': 'product_description'}.get(key, key)
        fragments = [{'text': text, 'citations': f.get('citations', [])} for text in claims.split(f['value'], key)]
        claims.preserve_traces(fragments, f.get('fragments', []))
        for index, fragment in enumerate(fragments):
            text, urls = fragment['text'], fragment['citations']
            if claims.separate(text, key, urls)[2]:
                continue
            candidates.append({'id': f'{key}:{index}', 'field': scope, 'value': text, 'state': 'CANDIDATE', 'verified': False,
                               'document_id': None, 'document_version': None, 'quote': 'Resumen candidato; no transcripción: ' + text,
                               'citations': urls, 'reference_matches': [r for r in f.get('reference_matches', []) if r.get('url') in urls]})
    # Catalogue identity is declared API context, never a verified maker fact.
    for key, field in (('product_name', 'product_name'), ('brand', 'brand'), ('variant_description', 'presentation')):
        value = row['expected_identity_v2'].get(key)
        if value and not claims.separate(str(value), 'title' if key == 'product_name' else key, [])[2]:
            candidates.insert(0, {'id': 'api:' + key, 'field': field, 'value': str(value), 'state': 'CANDIDATE', 'verified': False,
                                  'document_id': None, 'document_version': None, 'quote': 'Dato declarado por Ecomm-App; no hecho del fabricante', 'citations': [], 'reference_matches': []})
    bounded, size = [], 0
    for candidate in candidates:
        if size + len(candidate['value']) > 16000 or len(bounded) == 30:
            continue
        bounded.append(candidate)
        size += len(candidate['value'])
    candidates = bounded  # Existing 30-item contract, plus bounded input memory/tokens.
    pin = digest({'policy': POLICY, 'claim_policy': claims.POLICY, 'identity': row['expected_identity_v2'],
                  'research': result,
                  'taxonomy': sorted(options['categories'], key=lambda c:c['id']), 'model': config.kiki_ai_model, 'candidates': candidates})
    return {'pin': pin, 'research': result, 'fields': fields, 'candidates': candidates, 'workspace_version': saved['version'], 'workspace_pin': digest([saved['version'], saved['fields']])}


def validate(generated, ctx, identity):
    from .openai_web_research import field_identity_issue
    accepted, held = {}, []
    by_id = {c['id']: c for c in ctx['candidates']}
    for key, field in generated.items():
        try:
            checked = evidence_ai.validate_candidates({key: {'text': field['value'], 'evidence_ids': field.get('input_candidate_ids', field['evidence_ids'])}}, ctx['candidates'])[key]
            value = checked['value']
            if key == 'seo_keywords' and value != field['value']:
                held.append({'field': key, 'reason': 'Se conservaron sólo los tags individuales respaldados; revisar términos descartados', 'partial': True})
            sources = [by_id[i] for i in checked['evidence_ids']]
            # A bag of words cannot establish the scope of a negation.
            # Preserve the entire negative proposition verbatim (except
            # whitespace/case), rather than risk inverting an exclusion.
            negation = re.compile(r'\b(?:no|sin|excepto|ni|nunca|tampoco|salvo|excluye|excluidos?|excluidas?)\b', re.I)
            negative_sources = [s['value'] for s in sources if negation.search(s['value'])]
            if negative_sources or negation.search(value):
                def normalize(text):
                    return ' '.join(text.casefold().split()).rstrip('. ')
                clauses = {normalize(c) for c in claims.split(value,key)}
                negative = {normalize(c) for s in negative_sources for c in claims.split(s,key) if negation.search(c)}
                new_negative = {normalize(c) for c in claims.split(value,key) if negation.search(c)}
                if not negative_sources or not negative <= clauses or not new_negative <= negative:
                    raise ValueError('La redacción modificó el alcance de una negación o excepción del respaldo')
                from document_reader.product_identity import tokens
                positive_sources=[c for source in sources for c in claims.split(source['value'],key) if not negation.search(c)]
                positive_words=set().union(*(set(tokens(c)) for c in positive_sources)) - evidence_ai.CONNECTORS
                for clause in claims.split(value,key):
                    if not negation.search(clause) and not (set(tokens(clause))-evidence_ai.CONNECTORS) <= positive_words:
                        raise ValueError('Una afirmación positiva utiliza palabras de un respaldo negativo')
            # Qualifiers belong to the assertion, not just its word inventory.
            # A source saying "creamy when heated" cannot support "creamy".
            conditional = re.compile(r'\b(?:si|cuando|mientras|salvo|excepto|seg[uú]n|depende|durante|bajo|solamente|s[oó]lo)\b|\bal\s+\w+(?:ar|er|ir)(?:se)?\b|\b(?:antes|despu[eé]s)\s+de\b', re.I)
            def scoped(text):
                return ' '.join(text.casefold().split()).rstrip('. ')
            conditions = {scoped(c) for s in sources for c in claims.split(s['value'], key) if conditional.search(c)}
            if conditions and not conditions <= {scoped(c) for c in claims.split(value, key)}:
                raise ValueError('La redacción eliminó una condición o restricción del respaldo')
            urls = list(dict.fromkeys(u for s in sources for u in s['citations']))
            _, fragments, critical = claims.separate(value, key, urls)
            from app.services.ecomm_ai_editor_service import _needs_pack_verification
            from document_reader.product_measures import sale_quantities
            is_pack = identity.get('is_combo') is True or bool(sale_quantities(str(identity.get('product_name') or '') + ' ' + str(identity.get('variant_description') or '')))
            if is_pack and _needs_pack_verification(value, ' '.join(s['value'] for s in sources)):
                raise ValueError('Composición de pack no respaldada explícitamente')
            if critical or field_identity_issue(identity, key, value):
                raise ValueError('Afirmación crítica o identidad incompatible en la redacción')
            maximum = 70 if key == 'seo_title' else 160 if key == 'seo_description' else None
            if maximum and len(value) > maximum:
                raise ValueError('Redacción fuera del límite SEO del canal')
            if key == 'seo_keywords':
                tags = []
                for fragment in fragments:
                    tag = fragment['text']
                    repeated_title = len(tag.split()) > 1 and any(claims.key(tag) == claims.key(c['value']) for c in ctx['candidates'] if c['field'] == 'product_name')
                    if not tag or len(tag) > 60 or len(tag.split()) > 4 or repeated_title:
                        raise ValueError('Tags: usar términos individuales, no el título completo')
                    if claims.key(tag) not in {claims.key(t) for t in tags}:
                        tags.append(tag)
                        fragment['citations'] = list(dict.fromkeys(
                            url for eid in checked['tag_evidence_ids'][tag] for url in by_id[eid]['citations']
                        ))
                value = ', '.join(tags)
                fragments = [fragment for fragment in fragments if fragment['text'] in tags]
                urls = list(dict.fromkeys(url for fragment in fragments for url in fragment['citations']))
                checked.pop('tag_evidence_ids')
            accepted[key] = {**checked, 'value': value, 'clauses': [f['text'] for f in fragments], 'fragments': fragments,
                             'citations': urls, 'reference_matches': [r for s in sources for r in s['reference_matches'] if r.get('url') in urls],
                             'citation_kind': 'SEARCH_SOURCE_REFERENCE' if urls else 'CATALOG_CONTEXT',
                             'input_candidate_ids': checked['evidence_ids'], 'editorial_candidate': True}
            accepted[key]['evidence_ids'] = ['web:' + ctx['research']['response_id'] + ':editorial:' + key]
        except (ValueError, KeyError):
            held.append({'field': key, 'reason': 'La redacción no conserva respaldo, seguridad, identidad o límites del canal'})
    claims.filter_candidates(accepted, deepcopy(ctx['research'].get('held_claims',[])))
    held.extend(claims.avoid_repetition(accepted))
    return accepted, held



def deterministic_copy(ctx, identity):
    """Use the established validator; incomplete recipes keep the paid path."""
    from .commercial_editorial_composition import compose
    fields = deepcopy(ctx['fields'])
    compose(fields)
    if not evidence_ai.COPY_FIELDS <= fields.keys():
        return None
    generated = {}
    from document_reader.product_identity import tokens
    for key in evidence_ai.COPY_FIELDS:
        value = fields[key]['value']
        scope = evidence_ai.SCOPE[key]
        allowed = None if scope is None else scope | {key}
        ids = [c['id'] for c in ctx['candidates'] if (allowed is None or c['field'] in allowed)
               and set(tokens(c['value'])) - evidence_ai.CONNECTORS
               and set(tokens(c['value'])) <= set(tokens(value)) | evidence_ai.CONNECTORS]
        generated[key] = {'value': value, 'evidence_ids': ids}
    checked, held = validate(generated, ctx, identity)
    return checked if evidence_ai.COPY_FIELDS <= checked.keys() and not held else None


def step(service, ident, revision, *, client=None):
    from . import openai_research_workflow as webflow
    config = webflow.settings()  # Same explicit research authorization; no fake approvals.
    job = service._job(ident, locked=True)
    from app.services.commercial_flow import CommercialFlow
    if job.revision != revision or job.state == 'CANCELLED' or CommercialFlow.paused(job):
        raise ValueError('El lote cambió antes de redactar')
    rows = deepcopy(job.items)
    row = next((r for r in rows if r.get('automation', {}).get('editorial', {}).get('state') in {'PENDING', 'RUNNING'}), None)
    if row is None:
        service.db.rollback()
        return service.detail(ident)
    meta = row['automation']['editorial']
    if meta['state'] == 'RUNNING':
        record = service.db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == meta['receipt']))
        body = record.payload[0]
        if body['state'] == 'COMPLETED':
            current = context(service, row, config)
            if body.get('ecomm_id') != row['ecomm_id'] or body.get('input_pin') != current['pin']:
                meta.update(state='STALE', reason='El comprobante no corresponde a la identidad y respaldo vigentes')
                row.update(state='BLOCKED', claim_token=None, claim_until=None)
            else:
                attach(row, record.source, body, reused=True)
        elif row.get('claim_until') and datetime.fromisoformat(row['claim_until']) > now():
            raise ValueError('La redacción está en curso; no se duplicó')
        else:
            meta.update(state='UNCERTAIN', reason='Redacción interrumpida; consumo incierto, sin reintento automático')
            row.update(state='BLOCKED', claim_token=None, claim_until=None)
        service.queue._update(job, rows, 'EDITORIAL_RECOVERED_NO_REPEAT')
        return service.detail(ident)
    try:
        ctx = context(service, row, config)
        if not ctx['candidates']:
            raise ValueError('Sin información ordinaria suficiente para redactar')
    except ValueError as error:
        meta.update(state='BLOCKED', reason=str(error))
        row.update(state='BLOCKED')
        service.queue._update(job, rows, 'EDITORIAL_CONTEXT_BLOCKED_NO_CALL')
        return service.detail(ident)
    source = 'OAICOPY:' + ctx['pin'][:22]  # Existing VARCHAR(30), no migration.
    prior = service.db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == source))
    if prior:
        if prior.payload[0].get('ecomm_id') != row['ecomm_id'] or prior.payload[0].get('input_pin') != ctx['pin']:
            raise ValueError('El comprobante editorial no corresponde a esta variante e insumos exactos')
        if prior.payload[0]['state'] == 'COMPLETED':
            attach(row, source, prior.payload[0], reused=True)
        else:
            meta.update(state='UNCERTAIN', reason='Existe un comprobante previo no completado; no se repite')
            row.update(state='BLOCKED')
        service.queue._update(job, rows, 'EDITORIAL_CACHE_OR_RECEIPT_REUSED_NO_CALL')
        return service.detail(ident)
    deterministic = deterministic_copy(ctx, row['expected_identity_v2']) if client is None else None
    if deterministic:
        finished = now().isoformat()
        receipt = {'state':'COMPLETED', 'policy':POLICY, 'method':'DETERMINISTIC_NO_PROVIDER', 'input_pin':ctx['pin'],
            'ecomm_id':row['ecomm_id'], 'job_id':job.id, 'research_response_id':ctx['research']['response_id'],
            'researched_at':ctx['research']['researched_at'], 'input_candidates':deepcopy(ctx['candidates']),
            'workspace_version':ctx['workspace_version'], 'claim_policy':claims.POLICY,
            'authorized_by':row['automation']['commercial_flow']['authorized_by'], 'finished_at':finished,
            'fields':{**deepcopy(ctx['fields']), **deterministic}, 'held':[],
            'usage':{'prompt_tokens':0, 'completion_tokens':0, 'provider_requests':0},
            'cost':{'usd':'0', 'kind':'NO_PROVIDER_REQUEST_NOT_AN_INVOICE'}, 'synthetic':ctx['research'].get('synthetic',False)}
        service.db.add(CatalogSnapshot(source=source,payload=[receipt]))
        attach(row, source, receipt)
        service.queue._update(job, rows, 'EDITORIAL_DETERMINISTIC_NO_PROVIDER_NO_APPROVAL')
        return service.detail(ident)
    receipt = {'state': 'RESERVED', 'policy': POLICY, 'input_pin': ctx['pin'], 'ecomm_id': row['ecomm_id'], 'job_id': job.id,
               'research_response_id': ctx['research']['response_id'], 'researched_at': ctx['research']['researched_at'],
               'input_candidates': deepcopy(ctx['candidates']), 'claim_policy': claims.POLICY, 'workspace_version': ctx['workspace_version'],
               'authorized_by': row['automation']['commercial_flow']['authorized_by'], 'reserved_at': now().isoformat(), 'model': config.kiki_ai_model}
    service.db.add(CatalogSnapshot(source=source, payload=[receipt]))
    token = str(uuid4())
    meta.update(state='RUNNING', receipt=source)
    row.update(state='RUNNING', claim_token=token, claim_until=(now()+timedelta(minutes=5)).isoformat())
    row['processing'] = {**_processing(row), 'phase': 'AUTOMATIC_EDITORIAL', 'retryable': False}
    service.queue._update(job, rows, 'EDITORIAL_REQUEST_CLAIMED_NO_APPROVAL')
    slot, generated, usage, failure = None, {}, {}, None
    requests_started = 0
    try:
        slot = EcommAiEditor(service.db)._reserve(row['ecomm_id'], prevent_uncertain_repeat=True)
        webflow.settings()  # Recheck global off-switch immediately before I/O.
        requests_started = 1
        generated, usage = (client or evidence_ai.call_openai)(ctx['candidates'], config.kiki_ai_model, config.kiki_ai_api_key, candidate_mode=True)
        generated, held = validate(generated, ctx, row['expected_identity_v2'])
        if not generated:
            raise ValueError('No hubo redacción válida; se conservan los candidatos iniciales')
        generated.update({k: deepcopy(v) for k, v in ctx['fields'].items() if k not in evidence_ai.COPY_FIELDS})
    except Exception as error:
        usage = getattr(error, 'usage', {}) or {}
        failure = {'code': getattr(error, 'code', 'EDITORIAL_QUOTA_BLOCKED' if slot is None and isinstance(error, ValueError) else 'EDITORIAL_REJECTED'), 'reason': 'Cuota editorial agotada o intento pendiente; sin nueva llamada' if slot is None and isinstance(error, ValueError) else 'Redacción no disponible o rechazada; se conserva la investigación sin repetir solicitudes'}
        held = []
    slot_id = slot.id if slot else None
    service.db.rollback()
    job = service._job(ident, locked=True)
    record = service.db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == source).execution_options(populate_existing=True))
    rows = deepcopy(job.items)
    target = next(r for r in rows if r['ecomm_id'] == row['ecomm_id'])
    try:
        refreshed = context(service, target, config)
        if refreshed['pin'] != ctx['pin'] or refreshed['workspace_pin'] != ctx['workspace_pin']:
            raise ValueError('Cambió la ficha o su respaldo durante la redacción')
    except ValueError:
        failure = {'code': 'EDITORIAL_STALE', 'reason': 'Cambió la identidad, ficha, investigación o taxonomía; redacción no aplicada'}
    usage = {**usage, 'search_calls': 0, 'web_tool_calls': 0}
    reported = {'input_tokens': usage.get('prompt_tokens'), 'output_tokens': usage.get('completion_tokens'), 'search_calls': 0}
    try:
        pricing = json.loads(config.kiki_openai_research_pricing_json)
    except ValueError:
        pricing = {}
    receipt.update(state='FAILED' if failure else 'COMPLETED', finished_at=now().isoformat(), failure=failure, fields=generated, held=held,
                   usage=usage, requests_started=requests_started, cost=webflow.web.cost(reported, pricing, model=config.kiki_ai_model), slot_id=slot_id,
                   synthetic=client is not None or getattr(evidence_ai.call_openai, 'synthetic', False) is True)
    record.payload = [receipt]
    if slot_id:
        service.db.get(KikiEcommAiDailySlot, slot_id).status = 'COMPLETED' if not failure else str(failure['code'])[:32]
    if target.get('claim_token') == token and job.state != 'CANCELLED':
        if failure:
            target['automation']['editorial'].update(state='FAILED', reason=failure['reason'], failure_code=failure['code'], receipt=source, usage=usage)
            target.update(state='BLOCKED', claim_token=None, claim_until=None)
        else:
            attach(target, source, receipt)
        service.queue._update(job, rows, 'EDITORIAL_RESULT_RECORDED_NO_APPROVAL')
    else:
        service.db.commit()
    return service.detail(ident)


def attach(row, source, receipt, *, reused=False):
    row['automation']['editorial'] = {'state': 'COMPLETED', 'receipt': source, 'input_pin': receipt['input_pin'],
                                    'fields': deepcopy(receipt['fields']), 'held': receipt['held'], 'usage': receipt['usage'],
                                    'cost': receipt['cost'], 'method': receipt.get('method','OPENAI_REDACTION'), 'cache_reused': reused, 'synthetic': receipt['synthetic'], 'policy': POLICY}
    row.update(state='ALREADY_PRESENT', error=None, claim_token=None, claim_until=None, next_action='REVIEW_EDITORIAL_CANDIDATES')
    row['processing'] = {**_processing(row), 'phase': 'EDITORIAL_READY', 'retryable': False, 'error_code': None}
