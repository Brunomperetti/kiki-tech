"""Universal extraction, access control and genuine original acceptance.

Network transports are fakes. The separately labelled Hileret test reads the
user-supplied original already in the repository; no download is claimed.
"""

import base64
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4
import pytest
from sqlalchemy.orm import Session
from document_reader.parser import parse
from document_reader.product_measures import relation, sale_quantity
from app.services.documental.source_access import decide, permit, effective_hosts
from app.services.documental.identity_candidate import candidate
from app.services.documental.source_fetch import fetch_public_document, target
from app.services.documental.contracts import Incorporate
from app.services.documental.local_documents import LocalDocuments
from app.services.commercial_flow import CommercialFlow
from app.services.commercial_cards import cards, approve
from app.services.documental.research import Research
from app.services.documental.proposals import Proposals
from app.services.ecomm_api_product_workspace_service import EcommApiProductWorkspace
from test_commercial_flow import engine as _engine, factory as _factory
from test_commercial_three_step import decision
from test_documental_complete_draft_flow import IDENT
from test_stage3_pipeline import USER
from test_documental_manufacturer_batch_intake import FIRST, HOST
from test_documental_source_fetch import FakeTransport, Resolver


@pytest.fixture
def engine(tmp_path, monkeypatch):
    yield from _engine.__wrapped__(tmp_path, monkeypatch)


@pytest.fixture
def factory(monkeypatch):
    return _factory.__wrapped__(monkeypatch)


def html(body):
    return "<html><body><main>" + body + "</main></body></html>"


def read_html(text):
    return parse(
        "pagina.html",
        "text/html",
        base64.b64encode(text.encode()).decode(),
        web_snapshot=True,
    )


def product_html():
    return html("""<h1>Mix Ensaladas y Sopas</h1><article itemscope itemtype="https://schema.org/Product">
 <span itemprop="name">Mix Ensaladas y Sopas</span><span itemprop="brand">Marca de ensayo</span>
 <span itemprop="size">250 g</span><p itemprop="description">Mezcla de semillas para acompañar ensaladas y sopas. Presentación de 250 g.</p>
 <img itemprop="image" src="https://recursos.example.org/mix.jpg"/>
 <dl><dt>Ingredientes</dt><dd>Semillas de ensayo</dd></dl></article>""")


def test_universal_microdata_and_product_tables_are_cited_without_approvals():
    doc = read_html(product_html())
    assert doc["identity"]["name"] == "Mix Ensaladas y Sopas"
    assert doc["identity"]["presentation"] == "250 g"
    values = {f["field"]: f for f in doc["claims"]}
    assert values["product_description"]["value"].startswith("Mezcla de semillas")
    assert values["ingredients"]["value"] == "Semillas de ensayo"
    assert all(c["quote"] in doc["sections"][c["location"]] for c in doc["claims"])
    assert not any("APPROVED" in str(c) for c in doc["claims"])


def test_opengraph_requires_product_scope_and_exact_title():
    meta = """<head><meta property="og:type" content="product"/><meta property="og:title" content="Aceite de oliva Laur 5 litros"/><meta property="product:brand" content="Laur"/><meta property="og:description" content="Aceite de oliva en envase Bag in Box. Presentación de 5 litros."/></head>"""
    doc = read_html(meta + html("<h1>Aceite de oliva Laur 5 litros</h1>"))
    assert doc["identity"]["brand"] == "Laur"
    assert doc["identity"]["presentation"] == "5 litros"
    assert any(f["field"] == "product_description" for f in doc["claims"])
    unrelated = read_html(meta + html("<h1>Otro producto de 500 g</h1>"))
    assert not any(f["field"] == "product_description" for f in unrelated["claims"])


def test_related_hidden_or_unsafe_descriptions_do_not_become_claims():
    text = product_html().replace(
        "Mezcla de semillas para acompañar ensaladas y sopas.",
        "Cura enfermedades. Mezcla de semillas para acompañar ensaladas y sopas.",
    )
    text = text.replace(
        "</main>",
        '<aside><div class="product-description">Datos de otro producto</div></aside></main>',
    )
    doc = read_html(text)
    descriptions = [
        f["value"] for f in doc["claims"] if f["field"] == "product_description"
    ]
    assert descriptions and all(
        "Cura" not in v and "otro producto" not in v for v in descriptions
    )


@pytest.mark.parametrize(
    "left,right,expected",
    [
        ("100 sobres", "80 g", "COMPLEMENTARY"),
        ("250 cc", "250 ml", "EQUIVALENT"),
        ("5 litros", "5000 ml", "EQUIVALENT"),
        ("100 sobres", "50 sobres", "CONFLICT"),
        ("250 g", "500 g", "CONFLICT"),
        ("pack x2 250 g", "250 g", "CONFLICT"),
        ("12 x 250 g", "250 g", "CONFLICT"),
        ("10 x 250 g", "250 g", "CONFLICT"),
        ("2 × 250 g", "250 g", "CONFLICT"),
        ("12 x 250 g", "12 × 250 g", "EQUIVALENT"),
        ("2 x 250 g / 12 x 250 g", "250 g", "CONFLICT"),
    ],
)
def test_literal_presentation_dimensions_are_not_blind_string_conflicts(
    left, right, expected
):
    assert relation(left, right) == expected
    assert sale_quantity("Aceite Laur Clásico Bag in Box 5 litros") is None


def test_approved_complementary_presentation_retains_both_citations():
    facts = [
        {"id": "a", "field": "presentation", "value": "100 sobres", "unit": None},
        {"id": "b", "field": "presentation", "value": "80 g", "unit": None},
    ]
    fields, _ = Proposals.generate_fields(facts)
    assert fields["presentation"]["value"] == "100 sobres · 80 g"
    assert fields["presentation"]["evidence_ids"] == ["a", "b"]
    with pytest.raises(ValueError, match="contradictorios"):
        Proposals.generate_fields([facts[0], {**facts[1], "value": "50 sobres"}])


def test_public_api_json_retains_its_paths_and_never_coerces_numeric_gtin():
    data = {
        "data": {
            "product": {
                "name": "Semillas ensayo",
                "brand": {"name": "Marca ensayo"},
                "size": "250 g",
                "gtin13": "0123456789012",
                "description": "Semillas para acompañar ensaladas. Presentación de 250 g.",
            }
        }
    }
    doc = parse(
        "producto.json",
        "application/json",
        base64.b64encode(json.dumps(data).encode()).decode(),
        product_selector={"name": "Semillas ensayo", "presentation": "250 g"},
    )
    assert doc["identity"]["ean"] == "0123456789012"
    assert any(k.startswith("json/data/product/") for k in doc["sections"])
    data["data"]["product"]["gtin13"] = 123456789012
    doc = parse(
        "producto.json",
        "application/json",
        base64.b64encode(json.dumps(data).encode()).decode(),
        product_selector={"name": "Semillas ensayo"},
    )
    assert doc["identity"]["ean"] is None


def test_dynamic_policy_never_implicitly_authorizes_unknown_domains_and_is_revocable(
    engine,
):
    with Session(engine) as db:
        url = "https://distribuidor.example.org/productos/mix/"
        with pytest.raises(ValueError):
            permit(db, url, HOST)
        p = decide(
            db,
            USER,
            host="distribuidor.example.org",
            expected_version=0,
            decision="APPROVED",
            terms_url="https://distribuidor.example.org/terminos/",
            reason="Revisión SINTÉTICA de condiciones de acceso público; no licencia multimedia.",
            path_prefixes=["/productos/"],
        )
        pin = permit(db, url, HOST)
        assert (
            pin["version"] == 1
            and not p["official_source_verified"]
            and not p["media_rights_granted"]
        )
        with pytest.raises(ValueError):
            permit(db, "https://distribuidor.example.org/cuenta/", HOST)
        with pytest.raises(ValueError, match="versión"):
            decide(
                db,
                USER,
                host=p["host"],
                expected_version=0,
                decision="REVOKED",
                terms_url=p["terms_url"],
                reason=p["reason"],
                path_prefixes=p["path_prefixes"],
            )
        decide(
            db,
            USER,
            host=p["host"],
            expected_version=1,
            decision="REVOKED",
            terms_url=p["terms_url"],
            reason=p["reason"],
            path_prefixes=p["path_prefixes"],
        )
        assert p["host"] not in effective_hosts(db, HOST)
        with pytest.raises(ValueError):
            permit(db, url, HOST)


def test_safe_encoded_catalogue_path_and_mime_detection_preserve_ssrf_controls():
    assert (
        target("https://" + HOST + "/Folleto%20Ventas.pdf", {HOST})[1]
        == "/Folleto%20Ventas.pdf"
    )
    for path in ["/x%2Fy", "/%2e%2e/private", "/%255cprivate", "/%00x"]:
        with pytest.raises(ValueError):
            target("https://" + HOST + path, {HOST})
    transport = FakeTransport(content=b"%PDF-1.7\nexample", mime="application/pdf")
    raw, trace = fetch_public_document(
        FIRST, HOST, resolver=Resolver(), transport=transport
    )
    assert raw.startswith(b"%PDF-") and trace["content_type"] == "application/pdf"
    with pytest.raises(ValueError, match="PDF auténtico"):
        fetch_public_document(
            FIRST,
            HOST,
            resolver=Resolver(),
            transport=FakeTransport(
                content=b"<html>not pdf</html>", mime="application/pdf"
            ),
        )


def test_single_card_uses_documented_description_and_media_candidates_without_a_licence(
    engine, factory
):
    from app.services.commercial_enrichment_operations import media_context

    with Session(engine) as db:
        parsed = read_html(product_html())
        request = Incorporate(
            kind="FILE",
            web_snapshot=True,
            expected_version=0,
            filename="fuente-sintetica.html",
            content_type="text/html",
            content_base64=base64.b64encode(product_html().encode()).decode(),
            reference_url=FIRST,
            provenance_note="HTML de prueba sintético, no documento auténtico del fabricante.",
            declared_consulted_at=datetime.now(timezone.utc),
            authorized_local_processing=True,
        )
        LocalDocuments(db, USER).incorporate(IDENT, request, parsed)
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        assert row["changes"]["description"]["value"].startswith("Mezcla de semillas")
        assert not row["approved"]
        resources = media_context(flow, job["id"], IDENT)
        assert any(c.get("document_id") for c in resources["candidates"])
        assert not resources["entries"]
        result = approve(flow, job["id"], [decision(row)])
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        assert not EcommApiProductWorkspace(db).get(IDENT)["fields"]["media"]
    assert not factory[0].calls and not factory[1].requests


def test_human_correspondence_never_treats_forte_and_clasico_as_aliases():
    ref = {
        "name": "Hileret Forte 100 sobres",
        "presentation": "100 sobres",
        "ean": "7790490998064",
        "brand": "Hileret",
        "is_combo": False,
    }
    body = {
        "identity": {
            "name": "Hileret Clásico",
            "presentation": "100 sobres",
            "ean": "7790490998064",
            "brand": "Hileret",
        }
    }
    assert candidate(ref, body) is None
    ref["name"] = "Hileret Clásico 100 sobres"
    assert candidate(ref, body) and not candidate(ref, body)["automatic_approval"]
    body["identity"]["presentation"] = "50 sobres"
    assert candidate(ref, body) is None


def test_genuine_hileret_original_selects_native_row_and_keeps_logistics_separate():
    original = Path("/pilot-inputs/hileret-original.pdf")
    if not original.is_file():
        original = (
            Path(__file__).resolve().parents[2]
            / "integration/fixtures/hileret-original.pdf"
        )
    raw = original.read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "bd99c29548cbf683e57b1fd6f2973f37ccef76477e2f6bc45379017a63599291"
    )
    doc = parse(
        "hileret.pdf",
        "application/pdf",
        base64.b64encode(raw).decode(),
        product_selector={
            "ean": "7790490998064",
            "name": "Hileret Forte 100 sobres",
            "brand": "Hileret",
            "presentation": "100 sobres",
        },
    )
    assert doc["identity"]["name"] == "Hileret Clásico"
    assert doc["identity"]["ean"] == "7790490998064"
    assert doc["identity"]["presentation"] == "100 sobres"
    values = {f["field"]: f["value"] for f in doc["claims"]}
    assert (
        values["logistic_units"] == "8" and values["logistic_dun"] == "17790490998061"
    )
    assert not {"ingredients", "nutrition.energy", "certification"} & values.keys()
    assert all(
        f["quote"] == doc["sections"][f["location"]]
        and f["location"].startswith("pagina/1/")
        for f in doc["claims"]
    )


def test_genuine_hileret_name_lookup_remains_a_document_candidate_not_a_catalogue_link():
    original = Path("/pilot-inputs/hileret-original.pdf")
    if not original.is_file():
        original = (
            Path(__file__).resolve().parents[2]
            / "integration/fixtures/hileret-original.pdf"
        )
    doc = parse(
        "hileret.pdf",
        "application/pdf",
        base64.b64encode(original.read_bytes()).decode(),
        product_selector={
            "name": "Hileret Clásico líquido 250 ml",
            "brand": "Hileret",
            "presentation": "250 ml",
        },
    )
    assert doc["identity"]["presentation"] == "250 ml"
    assert doc["identity"]["ean"] == "7790490998231"
    assert (
        next(f for f in doc["claims"] if f["field"] == "logistic_units")["value"] == "9"
    )
    assert "ecomm_id" not in doc["identity"]


def incorporate_html(db, text, url=FIRST):
    return LocalDocuments(db, USER).incorporate(
        IDENT,
        Incorporate(
            kind="FILE",
            web_snapshot=True,
            expected_version=Research(db, USER).dossier(IDENT).version,
            filename="fuente-sintetica.html",
            content_type="text/html",
            content_base64=base64.b64encode(text.encode()).decode(),
            reference_url=url,
            provenance_note="Documento SINTÉTICO de regresión, no fuente comercial auténtica.",
            declared_consulted_at=datetime.now(timezone.utc),
            authorized_local_processing=True,
        ),
        read_html(text),
    )


def test_human_can_resolve_document_conflict_atomically_without_losing_originals(
    engine, factory
):
    from app.services.documental.storage import Document, Dossier
    from sqlalchemy import select
    from test_documental_manufacturer_batch_intake import SECOND

    with Session(engine) as db:
        incorporate_html(db, product_html())
        incorporate_html(
            db,
            product_html().replace(
                "Mezcla de semillas para acompañar ensaladas y sopas.",
                "Mezcla de semillas presentada para cocinar y acompañar diferentes platos.",
            ),
            SECOND,
        )
        original_ids = set(db.scalars(select(Document.id)).all())
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        assert len(row["source_choices"]) == 2
        option = row["source_choices"][0]
        request = decision(
            row,
            preferred_source_id=option["document_id"],
            fields={k: v["value"] for k, v in option["changes"].items()},
        )
        # A failure after documentary decisions rolls back rejections and editor.
        failed = approve(flow, job["id"], [{**request, "category_ids": [999999]}])
        assert failed["items"][0]["state"] == "CONFLICT", failed
        assert all(f["state"] == "PENDING" for f in db.get(Dossier, IDENT).facts)
        result = approve(flow, job["id"], [request])
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        dossier = db.get(Dossier, IDENT)
        assert all(
            f["state"] == "REJECTED"
            for f in dossier.facts
            if f["id"] in option["rejected_fact_ids"]
        )
        assert original_ids <= set(db.scalars(select(Document.id)).all())
        assert (
            EcommApiProductWorkspace(db).get(IDENT)["fields"]["description"]
            == request["fields"]["description"]
        )
        assert approve(flow, job["id"], [request])["items"][0]["state"] == "CONFLICT"
    with Session(engine) as db:
        assert (
            EcommApiProductWorkspace(db).get(IDENT)["fields"]["description"]
            == request["fields"]["description"]
        )


def test_nominal_identity_requires_explicit_human_consent_and_keeps_decision(
    engine, factory
):
    from app.services.documental.storage import Document

    text = (
        product_html()
        .replace(
            "<h1>Mix Ensaladas y Sopas</h1>", "<h1>Mix Ensaladas y Sopas 250 g</h1>"
        )
        .replace(
            '<span itemprop="name">Mix Ensaladas y Sopas</span>',
            '<span itemprop="name">Mix Ensaladas y Sopas 250 g</span>',
        )
    )
    from app.database.models import CatalogSnapshot
    from sqlalchemy import select
    from copy import deepcopy

    with Session(engine) as db:
        snap = db.scalar(
            select(CatalogSnapshot).where(
                CatalogSnapshot.source == "ECOMM_APP_API_STAGE"
            )
        )
        body = deepcopy(snap.payload)
        body[0]["items"][0]["brand"] = "Marca de ensayo"
        snap.payload = body
        db.commit()
        incorporate_html(db, text)
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        done = flow.step(job["id"], job["revision"])
        row = cards(flow, job["id"])["items"][0]
        assert row["identity_candidates"], row
        assert (
            approve(flow, job["id"], [decision(row)])["items"][0]["state"] == "CONFLICT"
        )
        result = approve(
            flow, job["id"], [decision(row, accept_identity_candidates=True)]
        )
        assert result["items"][0]["state"] == "SAVED_DRAFT", result
        doc = db.get(Document, done["items"][0]["document_id"])
        from app.services.documental.research import Research

        research = Research(db, USER)
        record = research._equivalence_record(research.dossier(IDENT), doc)
        assert record["decision"] == "APPROVED" and str(USER.id) in record["reviewer"]


@pytest.mark.parametrize("failure", [None, 403, 503])
def test_deep_research_preserves_first_original_limits_and_restart(
    engine, factory, monkeypatch, failure
):
    from app.services.documental.source_fetch import Result
    from app.services.documental.storage import Document, Dossier
    from sqlalchemy import select
    SECOND = "https://" + HOST + "/producto/mix-ensaladas-y-sopas-ficha/"
    from test_documental_source_fetch import PUBLIC_IP

    search, http = factory
    search.results = [
        {
            "url": url,
            "title": "Mix Ensaladas y Sopas 250 g",
            "snippet": "Marca de ensayo Mix Ensaladas y Sopas presentación de 250 g "
            + ("0123456789012" if url == FIRST else ""),
            "source_kind": "OFFICIAL_CANDIDATE",
            "official_verified": False,
        }
        for url in [FIRST, SECOND]
    ]
    original = http.get

    def get(host, ip, path, limit):
        if path == SECOND.removeprefix("https://" + HOST):
            http.requests.append((host, ip, path, limit))
            return Result(
                failure or 200,
                "text/html",
                b"Unavailable" if failure else product_html().encode(),
                PUBLIC_IP,
            )
        return original(host, ip, path, limit)

    monkeypatch.setattr(http, "get", get)
    with Session(engine) as db:
        from app.database.models import CatalogSnapshot
        from copy import deepcopy

        initial_docs = len(db.scalars(select(Document)).all())
        snap = db.scalar(
            select(CatalogSnapshot).where(
                CatalogSnapshot.source == "ECOMM_APP_API_STAGE"
            )
        )
        payload = deepcopy(snap.payload)
        payload[0]["items"][0]["variants"][0]["gtin"] = "0123456789012"
        payload[0]["items"][0]["brand"] = "Marca de ensayo"
        snap.payload = payload
        db.commit()
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        first = flow.step(job["id"], job["revision"])
        assert first["items"][0]["state"] == "PENDING", repr(first["items"][0])
        assert first["items"][0]["attempts"] == 1
        assert len(db.scalars(select(Document)).all()) == initial_docs + 1
    # New process/session reuses the durable row, never repeats the first fetch.
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.detail(job["id"])
        done = flow.step(job["id"], job["revision"])
        row = done["items"][0]
        assert row["state"] == "IMPORTED", row
        assert row["attempts"] == 2 and row["processing"]["download_attempts"] == 2, row
        assert row["processing"]["http_requests_reported"] == 4, row
        assert len(db.scalars(select(Document)).all()) == initial_docs + (
            1 if failure else 2
        )
        assert all(f["state"] == "PENDING" for f in db.get(Dossier, IDENT).facts)
        assert not cards(flow, job["id"])["items"][0]["approved"]
        if failure:
            assert row["automation"]["additional_source_errors"]
    assert len(search.calls) == 1 and len(http.requests) == 4


def test_access_expiry_or_revocation_invalidates_acquisition_pin(engine):
    from copy import deepcopy
    from sqlalchemy import select
    from app.database.models import CatalogSnapshot
    from app.services.documental.source_access import recheck, KEY

    with Session(engine) as db:
        url = "https://distribuidor.example.org/productos/mix/"
        decide(
            db,
            USER,
            host="distribuidor.example.org",
            expected_version=0,
            decision="APPROVED",
            terms_url="https://distribuidor.example.org/terminos/",
            reason="Revisión sintética offline de condiciones de lectura pública.",
            path_prefixes=["/productos/"],
        )
        pin = permit(db, url, HOST)
        snap = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == KEY))
        policy = deepcopy(snap.payload)
        policy[0]["expires_at"] = "2000-01-01T00:00:00+00:00"
        snap.payload = policy
        db.commit()
        with pytest.raises(ValueError):
            recheck(db, url, HOST, pin)


def test_repeated_gtin_can_be_researched_but_cannot_be_approved_or_sent(
    engine, factory
):
    from copy import deepcopy
    from sqlalchemy import select
    from app.database.models import CatalogSnapshot
    from app.services.documental.storage import Dossier

    with Session(engine) as db:
        snap = db.scalar(
            select(CatalogSnapshot).where(
                CatalogSnapshot.source == "ECOMM_APP_API_STAGE"
            )
        )
        payload = deepcopy(snap.payload)
        payload[0]["items"][0]["variants"][0]["gtin"] = "0123456789012"
        second = deepcopy(payload[0]["items"][0])
        second["variants"][0].update(id=7518950, sku="SHARED-GTIN-SYNTHETIC-SECOND")
        payload[0]["items"].append(second)
        snap.payload = payload
        db.commit()
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        done = flow.step(job["id"], job["revision"])
        assert done["items"][0]["document_id"], done
        assert all(f["state"] == "PENDING" for f in db.get(Dossier, IDENT).facts)
        row = cards(flow, job["id"])["items"][0]
        assert row["blockers"]
        assert (
            approve(flow, job["id"], [decision(row)])["items"][0]["state"] == "CONFLICT"
        )
        assert EcommApiProductWorkspace(db).get(IDENT)["version"] == 0


def test_source_access_route_requires_csrf_and_rejects_stale_or_unrecorded_candidates(
    engine, factory
):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from app.api.routes.commercial_flow import router, require_operator
    from app.api.routes.commercial_exports import enabled
    from app.core.security import require_csrf
    from app.database.session import get_db
    from app.services.documental.source_access import registry

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[enabled] = lambda: None

    def database():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = database

    def denied():
        raise HTTPException(403, "Synthetic CSRF required")

    app.dependency_overrides[require_csrf] = denied
    with Session(engine) as db:
        job = CommercialFlow(db, USER).create(
            str(uuid4()), [IDENT], background=False, simple=True
        )
    request = {
        "ecomm_id": IDENT,
        "candidate_url": FIRST,
        "expected_job_revision": job["revision"] + 1,
        "expected_policy_version": 0,
        "terms_url": "https://" + HOST + "/terms/",
        "reason": "SYNTHETIC review of public access conditions; no real authorization.",
        "path_prefixes": ["/producto/"],
        "confirm": True,
    }
    with TestClient(app) as client:
        path = (
            "/api/ecomm-app/workspace/commercial-flow/" + job["id"] + "/source-access"
        )
        assert client.post(path, json=request).status_code == 403
        app.dependency_overrides[require_operator] = lambda: USER
        assert client.post(path, json=request).status_code == 409
        request["expected_job_revision"] = job["revision"]
        request["candidate_url"] = "https://unknown-synthetic.invalid/product/"
        assert client.post(path, json=request).status_code == 409
    with Session(engine) as db:
        assert not registry(db)[1]
    assert not factory[0].calls and not factory[1].requests


def test_explicit_api_brand_and_manufacturer_survive_capture_without_parent_gtin():
    from app.integrations.ecomm_app.catalog_stage import _source_page
    from app.integrations.ecomm_app.api_catalog_browser import api_variant_row
    from test_ecomm_app_catalog_stage import fake_page

    raw = fake_page(1, total=1)
    raw["items"][0].update(
        brand="Marca original API",
        manufacturer="Fabricante original API",
        gtin="0123456789012",
    )
    raw["items"][0]["variants"][0]["brand"] = "Marca específica de variante"
    page = _source_page(raw, 1, None)
    parent = page["items"][0]
    row = api_variant_row(parent, parent["variants"][0], "2026-11-30T12:00:00+00:00")
    assert row["brand"] == "Marca específica de variante"
    assert row["manufacturer"] == "Fabricante original API"
    assert not row.get("gtin") and not row.get("barcode")


def test_revoked_dynamic_policy_during_download_never_archives_the_response(engine):
    from sqlalchemy import select
    from app.services.documental.storage import Document
    from app.services.documental.explicit_url_intake import import_explicit_url
    from app.services.documental.research import Research
    from test_documental_manufacturer_batch_intake import fake_source, parse_source
    from app.services.documental.source_access import decide, permit

    args = dict(
        host=HOST,
        terms_url="https://" + HOST + "/terms/",
        reason="SYNTHETIC access review; no actual manufacturer requests or permissions.",
        path_prefixes=["/producto/"],
    )
    with Session(engine) as db:
        decide(db, USER, **args, expected_version=0, decision="APPROVED")
        pin = permit(db, FIRST, "")
        count = len(db.scalars(select(Document.id)).all())
        version = Research(db, USER).dossier(IDENT).version

        def download(url, hosts, **kwargs):
            with Session(engine) as other:
                decide(other, USER, **args, expected_version=1, decision="REVOKED")
            return fake_source(url, hosts, **kwargs)

        with pytest.raises(ValueError):
            import_explicit_url(
                db,
                USER,
                ecomm_id=IDENT,
                expected_version=version,
                reference_url=FIRST,
                provenance_note="Synthetic test source; no real acquisition or approval.",
                configured_hosts="",
                source_access_pin=pin,
                downloader=download,
                parser=parse_source,
            )
        db.rollback()
        assert len(db.scalars(select(Document.id)).all()) == count


def test_recorded_dynamic_source_can_be_authorized_and_revoked_without_fetch_or_approval(
    engine, factory
):
    from app.api.routes.commercial_flow import SourceAccess, source_access
    from app.services.documental.source_access import registry
    from app.services.documental.storage import Document
    from sqlalchemy import select
    from uuid import UUID

    search, http = factory
    url = "https://distribuidor.example.org/producto/mix-ensaladas-y-sopas/"
    search.results = [
        {
            "url": url,
            "title": "Mix Ensaladas y Sopas 250 g",
            "snippet": "Fuente SINTÉTICA candidata para revisar acceso",
            "source_kind": "SECONDARY",
            "official_verified": False,
        }
    ]
    with Session(engine) as db:
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        job = flow.step(job["id"], job["revision"])
        assert job["items"][0]["state"] == "BLOCKED"
        assert cards(flow, job["id"])["items"][0]["source_access_candidates"]
        request = SourceAccess(
            ecomm_id=IDENT,
            candidate_url=url,
            expected_job_revision=job["revision"],
            expected_policy_version=0,
            terms_url="https://distribuidor.example.org/terms/",
            reason="SYNTHETIC review of public access; not real official-source or multimedia approval.",
            path_prefixes=["/producto/"],
            confirm=True,
        )
        result = source_access(UUID(job["id"]), request, db=db, session=USER)
        assert (
            result["policy"]["state"] == "APPROVED"
            and not result["policy"]["media_rights_granted"]
        )
        assert result["job"]["items"][0]["state"] == "PENDING"
        documents = db.scalars(
            select(Document).where(
                Document.body["associated_ecomm_id"].as_string() == IDENT
            )
        ).all()
        assert any(
            d.body["parse_status"] == "REFERENCE_ONLY"
            and d.body["source"]["reference_url"] == url
            for d in documents
        )
        request = request.model_copy(
            update={
                "decision": "REVOKED",
                "expected_job_revision": result["job"]["revision"],
                "expected_policy_version": 1,
            }
        )
        revoked = source_access(UUID(job["id"]), request, db=db, session=USER)
        assert revoked["policy"]["state"] == "REVOKED" and len(registry(db)[1]) == 1
        assert revoked["facts_approved"] == 0
    assert not http.requests and len(search.calls) == 2


def test_dom_does_not_attach_neighbor_product_attributes_or_descriptions():
    from document_reader.product_dom import extract
    text = product_html().replace(
        "</main>",
        """<article itemscope itemtype="https://schema.org/Product">
        <span itemprop="name">Otro producto</span>
        <div class="product-description">Descripción de otro producto sin relación.</div>
        <table><tr><th>Alérgenos</th><td>Maní</td></tr></table>
        <dl><dt>Ingredientes</dt><dd>Ingredientes ajenos</dd></dl>
        </article></main>""",
    )
    result = extract(text)
    assert result["attributes"] == [("Ingredientes", "Semillas de ensayo")]
    assert not any("otro producto" in v for v in result["descriptions"])
    assert not any(f["field"] == "allergens" for f in read_html(text)["claims"])


def test_dom_ignores_other_product_scopes_inside_selected_root():
    from document_reader.product_dom import extract
    text = product_html().replace(
        "</article>",
        """<article itemscope itemtype="https://schema.org/Product">
        <span itemprop="name">Vecino</span>
        <table><tr><th>Ingredientes</th><td>Ajeno</td></tr></table>
        </article></article>""",
    )
    assert extract(text)["attributes"] == [("Ingredientes", "Semillas de ensayo")]


def test_saved_internal_references_reappear_without_paid_search_or_timestamp():
    from app.services.documental.commercial_secondary import search_references

    url = "https://dietetic.example.org/productos/chocolate"
    ref = {"url": url, "origin": "EDITOR_SOURCE", "title": "Referencia interna", "snippet": "", "domain_authorized": False}
    row = {"automation": {"internal_context": {"references": [{"url": url, "origin": "EDITOR_SOURCE"}]}, "search": {"provider": "INTERNAL_REFERENCES", "results": [ref, {**ref, "url": "https://other.example.org/product"}]}}}
    refs = search_references(row)
    assert len(refs) == 1
    assert refs[0]["url"] == url
    assert refs[0]["access_review_required"] is True
    assert "access_review_required" not in ref
    assert not search_references({"automation": {"search": {"provider": "TAVILY", "results": [ref]}}})


def test_removed_internal_reference_does_not_return_from_history():
    from datetime import datetime, timezone
    from app.services.documental.commercial_secondary import search_references

    kept = "https://dietetic.example.org/productos/chocolate"
    removed = "https://other.example.org/product"
    history = {
        "provider": "INTERNAL_REFERENCES",
        "queried_at": datetime.now(timezone.utc).isoformat(),
        "results": [
            {"url": url, "domain_authorized": False, "access_review_required": True}
            for url in (kept, removed)
        ],
    }
    row = {"automation": {
        "internal_context": {"references": [{"url": kept}]},
        "search": {"provider": "INTERNAL_REFERENCES", "results": []},
        "search_history": [history],
    }}
    assert [r["url"] for r in search_references(row)] == [kept]
    row["automation"]["internal_context"]["references"] = []
    assert search_references(row) == []
