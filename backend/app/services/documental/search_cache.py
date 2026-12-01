"""Reuse bounded references for the same exact API identity, never approvals."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, or_
from .source_intake_storage import SourceIntakeJob


class CachedSearch:
    def __init__(self, db, provider):
        self.db, self.provider = db, provider

    def cached(self, identity):
        eid = identity.get("ecomm_id")
        jobs = self.db.scalars(
            select(SourceIntakeJob)
            .where(
                or_(
                    *(
                        SourceIntakeJob.items[i]["ecomm_id"].as_string() == eid
                        for i in range(20)
                    )
                )
            )
            .order_by(SourceIntakeJob.created_at.desc())
            .limit(10)
        )
        for job in jobs:
            for row in job.items:
                expected = {**row.get("expected_identity_v2", {})}
                expected.update(
                    name=expected.get("product_name"),
                    presentation=expected.get("variant_description"),
                )
                canonical = {
                    k: v
                    for k, v in identity.items()
                    if k not in {"research_context", "search_stage"}
                }
                if expected != canonical:
                    continue
                metadata = row.get("automation", {})
                results = [
                    metadata.get("search"),
                    *reversed(metadata.get("search_history") or []),
                ]
                for result in results[:8]:
                    if not isinstance(result, dict):
                        continue
                    stage = identity.get("search_stage", "EAN_EXACT")
                    # An older generic query cannot stand in for a new exact-EAN stage.
                    if (
                        "search_stage" in identity
                        and result.get("search_stage") != stage
                    ):
                        continue
                    if result.get("search_stage", "EAN_EXACT") != stage:
                        continue
                    if "search_stage" in identity and (
                        stage != "EAN_EXACT"
                        or not (identity.get("barcode") or identity.get("gtin"))
                    ):
                        from .storage import digest

                        if result.get("hint_fingerprint") != digest(
                            identity.get("research_context", {})
                        ):
                            continue
                    try:
                        at = datetime.fromisoformat(result.get("queried_at", ""))
                        valid = at.tzinfo is not None and timedelta(0) <= datetime.now(
                            timezone.utc
                        ) - at <= timedelta(hours=24)
                    except (ValueError, TypeError):
                        valid = False
                    if valid:
                        return {**deepcopy(result), "cache_reused_from_job": job.id}
        return None

    def search(self, identity):
        cached = self.cached(identity)
        return cached if cached is not None else self.provider.search(identity)
