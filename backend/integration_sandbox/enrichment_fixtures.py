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
    install_acceptance_projection()
    install_web_research(settings)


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


def synthetic_web_response(identity):
    """Native-shaped transport double, NOT a real web search or pilot approval."""
    import json
    from uuid import uuid4
    url = "https://manufacturer.example.org/products/synthetic-250g"
    fields = {"title": {"text": identity["product_name"] + " · 250 g", "citations": [url]},
              "description": {"text": "Semillas de ensayo para ensaladas y sopas. Presentación de 250 g.", "citations": [url]},
              "manufacturer": {"text": "Fabricante sintético de investigación", "citations": [url]},
              "seo_title": {"text": "Semillas de ensayo para ensaladas 250 g", "citations": [url]},
              "seo_keywords": {"text": "semillas de ensayo, ensaladas, 250 g", "citations": [url]},
              "ingredients": {"text": "Ingredientes sin documento: no aprobar", "citations": [url]}}
    text = json.dumps({"identity": {"name": identity["product_name"], "presentation": "250 g", "brand": None, "gtin": None}, "fields": fields, "contradictions": [], "missing": ["nutrición", "certificaciones"]}, ensure_ascii=False)
    annotations = []
    for key in fields:
        start = text.index('"' + key + '"', text.index('"fields"'))
        index = text.index(url, start)
        annotations.append({"type": "url_citation", "url": url, "title": "SYNTHETIC SOURCE NOT DOWNLOADED", "start_index": index, "end_index": index + len(url)})
    return {"id": "resp_SYNTHETIC_" + uuid4().hex, "status": "completed", "model": "gpt-4.1-mini", "usage": {"input_tokens": 2000, "output_tokens": 600, "total_tokens": 2600}, "output": [{"type": "web_search_call", "id": "ws_SYNTHETIC", "status": "completed", "action": {"type": "search", "sources": [{"type": "url", "url": url}]}}, {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text, "annotations": annotations}]}]}


def install_web_research(config):
    """Called exclusively inside guarded private fixture installation."""
    import app.services.commercial_flow as flow
    import app.api.routes.commercial_flow as routes
    from app.services.documental import openai_research_workflow as workflow
    from app.services.documental import openai_web_research as web
    guarded = config.model_copy(update={"kiki_openai_research_enabled": True})
    def offline(identity, settings):
        if settings.kiki_ai_api_key == "SYNTHETIC-NOT-A-CREDENTIAL" and identity.get("ecomm_id") in {"9204149"}:
            return diagnostic_response(identity)
        if settings.kiki_ai_api_key != "SYNTHETIC-NOT-A-CREDENTIAL" or identity.get("ecomm_id") not in {"9104007", "9104008", "9104009", "9104010"}:
            raise ValueError("Only two exact synthetic OpenAI variants are available offline")
        result = synthetic_web_response(identity)
        if identity["ecomm_id"] in {"9104009", "9104010"}:
            import json
            data = json.loads(result["output"][1]["content"][0]["text"])
            data["fields"]["description"]["text"] += " Ayuda a las articulaciones. Con 60% de almendras. Envase individual identificado en la referencia."
            data["fields"]["seo_keywords"]["text"] += ", sin gluten"
            data["missing"] = {"nutrition": "Documento específico pendiente", "certifications": "Sin evidencia vigente"}
            data["technical_candidates"] = {"allergens": {"text": "Puede contener trazas de maní.", "citations": data["fields"]["description"]["citations"]}, "dosage": {"text": "No aplica", "citations": data["fields"]["description"]["citations"]}}
            result["output"][1]["content"][0]["text"] = json.dumps(data, ensure_ascii=False)
            result["output"][0]["action"]["sources"].extend({"type": "url", "url": f"https://specialist.example.org/synthetic-source-{n}"} for n in range(1, 12))
            result["output"][1]["content"][0]["annotations"] = []
            text = result["output"][1]["content"][0]["text"]
            result["output"][1]["content"][0]["text"] = "```json\n" + text + "\n```"
            result["output"][0]["action"]["sources"][0]["url"] += "?utm_source=openai"
        return result
    offline.synthetic = True
    web.call = offline
    from app.services.documental import evidence_ai
    def offline_copy(facts, model, key, *, candidate_mode=False):
        if key != "SYNTHETIC-NOT-A-CREDENTIAL" or not candidate_mode:
            raise ValueError("Only synthetic unapproved candidate redaction is installed")
        descriptions = [f for f in facts if f["field"] == "product_description"]
        title = next(f for f in facts if f["field"] == "product_name")
        values = {
            "description": {"text": "\n\n".join(f["value"] for f in descriptions), "evidence_ids": [f["id"] for f in descriptions]},
            "short_description": {"text": descriptions[0]["value"], "evidence_ids": [descriptions[0]["id"]]},
            "seo_title": {"text": title["value"], "evidence_ids": [title["id"]]},
            "seo_keywords": {"text": "Semillas", "evidence_ids": [title["id"]]},
        }
        return evidence_ai.validate_candidates(values, facts), {"model": model, "prompt_tokens": 1100, "completion_tokens": 250, "synthetic": True}
    offline_copy.synthetic = True
    evidence_ai.call_openai = offline_copy
    workflow.get_settings = flow.get_settings = routes.get_settings = lambda: guarded


def acceptance_capture(base):
    from copy import deepcopy
    import json

    exported = json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "tests/fixtures/commercial_quality/turron-diagnostics-authentic-post261.json"
        ).read_text()
    )["items"][0]
    captured = deepcopy(base)
    for eid in [9204149]:
        captured[0]["items"].append(
            {
                "code": "DIAGNOSTIC_PROJECTION_NOT_REAL_ID_" + str(eid),
                "description": exported["identity"]["product_name"],
                "is_combo": False,
                "variants": [
                    {
                        "id": eid,
                        "sku": "SYNTHETIC-PROJECTION-" + str(eid),
                        "description": "150 g",
                        "is_combo": False,
                        "gtin": exported["identity"]["gtin"],
                        "total_stock": 0,
                        "warehouses": [],
                    }
                ],
            }
        )
    captured[0]["total"] = len(captured[0]["items"])
    return captured


def install_acceptance_projection():
    from copy import deepcopy
    from sqlalchemy import select
    from app.database.session import SessionLocal
    from app.database.models import CatalogSnapshot
    from .stage4_fixtures import _guard, capture

    with SessionLocal() as db:
        _guard(db)
        snapshot = db.scalar(
            select(CatalogSnapshot).where(
                CatalogSnapshot.source == "ECOMM_APP_API_STAGE"
            )
        )
        expected = acceptance_capture(capture())
        if snapshot.payload not in (expected, capture()):
            raise RuntimeError("Acceptance projection refuses an unexpected catalogue")
        snapshot.payload = deepcopy(expected)
        import json
        from datetime import datetime, timezone

        actual = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "tests/fixtures/commercial_quality/turron-diagnostics-authentic-post261.json"
            ).read_text()
        )["items"][0]
        options = db.scalar(
            select(CatalogSnapshot).where(
                CatalogSnapshot.source == "TN_PRODUCT_OPTIONS"
            )
        )
        body = {
            "store_id": "123",
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "categories": [
                {"id": 10, "name": "Dietética de prueba", "parent": None},
                {"id": 11, "name": "Semillas de prueba", "parent": 10},
                *[
                    {k: c[k] for k in ("id", "name", "parent")}
                    for c in actual["classification_candidates"]
                ],
            ],
            "locations": [{"id":"loc-a","name":"Depósito sintético A"},{"id":"loc-b","name":"Depósito sintético B"}],
            "locations_error": None,
            "synthetic": True,
            "provenance": "DIAGNOSTIC_TAXONOMY_COPY_NOT_LIVE_CAPTURE",
            "original_captured_at": actual["classification_candidates"][0][
                "captured_at"
            ],
        }
        if options:
            options.payload = [body]
        else:
            db.add(CatalogSnapshot(source="TN_PRODUCT_OPTIONS", payload=[body]))
        db.commit()


def diagnostic_response(identity):
    """RECONSTRUCTION FROM AUTHENTIC EXPORT, not an original Responses receipt.

    Registers ONLY the one known exact URL; never invent the eleven unlisted
    search URLs. No paid transport, original document, approval or real ID.
    """
    import json
    from uuid import uuid4

    original = json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "tests/fixtures/commercial_quality/turron-diagnostics-authentic-post261.json"
        ).read_text()
    )["items"][0]
    url = next(iter(original["field_references"].values()))["references"][0]["url"]
    fields = {
        k: {"text": v, "citations": [url]}
        for k, v in original["commercial_values"].items()
    }
    technical = {}
    for claim in original["held_claims"]:
        if claim["field"] in {
            "ingredients",
            "allergens",
            "nutrition",
            "health",
            "certifications",
        }:
            technical[claim["field"]] = {"text": claim["text"], "citations": [url]}
        else:
            previous = (fields.get(claim["field"]) or {}).get("text", "")
            fields[claim["field"]] = {
                "text": claim["text"] + " " + previous,
                "citations": [url],
            }
    body = {
        "identity": {
            "name": identity["product_name"],
            "brand": None,
            "gtin": identity["gtin"],
            "presentation": "150 g",
        },
        "fields": fields,
        "technical_candidates": technical,
        "contradictions": [],
        "missing": ["Marca acreditada", "Fabricante acreditado", "Permisos multimedia"],
    }
    return {
        "id": "resp_SYNTHETIC_DIAGNOSTIC_RECONSTRUCTION_" + uuid4().hex,
        "status": "completed",
        "model": "gpt-4.1-mini",
        "usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
        "output": [
            {
                "type": "web_search_call",
                "status": "completed",
                "action": {
                    "type": "search",
                    "sources": [{"url": url + "?utm_source=openai"}],
                },
            },
            {
                "type": "message",
                "role": "assistant",
                "content": [
                    {
                        "type": "output_text",
                        "text": "```json\n"
                        + json.dumps(body, ensure_ascii=False)
                        + "\n```",
                        "annotations": [],
                    }
                ],
            },
        ],
    }
