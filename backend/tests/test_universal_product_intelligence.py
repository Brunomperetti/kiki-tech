"""Real identities supplied by the client; ALL provider responses are synthetic.

These regressions demonstrate code behavior, not live recovery or correctness
of manufacturer facts. They must never seed the production catalogue.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database.models import CatalogSnapshot
from app.services.documental.catalog_automation import CatalogAutomation
from app.services.documental.source_access import decide, decide_many, permit, recheck, reserve, note_result, registry
from app.services.documental.source_intake_pipeline import check_identity, check_research_identity, identity_pin, PipelineError
from app.services.documental.storage import digest, Document, Dossier
from document_reader.product_measures import relation, sale_quantity
from document_reader.product_identity import compare
from document_reader.product_adapters import adapt
from app.services.commercial_cards import card_proposals
from test_catalog_automation import engine as _engine, Search
from test_stage3_pipeline import USER, importer
from test_documental_complete_draft_flow import IDENT
from test_documental_manufacturer_batch_intake import HOST, FIRST

CASES = json.loads((Path(__file__).parent / "fixtures/universal-product-identities.json").read_text())["cases"]


@pytest.fixture
def engine(tmp_path, monkeypatch):
    yield from _engine.__wrapped__(tmp_path, monkeypatch)


@pytest.mark.parametrize("a,b", [("300 GRS", "300g"), ("200 gramos", "200 g"), ("1 litro", "1000 ml"), ("60 cápsulas", "60 caps"), ("1 L", "1000ml")])
def test_canonical_retail_units(a, b):
    assert relation(a, b) == "EQUIVALENT"


@pytest.mark.parametrize("a,b", [("300g", "30 g"), ("200 g", "17 × 200 g"), ("2 x 200 g", "200 g"), ("60 caps", "30 cápsulas")])
def test_real_quantity_contradictions(a, b):
    assert relation(a, b) == "CONFLICT"


def test_seven_client_cases_without_manufacturer_requests():
    a, b, c, d, e, f, g = CASES
    ultra = compare(d, {"title": "Ultraflex colágeno 300g", "url": d["references"][0]})
    assert not ultra["identity_blockers"] and ultra["score"] >= 60
    assert not ultra["automatic_identity_assignment"]
    wrong = compare(e, {"title": "Tratenfu vainilla 1000 ml", "url": "https://world.openfoodfacts.org/product/7798290580557/otro"})
    assert wrong["identity_state"] == "CONTRADICTION"
    box = compare(g, {"title": "Castillo de Jijona caja 17 × 200g", "url": g["references"][2]})
    assert box["identity_blockers"] and sale_quantity("17 x 200 g") == 17
    combo = compare(f, {"title": "Omega 3 Natufarma 1000 Mg 60 caps", "url": "https://example.org/product/7795379100965"})
    assert combo["identity_warnings"] and not combo["automatic_identity_assignment"]
    for herb in (b, c):
        fields, _ = card_proposals([{"id": "api:" + herb["ecomm_id"], "field": "product_name", "value": herb["product_name"]}], enhanced=True)
        assert fields["title"] and "manufacturer" not in fields
        assert not any("medicinal" in str(v).lower() for v in fields.values())
    fields, _ = card_proposals([{"id": "api:a", "field": "product_name", "value": a["product_name"]}], enhanced=True)
    assert "sin gluten" not in fields["title"]["value"].lower()


def test_codes_in_related_context_and_ambiguous_snippet():
    case = CASES[6]
    base = {"title": "Turron Castillo de Jijona 200g", "url": case["references"][1]}
    related = compare(case, {**base, "snippet": "Producto. Productos relacionados: 7798290580557"})
    assert not related["identity_blockers"] and not related["identity_warnings"]
    unknown = compare(case, {**base, "snippet": "8411994015284 y 7798290580557"})
    assert unknown["identity_state"] == "INCOMPLETE" and unknown["identity_warnings"]
    wrong = compare(case, {"title": "Turron 200g", "url": "https://example.org/7798290580557", "snippet": "Productos relacionados: 8411994015284"})
    assert wrong["identity_state"] == "CONTRADICTION"


def test_opposite_formulations_are_not_name_similarity():
    row = {**CASES[4], "product_name": "Bebida Tratenfu vainilla sin azúcar 1 litro"}
    result = compare(row, {"title": "Bebida Tratenfu vainilla con azúcar 1000 ml"})
    assert result["identity_blockers"]


def test_empty_exact_query_falls_back_to_nominal_and_archives(engine):
    class Escalated(Search):
        def search(self, identity):
            result = super().search(identity)
            if identity["search_stage"] == "EAN_EXACT":
                result["results"] = []
            return result
    search = Escalated()
    run, http = importer()
    with Session(engine) as db:
        service = CatalogAutomation(db, USER, search, HOST, network_enabled=True)
        job = service.create(str(uuid4()), [IDENT])
        done = service.step(job["id"], job["revision"], explicit_importer=run)
        assert [r["search_stage"] for r in search.calls] == ["EAN_EXACT", "NOMINAL_PRODUCT"]
        assert done["items"][0]["document_id"] and len(http.requests) == 2
        assert done["research_diagnostics"]["totals"]["documents_recovered"] == 1
        assert done["automatic_fact_approvals"] == 0


def policy(host="sources.example.org", **kw):
    return {"host": host, "expected_version": 0, "decision": "APPROVED", "terms_url": "https://" + host + "/terms/", "reason": "SYNTHETIC administrative review of public access conditions only.", "path_prefixes": ["/products/"], **kw}


def test_policy_scope_durable_quota_cooldown_and_revocation(engine):
    with Session(engine) as db:
        decide(db, USER, **policy(days=180, request_limit=1))
        url = "https://sources.example.org/products/one"
        pin = permit(db, url, "")
        reserve(db, url, "", USER.id)
        recheck(db, url, "", pin)
        with pytest.raises(PipelineError, match="diario"):
            reserve(db, url, "", USER.id)
        with pytest.raises(ValueError, match="ruta"):
            permit(db, "https://sources.example.org/private/one", "")
        note_result(db, url, "SOURCE_HTTP_429")
        with pytest.raises(ValueError, match="esperar"):
            permit(db, url, "")
        decide(db, USER, **policy(expected_version=1, decision="REVOKED"))
        with pytest.raises(ValueError): recheck(db, url, "", pin)


def test_batch_policy_cas_is_atomic_and_auditable(engine):
    with Session(engine) as db:
        with pytest.raises(ValueError, match="versión"):
            decide_many(db, USER, [policy(), policy("other.example.org", expected_version=1)])
        assert registry(db)[1] == []
        results = decide_many(db, USER, [policy(days=365), policy("other.example.org")])
        assert len(results) == 2 and not any(p["media_rights_granted"] for p in results)
        assert db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source.startswith("DSAH:")))
        for version in range(1, 35): decide(db, USER, **policy(expected_version=version))
        current = next(p for p in registry(db)[1] if p["host"] == "sources.example.org")
        assert current["version"] == 35 and len(current["history"]) == 4


def test_expired_policy_and_legacy_hundred_cap(engine):
    with Session(engine) as db:
        for i in range(101):
            decide(db, USER, **policy(f"source-{i}.example.org"))
        record, policies = registry(db)
        assert len(policies) == 101
        policies[0]["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        record.payload = policies; db.commit()
        with pytest.raises(ValueError): permit(db, "https://source-0.example.org/products/one", "")


def test_combo_is_discoverable_but_association_guard_unchanged(engine):
    row = {**CASES[5], "identity_blockers": []}
    item = {"ecomm_id": row["ecomm_id"], "source_mode": "AUTOMATED_SEARCH", "identity_schema": 2, "expected_identity_v2": identity_pin(row), "identity_digest": digest(identity_pin(row))}
    assert check_research_identity(item, {row["ecomm_id"]: row}) == row
    with pytest.raises(PipelineError, match="Pack"):
        check_identity(item, {row["ecomm_id"]: row})


@pytest.mark.parametrize("platform,payload", [
    ("SHOPIFY", {"product": {"title": "Almendras ensayo 300g", "vendor": "Marca ensayo", "body_html": "Almendras de prueba para ensalada, presentación de 300 g.", "variants": [{"barcode": "0123456789012"}]}}),
    ("TIENDANUBE", {"name": {"es": "Almendras ensayo 300g"}, "brand": "Marca ensayo", "description": {"es": "Almendras en presentación de 300 g."}, "variants": [{"barcode": "0123456789012"}]}),
    ("WOOCOMMERCE", {"name": "Almendras ensayo 300g", "short_description": "Resumen de prueba", "description": "Almendras en presentación de 300 g.", "gtin13": "0123456789012"}),
    ("VTEX", [{"productName": "Almendras ensayo 300g", "brand": "Marca ensayo", "description": "Almendras en presentación de 300 g.", "items": [{"ean": "0123456789012"}]}]),
])
def test_passive_product_adapters(platform, payload):
    adapted = adapt(payload, {"ean": "0123456789012"})
    assert adapted["platform"] == platform and adapted["product"]["gtin"] == "0123456789012"
    assert not adapted["automatic_approval"]
    assert adapted["locations"]["gtin"].startswith("json/")


def test_variants_never_inherit_parent_gtin_or_logistical_weight():
    value = {"title": "Almendras", "body_html": "Prueba", "gtin13": "0123456789012", "weight": "0.4", "variants": [{"barcode": "8411994015284"}, {"barcode": "7798290581059"}]}
    with pytest.raises(ValueError, match="ambiguas"): adapt(value, {"ean": "0123456789012"})
    result = adapt(value, {"ean": "7798290581059"})
    assert result["product"]["gtin"] == "7798290581059" and "size" not in result["product"]
    with pytest.raises(ValueError, match="contradictorios"):
        adapt({"name": "Almendras", "gtin": "0123456789012", "gtin13": "8411994015284"})


def test_open_database_license_not_implicitly_approved():
    with pytest.raises(ValueError, match="ODbL"):
        adapt({"product_name": "Almendras", "nutriments": {}}, {})


def test_promotion_removed_without_changing_original_citation():
    from document_reader.product_structured import commercial_sentences
    from app.services.documental.commercial_enrichment import commercial_value
    assert commercial_sentences("Todo equipo tiene su estrella. Almendras en envase de 300 g.") == "Almendras en envase de 300 g."
    original = "Ingredientes: Cacao, manteca de cacao, xilitol, lecitina de girasol (0,4%), ¡y mucho amor!."
    output = commercial_value(original)
    assert "amor" not in output and "0,4%" in output and "amor" in original


def test_references_are_not_counted_as_documents(engine):
    from app.services.documental.local_documents import LocalDocuments
    from app.services.documental.contracts import Incorporate
    from app.services.documental.research_diagnostics import summarize
    with Session(engine) as db:
        LocalDocuments(db, USER).incorporate(IDENT, Incorporate(kind="URL", expected_version=0, reference_url=FIRST,
            provenance_note="SYNTHETIC reference without downloaded document", authorized_local_processing=True), {})
        reference_id = db.scalar(select(Document.id).where(Document.body["origin_kind"].as_string() == "URL"))
        row = {"ecomm_id": IDENT, "state": "BLOCKED", "document_id": reference_id, "automation": {}}
        result = summarize(db, [row])
        assert result["totals"]["documents_recovered"] == 0


def test_known_brand_reuses_locations_but_never_other_product_facts(engine):
    from app.services.documental.research_strategy import context
    with Session(engine) as db:
        decide(db, USER, **policy(organization="Marca ensayo", aliases=["Alias ensayo"]))
        data = context(db, IDENT, {"brand": "Alias ensayo"}, [])
        assert data["known_source_hosts"] == ["sources.example.org"]
        assert data["references"] == [] and data["automatic_approvals"] == 0


def test_definite_source_failure_continues_to_other_allowed_domain(engine):
    from app.services.documental.source_fetch import Result, fetch_html
    from app.services.documental.explicit_url_intake import import_explicit_url
    from document_reader.parser import parse
    from test_documental_source_fetch import HTML, PUBLIC_IP
    hosts = "first.example.org,second.example.org"
    seen = []
    class DNS:
        def resolve(self, host): return [PUBLIC_IP]
    class HTTP:
        def get(self, host, ip, path, limit):
            seen.append((host, path))
            return Result(200, "text/plain", b"User-agent: *\nAllow: /\n", PUBLIC_IP) if path == "/robots.txt" else Result(403 if host == "first.example.org" else 200, "text/html", HTML, PUBLIC_IP)
    def run(db, user, **kwargs):
        return import_explicit_url(db, user, **kwargs, downloader=lambda url, allowed, **opts: fetch_html(url, allowed, resolver=DNS(), transport=HTTP(), **opts), parser=lambda req: parse(req.filename, req.content_type, req.content_base64, web_snapshot=True))
    search = Search([{"url": "https://" + host + "/products/mix", "title": "Mix Ensaladas y Sopas 250 g", "source_kind": "SECONDARY"} for host in hosts.split(",")])
    with Session(engine) as db:
        service = CatalogAutomation(db, USER, search, hosts, network_enabled=True)
        job = service.create(str(uuid4()), [IDENT])
        first = service.step(job["id"], job["revision"], explicit_importer=run)
        assert first["items"][0]["state"] == "PENDING"
        second = service.step(job["id"], first["revision"], explicit_importer=run)
        assert second["items"][0]["document_id"]
        assert seen == [("first.example.org", "/robots.txt"), ("first.example.org", "/products/mix"), ("second.example.org", "/robots.txt"), ("second.example.org", "/products/mix")]
        assert second["research_diagnostics"]["totals"]["documents_recovered"] == 1
        assert not any(f["state"] == "APPROVED" for f in db.get(Dossier, IDENT).facts)


def test_failed_source_is_not_reselected_by_later_search_stages(engine):
    from app.services.documental.source_fetch import Result, fetch_html
    from app.services.documental.explicit_url_intake import import_explicit_url
    from document_reader.parser import parse
    from test_documental_source_fetch import HTML, PUBLIC_IP
    hosts = "first.example.org,second.example.org"
    seen = []
    class DNS:
        def resolve(self, host): return [PUBLIC_IP]
    class HTTP:
        def get(self, host, ip, path, limit):
            seen.append((host, path))
            return Result(200, "text/plain", b"User-agent: *\nAllow: /\n", PUBLIC_IP) if path == "/robots.txt" else Result(403 if host == "first.example.org" else 200, "text/html", HTML, PUBLIC_IP)
    def run(db, user, **kwargs):
        return import_explicit_url(db, user, **kwargs, downloader=lambda url, allowed, **opts: fetch_html(url, allowed, resolver=DNS(), transport=HTTP(), **opts), parser=lambda req: parse(req.filename, req.content_type, req.content_base64, web_snapshot=True))
    class RepeatedSearch(Search):
        def search(self, identity):
            result = super().search(identity)
            if len(self.calls) < 3:
                result["results"] = result["results"][:1]
            return result
    search = RepeatedSearch([{"url": "https://" + host + "/products/mix", "title": "Mix Ensaladas y Sopas 250 g", "source_kind": "SECONDARY"} for host in hosts.split(",")])
    with Session(engine) as db:
        service = CatalogAutomation(db, USER, search, hosts, network_enabled=True)
        job = service.create(str(uuid4()), [IDENT])
        first = service.step(job["id"], job["revision"], explicit_importer=run)
        assert first["items"][0]["state"] == "PENDING"
        second = service.step(job["id"], first["revision"], explicit_importer=run)
        assert second["items"][0]["document_id"]
        assert len(search.calls) == 3
        assert second["items"][0]["automation"]["attempted_sources"] == ["https://first.example.org/products/mix"]
        assert any(ref["url"] == "https://first.example.org/products/mix" for ref in second["items"][0]["automation"]["search"]["results"])
        assert seen == [("first.example.org", "/robots.txt"), ("first.example.org", "/products/mix"), ("second.example.org", "/robots.txt"), ("second.example.org", "/products/mix")]
        assert second["research_diagnostics"]["totals"]["documents_recovered"] == 1
        assert not any(f["state"] == "APPROVED" for f in db.get(Dossier, IDENT).facts)


@pytest.mark.parametrize("size", [7, 20])
def test_incremental_batch_respects_existing_quota_and_keeps_each_variant(engine, size):
    with Session(engine) as db:
        snapshot = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == "ECOMM_APP_API_STAGE"))
        pages = deepcopy(snapshot.payload)
        parent = deepcopy(pages[0]["items"][0])
        variant = deepcopy(parent["variants"][0])
        rows = []
        for i in range(size):
            v = {**variant, "id": str(9109000 + i), "sku": f"SYNTHETIC-{i}", "gtin": None, "barcode": None, "is_combo": False, "variant_description": "250 g"}
            rows.append({**parent, "id": str(990000 + i), "description": "Mix Ensaladas y Sopas", "variants": [v], "is_combo": False})
        pages[0]["items"] = rows; snapshot.payload = pages; db.commit()
        search = Search(); run, _ = importer()
        service = CatalogAutomation(db, USER, search, HOST, network_enabled=True)
        job = service.create(str(uuid4()), [str(9109000 + i) for i in range(size)])
        for _ in range(size):
            job = service.step(job["id"], job["revision"], explicit_importer=run)
        assert job["search_requests"] <= 20 and len(search.calls) == size
        assert len({r["ecomm_id"] for r in job["items"]}) == size
        assert job["research_diagnostics"]["total_variants"] == size
        assert all(r["document_id"] for r in job["items"])
        assert job["automatic_fact_approvals"] == 0


def test_batch_access_route_is_offline_and_keeps_variant_evidence_pending(engine, monkeypatch):
    from app.api.routes.commercial_flow import SourceAccessBatch, source_access_batch
    from app.services import commercial_flow
    from types import SimpleNamespace
    from uuid import UUID
    search = Search([{"url": "https://" + h + "/products/mix", "title": "Mix Ensaladas y Sopas 250 g", "source_kind": "SECONDARY"} for h in ["sources.example.org", "other.example.org"]])
    monkeypatch.setattr(commercial_flow, "automation", lambda db, session: CatalogAutomation(db, session, search, HOST, network_enabled=True))
    monkeypatch.setattr(commercial_flow, "get_settings", lambda: SimpleNamespace(kiki_editorial_executor_enabled=True))
    with Session(engine) as db:
        from app.services.commercial_flow import CommercialFlow
        flow = CommercialFlow(db, USER)
        job = flow.create(str(uuid4()), [IDENT], background=False, simple=True)
        result = flow.step(job["id"], job["revision"])
        reviews = [{"ecomm_id": IDENT, "candidate_url": ref["url"], "expected_job_revision": result["revision"], "expected_policy_version": 0,
            "terms_url": "https://" + ref["url"].split('/')[2] + "/terms/", "reason": "SYNTHETIC operator review; no official or multimedia acceptance.", "path_prefixes": ["/products/"], "confirm": True} for ref in search.results]
        response = source_access_batch(UUID(job["id"]), SourceAccessBatch(reviews=reviews, confirm=True), db=db, session=USER)
        assert len(response["policies"]) == 2 and response["network_requests"] == 0
        assert response["facts_approved"] == 0 and not response["media_rights_granted"]
        assert response["job"]["items"][0]["state"] == "PENDING"


def test_alerts_and_regulated_claims_remain_visible_not_automatically_approved():
    row = compare(CASES[0], {"title": "Avena Dicomere", "snippet": "Alerta alimentaria: condición sin gluten en revisión", "url": CASES[0]["references"][0]})
    assert row["safety_review_required"] and row["identity_warnings"]
    assert not row["automatic_identity_assignment"]


def test_off_access_is_not_enabled_before_license_evaluation(engine):
    with Session(engine) as db:
        with pytest.raises(ValueError, match="ODbL"):
            decide(db, USER, **policy("world.openfoodfacts.org"))
        assert registry(db)[1] == []


def test_review_keeps_existing_domain_budget_and_brand_memory(engine):
    with Session(engine) as db:
        decide(db, USER, **policy(request_limit=1, organization="Marca ensayo", aliases=["Alias ensayo"]))
        renewed = decide(db, USER, **policy(expected_version=1))
        assert renewed["request_limit"] == 1 and renewed["aliases"] == ["Alias ensayo"]


def test_configured_domain_revocation_dominates_the_legacy_allowlist(engine):
    with Session(engine) as db:
        url = "https://sources.example.org/products/one"
        assert permit(db, url, "sources.example.org") is None
        note_result(db, url, "SOURCE_HTTP_429", "172800")
        with pytest.raises(ValueError, match="esperar"): permit(db, url, "sources.example.org")
        decide(db, USER, **policy(decision="REVOKED"))
        with pytest.raises(ValueError): permit(db, url, "sources.example.org")


def test_product_family_layout_uses_only_documented_lines():
    from app.services.documental.commercial_enrichment import commercial_layout, composition_profile
    original = ["Descripción documentada.", "Presentación: 300 g.", "Ingredientes: Cacao."]
    assert commercial_layout("Suplemento 60 cápsulas", original)[1] == "Ingredientes: Cacao."
    assert commercial_layout("Bebida 300g", original)[1] == "Presentación: 300 g."
    assert composition_profile("Yerba suelta 50g") == "BULK"
    assert set(commercial_layout("Alimento", original)) == set(original)


def test_supplement_and_bulk_copy_never_invents_usage_or_botanical_identity():
    source = CASES[2]
    fields, _ = card_proposals([{"id": "api:herb", "field": "product_name", "value": source["product_name"]}], enhanced=True)
    assert "Modalidad de venta: suelta." in fields["description"]["value"]
    assert "medicinal" not in fields["description"]["value"].lower()
    assert "manufacturer" not in fields
