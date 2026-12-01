#!/usr/bin/env python3
"""Offline, read-only acceptance evaluator over the SAME engine as KIKI.

Never imports the backend engine, reads credentials or initiates network/DB I/O.
With --observations, evaluates a JSON exported from the normal dashboard.
A search reference, a synthetic source or a title-only fiche is not enrichment.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from document_reader.product_identity import compare  # noqa: E402


def evaluate(observations=None):
    manifest = json.loads((ROOT / "backend/tests/fixtures/universal-product-identities.json").read_text())
    output = []
    rows = {r["ecomm_id"]: r for r in (observations or {}).get("items", [])}
    for case in manifest["cases"]:
        row = rows.get(case["ecomm_id"])
        if row and any(row.get("identity", {}).get(k) != case[k] for k in ("sku", "gtin", "product_name", "is_combo")):
            raise ValueError("La observación no corresponde a la identidad comunicada")
        originals = (row or {}).get("originals", [])
        if any(not d.get("sha256") or len(d["sha256"]) != 64 or not d.get("url") for d in originals):
            raise ValueError("Original sin hash y procedencia; no cuenta como recuperación")
        output.append({"ecomm_id": case["ecomm_id"], "prior_queries": case["prior_queries"],
            "risk": case["risk"], "observed": row is not None,
            "state": row.get("state") if row else "NOT_EXECUTED_LIVE",
            "queries": row.get("search_requests", 0) if row else None,
            "recovered_originals": len(originals) if row else None,
            "documentary_fields": row.get("documentary_fields", []) if row else [],
            "identity_candidate_only": True,
            "candidate_assessments": [{"url": ref["url"], **compare(case, ref)} for ref in (row or {}).get("references", [])]})
    return {"benchmark": "KIKI_UNIVERSAL_INTELLIGENCE_V1", "mode": "EXPORTED_OBSERVATIONS" if observations else "PREPARED_NO_NETWORK",
        "sample_size": len(output), "denominator_includes_all_failures": True, "items": output,
        "prior_reported": {"products": 7, "queries": 8, "documents_recovered": 0, "blocked": 7, "provenance": "Informe del cliente; no reconsultado por Codex"},
        "live_effectiveness_proven": False,
        "notice": "La procedencia, relevancia y aceptación comercial requieren evaluación humana de originales auténticos. No se calculan porcentajes reales a partir de fixtures.",
        "new_provider_requests": 0, "new_paid_ai_requests": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations", type=Path)
    args = parser.parse_args()
    data = None
    if args.observations:
        if args.observations.stat().st_size > 2 * 1024 * 1024:
            raise ValueError("El diagnóstico excede 2 MiB")
        data = json.loads(args.observations.read_text())
        if data.get("schema") != "KIKI_RESEARCH_DIAGNOSTICS_V1" or len(data.get("items", [])) > 30:
            raise ValueError("Formato de observaciones no compatible")
    print(json.dumps(evaluate(data), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
