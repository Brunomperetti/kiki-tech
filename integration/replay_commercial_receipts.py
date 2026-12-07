"""Compare exported research traces offline using the checked-out KIKI policy."""

import argparse
from copy import deepcopy
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.core.config import Settings
from app.services.documental import openai_research_workflow as workflow
from app.services.documental import openai_web_research as web
from app.services.documental.commercial_claims import no_applicable, taxonomy_candidates
from app.services.documental.commercial_editorial_composition import assess
from app.services.documental.commercial_enrichment import suggest_categories
from app.services.documental.research_diagnostics import reference_statistics
from app.services.documental.source_intake_pipeline import identity_pin


def validate_trace(receipt):
    trace = receipt["provider_trace"]
    (text,) = trace["generated_content"]
    calls = []
    for call in trace["tool_calls"]:
        action = {"type": call["action"], "sources": [{"url": url} for url in call["sources"]]}
        if call["action"] in {"open_page", "find_in_page"} and len(call["sources"]) == 1:
            action["url"] = call["sources"][0]
        calls.append({"type": "web_search_call", "status": call["status"], "action": action})
    message = {"type": "output_text", "text": text, "annotations": [
        {**item, "type": "url_citation"} for item in trace["native_annotations"]
    ]}
    result = web.validate_response(
        {"id": receipt["response_id"], "model": receipt["model"], "status": trace["provider_status"],
         "output": [*calls, {"type": "message", "role": "assistant", "content": [message]}]},
        receipt["expected_identity"], expected_model=receipt["model"], max_tool_calls=len(calls),
    )
    result.update(researched_at=receipt["researched_at"], usage=deepcopy(receipt["usage"]),
                  cost=receipt.get("cost", {"kind": "UNKNOWN", "usd": None}))
    return result


def project(receipt, options):
    before = deepcopy(receipt)
    result = validate_trace(receipt)
    identity = receipt["expected_identity"]
    row = {"automation": {"openai_research": result}, "expected_identity_v2": identity_pin(identity), "state": "READY"}
    hours = Settings.model_fields["kiki_openai_research_cache_hours"].default
    config = SimpleNamespace(kiki_openai_research_cache_hours=hours)
    expired_at = datetime.fromisoformat(receipt["researched_at"]) + timedelta(hours=hours, seconds=1)
    with patch.object(workflow, "get_settings", return_value=config):
        with patch.object(workflow, "now", return_value=datetime.fromisoformat(receipt["finished_at"])):
            fields, info = workflow.proposals(row, identity)
            if (fields, info) != workflow.proposals(row, identity):
                raise ValueError("Replay returned different results for the same receipt")
        with patch.object(workflow, "now", return_value=expired_at):
            expired, expired_info = workflow.proposals(row, identity)
    if expired or expired_info["fresh"] or receipt != before:
        raise ValueError("Replay changed the source receipt or renewed its freshness")
    if (result["response_id"], info["researched_at"], info["usage"]) != (
        receipt["response_id"], receipt["researched_at"], receipt["usage"]
    ):
        raise ValueError("Replay changed receipt identity, timestamp or usage")
    if result["identity_validation"] != receipt["identity_validation"]:
        raise ValueError("Replay changed the original identity assessment")
    taxonomy_candidates(fields, info, options)
    holds = [*info["held_claims"], *info["held_fields"], *info["editorial_warnings"]]
    quality = assess(fields, [*info["held_claims"], *info["held_fields"]], info["editorial_warnings"])
    proposals = {}
    for name, state in quality["fields"].items():
        candidate = info["field_references"].get(name, {}) if name in fields else {}
        relevant = [r for r in holds if ("details" if r["field"] == "characteristics" else r["field"]) == name]
        proposals[name] = {**state, "value": candidate.get("value"), "references": candidate.get("references", []),
                           "fragments": candidate.get("fragments", []), "holds": relevant}
    matching_categories = suggest_categories(
        " ".join([identity["product_name"], *(f["value"] for f in fields.values())]), options["categories"],
    )
    return {
        "researched_at": info["researched_at"], "finished_at": receipt["finished_at"],
        "usage": info["usage"], "cost": info["cost"], "fresh_at_original_completion": info["fresh"],
        "eligible_after_original_expiry": bool(expired), "default_validity_hours_used_for_replay": hours,
        "fields_recovered": len(fields), "fields_pending_validation": len({
            "details" if r["field"] == "characteristics" else r["field"]
            for r in [*info["held_claims"], *info["held_fields"]] if not no_applicable(r.get("text", ""))
        }),
        "field_results": proposals, "contradictions": info["contradictions"], "quality": quality["state"],
        "source_accounting": reference_statistics(result, fields)["source_accounting"],
        "original_registered_urls": [url for call in receipt["provider_trace"]["tool_calls"] for url in call["sources"]],
        "sources_excluded_for_use": info["excluded_sources"], "taxonomy_candidates": matching_categories,
        "taxonomy_capture_at": options["captured_at"], "automatic_approvals": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipts", type=Path)
    parser.add_argument("taxonomy_diagnostics", type=Path)
    args = parser.parse_args()
    source = args.receipts.read_bytes()
    capture = json.loads(args.taxonomy_diagnostics.read_text())["items"][0]["classification_candidates"]
    categories = [{k: row[k] for k in ("id", "name", "parent")} for row in capture]
    options = {"categories": categories, "captured_at": capture[0]["captured_at"]}
    blocked = AssertionError("The local replay cannot contact a provider or database")
    with (
        patch("socket.socket.connect", side_effect=blocked), patch("socket.socket.connect_ex", side_effect=blocked),
        patch("socket.getaddrinfo", side_effect=blocked), patch.object(web, "call", side_effect=blocked) as provider,
    ):
        records = [project(receipt, options) for receipt in json.loads(source)["records"]]
        assert provider.call_count == 0
    print(json.dumps({"source_sha256": sha256(source).hexdigest(), "additional_paid_queries": 0,
                      "records": records}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
