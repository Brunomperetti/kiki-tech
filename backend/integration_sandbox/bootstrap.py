from .policy import route_allowed, CSP, preflight


def create_sandbox_app(*, autonomous=False, connections=False, production_compat=False, stage3=False, stage4=False):
    if stage3 and (not production_compat or autonomous or connections or stage4):
        raise RuntimeError("Etapa 3 requiere el perfil productivo aislado y ejecución manual independiente.")
    if stage4 and (stage3 or not production_compat or autonomous or connections):
        raise RuntimeError("Etapa 4 requiere un perfil comercial sintético independiente.")
    preflight()
    # Import ONLY after configuration, socket guard and database identity checks.
    from argon2 import PasswordHasher
    from cryptography.fernet import Fernet
    from app.core import config
    from .policy import DATABASE_URL

    settings = config.Settings(
        _env_file=None,
        database_url=DATABASE_URL,
        app_name="KIKI — integración sintética",
        enable_api_docs=False,
        kiki_admin_username="operador-prueba",
        kiki_admin_password_hash=PasswordHasher().hash("solo-datos-sinteticos"),
        app_session_secret="local-synthetic-session-secret-2b-only",
        app_encryption_key=Fernet.generate_key().decode(),
        cors_origins="https://127.0.0.1:8443",
        frontend_url="https://127.0.0.1:8443",
        ml_api_url="https://blocked.invalid",
        ml_authorization_url="https://auth.mercadolibre.com.ar/authorization" if connections else "https://blocked.invalid",
        ml_redirect_uri="https://127.0.0.1:8443/api/mercadolibre/callback" if connections else "",
        ml_client_id="SYNTHETIC-CLIENT" if connections else "",
        ml_client_secret="SYNTHETIC-NOT-A-CREDENTIAL" if connections else "",
        ecomm_app_api_token="SYNTHETIC-NOT-A-CREDENTIAL" if connections else "",
        kiki_refresh_token="",
        kiki_ai_api_key="",
        kiki_ai_enabled=False,
        kiki_v2_enabled=production_compat,
        kiki_v2_writes_enabled=production_compat,
        kiki_document_workspace_enabled=True,
        kiki_channel_workspace_enabled=True,
        kiki_editorial_batches_enabled=True,
        kiki_editorial_executor_enabled=autonomous,
        kiki_editorial_lease_seconds=6,
        kiki_document_resumable_intake_enabled=stage3 or stage4,
        kiki_document_explicit_url_intake_enabled=stage3 or stage4,
        kiki_document_parser_kernel_required=stage3 or stage4,
        kiki_document_source_fetch_hosts="fabricante-stage3.invalid" if stage3 else "fabricante-stage4.invalid" if stage4 else "",
        kiki_research_search_enabled=stage4,
        kiki_research_search_api_key="SYNTHETIC-OFFLINE-TEST-NOT-A-CREDENTIAL" if stage4 else "",
    )
    # Harness-only binding, before any service imports. Production get_settings is unchanged.
    config.get_settings = lambda: settings
    from app.main import create_app, lifespan as original_lifespan
    from app.database.session import SessionLocal, engine
    from contextlib import asynccontextmanager
    from fastapi.responses import JSONResponse
    from .fixtures import seed
    from .research.storage import initialize as initialize_research
    from .research.routes import router as research_router
    from .proposal_routes import router as proposal_router, editor_router
    from .document_routes import router as document_router
    from .assisted_routes import router as assisted_router
    from .mama_routes import router as mama_router
    from .hileret_routes import router as hileret_router

    application = create_app(settings)
    application.state.local_synthetic = True
    application.state.connection_test_mode = connections
    if connections:
        from .connection_fixtures import install
        install()
    application.include_router(research_router)
    application.include_router(proposal_router)
    application.include_router(document_router)
    application.include_router(assisted_router)
    application.include_router(mama_router)
    application.include_router(hileret_router)
    # Same contract and service; sandbox-only preconditions precede the old route.
    # Production router, DTO and service remain untouched.
    # Keep literal commercial/workspace operations before the sandbox editor's
    # dynamic variant path, while retaining its priority over the shared editor.
    index = next(i for i, route in enumerate(application.router.routes)
                 if getattr(route, "path", None) == "/api/ecomm-app/workspace/{ecomm_id}")
    application.router.routes[index:index] = editor_router.routes
    if stage3:
        from .stage3_fixtures import install_routes
        install_routes(application)

    @asynccontextmanager
    async def synthetic_lifespan(app):
        from pathlib import Path
        if production_compat:
            # Explicit, disposable-only legacy structure preparation after preflight.
            from app.database.models import Base
            Base.metadata.create_all(engine)
        async with original_lifespan(app):
            if stage4:
                from sqlalchemy import select
                from app.database.models import CatalogSnapshot
                from app.integrations.ecomm_app.catalog_stage import STAGE_SOURCE
                from .stage4_fixtures import capture
                with SessionLocal() as db:
                    current = db.scalar(select(CatalogSnapshot).where(CatalogSnapshot.source == STAGE_SOURCE))
                    already_seeded = bool(current and current.payload == capture())
                    if current and Path('/runtime/enrichment-mode').is_file() and Path('/runtime/enrichment-mode').read_text().strip()=='offline-evidence-ai':
                        from .enrichment_fixtures import acceptance_capture
                        already_seeded = already_seeded or current.payload == acceptance_capture(capture())
                if not already_seeded:
                    seed(SessionLocal)
            else:
                seed(SessionLocal, allow_scaled=autonomous)
            initialize_research(engine, SessionLocal)
            if connections:
                from .connection_fixtures import seed_connection
                seed_connection(SessionLocal)
            # Explicit additive migration ONLY after preflight + verified disposable database.
            from sqlalchemy import inspect, text
            from app.services.documental.migration import UP

            with engine.begin() as connection:
                if not inspect(connection).has_table("kiki_evidence_control"):
                    for statement in UP:
                        connection.execute(text(statement))
            from app.services.editorial_batches.migration import UP as EDITORIAL_UP

            with engine.begin() as connection:
                if not inspect(connection).has_table("kiki_editorial_batches"):
                    for statement in EDITORIAL_UP:
                        connection.execute(text(statement))
            from app.services.editorial_batches.migration_2r import UP as EXECUTOR_UP

            with engine.begin() as connection:
                if not inspect(connection).has_table("kiki_editorial_batch_signals"):
                    for statement in EXECUTOR_UP:
                        connection.execute(text(statement))
            if stage3 or stage4:
                # Test-only explicit migration after preflight and synthetic
                # source verification, never production app startup DDL.
                from app.services.documental.source_intake_migration import UP as INTAKE_UP
                with engine.begin() as connection:
                    if not inspect(connection).has_table("kiki_source_intake_jobs"):
                        for statement in INTAKE_UP:
                            connection.execute(text(statement))
            if stage3:
                from .stage3_fixtures import initialize
                initialize(app, SessionLocal)
            if stage4:
                from .stage4_fixtures import initialize, install_automation
                initialize(SessionLocal)
                install_automation(app)
                tn_test = Path("/runtime/tn-submission-mode")
                if tn_test.exists() and tn_test.read_text().strip() == "offline-hidden-only":
                    from .tiendanube_submission_fixture import install
                    install(app, settings)
                enrichment = Path("/runtime/enrichment-mode")
                if enrichment.exists() and enrichment.read_text().strip() == "offline-evidence-ai":
                    from .enrichment_fixtures import install
                    install()
            try:
                yield
            finally:
                engine.dispose()

    application.router.lifespan_context = synthetic_lifespan

    @application.middleware("http")
    async def isolation_boundary(request, call_next):
        from .stage4_policy import route_allowed as stage4_route
        if not (route_allowed(request.method, request.url.path, connections=connections, production_compat=production_compat, stage3=stage3)
                or (stage4 and stage4_route(request.method, request.url.path))):
            response = JSONResponse(
                status_code=403,
                content={"detail": "Operación deshabilitada en etapa 2B sintética."},
            )
        else:
            try:
                response = await call_next(request)
            except Exception:
                response = JSONResponse(
                    status_code=503,
                    content={
                        "detail": "Backend sintético no disponible; sin fallback."
                    },
                )
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Kiki-Environment"] = "local-synthetic"
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    return application
