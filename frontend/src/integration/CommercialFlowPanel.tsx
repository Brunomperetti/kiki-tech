import { useCallback, useEffect, useRef, useState } from "react";
import { request } from "./catalog-adapter";
import { capabilities, production } from "./runtime";
import { CommercialThreeStep } from "./CommercialThreeStep";
import { CommercialResearchStatus } from "./CommercialResearchStatus";
import { CommercialBulkReview } from "./CommercialBulkReview";
import { PeriodicReviewPanel } from "./PeriodicReviewPanel";
import { TaxonomyReview } from "./TaxonomyReview";
import { TiendanubeProductFields } from "./TiendanubeProductFields";
import {
  CommercialBackofficeFields,
  assessCommercialReadiness,
} from "../components/CommercialBackofficeFields";
import { saveWorkspace } from "./workspace-adapter";
import type { EcommEditableFields } from "../types/ecomm-app";

const root = "/api/ecomm-app/workspace/commercial-flow";
type Fact = {
  id: string;
  field: string;
  value: string;
  quote: string;
  location: string;
  state: string;
  blockers: string[];
  version: number;
  document_id: string;
  document_version: number;
};
type Doc = {
  id: string;
  version: number;
  issues: string[];
  body: {
    title: string;
    source: { reference_url: string; review_state: string };
    parse_status?: string;
    original?: { sha256: string; size?: number };
  };
};
type Asset = {
  kind: "IMAGE" | "VIDEO";
  url: string;
  alt: string;
  source_url: string;
  authorization: string;
  blockers: string[];
  document_id?: string;
};
type Candidate = {
  product_id: string;
  variant_id: string;
  fingerprint: string;
  can_review: boolean;
  blockers: string[];
  captured_at: string;
  evidence: Record<string, unknown>;
};
type Row = {
  ecomm_id: string;
  blocked?: string;
  identity?: { product_name: string; sku: string; variant_description: string };
  workspace_version: number;
  dossier_version: number;
  fields: EcommEditableFields;
  research?: {
    state?: string;
    error?: string;
    next_action?: string;
    context?: { hints?: Record<string, { value: string; origin: string }[]> };
    search?: {
      provider?: string;
      results?: {
        url: string;
        source_kind: string;
        score?: number;
        identity_signals?: string[];
        identity_blockers?: string[];
      }[];
    };
  };
  facts: Fact[];
  documents: Doc[];
  media: Asset[];
  media_rights: unknown[];
  coverage?: {
    total_fields: number;
    fields: { filled: boolean; state: string }[];
  };
  proposal?: {
    available: boolean;
    fields?: Record<string, { value: unknown }>;
    missing?: string[];
  };
  taxonomy?: { candidates: { id: number; name: string }[]; reason: string };
  destinations?: { product_id: string; variant_id: string }[];
  channel_candidates?: { items: Candidate[]; reason?: string };
  submissions?: Receipt[];
  channel_differences?: {
    state: string;
    captured_at?: string;
    notice?: string;
    fields: {
      field: string;
      current: unknown;
      remote: unknown;
      different: boolean;
    }[];
  };
  commercial_data?: { captured_at: string; stock_at_capture: number | null };
};
type Job = {
  id: string;
  revision: number;
  total: number;
  state: string;
  items: {
    ecomm_id: string;
    state: string;
    public_state?: string;
    error?: string;
    automation?: { phase: string };
  }[];
  commercial_flow: {
    background: boolean;
    paused: boolean;
    send_batch?: { state: string; items: { id: number; state: string }[] };
  };
  background_available: boolean;
  search_requests: number;
  search_daily_limit: number;
  search_batch_limit: number;
  cost_notice: string;
};
type Receipt = {
  id: number;
  ecomm_id: string;
  state: string;
  operation: string;
  target_product_id?: string;
  blockers?: string[];
  field_plan?: {
    product: Record<string, unknown>;
    variant: Record<string, unknown>;
    images: unknown[];
  };
  payload_preview?: Record<string, unknown>;
  product_admin_url?: string;
  pending_operations?: { operation: string; fields: string[] }[];
};
type Review = {
  job: Job;
  items: Row[];
  options: {
    categories: { id: number; name: string; parent: number | null }[];
    locations: unknown[];
    captured_at: string;
  };
  fingerprint: string;
};
const labels: Record<string, string> = {
  PENDING: "Pendiente",
  RUNNING: "En proceso",
  BLOCKED: "Revisión necesaria",
  IMPORTED: "Documentación recuperada",
  ALREADY_PRESENT: "Documentación reutilizada",
  EVIDENCE_REVIEW_REQUIRED: "Revisar hechos",
  PROPOSAL_REVIEW_REQUIRED: "Revisar propuesta",
  DRAFT_SAVED: "Ficha guardada",
  SUCCEEDED: "Envío confirmado",
  PARTIAL: "Envío parcial",
  UNKNOWN: "Resultado incierto: no repetir",
  FAILED: "Rechazo confirmado",
  CANCELLED: "Cancelado",
};
const sendFields: Record<string, string> = {
  name: "Título",
  description: "Descripción",
  brand: "Marca",
  sku: "SKU",
  barcode: "EAN original",
  categories: "Categorías",
  tags: "Tags",
  seo_title: "Título SEO",
  seo_description: "Descripción SEO",
  images: "Imágenes autorizadas",
  video_url: "Video autorizado",
  price: "Precio autorizado",
  promotional_price: "Promoción autorizada",
  stock: "Stock autorizado",
  weight: "Peso del paquete (kg)",
  width: "Ancho (cm)",
  height: "Alto (cm)",
  depth: "Profundidad (cm)",
};
const defaultSendFields = [
  "name",
  "description",
  "brand",
  "sku",
  "barcode",
  "categories",
  "tags",
  "seo_title",
  "seo_description",
];
async function api(path: string, csrf: string, body?: unknown) {
  const response = await request(
    path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
          body: JSON.stringify(body),
        },
  );
  const data = await response.json();
  if (!response.ok)
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : "No se completó la operación. Consultá el estado guardado antes de repetir.",
    );
  return data;
}
const display = (value: unknown) =>
  typeof value === "string" ? value : JSON.stringify(value, null, 2);

export function CommercialFlowPanel({
  ids,
  csrf,
  disabled,
  onOpen,
  onFilter,
  onRefresh,
  launch = 0,
}: {
  ids: Set<string>;
  csrf: string;
  disabled: boolean;
  onOpen: (id: string, tab?: string) => void;
  onFilter: (filter: string) => void;
  onRefresh: () => void;
  launch?: number;
}) {
  const [open, setOpen] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [job, setJob] = useState<Job>(),
    [jobs, setJobs] = useState<Job[]>([]),
    [review, setReview] = useState<Review>();
  const [authorize, setAuthorize] = useState(false),
    [running, setRunning] = useState(false),
    [reason, setReason] = useState("");
  const [facts, setFacts] = useState<Record<string, string[]>>({}),
    [fields, setFields] = useState(defaultSendFields),
    [toSend, setToSend] = useState<string[]>([]);
  const [preview, setPreview] = useState<{
      items: Receipt[];
      blocked?: { ecomm_id: string; reason?: string; blockers?: string[] }[];
      fingerprint: string;
    }>(),
    [results, setResults] = useState<Receipt[]>();
  const [showOnly, setShowOnly] = useState("all");
  const alive = useRef(true),
    pause = useRef(false),
    key = useRef(crypto.randomUUID());
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      pause.current = true;
    };
  }, []);
  const dirty = useRef(new Set<string>());
  const markDirty = useCallback((id: string, value: boolean) => {
    if (value) dirty.current.add(id);
    else dirty.current.delete(id);
  }, []);
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (dirty.current.size) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, []);
  async function run(action: () => Promise<void>) {
    if (
      dirty.current.size &&
      !window.confirm(
        "Hay cambios de ficha sin guardar. ¿Querés continuar? Guardá primero para conservarlos al cambiar de lote o recargar.",
      )
    )
      return;
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      if (alive.current) setError((e as Error).message);
    } finally {
      if (alive.current) setBusy(false);
    }
  }
  async function refresh(current?: Job) {
    const next = current || job;
    if (!next) return;
    const data = await api(`${root}/${next.id}`, csrf);
    if (alive.current) setJob(data);
  }
  async function inspect(current?: Job) {
    const next = current || job;
    if (!next) return;
    const data = (await api(`${root}/${next.id}/review`, csrf)) as Review;
    if (
      data.job.id !== next.id ||
      data.items.some(
        (row) => !data.job.items.some((i) => i.ecomm_id === row.ecomm_id),
      )
    )
      throw new Error("El resultado cambió de identidad de lote");
    if (alive.current) {
      setReview(data);
      setJob(data.job);
    }
  }
  useEffect(() => {
    if (!launch) return;
    void run(load);
    window.setTimeout(
      () =>
        document
          .querySelector('#commercial-three-step')
          ?.scrollIntoView({ block: "start" }),
      0,
    );
  }, [launch]);
  async function load() {
    const data = await api(root, csrf);
    setJobs(data.items || []);
  }
  useEffect(() => {
    if (
      !open ||
      !job ||
      job.commercial_flow.paused ||
      (!job.items.some((r) => ["PENDING", "RUNNING"].includes(r.state)) &&
        job.commercial_flow.send_batch?.state !== "QUEUED")
    )
      return;
    const timer = window.setInterval(() => {
      refresh().catch((e) => setError((e as Error).message));
    }, 2000);
    return () => clearInterval(timer);
  }, [open, job?.id, job?.revision]);
  async function executeFallback(current: Job) {
    pause.current = false;
    setRunning(true);
    try {
      for (let n = 0; n < 20 && alive.current && !pause.current; n++) {
        if (
          current.commercial_flow.paused ||
          !current.items.some((r) => r.state === "PENDING")
        )
          break;
        current = await api(`${root}/${current.id}/control/step`, csrf, {
          expected_revision: current.revision,
          confirm: true,
        });
        if (alive.current) setJob(current);
      }
      if (alive.current) await inspect(current);
    } finally {
      if (alive.current) setRunning(false);
    }
  }
  async function create() {
    if (!authorize || ids.size < 1 || ids.size > 20) return;
    const data = (await api(root, csrf, {
      request_key: key.current,
      ecomm_ids: [...ids],
      background: true,
      confirm: true,
    })) as Job;
    setJob(data);
    setReview(undefined);
    setAuthorize(false);
    key.current = crypto.randomUUID();
    if (!data.background_available) await executeFallback(data);
  }
  async function control(action: string) {
    if (!job) return;
    if (action === "pause") pause.current = true;
    const data = await api(`${root}/${job.id}/control/${action}`, csrf, {
      expected_revision: job.revision,
      confirm: true,
    });
    setJob(data);
    if (action === "resume" && !data.background_available)
      await executeFallback(data);
    if (action === "dispatch" && !data.background_available) {
      let current = data;
      for (
        let n = 1;
        n < 20 &&
        current.commercial_flow.send_batch?.items.some(
          (r: { state: string }) => r.state === "PENDING",
        ) &&
        !current.commercial_flow.paused;
        n++
      ) {
        current = await api(`${root}/${job.id}/control/dispatch`, csrf, {
          expected_revision: current.revision,
          confirm: true,
        });
        setJob(current);
      }
      await inspect(current);
    }
  }
  async function reviewFacts() {
    if (!job || !review || reason.trim().length < 20) return;
    const decisions = [];
    for (const row of review.items) {
      const chosen = row.facts.filter((f) =>
        (facts[row.ecomm_id] || []).includes(f.id),
      );
      for (const doc of row.documents) {
        const same = chosen.filter((f) => f.document_id === doc.id);
        if (same.length)
          decisions.push({
            ecomm_id: row.ecomm_id,
            expected_version: row.dossier_version,
            document_id: doc.id,
            document_version: doc.version,
            facts: same.map((f) => ({
              fact_id: f.id,
              expected_fact_version: f.version,
              reason,
            })),
          });
      }
    }
    if (!decisions.length) return;
    if (
      !window.confirm(
        "¿Aprobar únicamente los hechos marcados y sus citas? Esta revisión no aprueba fichas ni licencias multimedia.",
      )
    )
      return;
    const result = await api(`${root}/${job.id}/facts-review`, csrf, {
      decisions,
      confirm: true,
    });
    setFacts({});
    await inspect();
    if (result.results.some((r: { state: string }) => r.state === "BLOCKED"))
      setError(
        "Algunos hechos requieren revisión: consultá sus bloqueos. Las decisiones confirmadas se conservan individualmente.",
      );
  }
  async function prepareSends() {
    if (!job) return;
    const value = await api(`${root}/${job.id}/sends/preview`, csrf, {
      request_key: crypto.randomUUID(),
      confirm: true,
      items: toSend.map((id) => ({
        ecomm_id: id,
        selected_fields: fields,
        reason:
          "Revisé explícitamente identidad, destino, campos seleccionados, fuentes y permisos del lote comercial.",
      })),
    });
    setPreview(value);
    setResults(undefined);
  }
  async function send() {
    if (
      !job ||
      !preview ||
      !window.confirm(
        `¿Confirmás estos ${preview.items.length} envíos con los destinos y cambios mostrados? Las creaciones serán ocultas. No se repetirán resultados inciertos.`,
      )
    )
      return;
    const value = await api(`${root}/${job.id}/sends/confirm`, csrf, {
      receipt_ids: preview.items.map((r) => r.id),
      expected_fingerprint: preview.fingerprint,
      confirm: true,
    });
    setResults(value.items);
    setPreview(undefined);
    await inspect();
  }
  if (!production) return null;
  const jobIds = new Set(job?.items.map((r) => r.ecomm_id) || []);
  const items = (review?.items || []).filter(
    (r) =>
      showOnly === "all" ||
      (showOnly === "exceptions" && !!r.blocked) ||
      (showOnly === "update" && !!r.destinations?.length) ||
      (showOnly === "new" && !r.destinations?.length),
  );
  return (
    <>
    <CommercialThreeStep ids={ids} csrf={csrf} disabled={disabled} launch={launch} onRefresh={onRefresh} />
    <details className="commercial-advanced"><summary>Herramientas avanzadas</summary>
    <section
      className="r-notice commercial-flow"
      aria-label="Preparar fichas comerciales"
      data-testid="commercial-flow"
    >
      <h3>Preparar fichas comerciales</h3>
      <details>
        <summary>Guía rápida para Mercedes</summary>
        <ol>
          <li>
            Seleccioná hasta 20 variantes y pulsá Generar fichas. Confirmá el
            alcance y presupuesto.
          </li>
          <li>
            Revisá fuentes y citas; cuando falten datos, consultá el motivo o
            elegí una fuente permitida. Una referencia no equivale a un
            original.
          </li>
          <li>
            Revisá los hechos y compará propuestas. Aceptá, editá o rechazá
            campos y guardá un borrador, aunque sea parcial.
          </li>
          <li>
            Confirmá categorías reales y permisos de imágenes/videos por
            separado.
          </li>
          <li>
            Seleccioná productos y campos para Tiendanube. Revisá el resumen y
            confirmá: crear queda oculto; actualizar conserva lo no
            seleccionado.
          </li>
          <li>
            Consultá comprobantes y excepciones; no repitas envíos inciertos.
            Podés pausar y recuperar el trabajo.
          </li>
        </ol>
      </details>
      <p>
        {ids.size} variantes seleccionadas · hasta 20 por lote. Investigación,
        revisión y envío desde este espacio.
      </p>
      <div className="b-toolbar">
        <button
          type="button"
          className="d-primary"
          disabled={disabled || ids.size < 1 || ids.size > 20}
          onClick={() => {
            setOpen(true);
            void run(load);
          }}
        >
          Generar fichas
        </button>
        <button
          type="button"
          disabled={disabled}
          onClick={() => {
            if (open) pause.current = true;
            setOpen(!open);
            if (!open) void run(load);
          }}
        >
          Recuperar trabajo y revisión
        </button>
        <button
          type="button"
          disabled={disabled || busy}
          onClick={() => {
            if (!dirty.current.size) onRefresh();
            else
              setError(
                "Guardá los cambios de ficha antes de actualizar la tabla.",
              );
          }}
        >
          Actualizar tabla e indicadores
        </button>
        <button
          type="button"
          disabled={disabled}
          onClick={() => onFilter("commercial_pending")}
        >
          Fichas incompletas
        </button>
        <button
          type="button"
          disabled={disabled}
          onClick={() => onFilter("tn_api_no_match")}
        >
          Sin coincidencia en captura TN
        </button>
        <button
          type="button"
          disabled={disabled}
          onClick={() => onFilter("tn_content_changed")}
        >
          Ficha modificada después del envío
        </button>
      </div>
      {(disabled || ids.size < 1 || ids.size > 20) && (
        <p role="note">
          {ids.size < 1
            ? "Seleccioná una variante o hasta 20 para generar fichas."
            : ids.size > 20
              ? "El límite es 20 variantes. Reducí la selección."
              : "Guardá cambios pendientes, cerrá la ficha individual y comprobá permisos de edición para continuar."}
        </p>
      )}
      {open && (
        <>
          <details open={!job}>
            <summary>Investigar la selección actual</summary>
            <CommercialResearchStatus />{" "}
            <p>
              La investigación usa sólo los proveedores, dominios y límites
              configurados. Los marketplaces son referencias secundarias. No se
              aprueban datos, licencias ni publicaciones automáticamente.
            </p>
            {!capabilities?.executor && (
              <p role="status">
                El ejecutor del servidor no está habilitado. Se usa
                procesamiento incremental mientras este panel está abierto; el
                avance queda guardado para reanudar. Habilitar el ejecutor
                existente requiere revisión de configuración, sin servicios
                nuevos.
              </p>
            )}
            <label>
              <input
                type="checkbox"
                checked={authorize}
                onChange={(e) => setAuthorize(e.target.checked)}
              />
              Autorizo investigar estas {ids.size} variantes con los proveedores
              y el presupuesto configurados; revisaré los hechos y contenidos
              antes de enviarlos.
            </label>
            <button
              type="button"
              disabled={
                busy || disabled || !authorize || !ids.size || ids.size > 20
              }
              onClick={() => void run(create)}
            >
              Confirmar generación del lote
            </button>
          </details>
          <details>
            <summary>Recuperar lotes guardados · {jobs.length}</summary>{" "}
            <button
              type="button"
              disabled={busy}
              onClick={() => void run(load)}
            >
              Actualizar lotes guardados
            </button>
            <ul>
              {jobs.map((j) => (
                <li key={j.id}>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      pause.current = true;
                      setJob(j);
                      setReview(undefined);
                      setPreview(undefined);
                      setResults(undefined);
                      void run(() => inspect(j));
                    }}
                  >
                    Lote de {j.total} variantes ·{" "}
                    {
                      j.items.filter((i) =>
                        ["IMPORTED", "ALREADY_PRESENT"].includes(i.state),
                      ).length
                    }{" "}
                    documentadas ·{" "}
                    {j.commercial_flow.paused ? "Pausado" : "Guardado"}
                  </button>
                </li>
              ))}
            </ul>
          </details>
          {error && <p role="alert">{error}</p>}
          {job && (
            <section aria-label="Avance del lote comercial">
              <p>
                {job.items.filter((i) => i.state === "PENDING").length}{" "}
                pendientes ·{" "}
                {job.items.filter((i) => i.state === "RUNNING").length} en
                proceso ·{" "}
                {job.items.filter((i) => i.state === "BLOCKED").length}{" "}
                excepciones ·{" "}
                {review?.job.id === job.id
                  ? review.items.filter((row) => row.workspace_version > 0)
                      .length
                  : job.items.filter((i) => i.public_state === "DRAFT_SAVED")
                      .length}{" "}
                fichas guardadas
              </p>
              {job.commercial_flow.send_batch && !job.background_available && (
                <button
                  type="button"
                  disabled={busy || job.commercial_flow.paused}
                  onClick={() => void run(() => control("dispatch"))}
                >
                  Continuar envíos confirmados (no repite resultados inciertos)
                </button>
              )}
              {job.commercial_flow.send_batch && (
                <p role="status">
                  Envíos confirmados:{" "}
                  {
                    job.commercial_flow.send_batch.items.filter(
                      (r) => r.state === "SUCCEEDED",
                    ).length
                  }{" "}
                  completados ·{" "}
                  {
                    job.commercial_flow.send_batch.items.filter(
                      (r) => r.state === "PENDING",
                    ).length
                  }{" "}
                  pendientes ·{" "}
                  {
                    job.commercial_flow.send_batch.items.filter(
                      (r) => !["SUCCEEDED", "PENDING"].includes(r.state),
                    ).length
                  }{" "}
                  para revisar. {job.commercial_flow.send_batch.state}
                </p>
              )}
              <p>
                Consultas reservadas: {job.search_requests}/
                {job.search_batch_limit} por lote · límite diario global{" "}
                {job.search_daily_limit}. {job.cost_notice}
              </p>
              <p>
                {job.commercial_flow.paused
                  ? "Lote pausado; el paso en curso puede terminar."
                  : job.background_available && job.commercial_flow.background
                    ? "El servidor continúa aunque cierres el navegador."
                    : "Avance incremental guardado; podés recuperarlo al volver."}
              </p>
              <button
                type="button"
                disabled={busy || job.commercial_flow.paused}
                onClick={() => void run(() => control("pause"))}
              >
                Pausar
              </button>
              <button
                type="button"
                disabled={busy || !job.commercial_flow.paused}
                onClick={() => void run(() => control("resume"))}
              >
                Reanudar
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void run(() => control("recover"))}
              >
                Recuperar interrupción vencida
              </button>
              <button
                type="button"
                disabled={
                  busy ||
                  job.commercial_flow.paused ||
                  running ||
                  job.background_available
                }
                onClick={() => void run(() => executeFallback(job))}
              >
                Continuar procesamiento incremental
              </button>
              <button
                type="button"
                disabled={busy || running}
                onClick={() => void run(() => inspect())}
              >
                Revisar resultados del lote
              </button>
              <details>
                <summary>Avance por producto · {job.total} variantes</summary>{" "}
                <ul>
                  {job.items.map((i) => (
                    <li key={i.ecomm_id}>
                      Ecomm {i.ecomm_id} ·{" "}
                      {labels[i.public_state || i.state] ||
                        "Revisión pendiente"}
                      {i.error && ` · ${i.error}`}
                    </li>
                  ))}
                </ul>
              </details>
            </section>
          )}
          {review && job && (
            <>
              <label>
                Mostrar resultados{" "}
                <select
                  aria-label="Mostrar resultados del lote"
                  value={showOnly}
                  onChange={(e) => setShowOnly(e.target.value)}
                >
                  <option value="all">Todos</option>
                  <option value="exceptions">Excepciones</option>
                  <option value="new">
                    Sin destino validado (no demuestra ausencia)
                  </option>
                  <option value="update">Con destino para actualizar</option>
                </select>
              </label>
              <label>
                Motivo de la revisión de fuentes y hechos{" "}
                <textarea
                  value={reason}
                  maxLength={600}
                  onChange={(e) => setReason(e.target.value)}
                />
              </label>
              <div aria-label="Revisión de productos del lote">
                {items.map((row) => (
                  <article
                    data-testid={`commercial-flow-${row.ecomm_id}`}
                    key={row.ecomm_id}
                    className="i-source"
                  >
                    <h4>
                      {row.identity?.product_name || `Ecomm ${row.ecomm_id}`} ·{" "}
                      {row.identity?.variant_description} · SKU{" "}
                      {row.identity?.sku} · Ecomm {row.ecomm_id}
                    </h4>
                    {row.blocked ? (
                      <p role="status">{row.blocked}</p>
                    ) : (
                      <>
                        <p>
                          Cobertura:{" "}
                          {row.coverage?.fields.filter((f) => f.filled)
                            .length || 0}
                          /{row.coverage?.total_fields || 18} campos con
                          contenido;{" "}
                          {row.coverage?.fields.filter(
                            (f) => f.state === "APPROVED_BACKED",
                          ).length || 0}{" "}
                          con respaldo vigente. Contenido presente no equivale a
                          aprobación.
                        </p>
                        <p>
                          Stock capturado en Ecomm-App:{" "}
                          {row.commercial_data?.stock_at_capture ??
                            "No disponible"}{" "}
                          · fecha{" "}
                          {row.commercial_data?.captured_at || "desconocida"}.
                          Referencia informativa: no autoriza modificar
                          inventario. Peso neto documental y peso logístico del
                          paquete son datos separados.
                        </p>
                        <section aria-label="Fuentes y acciones de investigación">
                          {["BLOCKED", "PENDING"].includes(
                            row.research?.state || "",
                          ) && (
                            <>
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() =>
                                  void run(async () => {
                                    const current = await api(
                                      `${root}/${job.id}`,
                                      csrf,
                                    );
                                    await api(
                                      `/api/ecomm-app/workspace/research/automation/${job.id}/revisit-references`,
                                      csrf,
                                      {
                                        expected_revision: current.revision,
                                        ecomm_id: row.ecomm_id,
                                        confirm: true,
                                      },
                                    );
                                    const updated = await api(
                                      `${root}/${job.id}`,
                                      csrf,
                                    );
                                    setJob(updated);
                                    await inspect(updated);
                                  })
                                }
                              >
                                Revisar referencias internas y recuperar este
                                producto
                              </button>
                              <small>
                                Prepara la referencia sin consultas externas ni
                                reiniciar intentos o presupuesto. El lote queda
                                pausado; revisá la fuente y elegí Reanudar para
                                autorizar la captura.
                              </small>
                            </>
                          )}
                          {row.research?.error && (
                            <p role="status">{row.research.error}</p>
                          )}
                          {Object.entries(
                            row.research?.context?.hints || {},
                          ).map(([key, hints]) => (
                            <p key={key}>
                              {key === "brand"
                                ? "Marca candidata"
                                : "Fabricante candidato"}
                              : {hints.map((h) => h.value).join(" · ")}{" "}
                              (información interna, no aprobación automática)
                            </p>
                          ))}
                          {row.research?.search?.results?.map((c) => (
                            <div key={c.url}>
                              <p>
                                {c.url} ·{" "}
                                {c.source_kind === "OFFICIAL_CANDIDATE"
                                  ? "Dominio permitido; fuente pendiente de verificar"
                                  : "Dominio no autorizado o referencia secundaria"}
                                {c.score !== undefined
                                  ? ` · puntuación orientativa ${c.score}/100 (no prueba identidad)`
                                  : ""}
                              </p>
                              <p>
                                {c.identity_signals?.join("; ")}{" "}
                                {c.identity_blockers?.join("; ")}
                              </p>
                              {c.source_kind !== "OFFICIAL_CANDIDATE" ? (
                                <p>
                                  Solicitá al administrador revisar este dominio
                                  antes de capturarlo. No se agregará
                                  automáticamente a los permitidos.
                                </p>
                              ) : (
                                <>
                                  <button
                                    type="button"
                                    disabled={
                                      busy ||
                                      !["PENDING", "BLOCKED"].includes(
                                        row.research?.state || "",
                                      ) ||
                                      reason.trim().length < 20 ||
                                      !!c.identity_blockers?.length
                                    }
                                    onClick={() =>
                                      void run(async () => {
                                        if (
                                          !window.confirm(
                                            "¿Seleccionar esta fuente candidata de la misma variante? No aprueba sus hechos ni sus permisos.",
                                          )
                                        )
                                          return;
                                        const current = await api(
                                          `${root}/${job.id}`,
                                          csrf,
                                        );
                                        await api(
                                          `/api/ecomm-app/workspace/research/automation/${job.id}/select-source`,
                                          csrf,
                                          {
                                            expected_revision: current.revision,
                                            ecomm_id: row.ecomm_id,
                                            url: c.url,
                                            reason,
                                            confirm: true,
                                          },
                                        );
                                        const updated = await api(
                                          `${root}/${job.id}`,
                                          csrf,
                                        );
                                        setJob(updated);
                                        if (
                                          !updated.background_available &&
                                          !updated.commercial_flow.paused
                                        )
                                          await executeFallback(updated);
                                        else await inspect(updated);
                                      })
                                    }
                                  >
                                    Seleccionar fuente y continuar
                                  </button>
                                  {!["PENDING", "BLOCKED"].includes(
                                    row.research?.state || "",
                                  ) && (
                                    <p>
                                      El original ya fue procesado o está en
                                      curso. Revisá sus evidencias; no se repite
                                      la descarga.
                                    </p>
                                  )}
                                  {(reason.trim().length < 20 ||
                                    !!c.identity_blockers?.length) && (
                                    <small>
                                      {c.identity_blockers?.length
                                        ? "Resolver primero el conflicto de identidad; no se descargará este resultado."
                                        : "Indicá el motivo de revisión (mínimo 20 caracteres)."}
                                    </small>
                                  )}
                                </>
                              )}
                            </div>
                          ))}
                        </section>
                        <details>
                          <summary>
                            Fuentes, hechos y citas para revisar
                          </summary>
                          {row.documents.map((doc) => (
                            <div key={doc.id}>
                              <p>
                                {doc.body.title} ·{" "}
                                {doc.body.source.reference_url} ·{" "}
                                {doc.body.source.review_state} · SHA-256{" "}
                                {doc.body.original?.sha256 || "no disponible"}
                                {doc.body.parse_status === "REFERENCE_ONLY"
                                  ? " · Referencia sin contenido: 0 bytes; este hash identifica la URL, no un original."
                                  : ` · Original: ${doc.body.original?.size ?? "tamaño desconocido"} bytes`}
                              </p>
                              {doc.issues.map((v) => (
                                <p key={v}>{v}</p>
                              ))}
                              <button
                                type="button"
                                disabled={
                                  busy ||
                                  reason.trim().length < 20 ||
                                  doc.issues.length > 0
                                }
                                onClick={() =>
                                  void run(async () => {
                                    if (
                                      !window.confirm(
                                        "¿Confirmás que revisaste la procedencia oficial y la identidad de esta fuente? No aprueba sus hechos ni imágenes.",
                                      )
                                    )
                                      return;
                                    await api(
                                      `${root}/${job.id}/source-review`,
                                      csrf,
                                      {
                                        ecomm_id: row.ecomm_id,
                                        document_id: doc.id,
                                        document_version: doc.version,
                                        reason,
                                        confirm: true,
                                      },
                                    );
                                    await inspect();
                                  })
                                }
                              >
                                Confirmar procedencia revisada y extraer datos
                              </button>
                            </div>
                          ))}
                          {row.facts.map((f) => (
                            <label key={f.id}>
                              <input
                                type="checkbox"
                                checked={(facts[row.ecomm_id] || []).includes(
                                  f.id,
                                )}
                                disabled={
                                  f.state !== "PENDING" || f.blockers.length > 0
                                }
                                onChange={(e) =>
                                  setFacts((old) => ({
                                    ...old,
                                    [row.ecomm_id]: e.target.checked
                                      ? [...(old[row.ecomm_id] || []), f.id]
                                      : (old[row.ecomm_id] || []).filter(
                                          (id) => id !== f.id,
                                        ),
                                  }))
                                }
                              />
                              {f.field}: {f.value} · {f.state}
                              <blockquote>{f.quote}</blockquote>
                              <small>
                                {f.document_id} · {f.location} ·{" "}
                                {f.blockers.join("; ")}
                              </small>
                            </label>
                          ))}
                        </details>
                        <RowEditor
                          row={row}
                          csrf={csrf}
                          disabled={busy || disabled}
                          onSaved={() => void run(() => inspect())}
                          onDirty={markDirty}
                        />
                        <details>
                          <summary>
                            Categorías sugeridas y selección real
                          </summary>
                          <p>{row.taxonomy?.reason}</p>
                          <p>
                            {row.taxonomy?.candidates
                              .map((c) => `${c.name} (ID ${c.id})`)
                              .join(" · ") ||
                              "Sin coincidencia inequívoca: seleccioná manualmente categorías reales."}
                          </p>
                          <CategoryChoice
                            row={row}
                            options={review.options.categories}
                            csrf={csrf}
                            jobId={job.id}
                            onSaved={() => void run(() => inspect())}
                          />
                          <p>
                            Consultá categorías/depósitos reales desde «Corregir
                            ficha y datos comerciales». La clasificación
                            editorial se revisa separadamente.
                          </p>
                        </details>
                        <details>
                          <summary>
                            Fotos y videos candidatos · permisos separados
                          </summary>
                          {row.media.map((media) => (
                            <div key={media.url}>
                              <p>
                                {media.kind} · {media.url} · fuente{" "}
                                {media.source_url} · {media.authorization}
                              </p>
                              <p>{media.blockers.join("; ")}</p>
                              <button
                                type="button"
                                disabled={
                                  busy ||
                                  row.fields.media.some(
                                    (r) => r.url === media.url,
                                  )
                                }
                                onClick={() =>
                                  void run(async () => {
                                    await saveWorkspace(
                                      row.ecomm_id,
                                      {
                                        ...row.fields,
                                        media: [
                                          ...row.fields.media,
                                          {
                                            kind: media.kind,
                                            url: media.url,
                                            alt: media.alt,
                                            source_url: media.source_url,
                                          },
                                        ],
                                      },
                                      "DRAFT",
                                      row.workspace_version,
                                      csrf,
                                    );
                                    await inspect();
                                  })
                                }
                              >
                                Incorporar candidato sin aprobar derechos
                              </button>
                            </div>
                          ))}
                        </details>
                        <details>
                          <summary>
                            Destino y diferencias con Tiendanube
                          </summary>
                          {row.destinations?.map((d) => (
                            <p key={d.product_id}>
                              Actualizar producto {d.product_id} · variante{" "}
                              {d.variant_id}
                            </p>
                          ))}
                          <p>
                            {row.channel_differences?.notice} ·{" "}
                            {row.channel_differences?.captured_at}
                          </p>
                          <button
                            type="button"
                            disabled={busy || row.destinations?.length !== 1}
                            onClick={() =>
                              void run(async () => {
                                await api(
                                  `${root}/${job.id}/channel-read/${row.ecomm_id}`,
                                  csrf,
                                  {},
                                );
                                await inspect();
                              })
                            }
                          >
                            Consultar diferencias del destino (sólo lectura)
                          </button>
                          {row.channel_differences?.fields.map((f) => (
                            <p key={f.field}>
                              {f.field}: KIKI «{display(f.current)}» ·
                              Tiendanube «{display(f.remote)}» ·{" "}
                              {f.different
                                ? "Diferente en captura"
                                : "Igual en captura"}
                            </p>
                          ))}
                          <p>{row.channel_candidates?.reason}</p>
                          {row.channel_candidates?.items.map((c) => (
                            <div key={c.product_id}>
                              <p>
                                Candidato {c.product_id} · variante{" "}
                                {c.variant_id} · captura {c.captured_at} ·{" "}
                                {display(c.evidence)}
                              </p>
                              <p>{c.blockers.join("; ")}</p>
                              <button
                                type="button"
                                disabled={
                                  busy ||
                                  !c.can_review ||
                                  reason.trim().length < 20
                                }
                                onClick={() =>
                                  void run(async () => {
                                    if (
                                      !window.confirm(
                                        "¿Revisaste nombre, marca, presentación, cantidad, unidad/pack y códigos? Se guardará una vinculación interna, sin modificar la tienda.",
                                      )
                                    )
                                      return;
                                    await api(
                                      `${root}/${job.id}/link/${row.ecomm_id}`,
                                      csrf,
                                      {
                                        product_id: c.product_id,
                                        variant_id: c.variant_id,
                                        expected_fingerprint: c.fingerprint,
                                        checks: [
                                          "name",
                                          "brand",
                                          "presentation",
                                          "quantity",
                                          "sale_type",
                                          "codes",
                                        ],
                                        reason,
                                        confirm: true,
                                      },
                                    );
                                    await inspect();
                                  })
                                }
                              >
                                Validar vinculación con este producto existente
                              </button>
                            </div>
                          ))}
                        </details>
                        <label>
                          <input
                            type="checkbox"
                            checked={toSend.includes(row.ecomm_id)}
                            onChange={(e) => {
                              setToSend(
                                e.target.checked
                                  ? [...toSend, row.ecomm_id]
                                  : toSend.filter((v) => v !== row.ecomm_id),
                              );
                              setPreview(undefined);
                            }}
                          />
                          Incluir esta variante en la previsualización de envíos
                        </label>
                      </>
                    )}
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onOpen(row.ecomm_id, "Evidencias")}
                    >
                      Consulta avanzada de la variante
                    </button>
                  </article>
                ))}
              </div>
              <button
                type="button"
                disabled={
                  busy ||
                  reason.trim().length < 20 ||
                  !Object.values(facts).some((v) => v.length)
                }
                onClick={() => void run(reviewFacts)}
              >
                Aprobar hechos seleccionados y preparar propuestas
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  void run(async () => {
                    await control("proposals");
                    await inspect();
                  })
                }
              >
                Generar propuestas desde hechos ya aprobados
              </button>
              <CommercialBulkReview
                ids={jobIds}
                csrf={csrf}
                disabled={busy || disabled}
                onOpen={(id) => onOpen(id, "Ficha")}
              />
              <GroupedMedia
                rows={review.items}
                jobId={job.id}
                csrf={csrf}
                onDone={() => void run(() => inspect())}
              />
              <details>
                <summary>Clasificación editorial versionada</summary>
                <TaxonomyReview
                  ids={jobIds}
                  csrf={csrf}
                  disabled={busy || disabled}
                />
              </details>
              <details>
                <summary>
                  Enviar a Tiendanube · {toSend.length} variantes seleccionadas
                </summary>
                <p>
                  Se conservan los campos no seleccionados. Precios y stock
                  requieren fuente autorizada; el inventario se administra por
                  depósito real. Ninguna revisión documental autoriza por sí
                  sola una publicación.
                </p>
                <fieldset disabled={busy}>
                  {Object.entries(sendFields).map(([key, label]) => (
                    <label key={key}>
                      <input
                        type="checkbox"
                        checked={fields.includes(key)}
                        onChange={(e) => {
                          setFields(
                            e.target.checked
                              ? [...fields, key]
                              : fields.filter((v) => v !== key),
                          );
                          setPreview(undefined);
                        }}
                      />
                      {label}
                    </label>
                  ))}
                </fieldset>
                <button
                  type="button"
                  disabled={
                    busy || disabled || !toSend.length || !fields.length
                  }
                  onClick={() => void run(prepareSends)}
                >
                  Previsualizar destinos y modificaciones del lote
                </button>
                {preview && (
                  <>
                    {preview.blocked?.map((r) => (
                      <p key={r.ecomm_id} role="status">
                        Ecomm {r.ecomm_id}: no se enviará.{" "}
                        {r.reason || r.blockers?.join("; ")}
                      </p>
                    ))}
                    <ul>
                      {preview.items.map((r) => (
                        <li key={r.id}>
                          Ecomm {r.ecomm_id} ·{" "}
                          {r.operation === "CREATE_HIDDEN"
                            ? "Crear oculto"
                            : "Actualizar"}{" "}
                          · destino {r.target_product_id || "nuevo"} ·{" "}
                          {labels[r.state] || r.state}
                          <pre
                            style={{
                              whiteSpace: "pre-wrap",
                              overflowWrap: "anywhere",
                            }}
                          >
                            {display(r.field_plan || r.payload_preview)}
                          </pre>
                          {r.blockers?.join("; ")}
                        </li>
                      ))}
                    </ul>
                    <button
                      type="button"
                      disabled={
                        busy ||
                        !preview.items.length ||
                        preview.items.some((r) => r.state !== "PREVIEW")
                      }
                      onClick={() => void run(send)}
                    >
                      Confirmar envío del lote a Tiendanube
                    </button>
                  </>
                )}
                {results && (
                  <ul>
                    {results.map((r) => (
                      <li key={r.id}>
                        Ecomm {r.ecomm_id}: {labels[r.state] || r.state} ·
                        producto {r.target_product_id || "sin confirmar"}
                        {r.product_admin_url && (
                          <>
                            {" "}
                            ·{" "}
                            <a
                              href={r.product_admin_url}
                              rel="noreferrer noopener"
                              target="_blank"
                            >
                              Revisar destino
                            </a>
                          </>
                        )}
                        {r.pending_operations?.length
                          ? ` · ${r.pending_operations.length} operaciones pendientes`
                          : ""}
                      </li>
                    ))}
                  </ul>
                )}
              </details>
            </>
          )}
          <details>
            <summary>Revisión mensual del catálogo</summary>
            <PeriodicReviewPanel
              csrf={csrf}
              disabled={busy || disabled}
              onOpen={(id, tab) => onOpen(id, tab)}
            />
          </details>
        </>
      )}
    </section>
    </details>
    </>
  );
}

function RowEditor({
  row,
  csrf,
  disabled,
  onSaved,
  onDirty,
}: {
  row: Row;
  csrf: string;
  disabled: boolean;
  onSaved: () => void;
  onDirty: (id: string, dirty: boolean) => void;
}) {
  const [fields, setFields] = useState(row.fields),
    [error, setError] = useState(""),
    [saving, setSaving] = useState(false);
  useEffect(() => setFields(row.fields), [row.workspace_version, row.fields]);
  useEffect(() => {
    onDirty(
      row.ecomm_id,
      JSON.stringify(fields) !== JSON.stringify(row.fields),
    );
    return () => onDirty(row.ecomm_id, false);
  }, [fields, row.fields, row.ecomm_id, onDirty]);
  return (
    <details>
      <summary>Corregir ficha y datos comerciales</summary>
      <fieldset disabled={disabled || saving}>
        <CommercialBackofficeFields
          fields={fields}
          onChange={(key, value) =>
            setFields((old) => ({ ...old, [key]: value }))
          }
          readiness={assessCommercialReadiness(fields)}
          categories={[]}
          allowExternalResources={false}
        />
        {typeof row.proposal?.fields?.seo_keywords?.value === "string" && (
          <button
            type="button"
            onClick={() =>
              setFields((old) => ({
                ...old,
                tiendanube: {
                  ...old.tiendanube,
                  tags: String(row.proposal!.fields!.seo_keywords.value),
                },
              }))
            }
          >
            Proponer tags desde palabras clave respaldadas (guardar tras
            revisar)
          </button>
        )}
        <TiendanubeProductFields
          fields={fields}
          csrf={csrf}
          onChange={(value) =>
            setFields((old) => ({ ...old, tiendanube: value }))
          }
        />
        <button
          type="button"
          onClick={() => {
            setSaving(true);
            setError("");
            saveWorkspace(
              row.ecomm_id,
              fields,
              "DRAFT",
              row.workspace_version,
              csrf,
            )
              .then(() => {
                onDirty(row.ecomm_id, false);
                onSaved();
              })
              .catch((e) => setError((e as Error).message))
              .finally(() => setSaving(false));
          }}
        >
          Guardar ficha de esta variante
        </button>
        {error && <p role="alert">{error}</p>}
      </fieldset>
    </details>
  );
}
function CategoryChoice({
  row,
  options,
  csrf,
  jobId,
  onSaved,
}: {
  row: Row;
  options: Review["options"]["categories"];
  csrf: string;
  jobId: string;
  onSaved: () => void;
}) {
  const [parent, setParent] = useState(""),
    [child, setChild] = useState(""),
    [copy, setCopy] = useState(false),
    [error, setError] = useState("");
  return (
    <div>
      <label>
        Categoría real{" "}
        <select
          aria-label={`Categoría real ${row.ecomm_id}`}
          value={parent}
          onChange={(e) => {
            setParent(e.target.value);
            setChild("");
          }}
        >
          <option value="">Seleccionar categoría</option>
          {options.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Subcategoría real{" "}
        <select
          aria-label={`Subcategoría real ${row.ecomm_id}`}
          value={child}
          onChange={(e) => setChild(e.target.value)}
        >
          <option value="">Sin subcategoría</option>
          {options
            .filter((c) => String(c.parent) === parent)
            .map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
        </select>
      </label>
      <label>
        <input
          type="checkbox"
          checked={copy}
          onChange={(e) => setCopy(e.target.checked)}
        />
        Usar también estos nombres como clasificación editorial manual (no
        declaración del fabricante)
      </label>
      <button
        type="button"
        disabled={!parent}
        onClick={() =>
          void api(`${root}/${jobId}/categories/${row.ecomm_id}`, csrf, {
            expected_version: row.workspace_version,
            category_ids: [parent, child].filter(Boolean).map(Number),
            update_editorial_labels: copy,
            confirm: true,
          })
            .then(onSaved)
            .catch((e) => setError((e as Error).message))
        }
      >
        Confirmar categorías seleccionadas
      </button>
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
function GroupedMedia({
  rows,
  jobId,
  csrf,
  onDone,
}: {
  rows: Row[];
  jobId: string;
  csrf: string;
  onDone: () => void;
}) {
  const [chosen, setChosen] = useState<string[]>([]),
    [grants, setGrants] = useState<
      Record<
        string,
        { document: string; location: string; quote: string; reason: string }
      >
    >({}),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const resources = rows
    .filter((r) => !r.blocked)
    .flatMap((row) =>
      row.fields.media.map((media) => ({
        row,
        media,
        key: row.ecomm_id + ":" + media.url,
      })),
    );
  return (
    <details>
      <summary>Revisar permisos multimedia en conjunto</summary>
      <p>
        Seleccioná hasta 20 recursos ya guardados. Cada permiso conserva su
        cita, versión, producto y presentación. Una imagen pública no otorga
        derechos.
      </p>
      {rows
        .filter((r) => r.fields.media?.length)
        .map((row) => (
          <fieldset key={row.ecomm_id} disabled={busy}>
            <legend>
              Ecomm {row.ecomm_id} · {row.fields.presentation}
            </legend>
            {resources
              .filter((r) => r.row === row)
              .map((r) => (
                <label key={r.key}>
                  <input
                    type="checkbox"
                    checked={chosen.includes(r.key)}
                    onChange={(e) =>
                      setChosen(
                        e.target.checked
                          ? [...chosen, r.key]
                          : chosen.filter((k) => k !== r.key),
                      )
                    }
                  />
                  {r.media.kind} · {r.media.url}
                </label>
              ))}
            {(["document", "location", "quote", "reason"] as const).map(
              (key) => (
                <label key={key}>
                  {
                    {
                      document: "ID del documento del permiso de esta variante",
                      location: "Ubicación literal",
                      quote:
                        "Cita de autorización que incluya los recursos seleccionados",
                      reason: "Motivo de revisión y alcance comercial",
                    }[key]
                  }
                  <textarea
                    value={grants[row.ecomm_id]?.[key] || ""}
                    onChange={(e) =>
                      setGrants((old) => ({
                        ...old,
                        [row.ecomm_id]: {
                          ...(old[row.ecomm_id] || {
                            document: "",
                            location: "",
                            quote: "",
                            reason: "",
                          }),
                          [key]: e.target.value,
                        },
                      }))
                    }
                  />
                </label>
              ),
            )}
          </fieldset>
        ))}
      <button
        type="button"
        disabled={busy || !chosen.length || chosen.length > 20}
        onClick={async () => {
          if (
            !window.confirm(
              "¿Aprobar individualmente los permisos seleccionados con las citas revisadas? No se aprueban hechos ni se envían recursos todavía.",
            )
          )
            return;
          setBusy(true);
          setError("");
          try {
            await api(`${root}/${jobId}/media-review`, csrf, {
              confirm: true,
              items: resources
                .filter((r) => chosen.includes(r.key))
                .map(({ row, media }) => {
                  const grant = grants[row.ecomm_id];
                  const doc = row.documents.find(
                    (d) => d.id === grant?.document,
                  );
                  return {
                    ecomm_id: row.ecomm_id,
                    expected_dossier_version: row.dossier_version,
                    expected_workspace_version: row.workspace_version,
                    document_id: grant?.document || "",
                    document_version: doc?.version || 1,
                    media_url: media.url,
                    media_kind: media.kind,
                    source_url: media.source_url,
                    location: grant?.location || "",
                    quote: grant?.quote || "",
                    reason: grant?.reason || "",
                    decision: "APPROVED",
                    licence_basis: "DOCUMENTED_LICENSE",
                  };
                }),
            });
            setChosen([]);
            onDone();
          } catch (e) {
            setError((e as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        Aprobar permisos seleccionados
      </button>
      {error && <p role="alert">{error}</p>}
    </details>
  );
}
