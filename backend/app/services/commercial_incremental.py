"""Field decisions over the existing editor; never a second commercial record."""

from copy import deepcopy
from .documental.storage import digest


def same(a, b):
    if isinstance(a, str) and isinstance(b, str):
        return " ".join(a.split()) == " ".join(b.split())
    return a == b


def compare_fields(current, proposed, approval=None):
    decisions = (approval or {}).get("field_decisions", {})
    result = {}
    for key, proposal in proposed.items():
        old, new = current.get(key), proposal["value"]
        provenance = decisions.get(key, {})
        known = provenance.get("saved_digest") == digest(old)
        if same(old, new):
            operation = "SIN CAMBIOS"
        elif not old:
            operation = "COMPLETAR"
        elif known and provenance.get("origin") in {"DOCUMENTARY", "KIKI_PROVISIONAL"}:
            operation = "ENRIQUECER"
        else:
            operation = "REVISAR"
        rejected = known and provenance.get("rejected_proposal") == digest(proposal)
        result[key] = {
            "operation": "CONSERVAR" if rejected else operation,
            "current": deepcopy(old),
            "proposed": deepcopy(new),
            "evidence_ids": proposal.get("evidence_ids", []),
            "clauses": proposal.get("clauses", []),
            "origin": provenance.get("origin", "UNTRACED") if known else "UNTRACED",
            "requires_explicit_choice": bool(old and not same(old, new)),
            "rejected": rejected,
        }
    return result


def decision_record(current, values, proposals, comparisons):
    result = {}
    for key in set(proposals) | set(values):
        proposal = proposals.get(key)
        saved = values.get(key, current.get(key))
        accepted = (
            proposal is not None
            and key in values
            and not same(values[key], current.get(key))
        )
        origin = "HUMAN_RETAINED" if same(saved, current.get(key)) else "HUMAN_EDITED"
        if accepted:
            factual_ids = proposal.get("evidence_ids", [])
            documentary = any(
                not str(ident).startswith(("api:", "secondary:"))
                for ident in factual_ids
            )
            origin = "DOCUMENTARY" if documentary else "KIKI_PROVISIONAL"
            if not same(saved, proposal["value"]):
                origin = "HUMAN_EDITED_DOCUMENTARY" if documentary else "HUMAN_EDITED"
        result[key] = {
            "before": deepcopy(current.get(key)),
            "saved_digest": digest(saved),
            "origin": origin,
            "rejected_proposal": digest(proposal)
            if proposal and not accepted
            else None,
            "evidence_ids": proposal.get("evidence_ids", []) if accepted else [],
            "operation": comparisons.get(key, {}).get("operation", "REVISAR"),
        }
    return result
