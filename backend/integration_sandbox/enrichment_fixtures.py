"""Explicit offline AI dependency for disposable PostgreSQL/browser tests only."""

from pathlib import Path
import os


def install():
    from .policy import DATABASE_URL

    if (
        os.environ.get("KIKI_INTEGRATION_MODE") != "local-synthetic"
        or os.environ.get("DATABASE_URL") != DATABASE_URL
    ):
        raise RuntimeError("Enrichment fixtures require the disposable local database")
    if Path("/runtime/enrichment-mode").read_text().strip() != "offline-evidence-ai":
        raise RuntimeError("Unknown offline enrichment scenario")
    from app.database.session import SessionLocal
    from .stage4_fixtures import _guard

    with SessionLocal() as db:
        _guard(db)
    from app.services.documental import proposals
    from app.services import commercial_cards
    from app.services.documental.evidence_ai import validate

    settings = commercial_cards.get_settings().model_copy(
        update={
            "kiki_v2_ai_generation_enabled": True,
            "kiki_ai_enabled": True,
            "kiki_ai_api_key": "SYNTHETIC-NOT-A-CREDENTIAL",
        }
    )

    def offline(facts, model, key):
        if key != "SYNTHETIC-NOT-A-CREDENTIAL":
            raise RuntimeError("Offline enrichment rejects actual credentials")
        fact = next(f for f in facts if f["field"] == "product_name")
        fields = validate(
            {"short_title": {"text": fact["value"], "evidence_ids": [fact["id"]]}},
            facts,
        )
        return fields, {"synthetic": True, "total_tokens": 0, "external_calls": 0}

    proposals.get_settings = commercial_cards.get_settings = lambda: settings
    proposals.call_openai = offline
    install_semantic_originals()


def install_semantic_originals():
    """Private PG18 fixtures, clearly synthetic; preserve them across restart."""
    from .policy import DATABASE_URL
    if os.environ.get("KIKI_INTEGRATION_MODE")!="local-synthetic" or os.environ.get("DATABASE_URL")!=DATABASE_URL:
        raise RuntimeError("Semantic originals require the exact disposable environment before importing the engine")
    import base64
    from datetime import datetime, timezone
    import struct
    import zlib
    from hashlib import sha256
    from types import SimpleNamespace
    from sqlalchemy import select
    from app.database.session import SessionLocal
    from app.services.documental.storage import Document
    from app.services.documental.contracts import Incorporate
    from app.services.documental.local_documents import LocalDocuments
    from app.services.documental.research import Research
    from app.services.documental import source_fetch
    from .stage4_fixtures import _guard,_name,HOST
    template=(Path(__file__).resolve().parents[1]/'tests/fixtures/product-h5-synthetic.html').read_text()
    actor=SimpleNamespace(id='SYNTHETIC_FIXTURE_SEED_NOT_HUMAN')
    with SessionLocal() as db:
        _guard(db)
        for eid in ['9104015','9104016','9104017','9104018']:
            title='legacy-h5-synthetic-'+eid+'.html'
            if db.scalar(select(Document.id).where(Document.body['title'].as_string()==title)):continue
            html=template.replace('80% Puro Cacao Sin Azúcar Agregada (50g)',_name(eid)+' (250 g)').replace('Chocolate 80% · Marca de ensayo',_name(eid)).replace('Barra de 50 g','Barra de 250 g').replace('Chocolate de ensayo elaborado con cacao. Barra de 250 g para disfrutar en pequeñas porciones.','Semillas de ensayo para acompañar ensaladas y preparaciones. Presentación de 250 g.').replace('Pasta de cacao, manteca de cacao, edulcorante de ensayo.','Semillas de ensayo.').replace('Barra de chocolate presentada en envoltorio individual.','Semillas de ensayo en envase individual.').replace('Chocolate frente','Semillas frente').replace('Chocolate dorso','Semillas dorso').replace('/fotos/',f'/fotos/{eid}/')
            case=Research(db,actor).dossier(eid)
            request=Incorporate(kind='FILE',web_snapshot=True,expected_version=case.version,filename=title,content_type='text/html',content_base64=base64.b64encode(html.encode()).decode(),reference_url=f'https://{HOST}/legacy-product/{eid}/',provenance_note='Original SINTÉTICO de regresión, representa un lector anterior insuficiente; no es un documento auténtico de Dr Cacao.',declared_consulted_at=datetime.now(timezone.utc),authorized_local_processing=True)
            LocalDocuments(db,actor).incorporate(eid,request,{'identity':{},'sections':{},'claims':[],'parse_status':'INSUFFICIENT_DATA','parser_warnings':[],'parser_blockers':[]})
    def chunk(kind,raw):return struct.pack('!I',len(raw))+kind+raw+struct.pack('!I',zlib.crc32(kind+raw)&0xffffffff)
    raster=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!IIBBBBB',320,240,8,2,0,0,0))+chunk(b'IDAT',zlib.compress((b'\0'+b'\x40\x70\x50'*320)*240))+chunk(b'IEND',b'')
    def preview(url,hosts,**_kwargs):
        if HOST not in source_fetch.allowed_hosts(hosts) or not any(url.startswith(f'https://{HOST}/fotos/{eid}/') for eid in ['9104015','9104016','9104017','9104018']):raise ValueError('Only exact synthetic image candidates are available offline')
        return raster,{'content_type':'image/png','sha256':sha256(raster).hexdigest(),'width':320,'height':240,'synthetic':True}
    source_fetch.fetch_preview_image=preview
