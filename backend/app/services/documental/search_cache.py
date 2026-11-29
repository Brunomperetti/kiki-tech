"""Reuse bounded references for the same exact API identity, never approvals."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, or_
from .source_intake_storage import SourceIntakeJob


class CachedSearch:
    def __init__(self, db, provider):
        self.db, self.provider = db, provider

    def search(self, identity):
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
                result = row.get("automation", {}).get("search")
                if expected != identity or not isinstance(result, dict):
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
        return self.provider.search(identity)
