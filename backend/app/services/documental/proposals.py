"""2F adapter: existing AI draft + existing commercial save, local deterministic only.

No provider injection/monkeypatch: the real EcommAiEditor.suggest remains disabled.
Rich proposal metadata lives in the existing draft history, not a second editor DB.
"""

from copy import deepcopy
from datetime import datetime
from sqlalchemy import select
from app.database.models import KikiAiEditorialDraft, EcommApiProductEdit
from app.services.ecomm_ai_editor_service import EcommAiEditor
from app.services.ecomm_api_product_workspace_service import (
    TEXT_LIMITS,
)
from app.services.ecomm_api_product_workspace_service import EcommApiProductWorkspace
from .research import Research, now, fact_digest
from .storage import digest
from .fields import LABELS
from app.core.config import get_settings
from .evidence_ai import MODEL as AI_MODEL, EVENT as AI_EVENT, call_openai, EvidenceAIError

MODEL = "deterministic-reviewed-evidence-v1"
EVENT = "REVIEWED_EVIDENCE_PROPOSAL"
TEXT = {
    "width": "Ancho documentado",
        "height": "Alto documentado",
        "depth": "Profundidad documentada",
    "nutrition.carbohydrates": "Hidratos de carbono",
    "nutrition.sugars": "Azúcares",
    "nutrition.total_fat": "Grasas totales",
    "nutrition.saturated_fat": "Grasas saturadas",
    "nutrition.fiber": "Fibra alimentaria",
    "nutrition.sodium": "Sodio",
    "certification": "Certificación declarada",
    "certification_evidence": "Respaldo documental de certificación",
    "ingredients": "Ingredientes",
    "allergens": "Alérgenos",
    "nutrition.energy": "Energía",
    "nutrition.protein": "Proteínas",
    "net_weight": "Contenido neto",
    "commercial_claim": "Declaración comercial",
    "storage_conditions": "Conservación",
    "characteristics": "Características verificables",
    "formulation": "Formulación",
}


class Proposals:
    research_type = Research
    workspace_type = EcommApiProductWorkspace
    model, event = MODEL, EVENT
    product_prefix = "ECOMM_DOCUMENTAL:"

    def before_generate(self, ident, facts):
        if not facts:
            raise ValueError(
                "Faltan hechos documentales aprobados vigentes; no se inventa una ficha."
            )

    def __init__(self, db, session):
        self.db = db
        self._research = None
        self._session = session
        self.workspace = self.workspace_type(db)

    @property
    def research(self):
        # Context first locks the editorial row, then this existing documentary
        # mutex. Do not acquire Control in the constructor before lock_edit:
        # that reverses the bulk/editor lock order and can deadlock operators.
        if self._research is None:
            self._research = self.research_type(self.db, self._session)
        return self._research

    @research.setter
    def research(self, value):
        self._research = value

    def lock_edit(self, ident):
        # Serialize against existing commercial saves before checking their fields.
        self.db.scalar(
            select(EcommApiProductEdit)
            .where(EcommApiProductEdit.ecomm_id == ident)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    def context(self, ident):
        self.lock_edit(ident)
        item = self.research.dossier(ident)
        edit = self.workspace.get(ident)
        if edit["source_sku_changed"]:
            raise ValueError("La identidad de la ficha es incompatible.")
        authorized = [
            deepcopy(f)
            for f in item.facts
            if f["ecomm_id"] == ident
            and f["state"] == "APPROVED"
            and not self.research.blockers(item, f)
        ]
        for fact in authorized:
            fact.pop("history", None)
        fingerprint = digest(
            {
                "identity": item.identity_digest,
                "facts": sorted(
                    [(f["id"], f["version"], fact_digest(f)) for f in authorized]
                ),
            }
        )
        return edit, item, authorized, fingerprint

    @staticmethod
    def generate_fields(facts):
        by_field, support = {}, {}
        for fact in sorted(facts, key=lambda f: f["id"]):
            prior = by_field.get(fact["field"])
            from document_reader.product_measures import compatible
            if prior and not compatible(fact["field"], prior, fact):
                raise ValueError(
                    "Hechos aprobados contradictorios: resolvé las fuentes antes de generar una propuesta."
                )
            if prior and fact["field"] == "presentation" and prior["value"] != fact["value"]:
                parts = list(dict.fromkeys([*prior["value"].split(" · "), fact["value"]]))
                by_field[fact["field"]] = {**prior, "value":" · ".join(parts)}
            else:
                by_field.setdefault(fact["field"], fact)
            support.setdefault(fact["field"], []).append(fact["id"])
        fields, missing = {}, []

        def add(key, value, keys, clauses=None):
            if isinstance(value, str) and len(value) > TEXT_LIMITS[key]:
                missing.append(
                    f"{key}: el contenido respaldado excede el límite del editor."
                )
                return
            fields[key] = {
                "value": value,
                "evidence_ids": list(dict.fromkeys(
                    ident for key in keys for ident in support[key]
                )),
                "clauses": clauses or ([value] if isinstance(value, str) else []),
            }

        for key in ("brand", "manufacturer", "presentation", "category", "subcategory"):
            if key in by_field:
                if key == "subcategory" and "category" not in by_field:
                    missing.append("Subcategoría: falta categoría validada.")
                    continue
                add(key, by_field[key]["value"], [key])
            else:
                missing.append(f"{LABELS[key]}: sin evidencia aprobada; no se propone.")
        name = by_field.get("product_name")
        presentation = by_field.get("presentation")
        if name and presentation:
            long_title = name["value"] + " · " + presentation["value"]
            add(
                "title", long_title, ["product_name", "presentation"],
                [name["value"], presentation["value"]],
            )
            # Short title is the *documented* product name, not a cut-off of
            # the long title that could lose half a brand, variant or quantity.
            add("short_title", name["value"], ["product_name"], [name["value"]])
            add(
                "seo_title", long_title, ["product_name", "presentation"],
                [name["value"], presentation["value"]],
            )

            # Indexing keywords may only use independently approved identity
            # and taxonomy labels. No AI, inferred search terms, nutrition,
            # health claims or third-party barcode assumptions.
            candidates = ("brand", "product_name", "presentation", "category", "subcategory")
            chosen, seen = [], set()
            for candidate_key in candidates:
                fact = by_field.get(candidate_key)
                if not fact or not isinstance(fact.get("value"), str):
                    continue
                text = " ".join(fact["value"].split())
                token = text.casefold()
                if not text or token in seen:
                    continue
                chosen.append((candidate_key, text))
                seen.add(token)
            if chosen:
                add(
                    "seo_keywords", ", ".join(text for _, text in chosen),
                    [key for key, _ in chosen],
                    [text for _, text in chosen],
                )
        else:
            missing.append(
                "Títulos y palabras clave SEO: falta nombre o presentación con respaldo aprobado."
            )
        rows, keys = [], []
        for key, label in TEXT.items():
            if key not in by_field:
                missing.append(
                    f"{label}: afirmación bloqueada por falta de evidencia aprobada vigente."
                )
                continue
            fact = by_field[key]
            rows.append(
                f"{label}: {fact['value']}"
                + (f" {fact['unit']}" if fact["unit"] else "")
                + (f" ({fact['basis']})" if fact.get("basis") else "")
                + "."
            )
            keys.append(key)
        if rows:
            add("details", "\n".join(rows), keys, rows)
            add(
                "attributes",
                [
                    {
                        "name": TEXT[k],
                        "value": by_field[k]["value"]
                        + (f" {by_field[k]['unit']}" if by_field[k]["unit"] else "")
                        + (f" ({by_field[k]['basis']})" if by_field[k].get("basis") else ""),
                    }
                    for k in keys
                ],
                keys,
            )
        # Even if a manufacturer does not document optional technical claims,
        # the product identity and presentation can support an honest,
        # minimal commercial description. Never fabricate attributes, health
        # benefits, ingredients, a category or an image to fill the rest.
        if name and presentation:
            lead = name["value"] + " · " + presentation["value"] + "."
            add(
                "description",
                "\n".join([lead, *rows]),
                ["product_name", "presentation", *keys],
                [lead, *rows],
            )
            short = [
                lead,
                *[
                    row
                    for row, k in zip(rows, keys)
                    if k in {"ingredients", "allergens"}
                ],
            ]
            for key in ("short_description", "seo_description"):
                add(
                    key,
                    "\n".join(short),
                    [
                        "product_name",
                        "presentation",
                        *[k for k in keys if k in {"ingredients", "allergens"}],
                    ],
                    short,
                )
            if not rows:
                missing.append(
                    "Descripción comercial básica: faltan características documentadas "
                    "para enriquecer el texto sin inventar información."
                )
        missing.extend(
            [
                "Multimedia y fuentes manuales: se conservan exactamente; no se inventan recursos ni derechos.",
                "EAN y notas: no se generan ni se consideran verificados por la IA. Las palabras clave SEO solo provienen de identidad y taxonomía aprobadas.",
            ]
        )
        descriptive = by_field.get("product_description")
        if descriptive:
            paragraph = descriptive["value"]
            add("description", paragraph, ["product_description"], [paragraph])
            short = paragraph.split(". ")[0].rstrip(".") + "."
            if len(short) <= TEXT_LIMITS["short_description"]:
                add("short_description", short, ["product_description"], [short])
            if len(short) <= min(160,TEXT_LIMITS["seo_description"]):
                add("seo_description", short, ["product_description"], [short])
        return fields, missing

    def get_record(self, ident, draft_id):
        record = self.db.get(KikiAiEditorialDraft, draft_id)
        if (
            not record
            or record.product_key != self.product_prefix + ident
            or record.model not in {self.model, AI_MODEL}
            or not record.history
            or record.history[0].get("event") != (
                AI_EVENT if record.model == AI_MODEL else self.event
            )
        ):
            raise ValueError("La propuesta no pertenece a esta variante Ecomm-App.")
        return record

    @staticmethod
    def meta(record):
        return record.history[0]["proposal"]

    def validity(self, record, edit, item, fingerprint):
        meta = self.meta(record)
        reasons = []
        if (
            edit["version"] != meta["workspace_version"]
            or edit["fields"] != meta["base_fields"]
        ):
            reasons.append(
                "La ficha cambió desde la generación. Generá una propuesta nueva."
            )
        if (
            fingerprint != record.source_hash
            or item.identity_digest != meta["identity_hash"]
        ):
            reasons.append(
                "Las evidencias o la identidad cambiaron. Se requiere nueva generación y revisión."
            )
        if record.review_status == "APPLIED":
            reasons.append("La selección ya fue guardada; no puede aplicarse otra vez.")
        taxonomy_pin = meta.get("taxonomy_pin")
        if taxonomy_pin:
            facts = [
                fact for fact in item.facts
                if fact.get("state") == "APPROVED"
                and not self.research.blockers(item, fact)
            ]
            mapping = self.taxonomy_context(edit, item, facts)
            if (
                mapping.get("state") != "APPROVED"
                or digest(mapping.get("record")) != taxonomy_pin
            ):
                reasons.append("La clasificación o su vocabulario cambió; revisá la propuesta nueva.")
        return reasons

    def taxonomy_context(self, edit, item, facts):
        from .taxonomy_catalog import catalog_state
        from .taxonomy_review import inspection_from_context, current_review

        inspected = inspection_from_context(
            item.ecomm_id, item, edit, facts,
            self.research.documents(item.ecomm_id), catalog_state(self.db),
        )
        return current_review(inspected, item.history, "KIKI")

    def taxonomy_fields(self, edit, item, facts, fields):
        """A reviewed internal classification is not a manufacturer assertion."""
        mapping = self.taxonomy_context(edit, item, facts)
        if mapping["state"] != "APPROVED" or not mapping["catalog_bound"]:
            return None
        record = mapping["record"]
        evidence_ids = record.get("evidence_ids") or []
        if not evidence_ids or not set(evidence_ids).issubset({f["id"] for f in facts}):
            return None
        for key in ("category", "subcategory"):
            value = record["target_pair"][key]
            fields[key] = {
                "value": value, "clauses": [value], "evidence_ids": evidence_ids,
                "evidence_kind": "INTERNAL_TAXONOMY_DECISION",
                "taxonomy_revision": record["taxonomy_revision"],
                "taxonomy_reviewer": record["reviewer"],
                "explanation": record["reason"],
            }
        # Do not silently replace the manufacturer's terms in SEO. Such copy
        # remains a separate evidence-backed, field-specific human decision.
        if record["source_pair"] != record["target_pair"]:
            fields.pop("seo_keywords", None)
        return digest(record)

    def serialize(self, record, edit, item, authorized, fingerprint):
        reasons = self.validity(record, edit, item, fingerprint)
        if reasons and record.review_status not in {"APPLIED", "STALE"}:
            record.review_status = "STALE"
            record.history = record.history + [
                {
                    "event": "INVALIDATED",
                    "at": now(),
                    "actor": self.research.actor,
                    "reasons": reasons,
                }
            ]
        meta = self.meta(record)
        # Reuse existing draft DTO; source evidence is approved documental input, not API quantities.
        result = EcommAiEditor._serialize(record, current=not reasons)
        result.update(
            {
                "synthetic_only": all(
                    f["provenance"].startswith("fixture://")
                    for f in record.source_facts
                ),
                "isolated_only": self.research.isolated_only,
                "internal_only": True,
                "generator": record.model,
                "provider_usage": meta.get("provider_usage"),
                "ecomm_id": item.ecomm_id,
                "workspace_version": meta["workspace_version"],
                "revision": len(record.history),
                "fields": meta["fields"],
                "base_fields": meta["base_fields"],
                "missing": meta["missing"],
                "decisions": meta.get("decisions", {}),
                "blockers": reasons,
                "state": record.review_status,
                "history": record.history,
                "authorized_facts": authorized,
                "saved_to_product_fields": record.review_status == "APPLIED",
                "review_status": record.review_status,
            }
        )
        from .completion import proposal_completion

        result["completion"] = proposal_completion(
            meta["fields"], edit["fields"], meta.get("decisions", {}),
            authorized, current=not reasons,
            applied=record.review_status == "APPLIED",
        )
        self.db.commit()
        return result

    def latest(self, ident):
        edit, item, facts, fingerprint = self.context(ident)
        record = self.db.scalars(
            select(KikiAiEditorialDraft)
            .where(
                KikiAiEditorialDraft.product_key == self.product_prefix + ident,
                KikiAiEditorialDraft.model.in_((self.model, AI_MODEL)),
            )
            .order_by(KikiAiEditorialDraft.id.desc())
        ).first()
        if not record:
            self.db.commit()
            from .completion import proposal_completion

            return {
                "available": False,
                "synthetic_only": all(
                    f["provenance"].startswith("fixture://") for f in facts
                ),
                "isolated_only": self.research.isolated_only,
                "internal_only": True,
                "ecomm_id": ident,
                "external_writes_enabled": False,
                "authorized_facts": facts,
                "completion": proposal_completion(
                    {}, edit["fields"], {}, facts, current=True
                ),
            }
        return self.serialize(record, edit, item, facts, fingerprint)

    def generate(
        self, ident, expected_version, *, only_missing=False, batch_reference=None
    ):
        edit, item, facts, fingerprint = self.context(ident)
        self.before_generate(ident, facts)
        if edit["version"] != expected_version:
            raise ValueError(
                "La ficha cambió. Recuperá la versión nueva antes de generar."
            )
        fields, missing = self.generate_fields(facts)
        taxonomy_pin = self.taxonomy_fields(edit, item, facts, fields)
        if taxonomy_pin and "seo_keywords" not in fields:
            missing.append("seo_keywords: revisar palabras clave de la clasificación interna sin agregar afirmaciones no documentadas.")
        if only_missing:
            fields = {
                key: value
                for key, value in fields.items()
                if not edit["fields"].get(key)
            }
            if not fields:
                raise ValueError(
                    "No hay campos incompletos que puedan recibir una propuesta respaldada."
                )
        meta = {
            "workspace_version": edit["version"],
            "identity_hash": item.identity_digest,
            "base_fields": edit["fields"],
            "fields": fields,
            "missing": missing,
            "decisions": {},
            **({"taxonomy_pin": taxonomy_pin} if taxonomy_pin else {}),
        }
        record = KikiAiEditorialDraft(
            product_key=self.product_prefix + ident,
            source_hash=fingerprint,
            original_name=item.identity["name"],
            source_facts=facts,
            model=self.model,
            title=fields.get("title", {}).get("value", ""),
            description=fields.get("description", {}).get("value", ""),
            questions=missing[:3],
            review_status="PENDING_REVIEW",
            history=[
                {
                    "event": self.event,
                    "at": now(),
                    "actor": self.research.actor,
                    "proposal": meta,
                    **({"batch_reference": batch_reference} if batch_reference else {}),
                    "quality_warnings": [
                        "Redacción determinista desde hechos de documentos locales revisados; sin consumo OpenAI. La aprobación por campo no certifica derechos multimedia ni autoriza publicaciones."
                        if any(
                            not f["provenance"].startswith("fixture://") for f in facts
                        )
                        else "Demostración determinista con documentos sintéticos; no es IA ni investigación oficial."
                    ],
                }
            ],
        )
        self.db.add(record)
        self.db.flush()
        return self.serialize(record, edit, item, facts, fingerprint)

    def generate_ai(self, ident, expected_version, *, commercial_flow=False):
        """One paid request at operator click, never a product or channel write.

        The existing 10/day Ecomm AI quota is shared. If the input changes while
        OpenAI responds, discard its output and retain the intact source/editor.
        """
        settings = get_settings()
        allowed = (
            settings.kiki_v2_ai_generation_enabled and settings.kiki_ai_enabled
            and settings.kiki_document_workspace_enabled
        ) if commercial_flow else (
            settings.kiki_document_ai_generation_enabled
            and ident == settings.kiki_document_ai_pilot_id
        )
        if not (allowed and settings.kiki_ai_api_key.strip()):
            raise ValueError(
                "IA documental no habilitada para esta variante o falta conexión OpenAI."
            )
        edit, item, facts, fingerprint = self.context(ident)
        self.before_generate(ident, facts)
        if (
            edit["version"] != expected_version
            or any(f.get("provenance", "").startswith("fixture://") for f in facts)
        ):
            raise ValueError("La ficha cambió o la fuente no es auténtica. No se consultó IA.")
        existing = self.db.scalars(
            select(KikiAiEditorialDraft).where(
                KikiAiEditorialDraft.product_key == self.product_prefix + ident,
                KikiAiEditorialDraft.model == AI_MODEL,
                KikiAiEditorialDraft.source_hash == fingerprint,
            ).order_by(KikiAiEditorialDraft.id.desc())
        ).first()
        if (
            existing and existing.history
            and existing.history[0].get("proposal", {}).get("workspace_version") == expected_version
            and existing.review_status in {"PENDING_REVIEW", "REVIEWED"}
        ):
            return self.serialize(existing, edit, item, facts, fingerprint)
        baseline, missing = self.generate_fields(facts)
        # Release the editor lock before making a network call. Quota is
        # reserved and committed first, with no automatic retries.
        reservation = EcommAiEditor(self.db)._reserve(ident, prevent_uncertain_repeat=True)
        try:
            # context() has just checked state, citation, identity, source,
            # conflicts and expiry. Never take a client-provided verified flag.
            generated, usage = call_openai([{**f, "verified": True} for f in facts], settings.kiki_ai_model, settings.kiki_ai_api_key)
        except EvidenceAIError as exc:
            # Keep the precise, non-sensitive failure category in the existing
            # 32-character status field. No model text or API key is logged.
            reservation.status = exc.code[:32]
            self.db.commit()
            raise
        edit2, item2, facts2, fingerprint2 = self.context(ident)
        if edit2["version"] != expected_version or fingerprint2 != fingerprint or edit2["fields"] != edit["fields"]:
            reservation.status = "STALE"
            self.db.commit()
            raise ValueError("La ficha o evidencia cambió durante la llamada IA; no se guardó la propuesta.")
        proposed = {**baseline, **generated}
        missing = list(missing) + [
            "La IA no acredita licencias, fabricante, EAN ni taxonomía sin hechos revisados.",
            "La revisión humana por campo y el guardado explícito siguen siendo obligatorios.",
        ]
        meta = {
            "workspace_version": edit2["version"],
            "identity_hash": item2.identity_digest,
            "base_fields": edit2["fields"],
            "fields": proposed,
            "missing": missing,
            "decisions": {},
            "provider_usage": usage,
            "ai_fields": sorted(generated),
        }
        record = KikiAiEditorialDraft(
            product_key=self.product_prefix + ident,
            source_hash=fingerprint2,
            original_name=item2.identity["name"],
            source_facts=facts2,
            model=AI_MODEL,
            title=proposed.get("title", {}).get("value", ""),
            description=proposed.get("description", {}).get("value", ""),
            questions=missing[:3],
            review_status="PENDING_REVIEW",
            history=[{
                "event": AI_EVENT, "at": now(), "actor": self.research.actor,
                "proposal": meta,
                "quality_warnings": [
                    "Generación OpenAI limitada a hechos aprobados y vocabulario factual. "
                    "No certifica la semántica, exige revisión humana antes de usar el borrador."
                ],
            }],
        )
        self.db.add(record)
        self.db.flush()
        reservation.status = "COMPLETED"
        return self.serialize(record, edit2, item2, facts2, fingerprint2)

    @staticmethod
    def validate_edit(key, value, proposed):
        original = proposed["value"]
        if value == original:
            return
        if (
            not isinstance(value, str)
            or not isinstance(original, str)
            or not value.strip()
        ):
            raise ValueError(
                "La edición debe conservar un valor explícitamente respaldado."
            )
        if key in {"title", "short_title", "seo_title"}:
            parts = value.split(" · ")
        elif key in {"description", "short_description", "details", "seo_description"}:
            parts = value.splitlines()
        else:
            parts = [value]
        if (
            not parts
            or any(part not in proposed["clauses"] for part in parts)
            or len(set(parts)) != len(parts)
        ):
            raise ValueError(
                "Texto sin respaldo: sólo se permite quitar o reordenar frases completas documentadas. Agregar hechos requiere evidencia nueva."
            )
        if len(value) > TEXT_LIMITS[key]:
            raise ValueError("El texto excede el límite del editor.")

    def review(self, ident, draft_id, revision, decisions):
        edit, item, facts, fingerprint = self.context(ident)
        record = self.get_record(ident, draft_id)
        reasons = self.validity(record, edit, item, fingerprint)
        if (
            reasons
            or record.review_status == "STALE"
            or len(record.history) != revision
        ):
            raise ValueError(
                "Propuesta desactualizada o revisada en otra sesión. "
                + " ".join(reasons)
            )
        meta = deepcopy(self.meta(record))
        if not decisions or set(decisions) - set(meta["fields"]):
            raise ValueError("La selección contiene campos no propuestos.")
        for key, decision in decisions.items():
            if decision["decision"] == "ACCEPTED":
                self.validate_edit(key, decision["value"], meta["fields"][key])
        meta["decisions"] = deepcopy(decisions)
        history = deepcopy(record.history)
        history[0]["proposal"] = meta
        history.append(
            {
                "event": "FIELD_REVIEW",
                "at": now(),
                "actor": self.research.actor,
                "decisions": deepcopy(decisions),
            }
        )
        record.history = history
        record.review_status = "REVIEWED"
        return self.serialize(record, edit, item, facts, fingerprint)

    def apply(self, ident, draft_id, revision, body):
        edit, item, _facts, fingerprint = self.context(ident)
        record = self.get_record(ident, draft_id)
        reasons = self.validity(record, edit, item, fingerprint)
        if (
            reasons
            or record.review_status != "REVIEWED"
            or len(record.history) != revision
        ):
            raise ValueError(
                "Aplicación bloqueada: propuesta desactualizada o sin revisión vigente. "
                + " ".join(reasons)
            )
        meta = self.meta(record)
        merged = deepcopy(edit["fields"])
        selected = {}
        for key, decision in meta["decisions"].items():
            if decision["decision"] == "ACCEPTED":
                self.validate_edit(key, decision["value"], meta["fields"][key])
                merged[key] = decision["value"]
                selected[key] = decision["value"]
        if (
            not selected
            or body.expected_version != meta["workspace_version"]
            or body.status != "DRAFT"
            or body.fields.model_dump() != merged
        ):
            raise ValueError(
                "El guardado debe contener sólo la selección revisada sobre la misma versión, como borrador."
            )
        self.mark_applied(record, edit, selected)
        # Existing service performs validation, CAS, history and the single commercial commit.
        result = self.workspace.save(ident, merged, "DRAFT", body.expected_version)
        self.db.commit()  # also covers existing editor's unchanged-fields no-op
        return result

    def mark_applied(self, record, edit, selected):
        """Shared audit transition after validated field review, before editor CAS."""
        if record.review_status != "REVIEWED":
            raise ValueError("La propuesta requiere revisión antes de guardarse")
        record.review_status = "APPLIED"
        record.reviewed_at = datetime.fromisoformat(now())
        record.review_note = (
            "Selección individual guardada mediante el editor versionado existente."
        )
        record.history = record.history + [
            {
                "event": "APPLIED_VIA_WORKSPACE",
                "at": now(),
                "actor": self.research.actor,
                "workspace_version_before": edit["version"],
                "selected_fields": list(selected),
            }
        ]
