from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from .api.routes.catalog import router
from .api.routes.mercadolibre import router as mercadolibre_router
from .api.routes.auth import router as auth_router
from .api.routes.prepublication import router as prepublication_router
from .api.routes.reconciliation_review import router as reconciliation_review_router
from .api.routes.duplicate_review import router as duplicate_review_router
from .api.routes.ecomm_app import router as ecomm_app_router
from .api.routes.ecomm_api_workspace import router as ecomm_api_workspace_router
from .core.config import get_settings
from .core.logging import configure_logging
from .database.models import Base
from .database.session import engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    # A v2 rollout requires an explicitly reviewed schema; never performs DDL.
    # Preserve the historical bootstrap when v2 is disabled.
    if get_settings().kiki_auto_create_schema and not get_settings().kiki_v2_enabled:
        Base.metadata.create_all(engine)
    from .database.session import SessionLocal
    from .services.v2_lifecycle import start_executor, stop_executor
    handle = start_executor(app, SessionLocal)
    try:
        yield
    finally:
        stop_executor(handle)


def create_app(settings=None) -> FastAPI:
    settings = settings or get_settings()
    docs_enabled = settings.enable_api_docs
    application = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[x.strip() for x in settings.cors_origins.split(",")],
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    application.include_router(router)
    application.include_router(mercadolibre_router)
    application.include_router(auth_router)
    application.include_router(prepublication_router)
    application.include_router(reconciliation_review_router)
    application.include_router(duplicate_review_router)
    application.include_router(ecomm_app_router)
    # Literal workspace operations must precede /workspace/{ecomm_id}.
    from .api.routes.commercial_flow import router as commercial_flow_router
    application.include_router(commercial_flow_router)
    application.include_router(ecomm_api_workspace_router)
    from .api.routes.v2 import router as v2_router, guard_request
    from .database.session import SessionLocal
    from fastapi import HTTPException
    application.include_router(v2_router)

    @application.middleware("http")
    async def v2_boundary(request, call_next):
        if request.headers.get("X-Kiki-UI") != "v2":
            return await call_next(request)
        try:
            with SessionLocal() as db:
                guard_request(request.url.path, request.method, db)
            response = await call_next(request)
        except HTTPException as exc:
            response = JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        response.headers["X-Kiki-UI-Contract"] = "kiki-same-origin-v2-1"
        response.headers["Cache-Control"] = "no-store"
        return response

    from .api.routes.connections import router as connections_router
    application.include_router(connections_router)
    from .api.routes.documental_workspace import router as documental_router
    application.include_router(documental_router)
    from .api.routes.commercial_exports import router as commercial_exports_router
    application.include_router(commercial_exports_router)
    from .api.routes.catalog_periodic_review import router as periodic_review_router
    application.include_router(periodic_review_router)
    from .api.routes.catalog_automation import router as catalog_automation_router
    application.include_router(catalog_automation_router)
    from .api.routes.tiendanube_controlled_submission import router as controlled_submission_router
    application.include_router(controlled_submission_router)
    from .api.routes.mercadolibre_official_validation import router as ml_validation_router
    application.include_router(ml_validation_router)
    from .api.routes.ecomm_api_channels import router as channel_router
    application.include_router(channel_router)

    from .api.routes.editorial_batches import router as editorial_router
    application.include_router(editorial_router)

    @application.get("/health")
    def health():
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            return JSONResponse(
                status_code=503,
                content={
                    "status": "degraded",
                    "database": "unavailable",
                    "mode": "read-only-external-systems",
                },
            )
        return {
            "status": "ok",
            "database": "ok",
            "mode": "read-only-external-systems",
        }

    @application.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        return JSONResponse(
            status_code=500,
            content={"detail": "Ocurrió un error inesperado. Intentá nuevamente."},
        )

    return application


app = create_app()
