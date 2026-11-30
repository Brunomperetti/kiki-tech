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
