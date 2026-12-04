"""Central commercial workflow; same authentication, CSRF, services and ledger."""

from typing import Annotated, Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from app.core.security import require_csrf, require_session
from app.core.config import get_settings
from app.database.session import get_db
from app.services.commercial_flow import CommercialFlow
from app.services.documental.contracts import BatchFactApproval
from .commercial_exports import enabled, execute as existing_execute


def execute(db, action):
    try:
        return existing_execute(db, action)
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(403, str(exc)) from None


router = APIRouter(
    prefix="/api/ecomm-app/workspace/commercial-flow",
    tags=["commercial-flow"],
    dependencies=[Depends(enabled)],
)


def require_operator(session=Depends(require_csrf)):
    if not get_settings().kiki_v2_writes_enabled:
        raise HTTPException(
            403,
            "La preparación y revisión comercial requieren escrituras internas habilitadas",
        )
    return session


VariantId = Annotated[str, Field(pattern=r"^[1-9][0-9]{0,19}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Create(Strict):
    request_key: UUID
    ecomm_ids: list[VariantId] = Field(min_length=1, max_length=20)
    confirm: Literal[True]
    background: bool = True
    simple: bool = False
    research_provider: Literal["TAVILY", "OPENAI_WEB_SEARCH"] | None = None


class Step(Strict):
    expected_revision: int = Field(ge=1)
    confirm: Literal[True]


@router.get("")
def listing(db: Session = Depends(get_db), session=Depends(require_session)):
    return execute(db, lambda: CommercialFlow(db, session).listing())


@router.post("")
def create(
    body: Create, db: Session = Depends(get_db), session=Depends(require_operator)
):
    return execute(
        db,
        lambda: CommercialFlow(db, session).create(
            str(body.request_key), body.ecomm_ids, background=body.background, simple=body.simple, research_provider=body.research_provider or ("OPENAI_WEB_SEARCH" if body.simple else None), editorial_pipeline=body.simple
        ),
    )


@router.get("/research-options")
def research_options(db: Session = Depends(get_db), session=Depends(require_session)):
    from app.services.documental.openai_research_workflow import pilot
    from app.services.ecomm_ai_editor_service import EcommAiEditor
    config = get_settings()
    import json
    from app.database.models import CatalogSnapshot
    from sqlalchemy import select
    from app.services.documental.source_intake_queue import now
    from app.services.documental.openai_web_research import cost
    record = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == "OAIWEB_QUOTA:" + now().date().isoformat()))
    try:
        pricing = json.loads(config.kiki_openai_research_pricing_json)
    except (ValueError, TypeError):
        pricing = {}
    estimated = cost({"input_tokens": 2000, "output_tokens": config.kiki_openai_research_max_output_tokens, "search_calls": config.kiki_openai_research_max_tool_calls, "web_tool_calls": config.kiki_openai_research_max_tool_calls}, pricing, model=config.kiki_openai_research_model or config.kiki_ai_model)
    return {"estimated_cost_usd": estimated["usd"], "estimate_notice": "Escenario de 2.000 tokens de entrada; no es límite de facturación. Contexto web y consumo real pueden variar.", "quota_used": record.payload[0] if record else {}, "quota_day": now().date().isoformat() + " UTC", "default": "OPENAI_WEB_SEARCH", "legacy_default": config.kiki_commercial_research_provider, "openai_available": bool(config.kiki_openai_research_enabled and config.kiki_ai_enabled and config.kiki_ai_api_key.strip()),
            "pilot": pilot(db), "model": config.kiki_openai_research_model or config.kiki_ai_model,
            "daily_responses": config.kiki_openai_research_daily_responses, "max_tool_calls": config.kiki_openai_research_max_tool_calls,
            "max_output_tokens": config.kiki_openai_research_max_output_tokens, "independent_from_tavily": True,
            "automatic_editorial": True, "editorial_daily_limit": EcommAiEditor.MAX_DAILY_ATTEMPTS, "editorial_max_output_tokens": 900, "automatic_paid_retries": False, "pricing_configured": config.kiki_openai_research_pricing_json != "{}"}


class ResearchPilotStage(Strict):
    expected_version: int = Field(ge=0)
    max_items: Literal[5, 20]
    reason: str = Field(min_length=30, max_length=600)
    confirm: Literal[True]


@router.post("/{job_id}/research-pilot-stage")
def research_pilot_stage(job_id: UUID, body: ResearchPilotStage, db: Session = Depends(get_db), session=Depends(require_operator)):
    from app.services.documental.openai_research_workflow import promote
    return execute(db, lambda: promote(CommercialFlow(db, session), str(job_id), body.expected_version, body.max_items, body.reason))


@router.get("/{job_id}")
def detail(
    job_id: UUID, db: Session = Depends(get_db), session=Depends(require_session)
):
    return execute(db, lambda: CommercialFlow(db, session).detail(str(job_id)))


@router.post("/{job_id}/research-revalidate/{ecomm_id}")
def revalidate_research(job_id: UUID, ecomm_id: VariantId, body: Step, db: Session = Depends(get_db), session=Depends(require_operator)):
    from app.services.documental.openai_research_workflow import revalidate_stored
    return execute(db, lambda: revalidate_stored(CommercialFlow(db, session), str(job_id), ecomm_id, body.expected_revision))


@router.get("/{job_id}/review")
def review(
    job_id: UUID, db: Session = Depends(get_db), session=Depends(require_session)
):
    return execute(db, lambda: CommercialFlow(db, session).inspect(str(job_id)))


@router.get("/{job_id}/cards")
def cards(job_id: UUID, db: Session = Depends(get_db), session=Depends(require_session)):
    from app.services.commercial_cards import cards as preview
    return execute(db, lambda: preview(CommercialFlow(db, session), str(job_id)))


class CardDecision(Strict):
    preferred_source_id: str | None = Field(default=None,pattern=r"^local-[a-f0-9]{32}$")
    accept_identity_candidates: bool = False
    ecomm_id: VariantId
    expected_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    fields: dict = Field(max_length=18)
    category_ids: list[int] | None = Field(default=None, max_length=2)
    include_suggested_tags: bool = False
    copy_id: int | None = Field(default=None, ge=1)
    copy_revision: int | None = Field(default=None, ge=1)
    reason: str = Field(min_length=20, max_length=600)


class CardDecisions(Strict):
    items: list[CardDecision] = Field(min_length=1, max_length=20)
    confirm: Literal[True]


@router.post("/{job_id}/cards/approve")
def approve_cards(job_id: UUID, body: CardDecisions, db: Session = Depends(get_db), session=Depends(require_operator)):
    from app.services.commercial_cards import approve
    return execute(db, lambda: approve(CommercialFlow(db, session), str(job_id), [r.model_dump() for r in body.items]))


class CopyChoice(Strict):
    ecomm_id: VariantId
    expected_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")


class CopyBatch(Strict):
    items: list[CopyChoice] = Field(min_length=1, max_length=20)
    confirm: Literal[True]


@router.post("/{job_id}/copy")
def improve_copy(job_id: UUID, body: CopyBatch, db: Session = Depends(get_db), session=Depends(require_operator)):
    from app.services.commercial_enrichment_operations import generate_copy
    return execute(db, lambda: generate_copy(CommercialFlow(db, session), str(job_id), [r.model_dump() for r in body.items]))


@router.get("/{job_id}/resources/{ecomm_id}")
def resources(job_id: UUID, ecomm_id: VariantId, db: Session = Depends(get_db), session=Depends(require_session)):
    from app.services.commercial_enrichment_operations import media_context
    return execute(db, lambda: media_context(CommercialFlow(db, session), str(job_id), ecomm_id))


class AddResource(Strict):
    expected_version: int = Field(ge=0)
    document_id: str | None = Field(default=None, pattern=r"^local-[a-f0-9]{32}$")
    document_version: int | None = Field(default=None, ge=1)
    url: str = Field(min_length=1, max_length=1000)
    kind: Literal["IMAGE", "VIDEO"]
    confirm: Literal[True]


@router.post("/{job_id}/resources/{ecomm_id}/add")
def add_resource(job_id: UUID, ecomm_id: VariantId, body: AddResource, db: Session = Depends(get_db), session=Depends(require_operator)):
    from app.services.commercial_enrichment_operations import add_media
    return execute(db, lambda: add_media(CommercialFlow(db, session), str(job_id), ecomm_id, body.expected_version, body.url, body.kind, body.document_id, body.document_version))


@router.post("/{job_id}/control/{action}")
def control(
    job_id: UUID,
    action: Literal["pause", "resume", "step", "recover", "proposals", "dispatch"],
    body: Step,
    db: Session = Depends(get_db),
    session=Depends(require_operator),
):
    def run():
        flow = CommercialFlow(db, session)
        if action == "dispatch":
            job = flow.job(str(job_id))
            if job.revision != body.expected_revision:
                raise ValueError(
                    "Cambió el lote; actualizá antes de continuar envíos confirmados"
                )
            flow.dispatch_next(str(job_id))
            return flow.detail(str(job_id))
        if action == "step":
            return flow.step(str(job_id), body.expected_revision)
        if action == "recover":
            flow.job(str(job_id))
            flow.service.queue.recover(str(job_id), body.expected_revision)
            return flow.detail(str(job_id))
        if action == "proposals":
            flow.job(str(job_id))
            flow.service.prepare_proposals(str(job_id), body.expected_revision)
            return flow.detail(str(job_id))
        return flow.control(str(job_id), body.expected_revision, action)

    return execute(db, run)


class Source(Strict):
    ecomm_id: VariantId
    document_id: str = Field(pattern=r"^local-[a-f0-9]{32}$")
    document_version: int = Field(ge=1)
    reason: str = Field(min_length=20, max_length=600)
    confirm: Literal[True]


@router.post("/{job_id}/source-review")
def source(
    job_id: UUID,
    body: Source,
    db: Session = Depends(get_db),
    session=Depends(require_operator),
):
    return execute(
        db,
        lambda: CommercialFlow(db, session).review_source(
            str(job_id),
            body.ecomm_id,
            body.document_id,
            body.document_version,
            body.reason,
        ),
    )


class FactDecisions(Strict):
    ecomm_id: str = Field(min_length=1, max_length=120)
    expected_version: int = Field(ge=0)
    document_id: str = Field(min_length=1, max_length=80)
    document_version: int = Field(ge=1)
    facts: list[BatchFactApproval] = Field(min_length=1, max_length=20)


class Facts(Strict):
    decisions: list[FactDecisions] = Field(min_length=1, max_length=20)
    confirm: Literal[True]


@router.post("/{job_id}/facts-review")
def facts(
    job_id: UUID,
    body: Facts,
    db: Session = Depends(get_db),
    session=Depends(require_operator),
):
    return execute(
        db,
        lambda: CommercialFlow(db, session).review_facts(
            str(job_id), [row.model_dump() for row in body.decisions]
        ),
    )


class SendChoice(Strict):
    ecomm_id: VariantId
    selected_fields: list[str] = Field(min_length=1, max_length=25)
    reason: str = Field(min_length=20, max_length=600)


class PreviewSends(Strict):
    request_key: UUID
    items: list[SendChoice] = Field(min_length=1, max_length=20)
    confirm: Literal[True]


@router.post("/{job_id}/sends/preview")
def preview_sends(
    job_id: UUID,
    body: PreviewSends,
    db: Session = Depends(get_db),
    session=Depends(require_operator),
):
    return execute(
        db,
        lambda: CommercialFlow(db, session).prepare_sends(
            str(job_id), str(body.request_key), [r.model_dump() for r in body.items]
        ),
    )


class SendBatch(Strict):
    receipt_ids: list[int] = Field(min_length=1, max_length=20)
    expected_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirm: Literal[True]


@router.post("/{job_id}/sends/confirm")
def send_batch(
    job_id: UUID,
    body: SendBatch,
    db: Session = Depends(get_db),
    session=Depends(require_operator),
):
    return execute(
        db,
        lambda: CommercialFlow(db, session).send_batch(
            str(job_id), body.expected_fingerprint, body.receipt_ids
        ),
    )


class Link(Strict):
    product_id: VariantId
    variant_id: VariantId
    expected_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    checks: list[str] = Field(min_length=6, max_length=6)
    reason: str = Field(min_length=20, max_length=600)
    confirm: Literal[True]


@router.post("/{job_id}/link/{ecomm_id}")
def link(
    job_id: UUID,
    ecomm_id: str,
    body: Link,
    db: Session = Depends(get_db),
    session=Depends(require_operator),
):
    from app.services.tiendanube_native_link import approve_link

    def run():
        flow = CommercialFlow(db, session)
        if ecomm_id not in [r["ecomm_id"] for r in flow.job(str(job_id)).items]:
            raise ValueError("Variante fuera del lote")
        return approve_link(
            db,
            session,
            get_settings(),
            ecomm_id,
            body.product_id,
            body.variant_id,
            body.expected_fingerprint,
            body.checks,
            body.reason,
        )

    return execute(db, run)


@router.post("/{job_id}/channel-read/{ecomm_id}")
def channel_read(
    job_id: UUID,
    ecomm_id: str,
    db: Session = Depends(get_db),
    session=Depends(require_operator),
):
    from app.services.tiendanube_native_link import capture_product_detail

    def run():
        flow = CommercialFlow(db, session)
        if ecomm_id not in [r["ecomm_id"] for r in flow.job(str(job_id)).items]:
            raise ValueError("Variante fuera del lote")
        return capture_product_detail(db, session, get_settings(), ecomm_id)

    return execute(db, run)


class Categories(Strict):
    expected_version: int = Field(ge=0)
    category_ids: list[int] = Field(min_length=1, max_length=2)
    update_editorial_labels: bool = False
    confirm: Literal[True]


@router.post("/{job_id}/categories/{ecomm_id}")
def categories(
    job_id: UUID,
    ecomm_id: str,
    body: Categories,
    db: Session = Depends(get_db),
    session=Depends(require_operator),
):
    from copy import deepcopy
    from app.services.tiendanube_product_fields import option_snapshot
    from app.services.ecomm_api_product_workspace_service import (
        EcommApiProductWorkspace,
    )

    def run():
        flow = CommercialFlow(db, session)
        if ecomm_id not in [r["ecomm_id"] for r in flow.job(str(job_id)).items]:
            raise ValueError("Variante fuera del lote")
        options = option_snapshot(db, str(get_settings().tiendanube_store_id))
        selected = [
            next((r for r in options["categories"] if r["id"] == ident), None)
            for ident in body.category_ids
        ]
        if any(r is None for r in selected) or len(set(body.category_ids)) != len(
            body.category_ids
        ):
            raise ValueError(
                "Seleccioná categorías reales consultadas sin repeticiones"
            )
        if len(selected) == 2 and selected[1]["parent"] != selected[0]["id"]:
            raise ValueError("La subcategoría no pertenece a la categoría seleccionada")
        editor = EcommApiProductWorkspace(db)
        current = editor.get(ecomm_id, session=session)
        values = deepcopy(current["fields"])
        values["tiendanube"] = {
            **values.get("tiendanube", {}),
            "categories": ",".join(str(i) for i in body.category_ids),
        }
        if body.update_editorial_labels:
            values["category"] = selected[0]["name"]
            values["subcategory"] = selected[1]["name"] if len(selected) == 2 else ""
        return editor.save(
            ecomm_id, values, "DRAFT", body.expected_version, session=session
        )

    return execute(db, run)


class ResourceReview(Strict):
    ecomm_id: VariantId
    expected_dossier_version: int = Field(ge=0)
    expected_workspace_version: int = Field(ge=0)
    document_id: str = Field(pattern=r"^local-[a-f0-9]{32}$")
    document_version: int = Field(ge=1)
    media_url: str = Field(max_length=1000)
    media_kind: Literal["IMAGE", "VIDEO"]
    source_url: str = Field(max_length=1000)
    location: str = Field(max_length=200)
    quote: str = Field(min_length=30, max_length=1500)
    reason: str = Field(min_length=25, max_length=600)
    decision: Literal["APPROVED", "REJECTED", "REVOKED"]
    licence_basis: Literal["OWNER_AUTHORIZATION", "DOCUMENTED_LICENSE"]
    valid_until: str | None = Field(default=None, max_length=40)


class MediaReviews(Strict):
    items: list[ResourceReview] = Field(min_length=1, max_length=20)
    confirm: Literal[True]


class ResourceDecision(ResourceReview):
    confirm: Literal[True]


@router.post("/{job_id}/resources/{ecomm_id}/rights")
def review_resource_rights(job_id: UUID, ecomm_id: VariantId, body: ResourceDecision,
                          db: Session = Depends(get_db), session=Depends(require_operator)):
    from app.services.commercial_enrichment_operations import review_resource
    return execute(db, lambda: review_resource(CommercialFlow(db, session), str(job_id), ecomm_id, body))


@router.post("/{job_id}/media-review")
def media_review(
    job_id: UUID,
    body: MediaReviews,
    db: Session = Depends(get_db),
    session=Depends(require_operator),
):
    from app.services.documental.research import Research
    from app.services.documental.media_rights import review_media_rights
    from app.services.editorial_batches.context import AtomicSession
    from app.services.ecomm_api_product_workspace_service import (
        EcommApiProductWorkspace,
    )

    def run():
        flow = CommercialFlow(db, session)
        ids = {r["ecomm_id"] for r in flow.job(str(job_id)).items}
        research = Research(AtomicSession(db), session)
        initial = {}
        if len({(r.ecomm_id, r.media_url, r.media_kind) for r in body.items}) != len(
            body.items
        ):
            raise ValueError(
                "No se puede revisar dos veces el mismo recurso en una solicitud"
            )
        for item in body.items:
            if item.ecomm_id not in ids:
                raise ValueError("Recurso fuera del lote")
            if item.ecomm_id not in initial:
                case = research.dossier(item.ecomm_id)
                edit = EcommApiProductWorkspace(db).get(item.ecomm_id, session=session)
                initial[item.ecomm_id] = (case.version, edit)
            version, edit = initial[item.ecomm_id]
            if (
                version != item.expected_dossier_version
                or edit["version"] != item.expected_workspace_version
            ):
                raise ValueError(
                    "Cambió la ficha o el expediente antes de revisar recursos"
                )
        results = []
        for item in body.items:
            _, edit = initial[item.ecomm_id]
            resource = next(
                (
                    r
                    for r in edit["fields"]["media"]
                    if r["url"] == item.media_url and r["kind"] == item.media_kind
                ),
                None,
            )
            if resource is None:
                raise ValueError(
                    "Guardá primero el recurso candidato en esta ficha; no se autoriza otra presentación"
                )
            case = research.dossier(item.ecomm_id)
            result = review_media_rights(
                research,
                item.ecomm_id,
                case.version,
                item.document_id,
                item.document_version,
                item.media_url,
                item.media_kind,
                item.source_url,
                item.decision,
                item.licence_basis,
                item.location,
                item.quote,
                item.reason,
                alt_text=resource["alt"],
                presentation=edit["fields"]["presentation"],
                valid_until=item.valid_until,
                expected_workspace_version=edit["version"],
            )
            results.append(
                {
                    "ecomm_id": item.ecomm_id,
                    "url": item.media_url,
                    "decision": item.decision,
                    "version": result.get("version"),
                }
            )
        db.commit()
        return {"items": results, "automatic_permissions": 0}

    return execute(db, run)


class SourceAccess(Strict):
    decision: Literal["APPROVED","REVOKED"] = "APPROVED"
    ecomm_id: VariantId
    candidate_url: str = Field(max_length=1000)
    expected_job_revision: int = Field(ge=1)
    expected_policy_version: int = Field(ge=0)
    terms_url: str = Field(max_length=1000)
    reason: str = Field(min_length=30,max_length=600)
    path_prefixes: list[str] = Field(min_length=1,max_length=10)
    days: int = Field(default=30, ge=1, le=365)
    organization: str = Field(default="", max_length=160)
    source_type: Literal["UNCLASSIFIED", "MANUFACTURER", "DISTRIBUTOR", "SPECIALIST", "OPEN_DATABASE"] = "UNCLASSIFIED"
    platform: Literal["CUSTOM", "WOOCOMMERCE", "SHOPIFY", "VTEX", "TIENDANUBE", "CATALOGUE"] = "CUSTOM"
    aliases: list[str] = Field(default_factory=list, max_length=8)
    request_limit: int = Field(default=20, ge=1, le=200)
    confirm: Literal[True]


@router.post("/{job_id}/source-access")
def source_access(job_id: UUID, body: SourceAccess, db: Session=Depends(get_db), session=Depends(require_operator)):
    def operation():
        from urllib.parse import urlsplit
        from app.services.documental.source_access import decide,effective_hosts
        from app.services.documental.commercial_secondary import search_references
        from app.services.documental.local_documents import LocalDocuments
        from app.services.documental.contracts import Incorporate
        from app.services.documental.research import Research
        flow=CommercialFlow(db,session)
        job=flow.job(str(job_id))
        row=next((r for r in job.items if r['ecomm_id']==body.ecomm_id),None)
        from app.services.commercial_enrichment_operations import media_context
        assets=media_context(flow,str(job_id),body.ecomm_id)['candidates'] if row else []
        is_asset=any(a.get('url')==body.candidate_url and a.get('document_id') for a in assets)
        from app.services.documental.storage import Document
        from sqlalchemy import select
        is_registered=bool(db.scalar(select(Document.id).where(Document.body['associated_ecomm_id'].as_string()==body.ecomm_id,Document.body['origin_kind'].as_string().in_(['URL','FILE']),Document.body['source']['review_state'].as_string().in_(['PENDING','REVIEWED']),Document.body['source']['reference_url'].as_string()==body.candidate_url)))
        if job.revision!=body.expected_job_revision or not row or (body.decision=='APPROVED' and row['state'] not in ({'BLOCKED','PENDING','IMPORTED','ALREADY_PRESENT'} if is_asset or is_registered else {'BLOCKED','PENDING'})):
            raise ValueError('El trabajo cambió o tiene un paso activo')
        if not is_asset and not is_registered and not any(c['url']==body.candidate_url and not c.get('identity_blockers') for c in search_references(row)):
            raise ValueError('Seleccioná una referencia candidata de este producto')
        host=urlsplit(body.candidate_url).hostname
        policy=decide(db,session,host=host,expected_version=body.expected_policy_version,decision=body.decision,terms_url=body.terms_url,reason=body.reason,path_prefixes=body.path_prefixes,days=body.days,**body.model_dump(include={"organization", "source_type", "platform", "aliases", "request_limit"}, exclude_unset=True))
        if body.decision=='REVOKED' or is_asset:
            return {'policy':policy,'job':flow.detail(str(job_id)),'facts_approved':0,'media_rights_granted':False}
        from app.services.documental.source_access import permit
        permit(db,body.candidate_url,flow.service.queue.base_hosts)
        research=Research(db,session)
        case=research.dossier(body.ecomm_id)
        existing=any(d.body.get('source',{}).get('reference_url')==body.candidate_url for d in research.documents(body.ecomm_id))
        if not existing:
            LocalDocuments(db,session).incorporate(body.ecomm_id,Incorporate(kind='URL',expected_version=case.version,reference_url=body.candidate_url,provenance_note=body.reason,authorized_local_processing=True),{})
        flow=CommercialFlow(db,session)
        flow.service.queue.hosts=effective_hosts(db,flow.service.queue.base_hosts)
        current=flow.detail(str(job_id))
        updated=flow.service.revisit_references(str(job_id),current['revision'],body.ecomm_id,selected_url=body.candidate_url,allow_completed=is_registered)
        resumed=flow.control(str(job_id),updated['revision'],'resume')
        return {'policy':policy,'job':resumed,'facts_approved':0,'media_rights_granted':False}
    return execute(db,operation)


class SourceAccessBatch(Strict):
    reviews: list[SourceAccess] = Field(min_length=1, max_length=20)
    confirm: Literal[True]


@router.get("/{job_id}/source-inventory")
def source_inventory(job_id: UUID, offset: int = 0, db: Session = Depends(get_db), session=Depends(require_session)):
    def operation():
        CommercialFlow(db, session).job(str(job_id))
        if not 0 <= offset <= 1000:
            raise ValueError("Página de fuentes inválida")
        from app.services.documental.source_access import registry
        _, policies = registry(db)
        from app.services.documental.source_fetch import allowed_hosts
        from app.database.models import CatalogSnapshot
        from sqlalchemy import select
        operational = {p["host"]: p for payload in db.scalars(select(CatalogSnapshot.payload).where(CatalogSnapshot.source.startswith("DSAU:"))) for p in payload}
        known = {p["host"] for p in policies}
        for host in sorted(allowed_hosts(CommercialFlow(db, session).service.queue.base_hosts) - known):
            policies.append({"host": host, "version": 0, "state": "CONFIGURED", "organization": "Configuración existente; términos no revisados en este registro", "expires_at": "Vigencia gestionada por configuración", "method": "PUBLIC_HTTPS", "path_prefixes": ["/"], "request_limit": 20, "last_result": operational.get(host, {}).get("last_result"), "official_source_verified": False, "media_rights_granted": False})
        return {"total": len(policies), "offset": offset, "limit": 50, "items": policies[offset:offset + 50], "media_rights_granted": False}
    return execute(db, operation)


@router.post("/{job_id}/source-access/batch")
def source_access_batch(job_id: UUID, body: SourceAccessBatch, db: Session = Depends(get_db), session=Depends(require_operator)):
    def operation():
        from urllib.parse import urlsplit
        from app.services.documental.source_access import decide_many
        from app.services.documental.commercial_secondary import search_references
        flow = CommercialFlow(db, session)
        job = flow.service._job(str(job_id), locked=True)
        flow.job(str(job_id))
        if job.state == "CANCELLED" or any(r["state"] == "RUNNING" for r in job.items):
            raise ValueError("Esperá el paso activo antes de revisar políticas")
        decisions = []
        for review in body.reviews:
            if review.expected_job_revision != job.revision:
                raise ValueError("El lote cambió; revisá sus fuentes")
            row = next((r for r in job.items if r["ecomm_id"] == review.ecomm_id), None)
            refs = search_references(row) if row else []
            refs += (row or {}).get("automation", {}).get("access_pending_references", [])
            belongs = any(r["url"] == review.candidate_url for r in refs)
            if row and not belongs:
                from app.services.documental.storage import Document
                from sqlalchemy import select
                belongs = bool(db.scalar(select(Document.id).where(
                    Document.body["associated_ecomm_id"].as_string() == review.ecomm_id,
                    Document.body["source"]["reference_url"].as_string() == review.candidate_url,
                    Document.body["source"]["review_state"].as_string().in_(["PENDING", "REVIEWED"])).limit(1)))
            if row and not belongs:
                from app.services.commercial_enrichment_operations import media_context
                belongs = any(c.get("url") == review.candidate_url and c.get("document_id") for c in media_context(flow, str(job_id), review.ecomm_id)["candidates"])
            if not belongs:
                raise ValueError("El dominio debe proceder de referencias del lote")
            decisions.append({"host": urlsplit(review.candidate_url).hostname, "decision": review.decision,
                "expected_version": review.expected_policy_version,
                **review.model_dump(include={"decision", "terms_url", "reason", "path_prefixes", "days", "organization", "source_type", "platform", "aliases", "request_limit"}, exclude_unset=True)})
        policies = decide_many(db, session, decisions)
        from app.services.documental.source_access import effective_hosts
        flow.service.queue.hosts = effective_hosts(db, flow.service.queue.base_hosts)
        flow.service._advance_source(str(job_id))
        current = flow.detail(str(job_id))
        result = flow.control(str(job_id), current["revision"], "resume")
        return {"policies": policies, "job": result, "facts_approved": 0, "media_rights_granted": False, "network_requests": 0}
    return execute(db, operation)


class CommercialDocumentAction(Strict):
    action: Literal['REGISTER_URL','REPARSE','REVIEW_IDENTITY','CONTINUE']
    expected_job_revision: int = Field(ge=1)
    expected_dossier_version: int = Field(ge=0)
    document_id: str | None = Field(default=None,pattern=r'^local-[a-f0-9]{32}$')
    document_version: int | None = Field(default=None,ge=1)
    url: str | None = Field(default=None,max_length=1000)
    reason: str = Field(min_length=30,max_length=600)
    confirm: Literal[True]


@router.get('/{job_id}/documents/{ecomm_id}')
def commercial_documents(job_id:UUID,ecomm_id:VariantId,db:Session=Depends(get_db),session=Depends(require_session)):
    from app.services.commercial_document_operations import context
    return execute(db,lambda:context(CommercialFlow(db,session),str(job_id),ecomm_id))


@router.post('/{job_id}/documents/{ecomm_id}')
def commercial_document_action(job_id:UUID,ecomm_id:VariantId,body:CommercialDocumentAction,db:Session=Depends(get_db),session=Depends(require_operator)):
    from app.services.commercial_document_operations import operate
    if body.action in {'REPARSE','REVIEW_IDENTITY'} and (not body.document_id or not body.document_version):
        raise HTTPException(422,'Falta el documento y su versión')
    if body.action in {'REGISTER_URL','CONTINUE'} and not body.url:
        raise HTTPException(422,'Seleccioná una URL exacta de referencia')
    return execute(db,lambda:operate(CommercialFlow(db,session),str(job_id),ecomm_id,body))


class IdentificationPreview(Strict):
    document_id:str = Field(pattern=r'^local-[a-f0-9]{32}$')
    document_version:int = Field(ge=1)
    url:str = Field(max_length=1000)
    confirm:Literal[True]


@router.post('/{job_id}/resources/{ecomm_id}/preview')
def resource_identification(job_id:UUID,ecomm_id:VariantId,body:IdentificationPreview,db:Session=Depends(get_db),session=Depends(require_operator)):
    from app.services.commercial_enrichment_operations import preview_resource
    return execute(db,lambda:preview_resource(CommercialFlow(db,session),str(job_id),ecomm_id,body))
