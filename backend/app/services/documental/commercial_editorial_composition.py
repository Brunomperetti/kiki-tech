"""Extractive commercial layout from safe candidates, no invention or paid I/O."""
from copy import deepcopy
from . import commercial_claims as claims


def compose(fields):
    """Keep existing useful copy; join independent supported passages if missing."""
    from .commercial_enrichment import commercial_title
    for key in ("title", "short_title", "seo_title"):
        if key in fields:
            row = fields[key]
            value = commercial_title(row["value"], None)
            if value != row["value"]:
                row.update(original_value=row["value"], value=value, clauses=[value], editorial_formatting="CASE_ONLY")
    if fields.get("description"):
        return
    pieces, bases = [], []
    for name in ("short_description", "details", "presentation"):
        row = fields.get(name)
        if not row:
            continue
        for fragment in claims.split(row["value"], name):
            if not claims.separate(fragment, name, row.get("citations", []))[2] and claims.key(fragment) not in {claims.key(p) for p in pieces}:
                pieces.append(fragment)
                bases.append(row)
    if len(pieces) < 2:
        return  # A title or a lone detail is not a long description.
    from app.services.ecomm_api_product_workspace_service import TEXT_LIMITS
    value = "\n\n".join(pieces)
    if len(value) > TEXT_LIMITS["description"]:
        return
    field = deepcopy(bases[0])
    field.update(value=value, clauses=pieces, fragments=[{"text": p, "citations": b.get("citations", []), "verified": False} for p, b in zip(pieces, bases)],
        citations=list(dict.fromkeys(u for b in bases for u in b.get("citations", []))),
        evidence_ids=list(dict.fromkeys(i for b in bases for i in b.get("evidence_ids", []))),
        reference_matches=[r for b in bases for r in b.get("reference_matches", [])],
        derived_from_fields=[k for k in ("short_description", "details", "presentation") if k in fields],
        editorial_composition="DETERMINISTIC_EXTRACTIVE",
        citation_kind="SEARCH_SOURCE_REFERENCE" if any(b.get("citations") for b in bases) else "CATALOG_CONTEXT", verified=False)
    fields["description"] = field
