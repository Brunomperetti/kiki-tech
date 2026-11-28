import {
  production,
  canWrite,
  availableFeature,
  environmentText,
} from "./runtime";
import { GenerationReadiness } from "./GenerationReadiness";
import { TiendanubeProductFields } from "./TiendanubeProductFields";
import { ChannelsPanel } from "./ChannelsPanel";
import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import {
  CommercialBackofficeFields,
  assessCommercialReadiness,
} from "../components/CommercialBackofficeFields";
import type {
  EcommApiProductEdit,
  EcommEditableFields,
  EcommEditStatus,
} from "../types/ecomm-app";
import {
  CatalogError,
  captureDate,
  request,
  unavailable,
  type Variant,
} from "./catalog-adapter";
import {
  cloneFields,
  confirmMonthlyReview,
  compatibleWithRow,
  fieldKeys,
  getWorkspace,
  sameIdentity,
  saveWorkspace,
  stateLabels,
} from "./workspace-adapter";
import { ResearchPanel, ResearchSummary } from "./ResearchPanel";
import { Stage2PilotSummary, naturalSeedPilotId } from "./Stage2PilotSummary";
import { AutomationFlowPanel } from "./AutomationFlowPanel";
import { ProposalPanel } from "./ProposalPanel";
import { CommercialCoveragePanel } from "./CommercialCoverage";
import { MediaReview } from "./MediaReview";
import { MamaPilotSummary } from "./MamaPilot";
import { mamaPilotId } from "./mama-pilot";
import { HileretPilotSummary } from "./HileretPilot";
import { isAuxiliaryPilot, isHileret } from "./hileret-pilot";

type Props = {
  proposalId?: number;
  gtinEvidence?: ReactNode;
  variant: Variant;
  csrf: string;
  username: string;
  tab: string;
  onTab: (tab: string) => void;
  onDirty: (value: boolean) => void;
  onBusy: (value: boolean) => void;
  onChannelsReviewed: () => void;
  onRecord: (record: EcommApiProductEdit) => void;
  onAuthenticated: (value: unknown) => void;
  onClose: () => void;
};
const tabs = ["Ficha", "Evidencias", "IA", "Canales", "Historial"];
const show = (value: unknown) =>
  typeof value === "string" ? value || "Sin valor" : JSON.stringify(value);
export function PersistentWorkspace({
  variant,
  proposalId,
  gtinEvidence,
  csrf,
  username,
  tab,
  onTab,
  onDirty,
  onBusy,
  onRecord,
  onChannelsReviewed,
  onAuthenticated,
  onClose,
}: Props) {
  const [record, setRecord] = useState<EcommApiProductEdit>();
  const [fields, setFields] = useState<EcommEditableFields>();
  const [status, setStatus] = useState<EcommEditStatus>("DRAFT");
  const [remote, setRemote] = useState<EcommApiProductEdit>();
  const [loading, setLoading] = useState(true),
    [saving, setSaving] = useState(false);
  const [error, setError] = useState(""),
    [message, setMessage] = useState("");
  const [identityBlocked, setIdentityBlocked] = useState(false),
    [reauth, setReauth] = useState(false);
  const [password, setPassword] = useState("");
  const [loadRevision, reload] = useState(0);
  const [channelBusy, setChannelBusy] = useState(false);
  const [researchBusy, setResearchBusy] = useState(false);
  const [sourceLinkBusy, setSourceLinkBusy] = useState(false);
  const [researchStart, setResearchStart] = useState(0);
  const [proposalBusy, setProposalBusy] = useState(false),
    [proposalDirty, setProposalDirty] = useState(false);
  const contentRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (error || remote || reauth) contentRef.current?.scrollTo({ top: 0 });
  }, [error, remote, reauth]);
  useEffect(() => {
    contentRef.current?.scrollTo({ top: 0 });
  }, [tab, variant.id]);
  const dirty =
    !!record &&
    !!fields &&
    (JSON.stringify(record.fields) !== JSON.stringify(fields) ||
      status !== (record.status === "NOT_STARTED" ? "DRAFT" : record.status));
  useEffect(() => {
    onDirty(dirty || proposalDirty);
    return () => onDirty(false);
  }, [dirty, proposalDirty, onDirty]);
  useEffect(() => {
    onBusy(
      saving || researchBusy || proposalBusy || channelBusy || sourceLinkBusy,
    );
    return () => onBusy(false);
  }, [saving, researchBusy, proposalBusy, channelBusy, sourceLinkBusy, onBusy]);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    getWorkspace(variant.id, controller.signal)
      .then((value) => {
        if (controller.signal.aborted) return;
        setRecord(value);
        setFields(cloneFields(value.fields));
        setStatus(value.status === "NOT_STARTED" ? "DRAFT" : value.status);
        setIdentityBlocked(!compatibleWithRow(value, variant));
        onRecord(value);
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setError(err.message);
          setReauth(
            err instanceof CatalogError && [401, 403].includes(err.status),
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [variant.id, loadRevision]);
  function adopt(value: EcommApiProductEdit) {
    setRecord(value);
    setFields(cloneFields(value.fields));
    setStatus(value.status === "NOT_STARTED" ? "DRAFT" : value.status);
    setRemote(undefined);
    setIdentityBlocked(!compatibleWithRow(value, variant));
    onRecord(value);
  }
  async function reuseReviewedDocumentSources() {
    if (!record || !fields || saving || sourceLinkBusy || identityBlocked)
      return;
    setSourceLinkBusy(true);
    setError("");
    setMessage("");
    try {
      const response = await request(
        `/api/ecomm-app/workspace/${encodeURIComponent(variant.id)}/sources/suggestions`,
      );
      const payload = (await response.json()) as {
        ecomm_id: string;
        internal_only: boolean;
        external_writes_enabled: boolean;
        automatically_verified: boolean;
        suggestions: Array<{
          requires_operator_confirmation: boolean;
          source: {
            kind: string;
            name: string;
            url: string;
            note: string;
            verified: boolean;
          };
        }>;
      };
      if (
        payload.ecomm_id !== variant.id ||
        payload.internal_only !== true ||
        payload.external_writes_enabled !== false ||
        payload.automatically_verified !== false ||
        !Array.isArray(payload.suggestions) ||
        payload.suggestions.length > 10
      )
        throw new Error(
          "El servidor devolvió fuentes sin garantías de revisión.",
        );
      const candidates = payload.suggestions.map((item) => {
        const src = item.source;
        if (
          item.requires_operator_confirmation !== true ||
          !src ||
          src.verified !== false ||
          src.kind !== "OTRO" ||
          typeof src.name !== "string" ||
          !src.name.trim() ||
          typeof src.url !== "string" ||
          !src.url.startsWith("https://") ||
          typeof src.note !== "string" ||
          !src.note.trim()
        )
          throw new Error(
            "Una fuente no cumple la revisión documental mínima.",
          );
        return {
          kind: "OTRO" as const,
          name: src.name,
          url: src.url,
          note: src.note,
          verified: false,
        };
      });
      let prepared = 0;
      setFields((previous) => {
        if (!previous) return previous;
        const urls = new Set(
          previous.sources.map((x) =>
            x.url.trim().replace(/\/$/, "").toLowerCase(),
          ),
        );
        const next = [...previous.sources];
        for (const item of candidates) {
          const key = item.url.trim().replace(/\/$/, "").toLowerCase();
          if (urls.has(key) || next.length >= 20) continue;
          next.push(item);
          urls.add(key);
          prepared++;
        }
        return prepared ? { ...previous, sources: next } : previous;
      });
      setMessage(
        candidates.length
          ? "Fuentes documentales recuperadas cuando faltan vínculos. Revisá los datos, elegí el tipo, confirmá la verificación y guardá como borrador. Si ya existe el enlace, no se duplica."
          : "No hay documentos con procedencia, identidad y hechos aprobados vigentes para vincular.",
      );
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSourceLinkBusy(false);
    }
  }

  async function monthlyReview() {
    if (
      !record ||
      dirty ||
      saving ||
      identityBlocked ||
      !window.confirm(
        "¿Confirmar que revisaste fuentes, identidad y presentación de esta versión? Registra la revisión mensual interna; no cambia contenido ni publica.",
      )
    )
      return;
    setSaving(true);
    setError("");
    try {
      const current = await getWorkspace(variant.id);
      if (
        !compatibleWithRow(current, variant) ||
        !sameIdentity(record.source, current.source)
      )
        throw new CatalogError(
          409,
          "La identidad cambió; no se confirmó la revisión.",
        );
      adopt(await confirmMonthlyReview(variant.id, record.version, csrf));
      setMessage(
        "Revisión mensual registrada; contenido comercial conservado.",
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }
  async function persist(nextStatus: EcommEditStatus) {
    if (!record || !fields || saving || remote || identityBlocked) return;
    if (
      (nextStatus !== "DRAFT" || record.status === "READY_FOR_CHANNELS") &&
      !window.confirm(
        `${record.status === "READY_FOR_CHANNELS" ? "La ficha estaba marcada como lista para canales. " : ""}¿Guardar como «${stateLabels[nextStatus]}»? Es un estado interno; no publica productos.`,
      )
    )
      return;
    setSaving(true);
    setError("");
    setMessage("");
    try {
      const current = await getWorkspace(variant.id);
      if (
        !compatibleWithRow(current, variant) ||
        !sameIdentity(record.source, current.source)
      ) {
        setIdentityBlocked(true);
        throw new CatalogError(
          409,
          "La identidad de la variante cambió. Guardado bloqueado; conservamos tu edición para compararla.",
        );
      }
      if (current.version !== record.version) {
        setRemote(current);
        return;
      }
      const saved = await saveWorkspace(
        variant.id,
        fields,
        nextStatus,
        record.version,
        csrf,
      );
      adopt(saved);
      setMessage(
        environmentText(
          `Guardado en PostgreSQL de pruebas · Versión ${saved.version}.`,
          `Guardado en KIKI PostgreSQL · Versión ${saved.version}.`,
        ),
      );
    } catch (err) {
      const failure = err as CatalogError;
      setError(failure.message);
      if ([401, 403].includes(failure.status)) setReauth(true);
      if (failure.status === 409) {
        try {
          const current = await getWorkspace(variant.id);
          if (
            !compatibleWithRow(current, variant) ||
            !sameIdentity(record.source, current.source)
          )
            setIdentityBlocked(true);
          else if (current.version !== record.version) setRemote(current);
        } catch {
          /* Keep local fields and the original error, never invent a saved result. */
        }
      }
    } finally {
      setSaving(false);
    }
  }
  async function authenticate(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      const response = await request("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      onAuthenticated(await response.json());
      setPassword("");
      setReauth(false);
      setMessage(
        "Sesión restablecida. Tu edición se conservó; volvé a guardar explícitamente.",
      );
      if (!record) reload((value) => value + 1);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }
  return (
    <>
      <div className="d-drawer-status">
        <span className="d-pill">
          {record ? stateLabels[record.status] : "Consultando ficha"}
        </span>
        <span>
          Versión {record?.version ?? "—"} ·{" "}
          {dirty || proposalDirty
            ? "Cambios sin guardar"
            : "Sin cambios pendientes"}
        </span>
      </div>
      <div
        className="d-tabs"
        role="tablist"
        aria-label="Detalle de la variante"
      >
        {tabs.map((label) => (
          <button
            role="tab"
            className={label === "IA" ? "k-ai-tab" : undefined}
            disabled={saving || researchBusy || proposalBusy}
            key={label}
            aria-selected={tab === label}
            onClick={() => onTab(label)}
          >
            {label}
          </button>
        ))}
      </div>
      <div
        ref={contentRef}
        className="d-tab-content i-editor"
        role="tabpanel"
        aria-label={tab}
      >
        {loading && (
          <p role="status">
            {environmentText(
              "Cargando ficha desde PostgreSQL de pruebas…",
              "Cargando ficha de KIKI…",
            )}
          </p>
        )}
        {error && <p role="alert">{error}</p>}
        {message && (
          <p className="i-message" role="status">
            {message}
          </p>
        )}
        {reauth && (
          <form
            onSubmit={authenticate}
            className="i-reauth"
            aria-label="Restablecer sesión"
          >
            <p>Tu edición se conserva. Ingresá nuevamente con tu cuenta.</p>
            <label>
              {environmentText("Contraseña de prueba", "Contraseña")}
              <input
                type="password"
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete="current-password"
              />
            </label>
            <button disabled={saving}>Restablecer sesión</button>
          </form>
        )}
        {!loading && !record && !reauth && (
          <button onClick={() => reload((value) => value + 1)}>
            Reintentar carga de ficha
          </button>
        )}
        {record && fields && (
          <>
            {record.documentary_gate?.enabled &&
              record.status === "READY_FOR_CHANNELS" && (
                <div
                  className="i-message"
                  role={record.documentary_gate.ready ? "status" : "alert"}
                >
                  {record.documentary_gate.ready
                    ? "Control documental del piloto aprobado: identidad respaldada por el original archivado. La ficha sigue siendo interna, no se publicó en canales."
                    : "La ficha conservó un estado anterior, pero su fuente documental ya no cumple los requisitos. No debe enviarse a canales ni confirmarse una nueva revisión hasta corregir la evidencia."}
                  {!record.documentary_gate.ready &&
                    record.documentary_gate.reason && (
                      <p>{record.documentary_gate.reason}</p>
                    )}
                </div>
              )}
            {identityBlocked && (
              <div className="i-message" role="alert">
                La identidad de Ecomm-App es incompatible con esta ficha o
                cambió desde la consulta. No se permite guardar. Revisá SKU,
                Ecomm ID y presentación.
              </div>
            )}
            {remote && (
              <section className="i-conflict" aria-label="Comparar versiones">
                <h3>Otra sesión guardó una versión nueva</h3>
                <p>
                  Tu base es la versión {record.version}; PostgreSQL tiene la
                  versión {remote.version}. Tu edición permanece intacta.
                </p>
                <table>
                  <thead>
                    <tr>
                      <th>Campo</th>
                      <th>Tu base</th>
                      <th>Tu edición</th>
                      <th>Versión nueva</th>
                    </tr>
                  </thead>
                  <tbody>
                    {fieldKeys
                      .filter(
                        (key) =>
                          JSON.stringify(fields[key]) !==
                            JSON.stringify(record.fields[key]) ||
                          JSON.stringify(remote.fields[key]) !==
                            JSON.stringify(record.fields[key]),
                      )
                      .map((key) => (
                        <tr key={key}>
                          <th>{key}</th>
                          <td>{show(record.fields[key])}</td>
                          <td>{show(fields[key])}</td>
                          <td>{show(remote.fields[key])}</td>
                        </tr>
                      ))}
                    <tr>
                      <th>Estado editorial</th>
                      <td>{stateLabels[record.status]}</td>
                      <td>{stateLabels[status]}</td>
                      <td>{stateLabels[remote.status]}</td>
                    </tr>
                  </tbody>
                </table>
                <button
                  onClick={() => {
                    if (
                      window.confirm(
                        "¿Descartar tu edición y usar todos los campos de la versión nueva?",
                      )
                    ) {
                      adopt(remote);
                      setError("");
                      setMessage(
                        "Se recuperó la versión nueva desde PostgreSQL.",
                      );
                    }
                  }}
                >
                  Usar versión nueva
                </button>
                <button
                  onClick={() => {
                    if (
                      window.confirm(
                        "¿Conservar todos tus campos para revisar sobre la nueva versión? Un guardado posterior puede reemplazar sus valores. No se guardará automáticamente.",
                      )
                    ) {
                      setRecord(remote);
                      onRecord(remote);
                      setRemote(undefined);
                      setError("");
                      setMessage(
                        "Tu edición se conservó sobre la nueva base. Compará los campos antes de guardar.",
                      );
                    }
                  }}
                >
                  Conservar mi edición para revisar
                </button>
              </section>
            )}
            {tab === "Ficha" && (
              <>
                {availableFeature("documents") && (
                  <CommercialCoveragePanel
                    id={variant.id}
                    revision={record.version}
                    dirty={dirty}
                    onReview={onTab}
                  />
                )}
                {gtinEvidence}
                {production && variant.id === naturalSeedPilotId && (
                  <Stage2PilotSummary
                    record={record}
                    revision={record.version}
                    onTab={onTab}
                  />
                )}
                <button
                  className="k-ai-entry"
                  disabled={saving || researchBusy || proposalBusy}
                  onClick={() => onTab("IA")}
                >
                  Ir a IA · investigación y propuestas
                </button>
                {variant.id === mamaPilotId && (
                  <MamaPilotSummary revision={record.version} />
                )}
                {isHileret(variant.id) && (
                  <HileretPilotSummary
                    id={variant.id}
                    revision={record.version}
                  />
                )}
                {availableFeature("documents") && (
                  <ResearchSummary
                    id={variant.id}
                    revision={record.version}
                    onOpen={() => onTab("Evidencias")}
                  />
                )}
                <details className="i-source" open>
                  <summary>
                    {isAuxiliaryPilot(variant.id)
                      ? "Referencia auxiliar del cliente · No es captura Ecomm-App"
                      : "Datos originales de Ecomm-App · Sólo lectura"}
                  </summary>
                  <dl className="i-details">
                    {[
                      [
                        isAuxiliaryPilot(variant.id)
                          ? "ID SINTÉTICO de pruebas; Ecomm real pendiente"
                          : "Ecomm ID",
                        record.source.ecomm_id,
                      ],
                      [
                        isAuxiliaryPilot(variant.id)
                          ? "Marcador local; no es SKU del archivo"
                          : "SKU",
                        record.source.sku,
                      ],
                      [
                        isAuxiliaryPilot(variant.id)
                          ? "Nombre declarado por cliente"
                          : "Nombre original",
                        record.source.product_name,
                      ],
                      [
                        isAuxiliaryPilot(variant.id)
                          ? "Presentación declarada por cliente"
                          : "Presentación original",
                        record.source.variant_description,
                      ],
                      ["Stock de captura", record.source.stock_at_capture],
                      [
                        "Barcode original",
                        record.source.barcode ?? unavailable,
                      ],
                      ["GTIN original", record.source.gtin_raw ?? unavailable],
                      [
                        isAuxiliaryPilot(variant.id)
                          ? "EAN del catálogo maestro (pendiente)"
                          : "EAN original",
                        record.source.gtin,
                      ],
                      [
                        "Fecha de captura",
                        captureDate(record.source.captured_at),
                      ],
                    ].map(([key, value]) => (
                      <div key={String(key)}>
                        <dt>{key}</dt>
                        <dd>{value ?? unavailable}</dd>
                      </div>
                    ))}
                  </dl>
                </details>
                <p>
                  Los siguientes campos son información comercial editada en
                  KIKI. No modifican el catálogo Ecomm-App ni publicaciones.
                </p>
                <fieldset
                  disabled={!canWrite() || saving || identityBlocked}
                  className="i-editor-fields"
                >
                  <legend>Ficha comercial editable de KIKI</legend>
                  <CommercialBackofficeFields
                    fields={fields}
                    onChange={(key, value) => {
                      setFields((previous) =>
                        previous ? { ...previous, [key]: value } : previous,
                      );
                      setMessage("");
                    }}
                    readiness={assessCommercialReadiness(fields)}
                    categories={[]}
                    allowExternalResources={false}
                    onSuggestSources={
                      availableFeature("documents")
                        ? reuseReviewedDocumentSources
                        : undefined
                    }
                  />
                  <TiendanubeProductFields fields={fields} csrf={csrf} onChange={value => { setFields(previous => previous ? { ...previous, tiendanube: value } : previous); setMessage(""); }} />
                  <label className="i-editor-state">
                    Estado editorial
                    <select
                      aria-label="Estado editorial"
                      value={status}
                      onChange={(event) =>
                        setStatus(event.target.value as EcommEditStatus)
                      }
                    >
                      <option value="DRAFT">Borrador</option>
                      <option value="READY_FOR_REVIEW">
                        Lista para revisión
                      </option>
                      <option value="READY_FOR_CHANNELS">
                        Lista para canales (interno)
                      </option>
                    </select>
                  </label>
                </fieldset>
                <p>
                  Las URLs se guardan como texto. No se abren fuentes, imágenes
                  ni videos en este entorno.
                </p>
              </>
            )}
            {tab === "Evidencias" && (
              <>
                {availableFeature("documents") && (
                  <MediaReview
                    id={variant.id}
                    media={fields.media}
                    presentation={fields.presentation}
                    csrf={csrf}
                    revision={record.version}
                    disabled={dirty || identityBlocked || saving || !!remote}
                    onBusy={setResearchBusy}
                  />
                )}
                <fieldset
                  className="i-editor-fields"
                  disabled={
                    !canWrite() || identityBlocked || !!remote || reauth
                  }
                >
                  {availableFeature("documents") ? (
                    <ResearchPanel
                      id={variant.id}
                      csrf={csrf}
                      media={fields.media}
                      onBusy={setResearchBusy}
                      workspaceVersion={record.version}
                      autoStart={researchStart}
                      onStarted={() => setResearchStart(0)}
                    />
                  ) : (
                    <p>
                      Documentos pendientes de habilitación y migración
                      validada; las fuentes de la ficha siguen disponibles
                      debajo.
                    </p>
                  )}
                </fieldset>
                <h3>Fuentes registradas en KIKI</h3>
                <p>
                  Origen Ecomm-App: {captureDate(record.source.captured_at)}. La
                  verificación es una declaración del operador, sin
                  investigación automática.
                </p>
                {fields.sources.length ? (
                  fields.sources.map((source, index) => (
                    <div className="i-message" key={index}>
                      <strong>{source.name || "Fuente sin nombre"}</strong>
                      <p>
                        {source.kind} ·{" "}
                        {source.verified
                          ? "Verificada por el operador"
                          : "Sin verificar"}
                      </p>
                      <p>{source.url}</p>
                      <p>{source.note}</p>
                    </div>
                  ))
                ) : (
                  <p>Sin fuentes registradas.</p>
                )}
              </>
            )}
            {tab === "Historial" && (
              <>
                <h3>Historial persistido en KIKI</h3>
                <p>
                  Revisión de ficha lista para canales: cada 30 días. Próxima
                  revisión:{" "}
                  {captureDate(record.review_schedule?.next_review_at ?? null)}.
                </p>
                {!isAuxiliaryPilot(variant.id) && (
                  <button
                    disabled={
                      !canWrite() ||
                      dirty ||
                      saving ||
                      identityBlocked ||
                      record.status !== "READY_FOR_CHANNELS"
                    }
                    onClick={() => void monthlyReview()}
                  >
                    Confirmar revisión mensual
                  </button>
                )}
                <p>
                  Versión actual guardada: {record.version}.{" "}
                  {dirty &&
                    "Los cambios sin guardar no aparecen en este historial."}
                </p>
                {record.history.length ? (
                  [...record.history].reverse().map((event) => (
                    <details className="i-message" key={event.version}>
                      <summary>
                        Versión {event.version} ·{" "}
                        {stateLabels[event.new_status] || event.new_status} ·{" "}
                        {captureDate(event.at)}
                      </summary>
                      <p>
                        {stateLabels[event.previous_status] ||
                          event.previous_status}{" "}
                        → {stateLabels[event.new_status] || event.new_status}
                      </p>
                      {Object.entries(event.changes).map(([key, value]) => (
                        <div key={key}>
                          <strong>{key}</strong>
                          <p>Antes: {show(value.before)}</p>
                          <p>Después: {show(value.after)}</p>
                        </div>
                      ))}
                    </details>
                  ))
                ) : (
                  <p>Todavía no hay versiones guardadas.</p>
                )}
              </>
            )}
            <div hidden={tab !== "IA"}>
              <section
                className="k-ai-workflow"
                aria-label="Disponibilidad de investigación e IA"
              >
                <h3>Investigar, revisar y completar</h3>
                {!isAuxiliaryPilot(variant.id) &&
                  availableFeature("documents") && (
                    <AutomationFlowPanel
                      ids={new Set([variant.id])}
                      csrf={csrf}
                      disabled={
                        !canWrite() ||
                        dirty ||
                        proposalDirty ||
                        saving ||
                        researchBusy ||
                        proposalBusy ||
                        identityBlocked ||
                        reauth ||
                        !!remote
                      }
                      onOpen={() => onTab("Evidencias")}
                    />
                  )}
                <button
                  disabled={saving || researchBusy || proposalBusy}
                  onClick={() => {
                    setResearchStart(isAuxiliaryPilot(variant.id) ? 0 : 1);
                    onTab("Evidencias");
                  }}
                >
                  Revisar fuentes y documentos existentes
                </button>
                <p className="r-notice">
                  {environmentText(
                    "Investigación web real y OpenAI: bloqueados en este entorno. Se reutilizan fuentes de prueba o documentos locales autorizados y el generador determinista existente. Ninguna llamada externa ni consumo.",
                    "La disponibilidad efectiva de búsqueda y descarga se comprueba arriba. Los hechos nuevos requieren revisión humana antes de preparar propuestas. OpenAI histórico se informa por separado con su cuota original.",
                  )}{" "}
                  Recorrido: identidad → Evidencias → hechos aprobados →
                  propuesta → revisión por campo → guardado versionado.
                </p>
              </section>
              {availableFeature("documents") ? (
                <ProposalPanel
                  draftId={proposalId}
                  record={record}
                  csrf={csrf}
                  active={tab === "IA"}
                  blocked={
                    !canWrite() ||
                    dirty ||
                    identityBlocked ||
                    !!remote ||
                    reauth ||
                    saving ||
                    researchBusy
                  }
                  onBusy={setProposalBusy}
                  onDirty={setProposalDirty}
                  onSaved={adopt}
                />
              ) : (
                <>
                  <p>
                    Propuestas documentales pendientes de habilitación. Podés
                    consultar el servicio IA original sin generar consumo.
                  </p>
                  <GenerationReadiness
                    id={variant.id}
                    expectedVersion={record.version}
                    blocked={
                      dirty || saving || identityBlocked || !!remote || reauth
                    }
                  />
                </>
              )}
            </div>
            {tab === "Canales" &&
              (availableFeature("channels") ? (
                <ChannelsPanel
                  key={variant.id}
                  productTitle={
                    variant.commercialName ||
                    variant.name ||
                    "Producto sin nombre"
                  }
                  productSku={variant.sku || ""}
                  editorialLabel={stateLabels[record.status] || "Por revisar"}
                  editorialReady={record.status === "READY_FOR_CHANNELS"}
                  onOpenFicha={() => onTab("Ficha")}
                  id={variant.id}
                  csrf={csrf}
                  blocked={
                    !canWrite() ||
                    dirty ||
                    proposalDirty ||
                    identityBlocked ||
                    !!remote ||
                    reauth ||
                    saving ||
                    researchBusy ||
                    proposalBusy
                  }
                  onBusy={setChannelBusy}
                  onReviewed={onChannelsReviewed}
                />
              ) : (
                <p>
                  Revisión de canales deshabilitada por configuración. Las
                  capturas comerciales permanecen disponibles en la tabla.
                </p>
              ))}
            {(tab !== "Canales" || dirty || saving) && (
              <div className="i-save-bar">
                <span aria-live="polite">
                  {saving
                    ? "Guardando…"
                    : dirty
                      ? "Cambios sin guardar"
                      : `Versión guardada: ${record.version}`}
                </span>
                <button
                  className="d-primary"
                  disabled={
                    !canWrite() ||
                    !dirty ||
                    saving ||
                    proposalBusy ||
                    !!remote ||
                    identityBlocked ||
                    reauth
                  }
                  onClick={() => persist("DRAFT")}
                >
                  Guardar borrador
                </button>
                <button
                  disabled={
                    !canWrite() ||
                    !dirty ||
                    saving ||
                    proposalBusy ||
                    !!remote ||
                    identityBlocked ||
                    reauth
                  }
                  onClick={() => persist(status)}
                >
                  Guardar estado editorial
                </button>
              </div>
            )}
          </>
        )}
        {tab !== "Canales" && (
          <div className="i-disabled-actions">
            {["Generar con IA", "Aprobar cambios", "Preparar por canal"].map(
              (label) => (
                <button key={label} disabled>
                  {label}
                </button>
              ),
            )}
          </div>
        )}
        <button disabled={saving} onClick={onClose}>
          Volver a la tabla
        </button>
      </div>
    </>
  );
}
