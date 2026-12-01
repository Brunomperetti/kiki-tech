"""Generalized reference recovery and staged discovery; no genuine provider IO."""

from copy import deepcopy
from uuid import uuid4
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.services.documental.local_documents import LocalDocuments
from app.services.documental.contracts import Incorporate
from app.services.documental.storage import Document, Dossier
from app.services.documental.explicit_url_intake import (
    import_explicit_url,
    is_url_reference,
)
from app.services.documental.catalog_automation import CatalogAutomation
from app.services.documental.research_strategy import score
from test_catalog_automation import engine as _engine, Search
from test_stage3_pipeline import importer, USER
from test_documental_manufacturer_batch_intake import FIRST, SECOND, HOST
from test_documental_complete_draft_flow import IDENT
from test_documental_explicit_url_intake import fake_downloader, fake_parser


@pytest.fixture
def engine(tmp_path, monkeypatch):
    yield from _engine.__wrapped__(tmp_path, monkeypatch)


def reference(db, url=FIRST, manufacturer=""):
    service = LocalDocuments(db, USER)
    case = service.research.dossier(IDENT)
    result = service.incorporate(
        IDENT,
        Incorporate(
            kind="URL",
            expected_version=case.version,
            reference_url=url,
            declared_manufacturer=manufacturer,
            provenance_note="Referencia SINTÉTICA registrada por el operador, no original descargado.",
            authorized_local_processing=True,
        ),
        {},
    )
    return db.get(Document, result["incorporated_document_id"])


def test_zero_byte_reference_becomes_original_same_id_with_history_and_pending_facts(
    engine,
):
    with Session(engine) as db:
        doc = reference(db)
        original_id, old_digest = doc.id, doc.digest
        assert is_url_reference(doc)
        before_count = db.scalar(
            select(func.count())
            .select_from(Document)
            .where(Document.body["associated_ecomm_id"].as_string() == IDENT)
        )
        flow = CatalogAutomation(db, USER, Search(), HOST, network_enabled=True)
        job = flow.create(str(uuid4()), [IDENT])
        assert job["items"][0]["url"] == FIRST and job["search_requests"] == 0
        run, http = importer()
        done = flow.step(job["id"], job["revision"], explicit_importer=run)
        assert done["items"][0]["document_id"] == original_id, done["items"][0]
        assert done["items"][0]["processing"]["phase"] == "EXTRACTED"
        assert done["items"][0]["processing"]["candidate_count"] > 0
        assert done["items"][0]["processing"]["document_version"] == 2
        assert len(http.requests) == 2 and done["search_requests"] == 0
        db.expire_all()
        doc = db.get(Document, original_id)
        assert doc.version == 2 and doc.body["original"]["size"] > 0
        assert (
            doc.history[0]["hash"] == old_digest
            and doc.history[0]["body"]["parse_status"] == "REFERENCE_ONLY"
        )
        assert doc.body["source"]["review_state"] == "PENDING"
        assert (
            db.scalar(
                select(func.count())
                .select_from(Document)
                .where(Document.body["associated_ecomm_id"].as_string() == IDENT)
            )
            == before_count
        )
        assert db.get(Dossier, IDENT).facts
        assert all(f["state"] == "PENDING" for f in db.get(Dossier, IDENT).facts)
        next_job = flow.create(str(uuid4()), [IDENT])
        flow.step(next_job["id"], next_job["revision"], explicit_importer=run)
        assert len(http.requests) == 2 and db.get(Document, original_id).version == 2


def test_confirmed_download_failure_keeps_reference_for_explicit_recovery(engine):
    with Session(engine) as db:
        doc = reference(db)
        before = (doc.id, doc.version, doc.digest, deepcopy(doc.history))
        version = db.get(Dossier, IDENT).version

        def denied(*a, **k):
            raise ValueError("Rechazo HTTP confirmado del doble local")

        with pytest.raises(ValueError, match="confirmado"):
            import_explicit_url(
                db,
                USER,
                ecomm_id=IDENT,
                expected_version=version,
                reference_url=FIRST,
                provenance_note="Reintento explícito sintético de esta referencia conocida.",
                configured_hosts=HOST,
                downloader=denied,
                parser=fake_parser,
            )
        db.rollback()
        doc = db.get(Document, before[0])
        assert (doc.id, doc.version, doc.digest, doc.history) == before
        result = import_explicit_url(
            db,
            USER,
            ecomm_id=IDENT,
            expected_version=version,
            reference_url=FIRST,
            provenance_note="Recuperación explícita sintética, sin borrar versiones previas.",
            configured_hosts=HOST,
            downloader=fake_downloader,
            parser=fake_parser,
        )
        assert result["incorporated_document_id"] == before[0]


def test_unapproved_domain_is_actionable_without_wasting_a_search(engine):
    with Session(engine) as db:
        reference(db, "https://unapproved-factory.invalid/product/350g/")
        search = Search()
        flow = CatalogAutomation(db, USER, search, HOST, network_enabled=True)
        job = flow.create(str(uuid4()), [IDENT])
        row = job["items"][0]
        assert (
            row["state"] == "PENDING"
            and job["search_requests"] == 0
            and not search.calls
        )
        assert row["automation"]["search"]["results"][0]["domain_authorized"] is False
        assert not row["automation"]["search"]["results"][0]["official_verified"]


def test_two_known_references_need_selection_and_capture_keeps_selected_id(engine):
    with Session(engine) as db:
        first = reference(db)
        reference(db, SECOND)
        flow = CatalogAutomation(db, USER, Search(), HOST, network_enabled=True)
        job = flow.create(str(uuid4()), [IDENT])
        assert job["items"][0]["state"] == "PENDING"
        assert job["items"][0]["url"] == FIRST
        selected = flow.select_source(
            job["id"],
            job["revision"],
            IDENT,
            FIRST,
            "Seleccioné esta referencia SINTÉTICA después de revisar su identidad y dominio.",
        )
        run, http = importer()
        result = flow.step(job["id"], selected["revision"], explicit_importer=run)
        assert result["items"][0]["document_id"] == first.id and len(http.requests) == 2


@pytest.mark.parametrize("limit,expected_calls", [(20, 2), (1, 1)])
def test_stages_reserve_each_request_and_keep_internal_hints_separate(
    engine, limit, expected_calls
):
    from app.services.ecomm_api_product_workspace_service import (
        EcommApiProductWorkspace,
    )

    class Stages(Search):
        def search(self, identity):
            self.calls.append(deepcopy(identity))
            return {
                "results": []
                if identity["search_stage"] == "EAN_EXACT"
                else [
                    {
                        "url": FIRST,
                        "source_kind": "OFFICIAL_CANDIDATE",
                        "title": "Mix Ensaladas y Sopas 250 g",
                    }
                ]
            }

    with Session(engine) as db:
        EcommApiProductWorkspace(db).save(
            IDENT,
            {"manufacturer": "Fábrica FICTICIA de prueba"},
            "DRAFT",
            0,
            session=USER,
        )
        search = Stages()
        flow = CatalogAutomation(
            db, USER, search, HOST, network_enabled=True, max_search_requests=limit
        )
        job = flow.create(str(uuid4()), [IDENT])
        run, _ = importer()
        result = flow.step(job["id"], job["revision"], explicit_importer=run)
        assert (
            len(search.calls) == expected_calls
            and result["search_requests"] == expected_calls
        )
        assert search.calls[0]["search_stage"] == "EAN_EXACT"
        assert (
            search.calls[0]["research_context"]["hints"]["manufacturer"][0][
                "verified_for_commercial_use"
            ]
            is False
        )
        if limit == 1:
            assert (
                result["items"][0]["processing"]["error_code"]
                == "SEARCH_BUDGET_EXHAUSTED"
            )
        else:
            assert search.calls[1]["search_stage"] == "MANUFACTURER_PRODUCT"
            assert result["items"][0]["document_id"]
        assert result["automatic_fact_approvals"] == 0


def test_identity_scoring_is_not_officiality_and_rejects_wrong_codes_or_packs():
    identity = {
        "name": "Fideos arroz",
        "presentation": "350 g",
        "barcode": "7794940000796",
    }
    bad = score(
        identity, {"title": "Fideos arroz 350 g", "snippet": "EAN 7730114100015"}
    )
    assert bad["identity_blockers"]
    pack = score(identity, {"title": "Pack x6 Fideos arroz 350 g"})
    assert pack["identity_blockers"]
    good = score(identity, {"title": "Fideos arroz 350 g", "snippet": "7794940000796"})
    assert (
        not good["identity_blockers"]
        and good["score"] >= 60
        and good["score_is_identity_proof"] is False
    )


def test_provider_builds_exact_code_then_public_manufacturer_query():
    from test_catalog_search_provider import config, DNS, TavilyTransport, item
    from app.services.documental.search_provider import SearchProvider

    transport = TavilyTransport()
    provider = SearchProvider(
        config(provider="TAVILY"), resolver=DNS(), transport=transport
    )
    identity = {
        **item(),
        "research_context": {
            "hints": {"manufacturer": [{"value": "Fábrica Ficticia"}]}
        },
    }
    first = provider.search(identity)
    second = provider.search({**identity, "search_stage": "MANUFACTURER_PRODUCT"})
    assert first["query"] == '"7730114100015"'
    assert (
        "Fábrica Ficticia" in second["query"]
        and identity["ecomm_id"] not in second["query"]
    )
    assert len(transport.calls) == 2


def test_reference_version_changed_during_capture_is_not_overwritten(engine):
    with Session(engine) as db:
        doc = reference(db)
        expected = db.get(Dossier, IDENT).version
        ident = doc.id

        def changed(url, hosts, **kwargs):
            with Session(engine) as other:
                service = LocalDocuments(other, USER)
                case = service.research.dossier(IDENT)
                current = other.get(Document, ident)
                service.incorporate(
                    IDENT,
                    Incorporate(
                        kind="URL",
                        expected_version=case.version,
                        document_id=ident,
                        expected_document_version=current.version,
                        reference_url=FIRST,
                        provenance_note="Nueva procedencia registrada concurrentemente por otro operador de prueba.",
                        authorized_local_processing=True,
                    ),
                    {},
                )
            return fake_downloader(url, hosts, **kwargs)

        with pytest.raises(ValueError, match="cambió|referencia"):
            import_explicit_url(
                db,
                USER,
                ecomm_id=IDENT,
                expected_version=expected,
                reference_url=FIRST,
                provenance_note="Captura de prueba protegida contra edición concurrente de referencias.",
                configured_hosts=HOST,
                downloader=changed,
                parser=fake_parser,
            )
        db.rollback()
        current = db.get(Document, ident)
        assert current.version == 2 and is_url_reference(current)
        assert "concurrentemente" in current.body["source"]["note"]


def test_old_blocked_job_recovers_a_new_reference_without_search_or_limit_reset(engine):
    with Session(engine) as db:
        search = Search([])
        flow = CatalogAutomation(db, USER, search, HOST, network_enabled=True)
        job = flow.create(str(uuid4()), [IDENT])
        failed = flow.step(job["id"], job["revision"])
        assert failed["items"][0]["state"] == "BLOCKED"
        spent = failed["items"][0]["attempts"]
        ref = reference(db)
        from app.services.documental.source_intake_storage import SourceIntakeJob
        stored = db.get(SourceIntakeJob, job["id"])
        rows = deepcopy(stored.items)
        rows[0]["automation"]["refresh_receipt"] = {"document_id": "old-original"}
        stored.items = rows
        db.commit()
        resumed = flow.revisit_references(job["id"], failed["revision"], IDENT)
        assert "refresh_receipt" not in resumed["items"][0]["automation"]
        assert resumed["search_requests"] == failed["search_requests"]
        assert (
            resumed["items"][0]["automation"]["search"]["results"][0][
                "domain_authorized"
            ]
            is True
        )
        assert resumed["items"][0]["attempts"] == spent
        run, http = importer()
        final = flow.step(job["id"], resumed["revision"], explicit_importer=run)
        assert final["items"][0]["document_id"] == ref.id and len(search.calls) == 4
        assert final["items"][0]["processing"]["phase"] == "EXTRACTED"
        assert final["items"][0]["processing"]["candidate_count"] > 0
        assert len(http.requests) == 2 and final["items"][0]["attempts"] == spent + 1
        with pytest.raises(ValueError, match="procesada"):
            flow.revisit_references(job["id"], final["revision"], IDENT)


def test_query_url_and_different_sku_capture_the_same_variant_without_special_cases(
    engine,
):
    from sqlalchemy import select
    from app.database.models import CatalogSnapshot
    from test_documental_explicit_url_intake import HTML
    from hashlib import sha256
    from datetime import datetime, timezone

    url = "https://another-factory.invalid/Producto.aspx?id=29"
    with Session(engine) as db:
        captured = db.scalar(
            select(CatalogSnapshot).where(
                CatalogSnapshot.source == "ECOMM_APP_API_STAGE"
            )
        )
        pages = deepcopy(captured.payload)
        pages[0]["items"][0]["variants"][0]["sku"] = "SKU-DE-ENSAYO-29"
        pages[0]["items"][0]["variants"][0]["barcode"] = "7730114100015"
        captured.payload = pages
        db.commit()
        ref = reference(db, url, "Fábrica candidata sintética")

        def download(reference, hosts, **kwargs):
            assert reference == url
            return HTML, {
                "requested_url": url,
                "final_url": url,
                "host": "another-factory.invalid",
                "robots_checked": True,
                "tls_hostname_verified": True,
                "network_enabled": True,
                "redirects_followed": 0,
                "sha256": sha256(HTML).hexdigest(),
                "acquired_at": datetime.now(timezone.utc).isoformat(),
            }

        flow = CatalogAutomation(
            db,
            USER,
            Search(error=True),
            "another-factory.invalid",
            network_enabled=True,
        )
        job = flow.create(str(uuid4()), [IDENT])

        def run(db, actor, **kwargs):
            return import_explicit_url(
                db, actor, **kwargs, downloader=download, parser=fake_parser
            )

        final = flow.step(job["id"], job["revision"], explicit_importer=run)
        assert (
            final["search_requests"] == 0 and final["items"][0]["document_id"] == ref.id
        )
        assert db.get(Document, ref.id).body["source"]["reference_url"] == url
        assert db.get(Document, ref.id).version == 2


def test_stage_cache_does_not_reuse_legacy_generic_query_and_preserves_exact_history(
    engine,
):
    from datetime import datetime, timezone
    from app.services.documental.search_cache import CachedSearch
    from app.services.documental.source_intake_storage import SourceIntakeJob

    with Session(engine) as db:
        flow = CatalogAutomation(db, USER, Search(), HOST, network_enabled=True)
        job = flow.create(str(uuid4()), [IDENT])
        saved = db.get(SourceIntakeJob, job["id"])
        rows = deepcopy(saved.items)
        identity = deepcopy(rows[0]["expected_identity_v2"])
        identity.update(
            name=identity["product_name"], presentation=identity["variant_description"]
        )
        identity["barcode"] = "7730114100015"
        rows[0]["expected_identity_v2"]["barcode"] = "7730114100015"
        rows[0]["automation"]["search"] = {
            "queried_at": datetime.now(timezone.utc).isoformat(),
            "results": [],
        }
        saved.items = rows
        db.commit()
        provider = Search()
        cache = CachedSearch(db, provider)
        cache.search({**identity, "search_stage": "EAN_EXACT"})
        assert (
            len(provider.calls) == 1
        )  # Old generic miss does not suppress an exact search.
        rows = deepcopy(saved.items)
        exact = {
            "search_stage": "EAN_EXACT",
            "queried_at": datetime.now(timezone.utc).isoformat(),
            "results": [],
        }
        rows[0]["automation"]["search_history"] = [exact]
        rows[0]["automation"]["search"] = {
            **exact,
            "search_stage": "MANUFACTURER_PRODUCT",
        }
        saved.items = rows
        db.commit()
        assert (
            cache.search({**identity, "search_stage": "EAN_EXACT"})[
                "cache_reused_from_job"
            ]
            == job["id"]
        )
        assert len(provider.calls) == 1


def test_no_paid_generic_name_query_without_code_or_manufacturer():
    from test_catalog_search_provider import config, DNS, TavilyTransport, item
    from app.services.documental.search_provider import (
        SearchProvider,
        SearchIdentityError,
    )

    transport = TavilyTransport()
    provider = SearchProvider(
        config(provider="TAVILY"), resolver=DNS(), transport=transport
    )
    with pytest.raises(SearchIdentityError, match="Falta EAN"):
        provider.search({**item(), "barcode": None})
    assert transport.calls == [] and provider.requests == 0
    result = provider.search(
        {
            **item(),
            "barcode": None,
            "research_context": {
                "hints": {"manufacturer": [{"value": "Fabricante sintético"}]}
            },
        }
    )
    assert "Fabricante sintético" in result["query"] and len(transport.calls) == 1
