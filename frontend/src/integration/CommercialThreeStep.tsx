import { CommercialWebResearch, type WebResearch } from "./CommercialWebResearch";
import { CommercialResearchDiagnostics, type ResearchDiagnostics } from "./CommercialResearchDiagnostics";
import { CommercialSourceBatchAccess } from "./CommercialSourceBatchAccess";
import { CommercialDocumentTools } from "./CommercialDocumentTools";
import {
  CommercialSourceAccess,
  type SourcePolicy,
  type SourceReference,
} from "./CommercialSourceAccess";
import { useEffect, useRef, useState } from "react";
import { CatalogError, request } from "./catalog-adapter";
import "./commercial-three-step.css";
import { CommercialResourceReview } from "./CommercialResourceReview";
import type { EcommEditableFields } from "../types/ecomm-app";

const root = "/api/ecomm-app/workspace/commercial-flow";
type Job = {
  research_provider?: string;
  openai_pilot?: { version: number; max_items: number };
  research_diagnostics?: ResearchDiagnostics;
  id: string;
  revision: number;
  background_available: boolean;
  items: { state: string; ecomm_id: string }[];
  commercial_flow: {
    simple?: boolean;
    paused: boolean;
    send_batch?: { state: string };
  };
};
type Card = {
  web_research?: WebResearch;
  ecomm_id: string;
  fingerprint: string;
  approved: boolean;
  approval_changed_fields?: string[] | null;
  workspace_version: number;
  identity: {
    product_name: string;
    variant_description: string;
    sku: string;
    stock_at_capture?: number | null;
    captured_at?: string;
  };
  fields: EcommEditableFields;
  current: EcommEditableFields;
  changes: Record<string, { value: unknown }>;
  field_comparisons?: Record<string, {operation: string; origin?: string; current: unknown; proposed: unknown; evidence_ids: string[]; requires_explicit_choice: boolean; rejected: boolean}>;
  missing_fields: string[];
  editorial_warnings?: Array<{field: string; reason: string}>;
  category_options: { id: number; name: string; parent: number | null }[];
  category_suggestion_ids: number[];
  tag_suggestion?: string;
  existing_channel_link?: boolean;
  category_editorial_suggestion?: boolean;
  research_links?: { url: string; title: string; kind: string }[];
  media_candidates?: { url: string; kind: string; authorization: string; source_url?: string; identity_status?: string; discovery_status?: string }[];
  copy_suggestion?: {
    id: number;
    revision: number;
    fields: Record<string, { value: string; evidence_ids: string[] }>;
    usage?: { model: string };
  };
  source_comparison?: {
    documents: number;
    contradictions: number;
    excluded?: { field: string; document_id: string; reasons: string[] }[];
    fields: {
      field: string;
      state: string;
      sources: {
        value: string;
        unit?: string;
        url: string;
        quote: string;
        location: string;
        document_id: string;
      }[];
    }[];
  };
  completion?: { total_fields: number };
  send_media_fields: string[];
  send_fields: string[];
  pending_send: string[];
  blockers: string[];
  research_error?: string;
  research_warnings?: { url: string; reason: string }[];
  identity_candidates?: {
    document_id: string;
    source_name: string;
    document_name: string;
    source_presentation: string;
    document_presentation: string;
    ean_coincides: boolean;
  }[];
  source_choices?: {
    document_id: string;
    title: string;
    url: string;
    changes: Record<string, { value: unknown }>;
    rejected_fact_ids: string[];
  }[];
  source_notice: string;
  source_access_candidates?: SourceReference[];
  citations: {
    id: string;
    field: string;
    value: string;
    quote: string;
    location: string;
    url?: string;
    source_pending: boolean;
    secondary?: boolean;
  }[];
};
type Receipt = {
  id: number;
  ecomm_id: string;
  state: string;
  operation: string;
  catalog_detail_updated?: boolean;
  catalog_detail_notice?: string;
  tag_review?: {state:string;proposed:string};
  projection_gaps?: {field:string;value:string;reason:string}[];
  result_state?: string;
  remote_visibility?: string;
  result_visibility?: string;
  verification?: {state: string; mismatches: string[]; missing_fields?:string[]; visibility?: string; actual?: {visibility?:string}};
  target_snapshot?: Record<string, unknown>;
  target_product_id?: string;
  product_admin_url?: string;
  blockers?: string[];
  reason?: string;
  pending_operations?: unknown[];
  field_plan?: {
    product: Record<string, unknown>;
    variant?: Record<string, unknown>;
    missing_optional?: string[];
  };
  payload_preview?: unknown;
};
const names: Record<string, string> = {
  product_name: "Nombre del producto",
  characteristics: "Características",
  storage_conditions: "Conservación",
  title: "Título",
  short_title: "Título corto",
  description: "Descripción",
  short_description: "Descripción corta",
  brand: "Marca",
  manufacturer: "Fabricante",
  presentation: "Presentación",
  details: "Características",
  category: "Categoría",
  subcategory: "Subcategoría",
  seo_title: "Título SEO",
  seo_description: "Descripción SEO",
  seo_keywords: "Palabras clave",
  attributes: "Atributos",
  media: "Imágenes y videos",
};
const statuses: Record<string, string> = {
  SUCCEEDED_VERIFIED: "Enviado y verificado · oculto",
  PENDING_VERIFICATION: "Enviado · lectura pendiente, no repetir",
  MISMATCH: "Contenido remoto diferente: revisar, no repetir",
  SUCCEEDED: "Enviado · verificación no registrada",
  PARTIAL: "Envío parcial",
  UNKNOWN: "Resultado incierto: no repetir",
  RUNNING: "Enviando",
  FAILED: "Rechazo confirmado",
  PREVIEW: "Listo para enviar",
  BLOCKED: "Requiere atención",
};

function defaultFields(row: Card, changes = row.changes): Record<string, unknown> {
  return Object.fromEntries(Object.entries(changes).filter(([key]) => !row.current[key as keyof EcommEditableFields]).map(([key, value]) => [key, value.value]));
}
function previewValue(value: unknown): string {
  if (typeof value === "string") return value.replace(/<br\s*\/?>/gi, "\n").replace(/&lt;/g,"<").replace(/&gt;/g,">").replace(/&quot;/g,'"').replace(/&#x27;/g,"'").replace(/&amp;/g,"&");
  if (Array.isArray(value)) return value.map(v => typeof v === "object" && v ? ("sku" in v ? `SKU: ${v.sku} · GTIN: ${v.barcode || "Pendiente"}` : JSON.stringify(v)) : String(v)).join(", ");
  if (value && typeof value === "object") return String((value as {es?: string}).es ?? JSON.stringify(value));
  return value == null ? "Se conserva" : String(value);
}

export function CommercialThreeStep({
  ids,
  csrf,
  disabled,
  launch = 0,
  onRefresh,
}: {
  ids: Set<string>;
  csrf: string;
  disabled: boolean;
  launch?: number;
  onRefresh: () => void;
}) {
  const [job, setJob] = useState<Job>();
  const [cards, setCards] = useState<Card[]>([]);
  const [researchProvider, setResearchProvider] = useState("OPENAI_WEB_SEARCH");
  const [researchOptions, setResearchOptions] = useState<{ editorial_daily_limit?: number; editorial_max_output_tokens?: number; estimated_cost_usd?: string | null; openai_available: boolean; model: string; pilot: { version: number; max_items: number }; daily_responses: number; max_tool_calls: number; max_output_tokens: number; pricing_configured: boolean }>();
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [tagChoices, setTagChoices] = useState<Set<string>>(new Set());
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [edits, setEdits] = useState<Record<string, Record<string, unknown>>>(
    {},
  );
  const [editing, setEditing] = useState<Set<string>>(new Set());
  const [copyAvailable, setCopyAvailable] = useState(false);
  const [preferredSources, setPreferredSources] = useState<
    Record<string, string>
  >({});
  const [sourcePolicies, setSourcePolicies] = useState<SourcePolicy[]>([]);
  const [copyUsed, setCopyUsed] = useState<
    Record<string, { id: number; revision: number }>
  >({});
  const [categories, setCategories] = useState<Record<string, number[]>>({});
  const [selected, setSelected] = useState<string[]>([]);
  const [preview, setPreview] = useState<{
    items: Receipt[];
    blocked: Receipt[];
    fingerprint: string;
  }>();
  const [receipts, setReceipts] = useState<Receipt[]>([]);
  const alive = useRef(true),
    polling = useRef(false),
    dirty = useRef(false);
  const categoryTouched = useRef(new Set<string>());
  const requestKey = useRef<{ selection: string; key: string }>();
  const completed =
    !!job && !job.items.some((r) => ["PENDING", "RUNNING"].includes(r.state));
  // An explicitly paused research lot has no running worker. Keep its durable
  // history intact, but allow a separate confirmed request if no send exists.
  const pausedResearchOnly = !!job?.commercial_flow.paused &&
    !job.commercial_flow.send_batch && !job.items.some(r => r.state === "RUNNING");
  const blocksNewResearch = !!job && !completed && !pausedResearchOnly;
  async function api(path: string, body?: unknown) {
    const response = await request(
      path,
      body === undefined
        ? {}
        : {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-CSRF-Token": csrf,
            },
            body: JSON.stringify(body),
          },
    );
    const data = await response.json();
    if (!response.ok)
      throw new Error(
        typeof data.detail === "string"
          ? data.detail
          : "No se completó la operación. Revisá el resultado antes de repetir.",
      );
    return data;
  }
  async function loadCards(current: Job) {
    const data = await api(`${root}/${current.id}/cards`);
    if (!alive.current) return;
    setCards(data.items);
    setCopyAvailable(data.copy_available === true);
    setSourcePolicies(data.source_access_policies || []);
    setJob(data.job);
    setCategories((old) =>
      Object.fromEntries(
        (data.items as Card[]).map((r) => [
          r.ecomm_id,
          categoryTouched.current.has(r.ecomm_id)
            ? old[r.ecomm_id] || []
            : r.fields.tiendanube?.categories
              ? r.fields.tiendanube.categories.split(",").map(Number)
              : r.approved
                ? []
                : r.category_suggestion_ids,
        ]),
      ),
    );
    setSelected(
      (data.items as Card[]).filter((r) => r.approved).map((r) => r.ecomm_id),
    );
    if (data.job.commercial_flow.send_batch) {
      const review = await api(`${root}/${current.id}/review`);
      if (alive.current)
        setReceipts(
          review.items.flatMap(
            (r: { submissions?: Receipt[] }) =>
              r.submissions?.slice(0, 1) || [],
          ),
        );
    }
  }
  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      if (alive.current) {setError((e as Error).message);setMessage("");}
    } finally {
      if (alive.current) setBusy(false);
    }
  }
  useEffect(() => {
    alive.current = true;
    void api(`${root}/research-options`).then(data => { if (alive.current) { setResearchOptions(data); setResearchProvider(data.default); } }).catch(() => { /* Older/demo backends do not expose paid research. */ });
    void api(root)
      .then(async (data) => {
        const previous = (data.items as Job[]).find(
          (r) =>
            r.commercial_flow.simple &&
            (!ids.size ||
              (r.items.length === ids.size &&
                r.items.every((v) => ids.has(v.ecomm_id)))),
        );
        if (previous && alive.current) {
          setJob(previous);
          await loadCards(previous);
        }
      })
      .catch((e) => {
        if (alive.current) setError(e.message);
      });
    const warn = (e: BeforeUnloadEvent) => {
      if (dirty.current) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", warn);
    return () => {
      alive.current = false;
      window.removeEventListener("beforeunload", warn);
    };
  }, []);
  useEffect(() => {
    if (launch)
      document
        .getElementById("commercial-three-step")
        ?.scrollIntoView({ block: "start" });
  }, [launch]);
  useEffect(() => {
    if (
      !job ||
      job.commercial_flow.paused ||
      (completed && job.commercial_flow.send_batch?.state !== "QUEUED")
    )
      return;
    const timer = window.setInterval(async () => {
      if (polling.current || busy || dirty.current) return;
      polling.current = true;
      try {
        let next = (await api(`${root}/${job.id}`)) as Job;
        if (!next.background_available && !next.commercial_flow.paused) {
          const action =
            next.commercial_flow.send_batch?.state === "QUEUED"
              ? "dispatch"
              : next.items.some((r) => ["PENDING", "RUNNING"].includes(r.state))
                ? "step"
                : null;
          if (action)
            next = await api(`${root}/${job.id}/control/${action}`, {
              expected_revision: next.revision,
              confirm: true,
            });
        }
        if (!alive.current) return;
        setJob(next);
        if (!next.items.some((r) => ["PENDING", "RUNNING"].includes(r.state))) {
          await loadCards(next);
        }
      } catch (e) {
        if (alive.current) setError((e as Error).message);
      } finally {
        polling.current = false;
      }
    }, 1500);
    return () => window.clearInterval(timer);
  }, [job?.id, job?.revision, completed, busy]);
  async function complete() {
    if (
      dirty.current &&
      !window.confirm(
        "Hay ediciones sin aprobar. ¿Descartarlas y completar la nueva selección?",
      )
    )
      return;
    const selection = [...ids].sort().join(",");
    if (requestKey.current?.selection !== selection)
      requestKey.current = { selection, key: crypto.randomUUID() };
    // Read existing real categories, refreshing only if the capture expired.
    // This is a Tiendanube read; failure must not block completing content.
    try {
      const path = "/api/ecomm-app/workspace/channels/tn/submissions/options";
      try {
        await request(path + "/current");
      } catch (error) {
        if (
          !(error instanceof CatalogError) ||
          ![404, 409].includes(error.status)
        ) {
          throw error;
        }
        await request(path + "/refresh", {
          method: "POST",
          headers: { "X-CSRF-Token": csrf },
        });
      }
    } catch {
      // No category assignment without a verified current capture.
    }
    const data = await api(root, {
      request_key: requestKey.current.key,
      research_provider: researchProvider,
      ecomm_ids: [...ids],
      background: true,
      simple: true,
      confirm: true,
    });
    requestKey.current = undefined;
    categoryTouched.current.clear();
    setJob(data);
    setConfirm(false);
    setCopyUsed({});
    setPreferredSources({});
    setEditing(new Set());
    setEdits({});
    dirty.current = false;
    setPreview(undefined);
    setReceipts([]);
    setMessage("");
    await loadCards(data);
  }
  async function approve(chosen: Card[]) {
    if (
      !job ||
      !chosen.length ||
      !window.confirm(
        `¿Aprobar ${chosen.length} fichas con los datos, fuentes y citas mostrados? Confirmás las correspondencias nominales mostradas y el rechazo de datos alternativos incompatibles si elegiste una fuente. Se guardarán como borradores; no se otorgan permisos multimedia ni se publica.`,
      )
    )
      return;
    const result = await api(`${root}/${job.id}/cards/approve`, {
      confirm: true,
      items: chosen.map((r) => ({
        ecomm_id: r.ecomm_id,
        expected_fingerprint: r.fingerprint,
        accept_identity_candidates: !!r.identity_candidates?.length,
        preferred_source_id: preferredSources[r.ecomm_id],
        copy_id: copyUsed[r.ecomm_id]?.id,
        copy_revision: copyUsed[r.ecomm_id]?.revision,
        fields:
          edits[r.ecomm_id] ||
          defaultFields(r),
        category_ids:
          categoryTouched.current.has(r.ecomm_id) ||
          (!r.approved && !r.current.tiendanube?.categories)
            ? categories[r.ecomm_id] || []
            : undefined,
        include_suggested_tags: tagChoices.has(r.ecomm_id),
        reason:
          "Revisé la ficha visual, la identidad, las fuentes, las citas y los tags sugeridos y las mejoras seleccionadas; apruebo únicamente estos datos para el borrador comercial.",
      })),
    });
    const failures = result.items.filter(
      (r: { state: string }) => r.state === "CONFLICT",
    );
    const savedIds = new Set<string>(
      result.items
        .filter((r: { state: string }) => r.state === "SAVED_DRAFT")
        .map((r: { ecomm_id: string }) => r.ecomm_id),
    );
    setTagChoices(old => new Set([...old].filter(id => !savedIds.has(id))));
    setCopyUsed((old) =>
      Object.fromEntries(
        Object.entries(old).filter(([id]) => !savedIds.has(id)),
      ),
    );
    setPreferredSources((old) =>
      Object.fromEntries(
        Object.entries(old).filter(([id]) => !savedIds.has(id)),
      ),
    );
    const retained = Object.fromEntries(
      Object.entries(edits).filter(([id]) => !savedIds.has(id)),
    );
    setEditing((old) => new Set([...old].filter((id) => !savedIds.has(id))));
    setEdits(retained);
    categoryTouched.current = new Set(
      [...categoryTouched.current].filter((id) => !savedIds.has(id)),
    );
    dirty.current =
      Object.keys(retained).length > 0 || categoryTouched.current.size > 0;
    setPreview(undefined);
    await loadCards(job);
    setMessage(
      `${result.items.length - failures.length} fichas aprobadas y guardadas. ${result.items.filter((r: { values_retained?: boolean }) => r.values_retained).length} conservaron sus valores anteriores, sin cambios comerciales.`,
    );
    if (failures.length)
      setError(
        failures
          .map(
            (r: { ecomm_id: string; reason: string }) =>
              `${r.ecomm_id}: ${r.reason}`,
          )
          .join(" · "),
      );
  }
  async function improveCopy(rows: Card[]) {
    if (
      !job ||
      !rows.length ||
      !window.confirm(
        `¿Mejorar la redacción de ${rows.length} fichas usando sólo hechos documentales aprobados? Se aplica la cuota IA existente; no se guarda ni se envía automáticamente.`,
      )
    )
      return;
    const value = await api(`${root}/${job.id}/copy`, {
      confirm: true,
      items: rows.map((r) => ({
        ecomm_id: r.ecomm_id,
        expected_fingerprint: r.fingerprint,
      })),
    });
    await loadCards(job);
    const blocked = value.items.filter(
      (r: { state: string }) => r.state === "BLOCKED",
    );
    setMessage(
      `${value.items.length - blocked.length} propuestas disponibles para revisar.`,
    );
    if (blocked.length)
      setError(
        blocked
          .map(
            (r: { ecomm_id: string; reason: string }) =>
              `${r.ecomm_id}: ${r.reason}`,
          )
          .join(" · "),
      );
  }
  async function prepare() {
    if (!job) return;
    setMessage("Verificando visibilidad y contenido del destino…");
    // A completed background creation can appear in receipts before the last
    // card read sees its new link. Re-read before choosing update fields so a
    // stale new-product tag suggestion never replaces existing channel tags.
    const current = await api(`${root}/${job.id}/cards`);
    setCards(current.items);
    const data = await api(`${root}/${job.id}/sends/preview`, {
      request_key: crypto.randomUUID(),
      confirm: true,
      items: selected.map((id) => ({
        ecomm_id: id,
        selected_fields:
          (current.items as Card[]).find((r) => r.ecomm_id === id)
            ?.send_fields || [],
        reason:
          "Revisé y aprobé esta ficha, su identidad y el destino. Enviar sólo contenido disponible; conservar precios, stock y campos no seleccionados.",
      })),
    });
    setPreview(data);
    setMessage("Vista previa preparada: sólo productos ocultos.");
  }
  async function send() {
    if (
      !job ||
      !preview ||
      !window.confirm(
        `¿Enviar ${preview.items.length} fichas a los destinos mostrados? Sólo se crearán o actualizarán productos ocultos. No se modifican precios ni stock.`,
      )
    )
      return;
    let result;
    try {
      result = await api(`${root}/${job.id}/sends/confirm`, {
        receipt_ids: preview.items.map((r) => r.id),
        expected_fingerprint: preview.fingerprint,
        confirm: true,
      });
    } catch (error) {
      // Inspect the durable receipt after a lost response; never resend it.
      const current = (await api(`${root}/${job.id}`)) as Job;
      setJob(current);
      if (current.commercial_flow.send_batch) {
        setPreview(undefined);
        await loadCards(current);
      }
      throw error;
    }
    setReceipts(result.items);
    setPreview(undefined);
    await loadCards(job);
    onRefresh();
  }
  const eligible = cards.filter(
    (r) => (!r.approved || editing.has(r.ecomm_id)) && !r.blockers.length,
  );
  return (
    <section
      id="commercial-three-step"
      className="commercial-simple"
      aria-label="Completar, aprobar y enviar productos"
      data-testid="commercial-three-step"
    >
      <header>
        <div>
          <span className="commercial-eyebrow">KIKI · Gestión comercial</span>
          <h2>De tu catálogo a Tiendanube</h2>
        </div>
        <span className="commercial-count">
          {ids.size} seleccionados · máximo 20
        </span>
      </header>
      <ol className="commercial-steps">
        <li className={!job ? "active" : ""}>
          <b>1</b> Completar productos
        </li>
        <li className={job && !cards.some((r) => r.approved) ? "active" : ""}>
          <b>2</b> Aprobar fichas
        </li>
        <li className={cards.some((r) => r.approved) ? "active" : ""}>
          <b>3</b> Enviar a Tiendanube
        </li>
      </ol>
      <section
        aria-label="1. Completar productos"
        className="commercial-step-section"
      >
        <div className="commercial-step-heading">
          <h3>1. Completar productos</h3>
          <button
            className="d-primary"
            disabled={
              disabled ||
              busy ||
              !ids.size ||
              ids.size > 20 ||
              (researchProvider === "OPENAI_WEB_SEARCH" && (!researchOptions?.openai_available || ids.size > researchOptions.pilot.max_items)) ||
              job?.commercial_flow.send_batch?.state === "QUEUED" ||
              blocksNewResearch
            }
            onClick={() => setConfirm(true)}
          >
            Completar productos
          </button>
        </div>
        <p>Investigación, validación y redacción editorial se preparan en este paso. Después revisás y aprobás la ficha.</p>
        {researchOptions && <details className="commercial-citations"><summary>Opciones de investigación y consumo</summary><label>Investigar con <select aria-label="Proveedor de investigación" value={researchProvider} disabled={busy || blocksNewResearch} onChange={e => setResearchProvider(e.target.value)}>
          <option value="TAVILY">Motor documental existente</option>
          <option value="OPENAI_WEB_SEARCH" disabled={!researchOptions.openai_available}>OpenAI · búsqueda web real{!researchOptions.openai_available && " (no habilitada)"}</option>
        </select></label>
        {researchProvider === "OPENAI_WEB_SEARCH" && researchOptions && <p>Etapa autorizada: hasta {researchOptions.pilot.max_items} productos · {researchOptions.model} · hasta {researchOptions.max_tool_calls} llamadas web y {researchOptions.max_output_tokens} tokens de salida por producto. Cuota independiente: {researchOptions.daily_responses} respuestas/día. {researchOptions.pricing_configured ? "Costo calculado según tarifas configuradas; no es un límite de facturación." : "Tarifas pendientes: se registra el consumo real, sin inventar costo."} {researchOptions.estimated_cost_usd && ` Escenario estimado por producto: USD ${researchOptions.estimated_cost_usd} con 2.000 tokens de entrada; puede variar, no es límite de facturación.`} Redacción: hasta {researchOptions.editorial_daily_limit || 10} intentos/día, compartidos con el editor existente; {researchOptions.editorial_max_output_tokens || 900} tokens de salida por intento. No se consumirá Tavily.</p>}
        </details>}
        {!ids.size && <p>Seleccioná productos en la tabla para comenzar.</p>}
        {ids.size > 20 && <p>Seleccioná hasta 20 productos.</p>}
        {researchProvider === "OPENAI_WEB_SEARCH" && researchOptions && ids.size > researchOptions.pilot.max_items && <p>Primero revisá el piloto de hasta {researchOptions.pilot.max_items} productos antes de ampliar la selección.</p>}
        {confirm && (
          <div
            className="commercial-confirm"
            role="region"
            aria-label="Confirmar alcance de completar productos"
          >
            <p>
              Completar {ids.size} productos con datos y fuentes autorizadas. Se
              mantienen las cuotas del proveedor seleccionado. OpenAI realiza la investigación y una redacción editorial previa a la aprobación, con consumos separados y las cuotas existentes, sólo si está seleccionado y habilitado. No se envía nada a la
              tienda.
            </p>
            <div className="b-toolbar">
              <button
                className="d-primary"
                disabled={busy || disabled}
                onClick={() => void run(complete)}
              >
                Confirmar y completar
              </button>
              <button onClick={() => setConfirm(false)}>Cancelar</button>
            </div>
          </div>
        )}
        {job && !completed && (
          <p role="status">
            Completando productos…{" "}
            {
              job.items.filter((r) => !["PENDING", "RUNNING"].includes(r.state))
                .length
            }
            /{job.items.length}
          </p>
        )}
        {job?.commercial_flow.paused && (
          <p role="status">
            {pausedResearchOnly ? "Lote anterior pausado. Podés iniciar una nueva investigación con la selección actual; el lote anterior queda guardado y no se reanuda." : "Trabajo pausado. El presupuesto o una pausa previa requieren revisión en herramientas avanzadas."}
          </p>
        )}
      </section>
      {job && <CommercialResearchDiagnostics data={job.research_diagnostics} />}
      {job?.research_provider === "OPENAI_WEB_SEARCH" && job.openai_pilot && job.openai_pilot.max_items < 20 && completed && cards.some(c => c.approved && c.web_research) && <details className="commercial-citations"><summary>Herramientas avanzadas · ampliar piloto OpenAI</summary><button disabled={busy || disabled} onClick={() => void run(async () => {
        const next = job.openai_pilot!.max_items === 1 ? 5 : 20;
        const reason = window.prompt(`Revisión humana del piloto auténtico antes de habilitar hasta ${next} productos (mínimo 30 caracteres):`);
        if (!reason || !window.confirm(`¿Autorizar la etapa de hasta ${next} productos bajo las cuotas independientes de OpenAI?`)) return;
        await api(`${root}/${job.id}/research-pilot-stage`, { expected_version: job.openai_pilot!.version, max_items: next, reason, confirm: true });
        const options = await api(`${root}/research-options`); setResearchOptions(options); await loadCards(job);
      })}>Revisé el piloto real · habilitar hasta {job.openai_pilot.max_items === 1 ? 5 : 20} productos</button></details>}

      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
      <section
        aria-label="2. Aprobar fichas"
        className="commercial-step-section"
      >
        <div className="commercial-step-heading">
          <h3>2. Aprobar fichas</h3>
          <button
            disabled={disabled || busy || !completed || !eligible.length}
            onClick={() => void run(() => approve(eligible))}
          >
            Aprobar {eligible.length || "las"} fichas
          </button>
        </div>
        {!job && <p>Las fichas aparecerán aquí listas para revisar.</p>}
        {copyAvailable && (
          <button
            disabled={
              busy ||
              disabled ||
              dirty.current ||
              !cards.some((r) => r.approved)
            }
            onClick={() =>
              void run(() => improveCopy(cards.filter((r) => r.approved)))
            }
          >
            Mejorar redacción de fichas aprobadas
          </button>
        )}
        <div className={`commercial-card-grid${cards.length === 1 ? " commercial-card-grid-single" : ""}`}>
          {job && <CommercialSourceBatchAccess job={job} candidates={cards.flatMap(row => (row.source_access_candidates || []).map(c => ({ ...c, ecomm_id: row.ecomm_id })))} policies={sourcePolicies} csrf={csrf} disabled={busy || disabled || dirty.current} onChanged={() => loadCards(job)} />}
          {[...cards].sort((a, b) => Number(!!a.blockers.length) - Number(!!b.blockers.length)).map((row) => (
            <article
              className="commercial-card"
              key={row.ecomm_id}
              data-testid={`simple-card-${row.ecomm_id}`}
            >
              <header>
                <div>
                  <h4>{row.identity.product_name}</h4>
                  <p>
                    {row.identity.variant_description} · SKU {row.identity.sku}
                  </p>
                  <small>Ecomm ID {row.ecomm_id}</small>
                </div>
                <span
                  className={
                    row.approved ? "commercial-approved" : "commercial-pending"
                  }
                >
                  {row.approved
                    ? "Aprobada"
                    : row.blockers.length
                      ? "Revisar identidad"
                      : "Por aprobar"}
                </span>
              </header>
              {row.blockers.map((b) => (
                <p role="status" key={b}>
                  {b}
                </p>
              ))}
              {row.approved && !editing.has(row.ecomm_id) && (
                <button
                  type="button"
                  disabled={busy || disabled}
                  onClick={() =>
                    setEditing((old) => new Set([...old, row.ecomm_id]))
                  }
                >
                  Editar ficha
                </button>
              )}
              <div className="commercial-card-fields">
                {[
                  "title",
                  "short_description",
                  "description",
                  "brand",
                  "manufacturer",
                  "presentation",
                  "details",
                  "category",
                  "subcategory",
                  "seo_title",
                  "seo_description",
                ].map((key) => {
                  const preferred = row.source_choices?.find(s => s.document_id === preferredSources[row.ecomm_id]);
                  const effectiveChanges = preferred?.changes || row.changes;
                  const proposal = effectiveChanges[key];
                  const proposed = !!proposal;
                  const comparison = preferred && proposal ? {
                    ...row.field_comparisons?.[key], current: row.current[key as keyof EcommEditableFields], proposed: proposal.value,
                    operation: row.current[key as keyof EcommEditableFields] ? "REVISAR" : "COMPLETAR",
                    requires_explicit_choice: !!row.current[key as keyof EcommEditableFields]
                  } : row.field_comparisons?.[key];
                  const selectedFields = edits[row.ecomm_id];
                  const fieldSelected = selectedFields === undefined ? !row.current[key as keyof EcommEditableFields] : Object.prototype.hasOwnProperty.call(selectedFields,key);
                  const value = (selectedFields === undefined ? row.fields[key as keyof EcommEditableFields] : fieldSelected ? selectedFields[key] : row.current[key as keyof EcommEditableFields]) as string;
                  return (
                    <div key={key} className="commercial-edit-field"><label htmlFor={`commercial-${row.ecomm_id}-${key}`}>
                      {names[key]}
                      {proposed ? <small> · {comparison?.operation || "COMPLETAR"}</small> : null}</label>
                      {proposed && comparison?.requires_explicit_choice && <span className="commercial-field-comparison">
                        <small>{comparison.origin === "DOCUMENTARY" ? "Versión documental anterior" : comparison.origin === "KIKI_PROVISIONAL" ? "Texto inicial de KIKI basado en el catálogo" : comparison.origin?.startsWith("HUMAN_") ? "Contenido revisado o editado por el operador" : "Procedencia del texto anterior sin trazabilidad suficiente: requiere revisión"}</small>
                        <span>Anterior: {String(comparison.current || "Pendiente")}</span>
                        <span>Propuesto: {String(comparison.proposed || "Pendiente")}</span>

                      </span>}
                      {proposed && <span className="commercial-field-choice"><input type="checkbox" aria-label={`Aplicar mejora ${names[key]} ${row.ecomm_id}`} disabled={busy || disabled || (row.approved && !editing.has(row.ecomm_id))} checked={fieldSelected} onChange={e => {
                        dirty.current=true;setPreview(undefined);
                        setEdits(old => {const next={...(old[row.ecomm_id] ?? defaultFields(row,effectiveChanges))}; if(e.target.checked)next[key]=proposal.value;else delete next[key];return {...old,[row.ecomm_id]:next};});
                      }}/>Usar propuesta respaldada · si no se selecciona, se conserva el valor anterior</span>}

                      <textarea
                        id={`commercial-${row.ecomm_id}-${key}`}
                        aria-label={`${names[key]} ${row.ecomm_id}`}
                        rows={key === "description" ? 7 : key === "short_description" || key === "seo_description" || key === "details" ? 3 : 1}
                        value={value || ""}
                        placeholder="Pendiente"
                        readOnly={
                          (!proposed &&
                            !row.current[key as keyof EcommEditableFields]) ||
                          (row.approved && !editing.has(row.ecomm_id))
                        }
                        disabled={busy}
                        onChange={(e) => {
                          dirty.current = true;
                          setPreview(undefined);
                          setEdits((old) => ({
                            ...old,
                            [row.ecomm_id]: {
                              ...(old[row.ecomm_id] ?? defaultFields(row, effectiveChanges)),
                              [key]: e.target.value,
                            },
                          }));
                        }}
                      />
                    </div>
                  );
                })}
              </div>
              <div className="commercial-card-fields">
                <label>
                  Categoría Tiendanube
                  <select
                    aria-label={`Categoría Tiendanube ${row.ecomm_id}`}
                    disabled={
                      busy ||
                      (row.approved && !editing.has(row.ecomm_id)) ||
                      !row.category_options.length
                    }
                    value={categories[row.ecomm_id]?.[0] || ""}
                    onChange={(e) => {
                      dirty.current = true;
                      categoryTouched.current.add(row.ecomm_id);
                      setCategories((old) => ({
                        ...old,
                        [row.ecomm_id]: e.target.value
                          ? [Number(e.target.value)]
                          : [],
                      }));
                    }}
                  >
                    <option value="">Pendiente · enviar sin categoría</option>
                    {row.category_options
                      .filter((c) => !c.parent)
                      .map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name}
                        </option>
                      ))}
                  </select>
                </label>
                <label>
                  Subcategoría Tiendanube
                  <select
                    aria-label={`Subcategoría Tiendanube ${row.ecomm_id}`}
                    disabled={
                      busy ||
                      (row.approved && !editing.has(row.ecomm_id)) ||
                      !categories[row.ecomm_id]?.[0]
                    }
                    value={categories[row.ecomm_id]?.[1] || ""}
                    onChange={(e) => {
                      dirty.current = true;
                      categoryTouched.current.add(row.ecomm_id);
                      setCategories((old) => ({
                        ...old,
                        [row.ecomm_id]: [
                          old[row.ecomm_id][0],
                          ...(e.target.value ? [Number(e.target.value)] : []),
                        ],
                      }));
                    }}
                  >
                    <option value="">Sin subcategoría</option>
                    {row.category_options
                      .filter((c) => c.parent === categories[row.ecomm_id]?.[0])
                      .map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name}
                        </option>
                      ))}
                  </select>
                </label>
              </div>
              {!!row.tag_suggestion &&
                (!row.approved || editing.has(row.ecomm_id)) &&
                (
                  <p>
                    <b>Tags sugeridos:</b> {row.tag_suggestion}.{" "}
                    <label className="commercial-field-choice"><input type="checkbox" aria-label={`Agregar tags aprobados ${row.ecomm_id}`} checked={tagChoices.has(row.ecomm_id)} disabled={busy || disabled} onChange={e => { dirty.current=true; setPreview(undefined);setTagChoices(old => {const next=new Set(old);if(e.target.checked)next.add(row.ecomm_id);else next.delete(row.ecomm_id);return next;});}} />Agregar estos términos conservando los tags del destino</label>
                  </p>
                )}
              {row.current.tiendanube?.tags && (
                <p>
                  <b>Tags guardados:</b> {row.current.tiendanube.tags}
                </p>
              )}
              {row.category_editorial_suggestion &&
                !row.current.tiendanube?.categories && (
                  <p>
                    Clasificación sugerida según el producto y las categorías
                    reales. Confirmala al aprobar.
                  </p>
                )}
              {!row.category_options.length && !row.approved && (
                <button
                  disabled={
                    busy || !job || !completed || dirty.current || disabled
                  }
                  onClick={() =>
                    void run(async () => {
                      if (!job) return;
                      await request(
                        "/api/ecomm-app/workspace/channels/tn/submissions/options/refresh",
                        {
                          method: "POST",
                          headers: { "X-CSRF-Token": csrf },
                        },
                      );
                      await loadCards(job);
                    })
                  }
                >
                  Actualizar categorías de Tiendanube
                </button>
              )}
              <p className="commercial-missing">
                {row.current.tiendanube?.categories && (
                  <>
                    Categorías guardadas:{" "}
                    {row.current.tiendanube.categories
                      .split(",")
                      .map(
                        (id) =>
                          row.category_options.find((c) => c.id === Number(id))
                            ?.name || id,
                      )
                      .join(" · ")}
                    . Se conservan si no las cambiás.
                    <br />
                  </>
                )}
                {row.missing_fields.length} datos pendientes · Se puede enviar
                una ficha parcial como producto oculto.
              </p>
              {!!row.editorial_warnings?.length && <details className="commercial-citations"><summary>Redacción pendiente de contenido específico</summary>{row.editorial_warnings.map((r,i) => <p key={i}>{r.field}: {r.reason}</p>)}</details>}
              {row.pending_send.map((reason) => (
                <p className="commercial-missing" key={reason}>
                  {reason}
                </p>
              ))}
              {row.research_error && (
                <p className="commercial-missing">
                  No se recuperó toda la documentación. Se conserva la
                  información disponible.
                </p>
              )}
              {row.web_research?.editorial?.state === "COMPLETED" && <p role="status">Ficha redactada · {row.web_research?.quality?.state === "PARTIAL" ? "parcial según la evidencia disponible" : "revisá los datos y faltantes antes de aprobar"}.</p>}
              {row.web_research && <CommercialWebResearch data={row.web_research} originalDocuments={row.source_comparison?.documents || 0} disabled={busy || disabled || dirty.current} reprocess={() => void run(async () => { if (!job || !window.confirm("¿Revalidar la respuesta almacenada sin consultar OpenAI? No aprueba campos ni renueva la fecha de investigación.")) return; await api(`${root}/${job.id}/research-revalidate/${row.ecomm_id}`, { expected_revision: job.revision, confirm: true }); await loadCards(job); })} />}
              {!!row.research_warnings?.length && (
                <p role="status">
                  Investigación parcial:{" "}
                  {row.research_warnings.map((w) => w.reason).join(" · ")}. Se
                  conservan los documentos recuperados.
                </p>
              )}
              {!!row.identity_candidates?.length && (
                <section className="commercial-citations">
                  <b>Comparar identidad antes de aprobar</b>
                  {row.identity_candidates.map((c) => (
                    <p key={c.document_id}>
                      Ecomm-App: {c.source_name} · {c.source_presentation}
                      <br />
                      Documento: {c.document_name} · {c.document_presentation} ·{" "}
                      {c.ean_coincides
                        ? "EAN coincidente; no prueba identidad por sí solo"
                        : "EAN no contrastado"}
                      . La aprobación de la ficha registra tu revisión de esta
                      correspondencia.
                    </p>
                  ))}
                </section>
              )}
              {!!row.source_choices?.length && (
                <details className="commercial-citations">
                  <summary>Resolver datos diferentes desde esta ficha</summary>
                  {row.source_choices.map((option) => (
                    <section key={option.document_id}>
                      <b>{option.title}</b>
                      <small
                        style={{ display: "block", overflowWrap: "anywhere" }}
                      >
                        {option.url}
                      </small>
                      {Object.entries(option.changes)
                        .filter(([k]) =>
                          [
                            "description",
                            "presentation",
                            "brand",
                            "manufacturer",
                            "details",
                          ].includes(k),
                        )
                        .map(([k, f]) => (
                          <p key={k}>
                            {names[k] || k}: {String(f.value)}
                          </p>
                        ))}
                      <p>
                        Al aprobar, se rechazarán{" "}
                        {option.rejected_fact_ids.length} datos incompatibles de
                        las otras fuentes mostradas. Se conserva todo el
                        historial.
                      </p>
                      <button
                        disabled={busy || disabled}
                        onClick={() => {
                          if (
                            !window.confirm(
                              "¿Usar estos datos y marcar como rechazadas las alternativas incompatibles al aprobar la ficha?",
                            )
                          )
                            return;
                          dirty.current = true;
                          setCopyUsed((old) =>
                            Object.fromEntries(
                              Object.entries(old).filter(
                                ([id]) => id !== row.ecomm_id,
                              ),
                            ),
                          );
                          setPreferredSources((old) => ({
                            ...old,
                            [row.ecomm_id]: option.document_id,
                          }));
                          setEdits((old) => ({
                            ...old,
                            [row.ecomm_id]: Object.fromEntries(
                              Object.entries(option.changes).map(([k, v]) => [
                                k,
                                v.value,
                              ]),
                            ),
                          }));
                          setEditing((old) => new Set([...old, row.ecomm_id]));
                        }}
                      >
                        Usar estos datos para revisar
                      </button>
                    </section>
                  ))}
                </details>
              )}
              {row.source_comparison && (
                <details className="commercial-citations">
                  <summary>
                    Respaldo y datos contradictorios ·{" "}
                    {row.source_comparison.documents} documentos ·{" "}
                    {row.source_comparison.contradictions} contradicciones
                  </summary>
                  <p>
                    {
                      Object.entries(row.fields).filter(
                        ([k, v]) =>
                          k !== "tiendanube" &&
                          (Array.isArray(v) ? v.length > 0 : !!v),
                      ).length
                    }
                    /{row.completion?.total_fields || 18} campos con contenido.
                    La presencia no acredita verificación.
                  </p>
                  {row.source_comparison.excluded?.map((entry, index) => (
                    <p key={`${entry.document_id}-${index}`} role="status">
                      {names[entry.field] || entry.field}:{" "}
                      {entry.reasons.join(" · ")}
                    </p>
                  ))}
                  {row.source_comparison.fields.map((f) => (
                    <section key={f.field}>
                      <b>
                        {names[f.field] || f.field} ·{" "}
                        {f.state === "CONTRADICTION"
                          ? "Contradicción: resolver antes de completar este dato"
                          : f.state === "CORROBORATED" ||
                              f.state === "COMPLEMENTARY"
                            ? "Coincide en varios documentos"
                            : "Un documento"}
                      </b>
                      {f.sources.map((c) => (
                        <blockquote key={c.document_id}>
                          {c.value} {c.unit} · «{c.quote}»
                          <small
                            style={{
                              display: "block",
                              overflowWrap: "anywhere",
                            }}
                          >
                            {c.url} · {c.location}
                          </small>
                        </blockquote>
                      ))}
                    </section>
                  ))}
                </details>
              )}
              <details className="commercial-citations">
                <summary>{row.web_research?.editorial ? "Redacción adicional sobre hechos aprobados" : "Mejorar redacción con IA"}</summary>
                {row.web_research?.editorial && <p>La redacción inicial se prepara automáticamente en Completar productos. Esta herramienta opcional conserva el circuito de hechos aprobados.</p>}
                <button
                  disabled={
                    busy ||
                    disabled ||
                    dirty.current ||
                    !row.approved ||
                    !copyAvailable
                  }
                  onClick={() => void run(() => improveCopy([row]))}
                >
                  Mejorar redacción respaldada
                </button>
                {!copyAvailable && (
                  <p>
                    IA pendiente de habilitación en la configuración existente.
                    El completado documental continúa disponible.
                  </p>
                )}
                {!row.approved && (
                  <p>
                    Aprobá los hechos de esta ficha antes de solicitar
                    redacción.
                  </p>
                )}
                {row.copy_suggestion && (
                  <section aria-label={`Comparación IA ${row.ecomm_id}`}>
                    {Object.entries(row.copy_suggestion.fields).map(
                      ([key, field]) => (
                        <div key={key}>
                          <b>{names[key] || key}</b>
                          <p>
                            Actual:{" "}
                            {String(
                              row.current[key as keyof EcommEditableFields] ||
                                "Pendiente",
                            )}
                          </p>
                          <p>Propuesta: {field.value}</p>
                          <small>
                            Respaldo: {field.evidence_ids.join(", ")}
                          </small>
                          <button
                            disabled={
                              busy ||
                              disabled ||
                              !!preferredSources[row.ecomm_id]
                            }
                            onClick={() => {
                              dirty.current = true;
                              setCopyUsed((old) => ({
                                ...old,
                                [row.ecomm_id]: {
                                  id: row.copy_suggestion!.id,
                                  revision: row.copy_suggestion!.revision,
                                },
                              }));
                              setEditing(
                                (old) => new Set([...old, row.ecomm_id]),
                              );
                              setEdits((old) => ({
                                ...old,
                                [row.ecomm_id]: {
                                  ...old[row.ecomm_id],
                                  [key]: field.value,
                                },
                              }));
                            }}
                          >
                            Usar propuesta de {names[key] || key}
                          </button>
                        </div>
                      ),
                    )}
                  </section>
                )}
              </details>
              {job && (
                <>
                  <CommercialDocumentTools
                    job={job}
                    id={row.ecomm_id}
                    csrf={csrf}
                    disabled={busy || disabled}
                    onChanged={() => loadCards(job)}
                  />
                  <CommercialSourceAccess
                    job={job}
                    id={row.ecomm_id}
                    candidates={row.source_access_candidates || []}
                    policies={sourcePolicies}
                    csrf={csrf}
                    disabled={busy || disabled || dirty.current}
                    onChanged={() => loadCards(job)}
                  />
                </>
              )}
              {job && (
                <CommercialResourceReview
                  key={job.id + ":" + row.ecomm_id}
                  cardFingerprint={row.fingerprint}
                  jobId={job.id}
                  id={row.ecomm_id}
                  csrf={csrf}
                  disabled={busy || disabled || dirty.current}
                  onChanged={() => loadCards(job)}
                />
              )}
              <div className="commercial-media">
                <b>Imágenes y videos</b>
                <p>
                  {row.fields.media.length
                    ? `${row.fields.media.length} recursos asociados; el envío exige permisos vigentes.`
                    : "Sin recursos autorizados disponibles."}
                </p>
                {!!row.media_candidates?.length && (
                  <details>
                    <summary>
                      Recursos encontrados · requieren autorización comercial
                    </summary>
                    {row.media_candidates.map((m) => (
                      <p key={m.url}>
                        {m.kind}:{" "}
                        {m.url.startsWith("https://") && m.authorization === "APPROVED_CURRENT" ? (
                          <a
                            href={m.url}
                            target="_blank"
                            rel="noopener noreferrer"
                          >
                            Ver recurso
                          </a>
                        ) : (
                          m.url
                        )}{" "}
                        · {m.identity_status === "MATCHED_ARCHIVED_PRODUCT_METADATA" ? "Identidad contrastada con el original guardado" : "Identidad pendiente"} · {m.authorization === "APPROVED_CURRENT" ? "Permiso comercial vigente" : "Permiso comercial pendiente"} · fuente {m.source_url || "pendiente"}
                      </p>
                    ))}
                    <small>
                      Los permisos se gestionan en Calidad e investigación
                      avanzada. No se enviarán recursos sin autorización.
                    </small>
                  </details>
                )}
              </div>
              {!!row.research_links?.length && (
                <details>
                  <summary>Referencias adicionales de investigación</summary>
                  {row.research_links.map((r) => (
                    <p key={r.url}>
                      <a href={r.url} target="_blank" rel="noopener noreferrer">
                        {r.title}
                      </a>{" "}
                      · {r.kind}
                    </p>
                  ))}
                  <small>
                    Estas referencias no acreditan identidad, derechos ni hechos
                    oficiales.
                  </small>
                </details>
              )}
              {row.citations.some((c) => c.secondary) && (
                <p className="commercial-missing">
                  Marca candidata por EAN: contrastá las referencias comerciales
                  antes de aprobar.
                </p>
              )}
              {row.citations.length > 0 && (
                <details
                  className="commercial-citations"
                  open={row.citations.some((c) => c.secondary) || undefined}
                >
                  <summary>
                    Fuentes de los datos · {row.citations.length}
                  </summary>
                  <p>{row.source_notice}</p>
                  {row.citations.map((c) => (
                    <blockquote key={c.id}>
                      <b>
                        {c.field}: {c.value}
                      </b>
                      <p>«{c.quote}»</p>
                      <small>
                        {c.url?.startsWith("https://") ? (
                          <a
                            href={c.url}
                            target="_blank"
                            rel="noreferrer noopener"
                          >
                            {c.url}
                          </a>
                        ) : (
                          c.url
                        )}{" "}
                        · {c.location}
                        {c.source_pending
                          ? " · Se revisa al aprobar esta ficha"
                          : ""}
                      </small>
                    </blockquote>
                  ))}
                </details>
              )}
              <button
                className="d-primary"
                disabled={
                  disabled ||
                  busy ||
                  !completed ||
                  (row.approved && !editing.has(row.ecomm_id)) ||
                  !!row.blockers.length
                }
                onClick={() => void run(() => approve([row]))}
              >
                {row.approved
                  ? editing.has(row.ecomm_id)
                    ? "Aprobar cambios"
                    : row.approval_changed_fields?.length === 0 ? "Revisada · se conservaron los valores" : "Aprobada y guardada"
                  : "Aprobar ficha"}
              </button>
            </article>
          ))}
        </div>
      </section>
      <section
        aria-label="3. Enviar a Tiendanube"
        className="commercial-step-section"
      >
        <div className="commercial-step-heading">
          <h3>3. Enviar a Tiendanube</h3>
          <button
            className="d-primary"
            disabled={disabled || busy || !selected.length || dirty.current}
            onClick={() => void run(prepare)}
          >
            Enviar a Tiendanube
          </button>
        </div>
        {cards
          .filter((r) => r.approved)
          .map((r) => (
            <label className="commercial-send-choice" key={r.ecomm_id}>
              <input
                type="checkbox"
                checked={selected.includes(r.ecomm_id)}
                onChange={(e) => {
                  setSelected((old) =>
                    e.target.checked
                      ? [...old, r.ecomm_id]
                      : old.filter((v) => v !== r.ecomm_id),
                  );
                  setPreview(undefined);
                }}
              />
              {r.fields.title || r.identity.product_name}
            </label>
          ))}
        {!cards.some((r) => r.approved) && (
          <p>Aprobá las fichas que querés enviar.</p>
        )}
        {preview && (
          <div aria-label="Confirmación de envío a Tiendanube">
            {preview.blocked.map((r) => (
              <p key={r.ecomm_id} role="status">
                {r.ecomm_id}: {r.reason || r.blockers?.join(" · ")}
              </p>
            ))}
            {preview.items.map((r) => (
              <article className="commercial-send-preview" key={r.id}>
                <b>
                  {cards.find((c) => c.ecomm_id === r.ecomm_id)?.fields.title ||
                    r.ecomm_id}
                </b>
                <p>
                  {r.operation === "CREATE_HIDDEN"
                    ? "Crear producto oculto"
                    : `Actualizar producto oculto ${r.target_product_id}`}
                </p>
                {r.operation === "CREATE_HIDDEN" ? (
                  <p>
                    Ficha nueva oculta: este envío no asigna precio ni
                    inventario de venta. Stock Ecomm-App en última captura:{" "}
                    {cards.find((c) => c.ecomm_id === r.ecomm_id)?.identity
                      .stock_at_capture ?? "no disponible"}
                    . Tiendanube puede dejar precio cero e inventario infinito;
                    configurá ambos con autorización antes de publicar.
                  </p>
                ) : (
                  <p>Se conservan precios, stock y campos no seleccionados.</p>
                )}
                <p>Visibilidad actual: {r.operation === "CREATE_HIDDEN" ? "Producto nuevo" : r.remote_visibility || "Sin verificar"} · Resultado exigido: oculto</p>
                <dl className="commercial-payload">{Object.entries(r.field_plan?.product || (r.payload_preview as Record<string, unknown>) || {}).map(([key,value]) => <div key={key}><dt>{({name:"Título",description:"Descripción completa",brand:"Marca",categories:"Categorías",tags:"Tags finales",seo_title:"Título SEO",seo_description:"Descripción SEO",visibility:"Visibilidad",variants:"SKU y GTIN",video_url:"Video"} as Record<string,string>)[key] || key}</dt><dd>{previewValue(value)}</dd></div>)}</dl>
                {!!Object.keys(r.field_plan?.variant || {}).length && <dl>{Object.entries(r.field_plan!.variant!).map(([key,value]) => <div key={key}><dt>{({sku:"SKU",barcode:"GTIN/EAN"} as Record<string,string>)[key] || key}</dt><dd>{previewValue(value)}</dd></div>)}</dl>}
                {r.field_plan?.product.tags != null && <p>Tags actuales: {previewValue(r.target_snapshot?.tags || "Sin tags")} · Agregado aprobado: {cards.find(c => c.ecomm_id === r.ecomm_id)?.current.tiendanube?.tags || "Pendiente"} · Resultado: {previewValue(r.field_plan.product.tags)}</p>}
                {r.target_snapshot && <details><summary>Datos actuales del destino que se conservan</summary><dl>{Object.entries(r.target_snapshot).filter(([k]) => !Object.prototype.hasOwnProperty.call(r.field_plan?.product || {}, k)).map(([k,v]) => <div key={k}><dt>{k}</dt><dd>{previewValue(v)}</dd></div>)}</dl></details>}
                <p>No se modifican precios ni stock. Las imágenes sin permiso quedan pendientes y no se eliminan recursos existentes.</p>
                {r.tag_review?.state === "REMOTE_TAGS_UNAVAILABLE" && <p role="status">No se pudieron leer los tags actuales. Se conservan sin cambios; el agregado aprobado queda pendiente. Los otros campos disponibles pueden enviarse.</p>}
                {!!r.projection_gaps?.length && <details open><summary>Datos internos que no se enviarán en los textos</summary>{r.projection_gaps.map((g,i) => <p key={i}>{g.field}: {g.value}. {g.reason}</p>)}</details>}
                {!!r.field_plan?.missing_optional?.length && (
                  <small>
                    Pendiente: {r.field_plan.missing_optional.join(", ")}
                  </small>
                )}
              </article>
            ))}
            <button
              className="d-primary"
              disabled={busy || disabled || !preview.items.length}
              onClick={() => void run(send)}
            >
              Confirmar envío de {preview.items.length} fichas
            </button>
          </div>
        )}
        {receipts.map((r) => (
          <article className="commercial-receipt" key={r.id}>
            <b>
              {cards.find((c) => c.ecomm_id === r.ecomm_id)?.fields.title ||
                r.ecomm_id}
            </b>
            <p>
              {statuses[r.result_state || r.state] || r.result_state || r.state} · Comprobante {r.id}
              {r.target_product_id ? ` · Producto ${r.target_product_id}` : ""}
            </p>
            {r.verification && <p>Visibilidad comprobada: {r.verification.actual?.visibility || r.verification.visibility || "Pendiente"}{r.verification.mismatches.length ? ` · Datos que difieren: ${r.verification.mismatches.join(", ")}` : ""}{r.verification.missing_fields?.length ? ` · Pendiente de lectura: ${r.verification.missing_fields.join(", ")}` : ""}</p>}
            {r.catalog_detail_updated && <p>Destino y datos del canal actualizados con la lectura verificada.</p>}
            {r.catalog_detail_notice && <p role="status">{r.catalog_detail_notice}</p>}
            {r.product_admin_url && (
              <a href={r.product_admin_url} target="_blank" rel="noreferrer">
                Ver en Tiendanube
              </a>
            )}
            {r.blockers?.map((b) => (
              <p key={b}>{b}</p>
            ))}
            {!!r.pending_operations?.length && (
              <p>
                Hay operaciones pendientes. Revisá el comprobante en
                herramientas avanzadas; no repetir automáticamente.
              </p>
            )}
          </article>
        ))}
      </section>
    </section>
  );
}
