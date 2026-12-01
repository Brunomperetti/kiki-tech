import base64
from pathlib import Path
import pytest
from document_reader.parser import parse

HTML = (
    Path(__file__)
    .with_name("fixtures")
    .joinpath("product-h5-synthetic.html")
    .read_text()
)


def read(html=HTML):
    return parse(
        "producto.html",
        "text/html",
        base64.b64encode(html.encode()).decode(),
        web_snapshot=True,
    )


def test_h5_brand_header_plain_div_gallery_labels_and_linked_modal():
    doc = read()
    assert doc["identity"]["name"] == "80% Puro Cacao Sin Azúcar Agregada (50g)"
    assert doc["identity"]["presentation"] == "50g"
    assert doc["identity"]["ean"] is None
    fields = {c["field"]: c for c in doc["claims"]}
    assert fields["ingredients"]["value"].startswith("Pasta de cacao")
    assert "Puede contener" in fields["allergens"]["value"]
    assert fields["product_description"]["value"].startswith("Chocolate de ensayo")
    assert (
        fields["nutrition.energy"]["value"] == "120"
        and fields["nutrition.energy"]["unit"] == "kcal"
        and fields["nutrition.energy"]["basis"] == "Porción: 25 g"
    )
    assert fields["nutrition.protein"]["unit"] == "g"
    assert len(doc["product_resources"]["image"]) == 4
    assert all(c["quote"] in doc["sections"][c["location"]] for c in doc["claims"])
    assert "NO COPIAR" not in repr(doc["claims"])
    assert not any("APPROVED" in repr(c) for c in doc["claims"])


@pytest.mark.parametrize(
    "change",
    [
        lambda h: h.replace("<h5>80%", "<h1>80%").replace("(50g)</h5>", "(50g)</h1>"),
        lambda h: h.replace("<h5>80%", "<h3>80%").replace("(50g)</h5>", "(50g)</h3>"),
        lambda h: h.replace('class="galeria"', 'class="product-photos"'),
    ],
)
def test_layout_does_not_depend_on_one_heading_or_commerce_class(change):
    doc = read(change(HTML))
    assert doc["identity"]["presentation"] == "50g"
    assert len(doc["product_resources"]["image"]) == 4


def test_ambiguous_products_do_not_select_a_page_heading_or_an_arbitrary_gallery():
    doc = read(HTML.replace('class="related-products"', 'class="second-product"'))
    assert doc["identity"]["name"] is None
    assert not doc["product_resources"]


def test_unlinked_or_unbased_nutrition_is_not_claimed():
    for html in [
        HTML.replace('data-bs-target="#nutrition-test"', 'data-bs-target="#missing"'),
        HTML.replace("Porción: 25 g", "Cantidades de referencia"),
    ]:
        doc = read(html)
        assert not any(c["field"].startswith("nutrition.") for c in doc["claims"])


def test_different_presentations_inside_product_still_block_approval():
    doc = read(
        HTML.replace("<p>Ingredientes:", "<p>Presentación: 100 g</p><p>Ingredientes:")
    )
    assert doc["identity"]["presentation"] is None
    assert doc["parser_blockers"]


def test_nutrition_basis_survives_proposal_and_cannot_be_omitted_by_ai():
    from app.services.documental.proposals import Proposals
    from app.services.documental.evidence_ai import validate
    from document_reader.product_measures import compatible

    facts = [
        {**c, "id": str(i), "state": "APPROVED", "verified": True}
        for i, c in enumerate(read()["claims"])
    ]
    fields, _ = Proposals.generate_fields(facts)
    assert "Porción: 25 g" in fields["details"]["value"]
    protein = next(c for c in facts if c["field"] == "nutrition.protein")
    assert not compatible(
        "nutrition.protein", protein, {**protein, "basis": "Porción: 50 g"}
    )
    with pytest.raises(ValueError, match="base"):
        validate({"details": {"text": "2 g", "evidence_ids": [protein["id"]]}}, facts)
    good = validate(
        {"details": {"text": "2 g · Porción: 25 g", "evidence_ids": [protein["id"]]}},
        facts,
    )
    assert good["details"]["value"].endswith("25 g")


def png():
    import zlib
    import struct

    def chunk(kind, raw):
        return (
            struct.pack("!I", len(raw))
            + kind
            + raw
            + struct.pack("!I", zlib.crc32(kind + raw) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack("!IIBBBBB", 320, 240, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress((b"\0" + b"\x40\x70\x50" * 320) * 240))
        + chunk(b"IEND", b"")
    )


def test_identification_preview_uses_https_dns_robots_and_raster_limits_only():
    from app.services.documental.source_fetch import fetch_preview_image
    from test_documental_source_fetch import FakeTransport, Resolver, URL, HOST

    raw, trace = fetch_preview_image(
        URL,
        HOST,
        resolver=Resolver(),
        transport=FakeTransport(content=png(), mime="image/png"),
    )
    assert (
        raw == png()
        and trace["width"] == 320
        and not trace["commercial_permission_granted"]
    )
    for content, mime in [
        (b'<svg onload="bad()"/>', "image/png"),
        (png(), "image/svg+xml"),
    ]:
        with pytest.raises(ValueError):
            fetch_preview_image(
                URL,
                HOST,
                resolver=Resolver(),
                transport=FakeTransport(content=content, mime=mime),
            )
    with pytest.raises(ValueError):
        fetch_preview_image(
            URL,
            HOST,
            resolver=Resolver(["127.0.0.1"]),
            transport=FakeTransport(content=png(), mime="image/png"),
        )


@pytest.fixture
def engine(tmp_path, monkeypatch):
    from test_commercial_flow import engine as existing

    yield from existing.__wrapped__(tmp_path, monkeypatch)


@pytest.fixture
def factory(monkeypatch):
    from test_commercial_flow import factory as existing

    return existing.__wrapped__(monkeypatch)


def archived_case(db, monkeypatch):
    from copy import deepcopy
    from datetime import datetime, timezone
    from sqlalchemy import select
    from app.database.models import CatalogSnapshot
    from app.services.documental import local_documents
    from app.services.documental.contracts import Incorporate
    from app.services.documental.local_documents import LocalDocuments
    from app.services.documental.research import Research
    from test_documental_complete_draft_flow import IDENT
    from test_documental_manufacturer_batch_intake import FIRST
    from test_stage3_pipeline import USER

    snapshot = db.scalar(
        select(CatalogSnapshot).where(CatalogSnapshot.source == "ECOMM_APP_API_STAGE")
    )
    capture = deepcopy(snapshot.payload)
    capture[0]["items"][0].update(description="Chocolate de ensayo 80 %")
    capture[0]["items"][0]["variants"][0].update(
        description="50g", variant_description="50g"
    )
    snapshot.payload = capture
    db.commit()
    payload = Incorporate(
        kind="FILE",
        web_snapshot=True,
        expected_version=0,
        filename="estructura-sintetica.html",
        content_type="text/html",
        content_base64=base64.b64encode(HTML.encode()).decode(),
        reference_url=FIRST,
        provenance_note="Reproducción SINTÉTICA para prueba; no es el original de Dr Cacao ni información productiva.",
        declared_consulted_at=datetime.now(timezone.utc),
        authorized_local_processing=True,
    )
    legacy = {
        "sections": {"web/text/1": "Marca de ensayo"},
        "identity": {},
        "claims": [],
        "parser_warnings": [],
        "parser_blockers": [],
        "parse_status": "INSUFFICIENT_DATA",
    }
    result = LocalDocuments(db, USER).incorporate(IDENT, payload, legacy)
    monkeypatch.setattr(
        local_documents,
        "parse_local",
        lambda b: parse(
            b.filename, b.content_type, b.content_base64, web_snapshot=b.web_snapshot
        ),
    )
    return result["incorporated_document_id"], Research(db, USER).dossier(IDENT).version


def action(flow, job, doc_id, kind, version=1, **extra):
    from app.api.routes.commercial_flow import CommercialDocumentAction
    from app.services.documental.research import Research
    from app.services.commercial_document_operations import operate
    from test_documental_complete_draft_flow import IDENT

    current = flow.detail(job["id"])
    request = CommercialDocumentAction(
        action=kind,
        expected_job_revision=current["revision"],
        expected_dossier_version=Research(flow.db, flow.session).dossier(IDENT).version,
        document_id=doc_id,
        document_version=version,
        reason="Revisión SINTÉTICA explícita de nombre, presentación y fuente; no aceptación comercial auténtica.",
        confirm=True,
        **extra,
    )
    return operate(flow, job["id"], IDENT, request)


@pytest.mark.parametrize("compact", [False, True])
def test_reparse_original_identity_review_pending_facts_preview_and_same_editor(
    engine, factory, monkeypatch, compact
):
    if compact:
        import sys

        monkeypatch.setattr(
            sys.modules[__name__],
            "HTML",
            HTML.replace("<p>Ingredientes:", "<p>Alto: 20cm</p><p>Ingredientes:"),
        )
    from sqlalchemy.orm import Session
    from uuid import uuid4
    from types import SimpleNamespace
    from hashlib import sha256
    from app.services.commercial_flow import CommercialFlow
    from app.services.commercial_document_operations import context
    from app.services.commercial_enrichment_operations import (
        preview_resource,
        media_context,
    )
    from app.services.documental.storage import Document, Dossier
    from app.services.documental import source_fetch
    from app.services.ecomm_api_product_workspace_service import (
        EcommApiProductWorkspace,
    )
    from app.services.commercial_cards import cards, approve
    from test_commercial_three_step import decision
    from test_documental_complete_draft_flow import IDENT
    from test_stage3_pipeline import USER

    with Session(engine) as db:
        doc_id, _ = archived_case(db, monkeypatch)
        original = db.get(Document, doc_id).body["original"].copy()
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        recovered = action(flow, job, doc_id, "REPARSE")
        doc = db.get(Document, doc_id)
        assert doc.version == 2 and doc.body["original"] == original
        assert recovered["documents"][0]["claims"] or any(
            d["id"] == doc_id and d["claims"] for d in recovered["documents"]
        )
        assert all(f["state"] == "PENDING" for f in db.get(Dossier, IDENT).facts)
        assert context(flow, job["id"], IDENT)["documents"]
        reviewed = action(flow, job, doc_id, "REVIEW_IDENTITY", version=2)
        assert reviewed["identity"]["ean"] is None
        assert all(f["state"] == "PENDING" for f in db.get(Dossier, IDENT).facts)
        resources = media_context(flow, job["id"], IDENT)
        assert len(resources["candidates"]) == 4, resources
        assert not resources["entries"]
        raw = png()
        monkeypatch.setattr(
            source_fetch,
            "fetch_preview_image",
            lambda *args, **kwargs: (
                raw,
                {
                    "content_type": "image/png",
                    "sha256": sha256(raw).hexdigest(),
                    "width": 320,
                    "height": 240,
                },
            ),
        )
        media = resources["candidates"][0]
        preview = preview_resource(
            flow,
            job["id"],
            IDENT,
            SimpleNamespace(
                url=media["url"],
                document_id=media["document_id"],
                document_version=media["document_version"],
            ),
        )
        assert (
            preview["data_url"].startswith("data:image/png;base64,")
            and not preview["stored"]
        )
        assert not EcommApiProductWorkspace(db).get(IDENT)["fields"]["media"]
        row = cards(flow, job["id"])["items"][0]
        saved = approve(flow, job["id"], [decision(row)])
        assert saved["items"][0]["state"] == "SAVED_DRAFT", saved
        assert (
            "Chocolate de ensayo"
            in EcommApiProductWorkspace(db).get(IDENT)["fields"]["description"]
        )
        if compact:
            attributes = EcommApiProductWorkspace(db).get(IDENT)["fields"]["attributes"]
            assert any(
                a["name"] == "Alto documentado" and a["value"] == "20 cm"
                for a in attributes
            )
        assert not factory[0].calls and not factory[1].requests
    with Session(engine) as db:
        assert EcommApiProductWorkspace(db).get(IDENT)["fields"]["description"]
        assert db.get(Document, doc_id).body["original"] == original


def test_reparse_old_version_or_forged_original_never_overwrites(
    engine, factory, monkeypatch
):
    from sqlalchemy.orm import Session
    from uuid import uuid4
    from copy import deepcopy
    from app.services.commercial_flow import CommercialFlow
    from app.services.documental.storage import Document
    from test_documental_complete_draft_flow import IDENT
    from test_stage3_pipeline import USER

    with Session(engine) as db:
        doc_id, _ = archived_case(db, monkeypatch)
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        with pytest.raises(ValueError, match="original cambió"):
            action(flow, job, doc_id, "REPARSE", version=2)
        db.rollback()
        doc = db.get(Document, doc_id)
        body = deepcopy(doc.body)
        body["original_base64"] = base64.b64encode(b"fake").decode()
        doc.body = body
        db.commit()
        with pytest.raises(ValueError, match="SHA-256"):
            action(flow, job, doc_id, "REPARSE")
        db.rollback()
        assert db.get(Document, doc_id).version == 1


def test_registered_new_reference_is_visible_without_network_and_ready_for_access_review(
    engine, factory, monkeypatch
):
    from sqlalchemy.orm import Session
    from uuid import uuid4
    from app.services.commercial_flow import CommercialFlow
    from app.services.commercial_cards import cards
    from test_documental_complete_draft_flow import IDENT
    from test_stage3_pipeline import USER

    with Session(engine) as db:
        doc, _ = archived_case(db, monkeypatch)
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        action(
            flow,
            job,
            doc,
            "REGISTER_URL",
            url="https://new-manufacturer.invalid/product/",
        )
        row = cards(flow, job["id"])["items"][0]
        assert any(
            c["url"] == "https://new-manufacturer.invalid/product/"
            for c in row["source_access_candidates"]
        )
        assert not factory[0].calls and not factory[1].requests


def test_refresh_saved_original_reuses_queue_receipt_and_does_not_reset_limits(
    engine, factory, monkeypatch
):
    from sqlalchemy.orm import Session
    from uuid import uuid4
    from app.services.commercial_flow import CommercialFlow
    from app.services.documental.storage import Document
    from test_documental_complete_draft_flow import IDENT
    from test_documental_manufacturer_batch_intake import FIRST
    from test_stage3_pipeline import USER

    with Session(engine) as db:
        doc, _ = archived_case(db, monkeypatch)
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        action(flow, job, doc, "REPARSE")
        before = flow.detail(job["id"])["items"][0]
        action(flow, job, doc, "CONTINUE", url=FIRST)
        row = flow.detail(job["id"])["items"][0]
        assert row["state"] == "PENDING" and row["attempts"] == before["attempts"]
        assert row["automation"]["refresh_receipt"]["document_id"] == doc
        assert (
            db.get(Document, doc).body["original_base64"]
            == base64.b64encode(HTML.encode()).decode()
        )
        assert not factory[1].requests and not factory[0].calls


@pytest.mark.parametrize("tag", ["h2", "h4", "h6"])
def test_all_remaining_heading_levels_are_product_scoped(tag):
    doc = read(
        HTML.replace("<h5>80%", f"<{tag}>80%").replace("(50g)</h5>", f"(50g)</{tag}>")
    )
    assert doc["identity"]["presentation"] == "50g"
    assert len(doc["product_resources"]["image"]) == 4


def test_title_context_and_physical_identity_conflicts_are_not_waived():
    doc = read(HTML.replace("Chocolate 80% · Marca de ensayo", "Chocolate 80% · 100 g"))
    assert doc["identity"]["presentation"] is None and doc["parser_blockers"]
    from test_documental_identity_reconciliation import setup_case, approve

    service, case, document = setup_case()
    case.identity["presentation"] = "500 g"
    with pytest.raises(ValueError, match="física incompatible"):
        approve(service, case, document)


def test_embedded_video_is_only_a_passive_url_candidate():
    doc = read(
        HTML.replace(
            "<button data-bs-target=",
            '<iframe title="Video del producto" src="https://videos.example.org/producto.mp4"></iframe><button data-bs-target=',
        )
    )
    assert doc["product_resources"]["video"] == [
        "https://videos.example.org/producto.mp4"
    ]
    assert not any(c["field"] == "video" for c in doc["claims"])


def test_multiple_nutritional_tables_in_shared_modal_require_review():
    doc = read(
        HTML.replace(
            "</table></div>",
            "</table><table><tr><td>Proteínas</td><td>8 g</td></tr></table></div>",
        )
    )
    assert not any(c["field"].startswith("nutrition.") for c in doc["claims"])


def test_compact_units_are_cited_without_confusing_other_numbers():
    doc = read(HTML.replace("<p>Ingredientes:", "<p>Alto: 20cm</p><p>Ingredientes:"))
    assert next(c for c in doc["claims"] if c["field"] == "height")["unit"] == "cm"
    # Literal validation is tested through the actual document/fact pipeline below;
    # no fabricated value or stripped unit becomes an approved measurement.
    assert all(c["quote"] in doc["sections"][c["location"]] for c in doc["claims"])


def test_failed_identity_review_rolls_back_provenance_and_decisions(
    engine, factory, monkeypatch
):
    import sys
    from sqlalchemy.orm import Session
    from uuid import uuid4
    from app.services.commercial_flow import CommercialFlow
    from app.services.documental.storage import Document, Dossier
    from test_documental_complete_draft_flow import IDENT
    from test_stage3_pipeline import USER

    monkeypatch.setattr(sys.modules[__name__], "HTML", HTML.replace("(50g)", "(500g)"))
    with Session(engine) as db:
        doc, _ = archived_case(db, monkeypatch)
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        action(flow, job, doc, "REPARSE")
        with pytest.raises(ValueError, match="física incompatible"):
            action(flow, job, doc, "REVIEW_IDENTITY", version=2)
        assert db.get(Document, doc).version == 2
        assert db.get(Document, doc).body["source"]["review_state"] == "PENDING"
        assert all(f["state"] == "PENDING" for f in db.get(Dossier, IDENT).facts)


def test_preview_transport_negotiates_raster_types_without_authorization_headers(monkeypatch):
    from app.services.documental.source_fetch import fetch_preview_image,HTTPSFetcher
    from test_documental_source_fetch import FakeTransport,Resolver,URL,HOST
    transport=FakeTransport(content=png(),mime='image/png');accepts=[]
    def get(client,*args):
        accepts.append(client.accept)
        return transport.get(*args)
    monkeypatch.setattr(HTTPSFetcher,'get',get)
    _,trace=fetch_preview_image(URL,HOST,resolver=Resolver())
    assert trace['width']==320 and len(accepts)==2
    assert 'image/png' in accepts[1] and 'image/jpeg' in accepts[1]


def test_multibasis_nutrition_is_not_attached_to_the_wrong_column():
    html = HTML.replace(
        "<th>Cantidad</th><th>%VD</th>",
        "<th>Por 100 g</th><th>Por porción</th>",
    ).replace("<td>2 g</td><td>3%</td>", "<td>8 g</td><td>2 g</td>")
    assert not any(c["field"].startswith("nutrition.") for c in read(html)["claims"])


def test_unlabelled_extra_nutrition_value_column_is_not_assumed_to_be_daily_value():
    html = HTML.replace("<th>%VD</th>", "<th>Otra cantidad</th>")
    assert not any(c["field"].startswith("nutrition.") for c in read(html)["claims"])


def test_navigation_before_and_after_heading_never_becomes_description():
    html = HTML.replace(
        '<section class="detalle">',
        '<div><a href="/catalogo">Volver al listado de productos</a></div>'
        '<div>Texto introductorio general de la tienda que no describe el producto.</div>'
        '<section class="detalle">',
    ).replace(
        "(50g)</h5>",
        '(50g)</h5><div><a href="/all">Browse all our products</a></div>'
        '<p>Volver al listado de productos</p>',
    )
    claims = read(html)["claims"]
    descriptions = [c for c in claims if c["field"] == "product_description"]
    assert descriptions and descriptions[0]["value"].startswith("Chocolate de ensayo")
    assert "Volver al listado" not in repr(descriptions)
    assert "Browse all" not in repr(descriptions)
