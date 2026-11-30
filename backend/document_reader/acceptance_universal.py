"""Reproducible offline acceptance using the original supplied by the user.

No catalogue, provider, credential, database or network access. Document rows
are candidates only; these SKU labels never become fabricated Ecomm IDs.
Run in the isolated reader/test container with the original mounted read-only.
"""

import base64
from hashlib import sha256
import json
from pathlib import Path
import sys
from .parser import parse

SHA256 = "bd99c29548cbf683e57b1fd6f2973f37ccef76477e2f6bc45379017a63599291"
SOURCE = "https://descargas.hileret.com.ar/Hileret/Folleto%20Ventas%20Hileret%2017x25_400s.pdf"


def evaluate(path):
    raw = Path(path).read_bytes()
    if sha256(raw).hexdigest() != SHA256:
        raise ValueError(
            "El original no coincide con el documento auténtico autorizado"
        )
    cases = []
    for sku, selector in [
        (
            "6305",
            {
                "ean": "7790490998064",
                "name": "Hileret Forte 100 sobres",
                "brand": "Hileret",
                "presentation": "100 sobres",
            },
        ),
        (
            "603",
            {
                "name": "Hileret Clásico líquido 250 ml",
                "brand": "Hileret",
                "presentation": "250 ml",
            },
        ),
    ]:
        doc = parse(
            "hileret.pdf",
            "application/pdf",
            base64.b64encode(raw).decode(),
            product_selector=selector,
        )
        cases.append(
            {
                "sku_supplied_by_user": sku,
                "ecomm_id": None,
                "requested_identity": selector,
                "document_identity": doc["identity"],
                "claims": doc["claims"],
                "state": "IDENTITY_CONFLICT_FORTE_VS_CLASICO"
                if sku == "6305"
                else "DOCUMENT_CANDIDATE_REPEATED_CODE_REQUIRES_VARIANT_REVIEW",
                "approved_facts": 0,
                "commercial_fiche_saved": False,
                "pending": [
                    "Identidad auténtica de la variante API y cantidad comercial",
                    "Revisión humana del original y sus citas",
                    "Composición y certificaciones específicas",
                    "Permisos multimedia",
                ],
            }
        )
    for sku, name, code in [
        ("1098", "Barra de chocolate 80 % Dr Cacao", "606110439800"),
        ("100000999", "Aceite de oliva Laur Clásico Bag in Box 5 litros", None),
    ]:
        cases.append(
            {
                "sku_supplied_by_user": sku,
                "name_supplied_by_user": name,
                "code_supplied_by_user": code,
                "ecomm_id": None,
                "state": "NO_AUTHENTIC_LOCAL_DOCUMENT_EXTERNAL_NETWORK_RESTRICTED",
                "approved_facts": 0,
                "commercial_fiche_saved": False,
                "claims": [],
            }
        )
    return {
        "mode": "OFFLINE_AUTHENTIC_DOCUMENT_ONLY",
        "source": {
            "sha256": SHA256,
            "size": len(raw),
            "reference_url": SOURCE,
            "provenance": "Original facilitado por el usuario; procedencia declarada oficial, sin nueva descarga ni verificación de dominio",
            "freshness": "Fecha de publicación/vigencia desconocida; no demuestra catálogo actual",
        },
        "network_calls": 0,
        "external_writes": 0,
        "automatic_approvals": 0,
        "coverage": {
            "requested_cases": 4,
            "document_rows_recovered": 2,
            "identity_conflicts": 1,
            "authenticated_catalogue_variants": 0,
            "commercial_cards_approved": 0,
        },
        "cases": cases,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(sys.argv[1]), ensure_ascii=False, indent=2))
