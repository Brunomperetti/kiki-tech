import { useState } from "react";
import { request } from "./catalog-adapter";
function hostname(url: string) {
  try {
    return new URL(url).hostname;
  } catch {
    return "Fuente inválida";
  }
}
export type SourcePolicy = {
  host: string;
  version: number;
  state: string;
  expires_at: string;
  path_prefixes: string[];
  organization?: string;
  source_type?: string;
  platform?: string;
  aliases?: string[];
  request_limit?: number;
};
export type SourceReference = { url: string; title: string; snippet?: string };
export function CommercialSourceAccess({
  job,
  id,
  candidates,
  policies,
  csrf,
  disabled,
  onChanged,
}: {
  job: { id: string; revision: number };
  id: string;
  candidates: SourceReference[];
  policies: SourcePolicy[];
  csrf: string;
  disabled: boolean;
  onChanged: () => Promise<void>;
}) {
  const [selected, setSelected] = useState<SourceReference>();
  const [terms, setTerms] = useState("");
  const [reason, setReason] = useState("");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function decide(decision: "APPROVED" | "REVOKED") {
    if (
      !selected ||
      !consent ||
      !window.confirm(
        decision === "APPROVED"
          ? "¿Autorizar lectura pública de este dominio durante 30 días y continuar esta investigación? No se aprueban hechos, identidades ni derechos multimedia."
          : "¿Revocar el acceso de lectura a esta fuente?",
      )
    )
      return;
    setBusy(true);
    setError("");
    try {
      const host = hostname(selected.url);
      const policy = policies.find((p) => p.host === host);
      const response = await request(
        `/api/ecomm-app/workspace/commercial-flow/${job.id}/source-access`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
          body: JSON.stringify({
            ecomm_id: id,
            candidate_url: selected.url,
            expected_job_revision: job.revision,
            expected_policy_version: policy?.version || 0,
            decision,
            terms_url: terms,
            reason,
            path_prefixes: policy?.path_prefixes || ["/"],
            confirm: true,
          }),
        },
      );
      const data = await response.json();
      if (!response.ok)
        throw new Error(
          typeof data.detail === "string"
            ? data.detail
            : "No se pudo registrar la revisión de acceso",
        );
      setSelected(undefined);
      setConsent(false);
      await onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!candidates.length) return null;
  return (
    <details
      className="commercial-citations commercial-source-access"
      data-testid={`source-access-${id}`}
    >
      <summary>
        Fuentes candidatas · revisar acceso ({candidates.length})
      </summary>
      <p>
        Un dominio nuevo requiere revisar sus condiciones. Robots, HTTPS, DNS,
        límites e identidad se verifican por separado. Este permiso no acredita
        que una fuente sea oficial ni autoriza sus imágenes.
      </p>
      {candidates.map((c) => (
        <section key={c.url} className="commercial-source-option">
          <b>{c.title}</b>
          <p style={{ overflowWrap: "anywhere" }}>{c.url}</p>
          <button
            disabled={disabled || busy}
            onClick={() => {
              setSelected(c);
              setTerms("");
              setReason("");
              setConsent(false);
            }}
          >
            Revisar acceso a la fuente
          </button>
        </section>
      ))}
      {selected && (
        <fieldset
          className="commercial-source-form"
          disabled={disabled || busy}
        >
          <legend>{hostname(selected.url)}</legend>
          <label>
            Referencia de condiciones de acceso
            <input
              type="url"
              value={terms}
              onChange={(e) => setTerms(e.target.value)}
              maxLength={1000}
            />
          </label>
          <label>
            Resultado de la revisión
            <textarea
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              maxLength={600}
            />
          </label>
          <label className="commercial-source-consent">
            <input
              type="checkbox"
              checked={consent}
              onChange={(e) => setConsent(e.target.checked)}
            />
            Revisé las condiciones y autorizo únicamente lectura pública; no se
            otorgan derechos multimedia.
          </label>
          <button
            disabled={!consent || reason.trim().length < 30 || !terms}
            onClick={() => void decide("APPROVED")}
          >
            Autorizar fuente y continuar investigación
          </button>
          {policies.some(
            (p) => p.host === hostname(selected.url) && p.state === "APPROVED",
          ) && (
            <button
              disabled={!consent || reason.trim().length < 30 || !terms}
              onClick={() => void decide("REVOKED")}
            >
              Revocar acceso a esta fuente
            </button>
          )}
        </fieldset>
      )}
      {error && <p role="alert">{error}</p>}
    </details>
  );
}
