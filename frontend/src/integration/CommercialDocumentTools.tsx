import { useEffect, useState } from "react";
import { request } from "./catalog-adapter";
type Doc = {
  id: string;
  version: number;
  title: string;
  source_url: string;
  status: string;
  source_state: string;
  sha256: string;
  reader_version?: string;
  can_reparse: boolean;
  identity: Record<string, unknown>;
  issues: string[];
  claims: { field: string; value: string; unit?: string; quote: string }[];
};
type Data = {
  dossier_version: number;
  identity: Record<string, unknown>;
  documents: Doc[];
};
export function CommercialDocumentTools({
  job,
  id,
  csrf,
  disabled,
  onChanged,
}: {
  job: { id: string; revision: number };
  id: string;
  csrf: string;
  disabled: boolean;
  onChanged: () => Promise<void>;
}) {
  const [open, setOpen] = useState(false),
    [data, setData] = useState<Data>(),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [url, setUrl] = useState(""),
    [reason, setReason] = useState(""),
    [consent, setConsent] = useState<string>();
  const root = `/api/ecomm-app/workspace/commercial-flow/${job.id}/documents/${id}`;
  async function load() {
    const r = await request(root);
    const body = await r.json();
    if (!r.ok)
      throw new Error(body.detail || "No se recuperaron los originales");
    setData(body);
  }
  useEffect(() => {
    if (open) void load().catch((e) => setError(e.message));
  }, [open, job.revision, id]);
  async function act(action: string, doc?: Doc, ref?: string) {
    if (
      !data ||
      !window.confirm(
        action === "REVIEW_IDENTITY"
          ? "¿Confirmás la correspondencia entre esta variante y este documento? No se completa ni cambia su EAN; los hechos requieren aprobación posterior."
          : action === "CONTINUE"
            ? "¿Continuar con esta referencia usando los permisos y límites existentes? Puede consultar la fuente pública; no publica ni ejecuta IA."
            : action === "REPARSE"
              ? "¿Releer el original guardado sin descargarlo? Sus citas y decisiones anteriores se conservarán en el historial; la nueva lectura requiere revisión."
              : "¿Registrar esta referencia sin descargarla ni aprobar sus datos?",
      )
    )
      return;
    setBusy(true);
    setError("");
    try {
      const r = await request(root, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({
          action,
          expected_job_revision: job.revision,
          expected_dossier_version: data.dossier_version,
          document_id: doc?.id,
          document_version: doc?.version,
          url: ref || url,
          reason:
            reason.trim() ||
            "Revisión humana explícita del original y de la identidad mostrada; sin aprobación automática de hechos o derechos.",
          confirm: true,
        }),
      });
      const result = await r.json();
      if (!r.ok)
        throw new Error(
          result.detail || "No se completó la operación documental",
        );
      setData(result);
      setConsent(undefined);
      await onChanged();
      await load();
    } catch (e) {
      setError((e as Error).message);
      await onChanged();
    } finally {
      setBusy(false);
    }
  }
  return (
    <details
      className="commercial-citations commercial-document-tools"
      data-testid={`document-tools-${id}`}
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary>Fuentes y documentación guardada</summary>
      <fieldset disabled={busy || disabled}>
        <label>
          URL del fabricante o fuente
          <input
            type="url"
            maxLength={1000}
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://…"
          />
        </label>
        <button
          disabled={!url.startsWith("https://") || !data}
          onClick={() => void act("REGISTER_URL")}
        >
          Agregar referencia
        </button>
      </fieldset>
      <label>
        Motivo de la revisión (opcional)
        <textarea
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          maxLength={600}
        />
      </label>
      {data?.documents.map((doc) => (
        <section key={doc.id} className="commercial-document">
          <b>{doc.title}</b>
          <p className="commercial-source-url">{doc.source_url}</p>
          <p>
            {doc.status} · Versión {doc.version} · {doc.source_state}
          </p>
          <details>
            <summary>Identidad y citas del original</summary>
            <p>
              Variante Ecomm: {String(data.identity.name || "Pendiente")} ·{" "}
              {String(data.identity.presentation || "Pendiente")} · EAN{" "}
              {String(data.identity.ean || "No informado")}
            </p>
            <p>
              Documento: {String(doc.identity.name || "Sin nombre extraído")} ·{" "}
              {String(doc.identity.presentation || "Sin presentación")} · EAN{" "}
              {String(doc.identity.ean || "No figura en el documento")}
            </p>
            {doc.issues.map((i) => (
              <p key={i}>{i}</p>
            ))}
            {doc.claims.map((c, i) => (
              <blockquote key={i}>
                <b>
                  {c.field}: {c.value} {c.unit}
                </b>
                <p>«{c.quote}»</p>
              </blockquote>
            ))}
            <small className="commercial-source-url">
              SHA-256: {doc.sha256}
            </small>
          </details>
          <div className="commercial-source-actions">
            {doc.can_reparse && (
              <button
                disabled={busy || disabled}
                onClick={() => void act("REPARSE", doc)}
              >
                Reprocesar original guardado
              </button>
            )}
            {doc.source_url && (
              <button
                disabled={busy || disabled}
                onClick={() => void act("CONTINUE", undefined, doc.source_url)}
              >
                Actualizar referencia y continuar
              </button>
            )}
          </div>
          {!!doc.issues.length &&
            !!doc.identity.name &&
            !!doc.identity.presentation && (
              <div className="commercial-identity-review">
                <label className="commercial-source-consent">
                  <input
                    type="checkbox"
                    checked={consent === doc.id}
                    onChange={(e) =>
                      setConsent(e.target.checked ? doc.id : undefined)
                    }
                  />
                  Comparé nombre, marca, presentación y cantidad comercial; esta
                  fuente corresponde a la variante seleccionada. Un EAN
                  compartido no demuestra identidad.
                </label>
                <button
                  disabled={busy || disabled || consent !== doc.id}
                  onClick={() => void act("REVIEW_IDENTITY", doc)}
                >
                  Confirmar correspondencia documental
                </button>
              </div>
            )}
        </section>
      ))}
      {busy && <p role="status">Procesando documentación…</p>}
      {error && <p role="alert">{error}</p>}
    </details>
  );
}
