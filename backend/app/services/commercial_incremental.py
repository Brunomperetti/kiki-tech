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


def decision_record(current, values, proposals, comparisons, *, prior_approval=None, saved_fields=None):
    prior = (prior_approval or {}).get("field_decisions", {})
    final = {**current, **values} if saved_fields is None else saved_fields
    # Preserve historical decisions only while the exact saved value survives.
    # This is provenance, not authorization to reuse a revoked fact.
    result = {
        key: deepcopy(record)
        for key, record in prior.items()
        if record.get("saved_digest") == digest(current.get(key))
        and record.get("saved_digest") == digest(final.get(key))
    }
    for key in set(proposals) | set(values):
        proposal = proposals.get(key)
        saved = final.get(key)
        if key in result and same(saved, current.get(key)):
            # An unrelated edit must not erase a retained proposal or the
            # provenance of already accepted text. A newly rejected proposal
            # replaces only the rejection marker, not the origin of that text.
            if proposal is not None and not same(saved, proposal["value"]):
                result[key]["rejected_proposal"] = digest(proposal)
            continue
        accepted = (
            proposal is not None
            and key in values
            and not same(values[key], current.get(key))
        )
        origin = "HUMAN_RETAINED" if same(saved, current.get(key)) else "HUMAN_EDITED"
        if accepted:
            factual_ids = proposal.get("evidence_ids", [])
            documentary = any(
                not str(ident).startswith(("api:", "secondary:", "web:"))
                for ident in factual_ids
            )
            web_cited = any(str(ident).startswith("web:") for ident in factual_ids)
            origin = "DOCUMENTARY" if documentary else "WEB_CITED_HUMAN_REVIEWED" if web_cited else "KIKI_PROVISIONAL"
            if not same(saved, proposal["value"]):
                origin = "HUMAN_EDITED_DOCUMENTARY" if documentary else "WEB_CITED_HUMAN_REVIEWED" if web_cited else "HUMAN_EDITED"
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
