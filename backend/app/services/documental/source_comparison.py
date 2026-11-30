"""Compare current originals of one variant. Consensus never approves a fact."""

from collections import defaultdict
from urllib.parse import urlsplit


def compare(research, case):
    documents = {d.id: d for d in research.documents(case.ecomm_id)}
    groups, excluded = defaultdict(list), []
    for fact in case.facts:
        doc = documents.get(fact["document_id"])
        if fact["state"] in {"REJECTED", "REVOKED"} or not doc:
            continue
        blockers = research.blockers(case, fact, include_conflicts=False)
        if blockers:
            excluded.append(
                {
                    "field": fact["field"],
                    "document_id": fact["document_id"],
                    "reasons": blockers,
                }
            )
            continue
        source = doc.body.get("source", {})
        url = source.get("reference_url") or ""
        groups[fact["field"]].append(
            {
                "fact_id": fact["id"],
                "value": fact["value"],
                "unit": fact.get("unit"),
                "document_id": doc.id,
                "document_version": doc.version,
                "sha256": (doc.body.get("original") or {}).get("sha256"),
                "url": url,
                "domain": urlsplit(url).hostname,
                "quote": fact["quote"],
                "location": fact["location"],
                "state": fact["state"],
                "source_review_state": source.get("review_state"),
            }
        )
    rows = []
    for field, facts in sorted(groups.items()):
        values = {
            (
                str(f["value"]).strip().casefold(),
                str(f["unit"] or "").strip().casefold(),
            )
            for f in facts
        }
        rows.append(
            {
                "field": field,
                "state": "CONTRADICTION"
                if len(values) > 1
                else "CORROBORATED"
                if len({f["sha256"] for f in facts if f["sha256"]}) > 1
                else "SINGLE_SOURCE",
                "sources": facts,
                "independent_domains": len({f["domain"] for f in facts if f["domain"]}),
                "automatic_approval": False,
            }
        )
    return {
        "fields": rows,
        "contradictions": sum(r["state"] == "CONTRADICTION" for r in rows),
        "documents": len(documents),
        "excluded": excluded[:40],
        "automatic_approvals": 0,
    }
