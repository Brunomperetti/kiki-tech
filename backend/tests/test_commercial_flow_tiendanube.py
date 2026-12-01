"""Native existing-product attestation and consolidated dispatch, no real I/O."""

from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4
import pytest
from sqlalchemy.orm import Session
from app.database.models import CatalogSnapshot
from app.services import commercial_flow as module
from app.services import tiendanube_native_link as native
from app.services import tiendanube_controlled_submission as tn
from app.services.documental.storage import ResearchBase, Control
from app.services.documental.source_intake_storage import SourceIntakeBase
from app.services.documental.catalog_automation import CatalogAutomation
from app.services.ecomm_api_product_workspace_service import EcommApiProductWorkspace
from test_tiendanube_manual_submission import case as _case
from test_tiendanube_complete_product import Provider
from test_tiendanube_controlled_submission import settings, USER

case = _case


def capture(db, rows):
    row = CatalogSnapshot(
        source="TIENDANUBE_API",
        payload=[
            {
                "store_id": "123",
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "rows": rows,
                "complete": True,
                "total_products": len(rows),
                "total_variants": len(rows),
            }
        ],
    )
    db.add(row)
    db.commit()
    return row


def candidate_row():
    return {
        "product_id": 876,
        "variant_id": 8761,
        "sku": "2500",
        "barcode": "7794940000796",
        "name": "Magnesio con Potasio 30 cápsulas",
        "brand": "Marca revisada",
        "published": True,
        "visibility": "visible",
    }


def test_existing_native_product_requires_human_checks_and_survives_unrelated_editor_save(
    case,
):
    with Session(case) as db:
        capture(db, [candidate_row()])
        candidate = native.native_candidates(db, settings(), "101")["items"][0]
        assert candidate["can_review"], candidate
        assert native.verified_native_links(db, "123", "101") == []
        with pytest.raises(ValueError, match="humana"):
            native.approve_link(
                db,
                USER,
                settings(),
                "101",
                "876",
                "8761",
                candidate["fingerprint"],
                [],
                "Revisión humana sintética completa de la identidad.",
            )
        native.approve_link(
            db,
            USER,
            settings(),
            "101",
            "876",
            "8761",
            candidate["fingerprint"],
            sorted(native.CHECKS),
            "Revisión humana sintética completa de la identidad.",
        )
        assert native.verified_native_links(db, "123", "101") == [
            {"product_id": "876", "variant_id": "8761"}
        ]
        editor = EcommApiProductWorkspace(db)
        before = editor.get("101")
        values = deepcopy(before["fields"])
        values["description"] = "Nueva descripción manual conservando identidad."
        editor.save("101", values, "DRAFT", before["version"], session=USER)
        assert native.verified_native_links(db, "123", "101") == [
            {"product_id": "876", "variant_id": "8761"}
        ]
        provider=Provider()
        provider.product={"id":876,"visibility":"hidden","published":False,"name":{"es":"Magnesio con Potasio 30 cápsulas"},"brand":"Marca revisada","variants":[{"id":8761,"sku":"2500","barcode":"7794940000796"}]}
        receipt = tn.prepare_submission(
            db,
            USER,
            settings(),
            request_key=str(uuid4()),
            ecomm_id="101",
            operation="UPDATE_CONTENT",
            review_mode="MANUAL",
            selected_fields=["description"],
            target_product_id="876",
            target_variant_id="8761",
            identity_checks=sorted(tn.CHECKS),
            reason="Revisión explícita de producto nativo que no fue creado por KIKI.",
            transport=provider,
        )
        assert receipt["state"] == "PREVIEW" and set(
            receipt["field_plan"]["product"]
        ) == {"description"}


@pytest.mark.parametrize(
    "change", ["pack", "duplicate", "bad-code", "different-sku", "multi-variant"]
)
def test_ambiguous_native_candidates_cannot_be_attested(case, change):
    row = candidate_row()
    rows = [row]
    if change == "pack":
        row["name"] = "Pack x6 Magnesio con Potasio 30 cápsulas"
    elif change == "duplicate":
        rows.append({**row, "product_id": 877, "variant_id": 8771})
    elif change == "bad-code":
        row["barcode"] = "7790000000000"
    elif change == "different-sku":
        row["sku"] = "another"
    else:
        rows.append({**row, "variant_id": 8762, "sku": "other"})
    with Session(case) as db:
        capture(db, rows)
        candidate = native.native_candidates(db, settings(), "101")["items"][0]
        assert not candidate["can_review"]
        with pytest.raises(ValueError, match="ambigüedad"):
            native.approve_link(
                db,
                USER,
                settings(),
                "101",
                "876",
                "8761",
                candidate["fingerprint"],
                sorted(native.CHECKS),
                "Revisión humana sintética, no debe superar el conflicto.",
            )


@pytest.fixture
def flow(case, monkeypatch):
    ResearchBase.metadata.create_all(case)
    SourceIntakeBase.metadata.create_all(case)
    with Session(case) as db:
        db.add(Control(id=1))
        db.commit()
    cfg = settings(True)
    cfg.kiki_editorial_executor_enabled = True
    cfg.kiki_document_workspace_enabled = True
    cfg.kiki_document_resumable_intake_enabled = True
    monkeypatch.setattr(module, "get_settings", lambda: cfg)
    monkeypatch.setattr(
        module,
        "automation",
        lambda db, user: CatalogAutomation(
            db,
            user,
            SimpleNamespace(search=lambda _: pytest.fail("No searches")),
            "example.invalid",
        ),
    )
    return case


def test_confirmed_batch_drains_one_receipt_per_worker_tick_and_does_not_repeat(
    flow, monkeypatch
):
    provider = Provider()
    real_send = tn.send_submission
    monkeypatch.setattr(
        module,
        "send_submission",
        lambda *a, **kw: real_send(*a, **kw, transport=provider),
    )
    with Session(flow) as db:
        service = module.CommercialFlow(db, USER)
        job = service.create(str(uuid4()), ["101"], background=False)
        preview = service.prepare_sends(
            job["id"],
            str(uuid4()),
            [
                {
                    "ecomm_id": "101",
                    "selected_fields": ["name", "description"],
                    "reason": "Revisión sintética explícita del lote, los campos y los destinos.",
                }
            ],
        )
        assert not preview["blocked"] and len(preview["items"]) == 1
        assert provider.calls == []
        with pytest.raises(ValueError, match="previsualización"):
            service.send_batch(job["id"], "0" * 64, [preview["items"][0]["id"]])
        service.send_batch(
            job["id"], preview["fingerprint"], [preview["items"][0]["id"]]
        )
        assert (
            provider.calls == []
        )  # Persistent queue, not a blocking twenty-product HTTP loop.
    runner = module.CommercialFlowRunner(lambda: Session(flow))
    assert runner.tick()
    writes = [r for r in provider.calls if r[0] != "GET"]
    assert len(writes) == 1 and writes[0][2]["visibility"] == "hidden"
    assert not runner.tick()
    with Session(flow) as db:
        service = module.CommercialFlow(db, USER)
        batch = service.detail(job["id"])["commercial_flow"]["send_batch"]
        assert batch["state"] == "COMPLETED"
        assert not service.dispatch_next(job["id"])
        assert len([r for r in provider.calls if r[0] != "GET"]) == 1
        assert tn.get_submission(db, preview["items"][0]["id"])["state"] == "SUCCEEDED"


def test_preview_keeps_eligible_products_when_another_is_blocked(flow):
    with Session(flow) as db:
        service = module.CommercialFlow(db, USER)
        job = service.create(str(uuid4()), ["101", "102"], background=False)
        preview = service.prepare_sends(
            job["id"],
            str(uuid4()),
            [
                {
                    "ecomm_id": eid,
                    "selected_fields": ["name"],
                    "reason": "Revisión sintética explícita de los campos y de los destinos del lote.",
                }
                for eid in ["101", "102"]
            ],
        )
        assert len(preview["items"]) == 1
        assert (
            len(preview["blocked"]) == 1 and preview["blocked"][0]["ecomm_id"] == "102"
        )


def test_work_queue_distinguishes_incomplete_and_locally_changed_since_send(
    case, monkeypatch
):
    from app.core.config import Settings
    from app.services import ecomm_api_work_queue_service as queue
    from app.database.models import ImportJobRecord

    monkeypatch.setattr(
        queue,
        "get_settings",
        lambda: Settings(_env_file=None, tiendanube_store_id="123"),
    )
    with Session(case) as db:
        db.add(
            ImportJobRecord(
                source="TN_CONTROLLED",
                filename="test-only",
                records=1,
                processed=1,
                errors=0,
                status="SUCCEEDED",
                unknown_columns={
                    "ecomm_id": "101",
                    "store_id": "123",
                    "workspace_version": 1,
                },
            )
        )
        editor = EcommApiProductWorkspace(db)
        old = editor.get("101")
        values = deepcopy(old["fields"])
        values["note"] = (
            "Cambio editorial posterior al envío, no diferencia remota comprobada."
        )
        editor.save("101", values, "DRAFT", old["version"], session=USER)
        incomplete = queue.build_queue(db, filter_name="commercial_pending")
        assert {row["ecomm_id"] for row in incomplete["items"]} == {"101", "102"}
        changed = queue.build_queue(db, filter_name="tn_content_changed")
        assert [row["ecomm_id"] for row in changed["items"]] == ["101"]
        assert changed["external_writes_enabled"] is False


def test_uncertain_batch_outcome_is_durable_and_never_retried(flow, monkeypatch):
    from app.integrations.tiendanube.client import TiendanubeError

    provider = Provider()
    real_send = tn.send_submission

    def uncertain(method, url, **kwargs):
        if method == "POST":
            provider.calls.append((method, url, None))
            raise TiendanubeError(502, outcome_unknown=True)
        return provider(method, url, **kwargs)

    monkeypatch.setattr(
        module,
        "send_submission",
        lambda *a, **kw: real_send(*a, **kw, transport=uncertain),
    )
    with Session(flow) as db:
        service = module.CommercialFlow(db, USER)
        job = service.create(str(uuid4()), ["101"], background=True)
        preview = service.prepare_sends(
            job["id"],
            str(uuid4()),
            [
                {
                    "ecomm_id": "101",
                    "selected_fields": ["name"],
                    "reason": "Revisión humana sintética explícita de destino y creación oculta.",
                }
            ],
        )
        service.send_batch(
            job["id"], preview["fingerprint"], [preview["items"][0]["id"]]
        )
        assert service.dispatch_next(job["id"])
    with Session(flow) as db:
        service = module.CommercialFlow(db, USER)
        batch = service.detail(job["id"])["commercial_flow"]["send_batch"]
        assert (
            batch["state"] == "REVIEW_REQUIRED"
            and batch["items"][0]["state"] == "UNKNOWN"
        )
        assert not service.dispatch_next(job["id"])
        assert len([r for r in provider.calls if r[0] == "POST"]) == 1
        with pytest.raises(ValueError, match="previsualización"):
            service.send_batch(
                job["id"], preview["fingerprint"], [preview["items"][0]["id"]]
            )
        assert len([r for r in provider.calls if r[0] == "POST"]) == 1


def test_native_link_blocks_unknown_combo_condition(case):
    from sqlalchemy import select

    with Session(case) as db:
        source = db.scalar(
            select(CatalogSnapshot).where(
                CatalogSnapshot.source == "ECOMM_APP_API_STAGE"
            )
        )
        payload = deepcopy(source.payload)
        payload[0]["items"][0]["variants"][0]["is_combo"] = None
        source.payload = payload
        db.commit()
        capture(db, [candidate_row()])
        candidate = native.native_candidates(db, settings(), "101")["items"][0]
        assert not candidate["can_review"]
        assert any(
            "unidad individual explícita" in reason for reason in candidate["blockers"]
        )
