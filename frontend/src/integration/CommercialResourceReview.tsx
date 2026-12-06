import { useEffect, useState } from "react";
import { request } from "./catalog-adapter";

type Asset = {
  url: string;
  kind: "IMAGE" | "VIDEO";
  alt: string;
  source_url: string;
  document_id?: string;
  document_version?: number;
  preview_allowed?: boolean;
  origin?: string;
  state?: string;
  blockers?: string[];
};
type Doc = {
  id: string;
  version: number;
  title: string;
  source_url: string;
  identity_compatible: boolean;
  sections: { location: string; text: string }[];
};
const states: Record<string, string> = {
  NO_PERMISSION: "Permiso pendiente",
  APPROVED_CURRENT: "Autorización vigente",
  REJECTED: "Recurso rechazado",
  REVOKED: "Permiso revocado",
  STALE: "Revisar autorización vencida o modificada",
};
type Registry = {
  workspace_version: number;
  dossier_version: number;
  candidates: Asset[];
  entries: Asset[];
  documents: Doc[];
};
export function CommercialResourceReview({
  jobId,
  id,
  cardFingerprint,
  csrf,
  disabled,
  onChanged,
}: {
  jobId: string;
  id: string;
  cardFingerprint: string;
  csrf: string;
  disabled: boolean;
  onChanged: () => Promise<void>;
}) {
  const [data, setData] = useState<Registry>();
  const [loadedFingerprint, setLoadedFingerprint] = useState("");
  const [expanded, setExpanded] = useState(false);
  const [reload, setReload] = useState(0);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [asset, setAsset] = useState<Asset>(),
    [document, setDocument] = useState("");
  const [location, setLocation] = useState(""),
    [quote, setQuote] = useState("");
  const [licence, setLicence] = useState("OWNER_AUTHORIZATION"),
    [reason, setReason] = useState("");
  const [preview, setPreview] = useState<string>();
  const [identification, setIdentification] = useState<Record<string, string>>(
    {},
  );
  const [validUntil, setValidUntil] = useState("");
  const [manualURL, setManualURL] = useState(""), [manualAlt, setManualAlt] = useState("");
  const [manualKind, setManualKind] = useState<"IMAGE"|"VIDEO">("IMAGE"), [manualDoc,setManualDoc] = useState("");
  const root = `/api/ecomm-app/workspace/commercial-flow/${jobId}`;
  async function api(path: string, body?: unknown) {
    const r = await request(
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
    const value = await r.json();
    if (!r.ok)
      throw new Error(
        typeof value.detail === "string"
          ? value.detail
          : "No se completó la revisión del recurso",
      );
    return value;
  }
  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function load() {
    setData(await api(`${root}/resources/${id}`));
    setLoadedFingerprint(cardFingerprint);
  }
  async function arrange(url: string, action: "up" | "down" | "remove") {
    if (!data) return;
    const path = `/api/ecomm-app/workspace/${id}`;
    const saved = await api(path);
    if (saved.version !== data.workspace_version) throw new Error("Cambió la ficha; actualizá los recursos antes de ordenarlos");
    const media = [...saved.fields.media] as Asset[];
    const index = media.findIndex(m => m.url === url);
    if (index < 0) throw new Error("El recurso ya no pertenece a esta ficha");
    if (action === "remove") {
      if (!window.confirm("¿Quitar el recurso de esta ficha? Se conserva su historial y no se elimina de Tiendanube.")) return;
      media.splice(index, 1);
    } else {
      const indices = media.map((m, i) => m.kind === "IMAGE" ? i : -1).filter(i => i >= 0);
      const position = indices.indexOf(index);
      const other = indices[position + (action === "up" ? -1 : 1)];
      if (other === undefined) return;
      if ([media[index], media[other]].some(m => !data.entries.some(e => e.url === m.url && e.state === "APPROVED_CURRENT")))
        throw new Error("El orden de envío requiere permisos vigentes para ambas imágenes");
      [media[index], media[other]] = [media[other], media[index]];
    }
    await api(path, {fields: {...saved.fields, media}, status: "DRAFT", expected_version: saved.version});
    await load(); await onChanged();
  }
  // A parent save or evidence change invalidates the displayed CAS versions.
  // Hide old controls until the current registry arrives; ignore late reads.
  useEffect(() => {
    if (!expanded || busy) return;
    let active = true;
    setAsset(undefined);
    setPreview(undefined);
    setData(undefined);
    setLoadedFingerprint("");
    void api(`${root}/resources/${id}`)
      .then((value: Registry) => {
        if (active) {
          setData(value);
          setLoadedFingerprint(cardFingerprint);
        }
      })
      .catch((e: Error) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
    // api uses only root, id and csrf for this GET.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expanded, busy, cardFingerprint, reload, root, id, csrf]);
  useEffect(() => {
    setIdentification({});
  }, [cardFingerprint, jobId, id]);
  async function rights(decision: "APPROVED" | "REJECTED" | "REVOKED") {
    const doc = data?.documents.find((d) => d.id === document);
    if (
      !asset ||
      !data ||
      !doc ||
      !window.confirm(
        `¿Confirmar ${decision === "APPROVED" ? "la autorización comercial documentada" : decision === "REVOKED" ? "la revocación del permiso" : "el rechazo"} de este recurso exacto?`,
      )
    )
      return;
    await api(`${root}/resources/${id}/rights`, {
      ecomm_id: id,
      expected_dossier_version: data.dossier_version,
      expected_workspace_version: data.workspace_version,
      document_id: doc.id,
      document_version: doc.version,
      media_url: asset.url,
      media_kind: asset.kind,
      source_url: doc.source_url,
      location,
      quote,
      reason,
      decision,
      licence_basis: licence,
      confirm: true,
      valid_until: validUntil ? `${validUntil}T23:59:59Z` : null,
    });
    setAsset(undefined);
    setPreview(undefined);
    await load();
    await onChanged();
  }
  return (
    <details
      className="commercial-citations commercial-resource-review"
      data-testid={`resources-${id}`}
      onToggle={(e) => {
        setExpanded(e.currentTarget.open);
        if (!e.currentTarget.open) {
          setLoadedFingerprint("");
          setData(undefined);
        }
      }}
    >
      <summary>Imágenes y videos · revisar recursos y permisos</summary>
      {busy && <p role="status">Comprobando originales y permisos…</p>}
      {error && (
        <p role="alert">
          {error}{" "}
          <button
            disabled={busy || disabled}
            onClick={() => setReload((n) => n + 1)}
          >
            Actualizar recursos
          </button>
        </p>
      )}
      {!busy &&
        expanded &&
        !error &&
        (!data || loadedFingerprint !== cardFingerprint) && (
          <p role="status">Actualizando versiones de la ficha…</p>
        )}
      {data && loadedFingerprint === cardFingerprint && (
        <>
          <details className="commercial-citations"><summary>Incorporar imagen o video manualmente</summary>
            <p>Registrá el recurso exacto y su procedencia. No se descarga ni queda autorizado. Si falta el original del permiso, incorporalo en «Fuentes y documentación guardada» de esta misma ficha.</p>
            <label>URL del recurso manual<input type="url" value={manualURL} onChange={e=>setManualURL(e.target.value)} /></label>
            <label>Descripción del recurso manual<input value={manualAlt} maxLength={180} onChange={e=>setManualAlt(e.target.value)} /></label>
            <label>Tipo de recurso manual<select value={manualKind} onChange={e=>setManualKind(e.target.value as "IMAGE"|"VIDEO")}><option value="IMAGE">Imagen</option><option value="VIDEO">Video HTTPS</option></select></label>
            <label>Documento de procedencia manual<select value={manualDoc} onChange={e=>setManualDoc(e.target.value)}><option value="">Elegí un documento del producto exacto</option>{data.documents.filter(d=>d.identity_compatible).map(d=><option key={d.id} value={d.id}>{d.title}</option>)}</select></label>
            <button disabled={busy || disabled || !manualURL || !manualAlt || !manualDoc} onClick={()=>void run(async()=>{
              const url = new URL(manualURL);
              if(url.protocol!=="https:" || url.username || url.password) throw new Error("Usá una URL HTTPS pública sin credenciales");
              const source = data.documents.find(d=>d.id===manualDoc && d.identity_compatible);
              if(!source || !window.confirm("¿Registrar el recurso como pendiente de identidad y permiso comercial, sin descargarlo?")) return;
              const path=`/api/ecomm-app/workspace/${id}`, current=await api(path);
              if(current.version!==data.workspace_version) throw new Error("La ficha cambió: actualizá antes de incorporar el recurso");
              if(current.fields.media.some((r:Asset)=>r.url===url.href && r.kind===manualKind)) throw new Error("El recurso ya está incorporado");
              await api(path,{fields:{...current.fields,media:[...current.fields.media,{url:url.href,kind:manualKind,alt:manualAlt,source_url:source.source_url}]}, status:"DRAFT",expected_version:current.version});
              setManualURL("");setManualAlt("");await load();await onChanged();
            })}>Registrar recurso pendiente</button>
          </details>
          {!data.candidates.length && !data.entries.length && (
            <p>
              No hay recursos del producto exacto en los documentos disponibles.
            </p>
          )}
          {[
            // Workspace order is authoritative; discovery order may be cached.
            ...data.entries.map(e => ({...data.candidates.find(c => c.url === e.url && c.kind === e.kind), ...e})),
            ...data.candidates.filter(c => !data.entries.some(e => e.url === c.url && e.kind === c.kind)),
          ].map((c) => {
            const saved = data.entries.find(
              (e) => e.url === c.url && e.kind === c.kind,
            );
            const savedImages = data.entries.filter(e => e.kind === "IMAGE");
            const imageIndex = savedImages.findIndex(e => e.url === c.url);
            return (
              <section key={`${c.kind}:${c.url}`} className="commercial-media" data-media-url={c.url} data-media-saved={!!saved}>
                <strong>{c.kind === "IMAGE" ? "Imagen" : "Video"}</strong>
                <p style={{ overflowWrap: "anywhere" }}>{c.alt || c.url}</p>
                <small>{saved ? c.kind === "IMAGE" ? `Posición ${imageIndex + 1}${imageIndex === 0 ? " · Imagen principal del borrador" : ""}` : "Video guardado en ficha" : "Candidato aún no incorporado"}</small>
                <small>
                  {c.source_url} ·{" "}
                  {(saved?.state && states[saved.state]) ||
                    "Candidato sin permiso"}
                </small>
                {c.kind === "IMAGE" && c.document_id && c.document_version && (
                  <>
                    <button
                      disabled={busy || disabled}
                      onClick={() =>
                        void run(async () => {
                          if (
                            !window.confirm(
                              "¿Consultar esta imagen únicamente para identificar el producto? No se guarda ni concede permiso de uso comercial.",
                            )
                          )
                            return;
                          const preview = await api(
                            `${root}/resources/${id}/preview`,
                            {
                              document_id: c.document_id,
                              document_version: c.document_version,
                              url: c.url,
                              confirm: true,
                            },
                          ).finally(onChanged);
                          setIdentification((old) => ({
                            ...old,
                            [c.url]: preview.data_url,
                          }));
                        })
                      }
                    >
                      Ver miniatura candidata
                    </button>
                    {identification[c.url] && (
                      <figure className="commercial-identification">
                        <img
                          src={identification[c.url]}
                          alt={c.alt || "Recurso candidato para identificación"}
                        />
                        <figcaption>
                          Sólo identificación · sin autorización comercial
                        </figcaption>
                      </figure>
                    )}
                  </>
                )}
                {!saved && (c.document_id || c.origin === "ECOMM_VARIANT_CAPTURE" || c.origin === "TN_VERIFIED_LINK_CAPTURE") && (
                  <button
                    disabled={busy || disabled}
                    onClick={() =>
                      void run(async () => {
                        await api(`${root}/resources/${id}/add`, {
                          expected_version: data.workspace_version,
                          url: c.url,
                          kind: c.kind,
                          document_id: c.document_id || null,
                          document_version: c.document_version || null,
                          confirm: true,
                        });
                        await load();
                        await onChanged();
                      })
                    }
                  >
                    Incorporar candidato
                  </button>
                )}
                {saved && (
                  <button
                    disabled={busy || disabled}
                    onClick={() => {
                      setAsset(saved);
                      setDocument(saved.document_id || "");
                      setLocation("");
                      setQuote("");
                      setValidUntil("");
                    }}
                  >
                    Revisar autorización
                  </button>
                )}
                <button
                  disabled={!saved?.preview_allowed || busy || disabled}
                  title={
                    saved?.preview_allowed
                      ? "Cargar recurso autorizado"
                      : "Se necesita un permiso comercial vigente para cargar la foto o el video"
                  }
                  onClick={() => {
                    if (saved?.preview_allowed) {
                      window.open(c.url, "_blank", "noopener,noreferrer");
                      setPreview(c.url);
                    }
                  }}
                >
                  Vista previa autorizada
                </button>
                {saved && <span className="commercial-media-order">
                  {c.kind === "IMAGE" && saved.state === "APPROVED_CURRENT" && <>
                    <button disabled={busy || disabled || imageIndex <= 0} onClick={() => void run(() => arrange(c.url,"up"))}>Subir imagen</button>
                    <button disabled={busy || disabled || imageIndex >= savedImages.length - 1} onClick={() => void run(() => arrange(c.url,"down"))}>Bajar imagen</button>
                  </>}
                  <button disabled={busy || disabled} onClick={() => void run(() => arrange(c.url,"remove"))}>Quitar de ficha</button>
                </span>}
                {!saved?.preview_allowed && (
                  <small>
                    La URL pública no autoriza usar la imagen o el video.
                  </small>
                )}
                {preview === c.url && saved?.preview_allowed && (
                  <p role="status">
                    Vista previa abierta en otra pestaña; consulta explícita
                    desde tu navegador.
                  </p>
                )}
              </section>
            );
          })}
          {asset && (
            <fieldset className="commercial-source-form" disabled={busy || disabled}>
              <legend>Permiso del recurso seleccionado</legend>
              <label>
                Documento de autorización
                <select
                  value={document}
                  onChange={(e) => {
                    setDocument(e.target.value);
                    setLocation("");
                    setQuote("");
                  }}
                >
                  <option value="">Seleccionar original</option>
                  {data.documents
                    .filter((d) => d.identity_compatible)
                    .map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.title}
                      </option>
                    ))}
                </select>
              </label>
              <label>
                Ubicación del permiso
                <select
                  value={location}
                  onChange={(e) => {
                    setLocation(e.target.value);
                    setQuote(
                      data.documents
                        .find((d) => d.id === document)
                        ?.sections.find((s) => s.location === e.target.value)
                        ?.text || "",
                    );
                  }}
                >
                  <option value="">Seleccionar fragmento</option>
                  {data.documents
                    .find((d) => d.id === document)
                    ?.sections.map((s) => (
                      <option key={s.location} value={s.location}>
                        {s.location}
                      </option>
                    ))}
                </select>
              </label>
              <label>
                Cita literal de autorización
                <textarea
                  value={quote}
                  onChange={(e) => setQuote(e.target.value)}
                  maxLength={1500}
                />
              </label>
              <label>
                Base del permiso
                <select
                  value={licence}
                  onChange={(e) => setLicence(e.target.value)}
                >
                  <option value="OWNER_AUTHORIZATION">
                    Autorización del titular
                  </option>
                  <option value="DOCUMENTED_LICENSE">
                    Licencia documentada
                  </option>
                </select>
              </label>
              <label>
                Vencimiento documentado (si corresponde)
                <input
                  type="date"
                  value={validUntil}
                  onChange={(e) => setValidUntil(e.target.value)}
                />
              </label>
              <label>
                Alcance y motivo
                <textarea
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  maxLength={600}
                />
              </label>
              <button
                disabled={
                  !document ||
                  !location ||
                  quote.length < 30 ||
                  reason.trim().length < 25
                }
                onClick={() => void run(() => rights("APPROVED"))}
              >
                Registrar autorización comercial
              </button>
              <button
                disabled={
                  !document ||
                  reason.trim().length < 25 ||
                  quote.length < 30 ||
                  !location
                }
                onClick={() => void run(() => rights("REJECTED"))}
              >
                Rechazar recurso
              </button>
              {asset.state === "APPROVED_CURRENT" && (
                <button
                  disabled={
                    !document ||
                    reason.trim().length < 25 ||
                    quote.length < 30 ||
                    !location
                  }
                  onClick={() => void run(() => rights("REVOKED"))}
                >
                  Revocar permiso
                </button>
              )}
              <button onClick={() => setAsset(undefined)}>
                Cerrar revisión
              </button>
            </fieldset>
          )}
        </>
      )}
    </details>
  );
}
