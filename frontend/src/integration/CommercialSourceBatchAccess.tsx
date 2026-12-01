import { useState } from "react";
import { request } from "./catalog-adapter";
import type { SourcePolicy, SourceReference } from "./CommercialSourceAccess";

type Candidate = SourceReference & { ecomm_id: string };
type Review = { terms: string; reason: string; paths: string; days: number; organization: string; sourceType: string; platform: string; aliases: string; requestLimit: number; selected: boolean };
export function CommercialSourceBatchAccess({ job, candidates, policies, csrf, disabled, onChanged }: {
  job: { id: string; revision: number }; candidates: Candidate[]; policies: SourcePolicy[];
  csrf: string; disabled: boolean; onChanged: () => Promise<void>;
}) {
  const [reviews, setReviews] = useState<Record<string, Review>>({});
  const [consent, setConsent] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const [inventory, setInventory] = useState<{ total: number; offset: number; items: Array<SourcePolicy & { organization?: string; last_result?: { code: string }; request_limit?: number; method?: string; source_type?: string; platform?: string; reviewed_at?: string; terms_url?: string }> }>();
  const byHost = new Map<string, Candidate>();
  for (const c of candidates) { try { byHost.set(new URL(c.url).hostname, c); } catch { /* invalid references are never authorized */ } }
  const edit = (host: string, patch: Partial<Review>) => setReviews(old => {
    const policy = policies.find(p => p.host === host);
    return { ...old, [host]: old[host] ? { ...old[host], ...patch } : {
      terms: "", reason: "", paths: policy?.path_prefixes.join(", ") || "/", days: 30,
      organization: policy?.organization || "", sourceType: policy?.source_type || "UNCLASSIFIED", platform: policy?.platform || "CUSTOM",
      aliases: policy?.aliases?.join(", ") || "", requestLimit: policy?.request_limit || 20, selected: false, ...patch,
    } };
  });
  const selected = [...byHost].filter(([host]) => reviews[host]?.selected);
  async function inspect(offset = 0) {
    try {
      const r = await request(`/api/ecomm-app/workspace/commercial-flow/${job.id}/source-inventory?offset=${offset}`);
      const data = await r.json(); if (!r.ok) throw new Error(data.detail || "No se pudo consultar el inventario"); setInventory(data);
    } catch (e) { setError((e as Error).message); }
  }
  async function approve() {
    if (!consent || !window.confirm("¿Registrar estas revisiones de acceso y continuar el lote bajo sus límites existentes? No se aprueban identidades, hechos ni fotografías.")) return;
    setBusy(true); setError("");
    try {
      const r = await request(`/api/ecomm-app/workspace/commercial-flow/${job.id}/source-access/batch`, {
        method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ confirm: true, reviews: selected.map(([host, c]) => ({
          ecomm_id: c.ecomm_id, candidate_url: c.url, expected_job_revision: job.revision,
          expected_policy_version: policies.find(p => p.host === host)?.version || 0,
          decision: "APPROVED", terms_url: reviews[host].terms, reason: reviews[host].reason,
          path_prefixes: reviews[host].paths.split(",").map(s => s.trim()), days: reviews[host].days,
          organization: reviews[host].organization, source_type: reviews[host].sourceType, platform: reviews[host].platform, aliases: reviews[host].aliases.split(",").map(s => s.trim()).filter(Boolean), request_limit: reviews[host].requestLimit, confirm: true,
        })) }),
      });
      const data = await r.json(); if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Revisión inválida; no se registró el grupo");
      setReviews({}); setConsent(false); await onChanged();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  return <details className="commercial-citations" data-testid="source-batch-access">
    <summary>Herramientas avanzadas · fuentes del lote ({byHost.size} dominios)</summary>
    <p>La autorización de lectura se reutiliza por dominio y rutas. No verifica al fabricante ni concede derechos multimedia.</p>
    <button disabled={busy} onClick={() => void inspect()}>Consultar inventario de fuentes</button>
    {inventory && <section aria-label="Inventario de fuentes">
      <p>{inventory.total} fuentes · página {Math.floor(inventory.offset / 50) + 1}</p>
      {inventory.items.map(p => <details key={p.host}><summary>{p.host} · {p.state} · {p.last_result?.code || "Sin consulta registrada"}</summary><p>{p.organization || "Organización sin declarar"} · {p.method || "PUBLIC_HTTPS"} · {p.source_type || "Tipo pendiente"} · {p.platform || "Plataforma pendiente"}</p><p>Rutas: {p.path_prefixes.join(", ")} · {p.request_limit || 20} lecturas/día · hasta {p.expires_at}</p><p>Revisión: {p.reviewed_at || "No registrada"} · Condiciones: {p.terms_url || "Revisión externa a este registro"}</p></details>)}
      <button disabled={!inventory.offset} onClick={() => void inspect(inventory.offset - 50)}>Fuentes anteriores</button>
      <button disabled={inventory.offset + 50 >= inventory.total} onClick={() => void inspect(inventory.offset + 50)}>Fuentes siguientes</button>
    </section>}
    {[...byHost].slice(0, 20).map(([host]) => <fieldset className="commercial-source-form" key={host} disabled={busy || disabled}>
      <legend><label><input type="checkbox" checked={reviews[host]?.selected || false} onChange={e => edit(host, { selected: e.target.checked })} />{host}</label></legend>
      {reviews[host]?.selected && <>
        <label>Organización<input value={reviews[host].organization} maxLength={160} onChange={e => edit(host, { organization: e.target.value })} /></label>
        <label>Tipo de fuente<select value={reviews[host].sourceType} onChange={e => edit(host, { sourceType: e.target.value })}>
          <option value="UNCLASSIFIED">Por clasificar</option><option value="MANUFACTURER">Fabricante candidato</option><option value="DISTRIBUTOR">Distribuidor</option><option value="SPECIALIST">Comercio especializado</option><option value="OPEN_DATABASE">Base abierta · requiere revisar licencia</option>
        </select></label>
        <label>Plataforma<select value={reviews[host].platform} onChange={e => edit(host, { platform: e.target.value })}>
          {["CUSTOM", "WOOCOMMERCE", "SHOPIFY", "VTEX", "TIENDANUBE", "CATALOGUE"].map(value => <option key={value} value={value}>{value}</option>)}
        </select></label>
        <label>Alias de marca revisados, separados por coma<input value={reviews[host].aliases} onChange={e => edit(host, { aliases: e.target.value })} /></label>
        <label>Límite diario de documentos · hasta dos solicitudes HTTP por documento<input type="number" min={1} max={200} value={reviews[host].requestLimit} onChange={e => edit(host, { requestLimit: Number(e.target.value) })} /></label>
        <label>Condiciones revisadas · {host}<input type="url" value={reviews[host].terms} onChange={e => edit(host, { terms: e.target.value })} /></label>
        <label>Revisión de acceso · {host}<textarea maxLength={600} value={reviews[host].reason} onChange={e => edit(host, { reason: e.target.value })} /></label>
        <label>Rutas permitidas, separadas por coma<input value={reviews[host].paths} onChange={e => edit(host, { paths: e.target.value })} /></label>
        <label>Vigencia en días<input type="number" min={1} max={365} value={reviews[host].days} onChange={e => edit(host, { days: Number(e.target.value) })} /></label>
      </>}
    </fieldset>)}
    {!!selected.length && <><label><input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} />Revisé las condiciones de cada dominio seleccionado. Autorizo sólo lectura pública.</label>
      <button disabled={busy || disabled || !consent || selected.some(([h]) => !reviews[h].terms || reviews[h].reason.trim().length < 30)} onClick={() => void approve()}>Autorizar {selected.length} dominios y continuar</button></>}
    {error && <p role="alert">{error}</p>}
  </details>;
}
