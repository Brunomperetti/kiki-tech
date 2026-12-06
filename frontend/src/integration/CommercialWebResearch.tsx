export type WebResearch = {
  source_accounting?: {provider_reported_urls: number; claim_associated_unique_urls: number; verified_web_sources: number; claim_associated_domains: number};
  quality?: {state: string; fields: Record<string,{status:string; reasons:string[]}>; counts: Record<string,number>};
  editorial_warnings?: Array<{field:string; reason:string}>;
  synthetic?: boolean; response_id: string; model: string; researched_at: string; fresh: boolean; cache_reused: boolean;
  usage: { input_tokens: number | null; output_tokens: number | null; search_calls: number; web_tool_calls: number };
  cost: { usd: string | null; kind: string; reason?: string };
  editorial?: {method?: string; state: string; reason?: string; receipt?: string; cache_reused?: boolean; usage?: {prompt_tokens?: number; completion_tokens?: number}; cost?: {usd: string | null}; held?: Array<{field: string; reason: string}>};
  failure?: { code: string; message: string };
  field_references?: Record<string, { value: string; kind: string; fragments?: Array<{ text: string; citations: string[]; status?: string }>; references: Array<{ url: string; provider_urls: string[] }> }>;
  held_claims?: Array<{ field: string; text: string; code: string; required_evidence: string; reason: string; citations: string[]; status?: string }>;
  normalization_warnings?: string[]; excluded_sources?: string[];
  content_revalidated_from_stored?: boolean;
  citation_kind?: string; stored_response_reprocess_available?: boolean; stored_response_revalidated?: boolean;
  identity?: { name?: string; brand?: string; gtin?: string; presentation?: string };
  sources_consulted: string[]; held_fields: { field: string; reason: string; text?: string; partial?: boolean }[];
  contradictions: { field: string; reason: string }[]; missing: string[];
};
export function CommercialWebResearch({ data, reprocess, disabled, originalDocuments = 0 }: { data: WebResearch; originalDocuments?: number; reprocess?: () => void; disabled?: boolean }) {
  const notApplicable = (data.held_claims || []).filter(r => r.status === "DECLARED_NOT_APPLICABLE_UNVERIFIED");
  const held = (data.held_claims || []).filter(r => r.status !== "DECLARED_NOT_APPLICABLE_UNVERIFIED");
  return <details className="commercial-citations commercial-web-research" data-testid="openai-web-research">
    <summary>Investigación web OpenAI · {data.sources_consulted.length} referencias informadas · {Object.keys(data.field_references || {}).length} campos comerciales · {data.failure ? "Intento sin propuesta válida" : data.fresh ? "Para revisar" : "Revisión vencida"}</summary>
    {data.editorial && <section data-testid="automatic-editorial"><b>Redacción editorial · {data.editorial.state === "COMPLETED" ? "Lista para revisión humana" : data.editorial.state === "PENDING" || data.editorial.state === "RUNNING" ? "En preparación" : "Requiere revisión"}</b><p>{data.editorial.method === "DETERMINISTIC_NO_PROVIDER" ? "Composición determinista con respaldo existente · sin nuevas solicitudes a OpenAI." : data.editorial.reason || "Candidatos redactados antes de aprobar; no son hechos verificados ni fichas aprobadas."}</p><p>Consumo de redacción separado: {data.editorial.usage?.prompt_tokens ?? "?"} tokens de entrada · {data.editorial.usage?.completion_tokens ?? "?"} de salida · {data.editorial.cache_reused ? "reutilizada sin nueva llamada" : "un intento como máximo"} · costo USD {data.editorial.cost?.usd ?? "no disponible"}.</p>{data.editorial.held?.map((h,i) => <p key={i}>{h.field}: {h.reason}</p>)}</section>}
    {data.failure && <p role="alert">{data.failure.code}: {data.failure.message}. No hay reintento pago automático.</p>}
    {data.synthetic && <p role="status"><b>PRUEBA SINTÉTICA · sin búsqueda web real ni consumo.</b></p>}
    <p data-testid="web-research-coverage"><b>{data.sources_consulted.length} referencias web informadas · {Object.keys(data.field_references || {}).length} campos comerciales recuperados · {new Set([...(data.held_fields || []), ...held].map(r => r.field)).size} campos pendientes de validación</b></p>
    {data.source_accounting && <p data-testid="source-accounting">{data.source_accounting.provider_reported_urls} referencias informadas · {data.source_accounting.claim_associated_unique_urls} URLs únicas asociadas a afirmaciones · {data.source_accounting.verified_web_sources} fuentes web verificadas. Varias referencias de una misma URL no constituyen corroboración independiente.</p>}
    <p>Los campos recuperados y pendientes pueden superponerse: un campo puede conservar afirmaciones útiles y tener otras retenidas.</p>
    {data.quality && <details data-testid="commercial-quality"><summary>{data.quality.state === "PARTIAL" ? "Ficha comercial parcial" : "Candidatos para revisión humana"}</summary>{Object.entries(data.quality.fields).map(([name,f]) => <p key={name}>{name}: {f.status}{f.reasons.length ? ` · ${f.reasons.join(" · ")}` : ""}</p>)}</details>}
    {data.editorial_warnings?.map((r,i)=><p key={i}>{r.field}: {r.reason}</p>)}
    <p>{originalDocuments} documentos originales archivados en esta ficha. Las fuentes web no se cuentan como originales.</p>
    {!!data.normalization_warnings?.length && <p>Formato recuperado: {data.normalization_warnings.join(" · ")}</p>}
    {!!data.excluded_sources?.length && <p>Fuentes excluidas del respaldo comercial (supermercados): {data.excluded_sources.join(" · ")}</p>}
    {data.content_revalidated_from_stored && <p>Contenido recuperado de la investigación guardada con la política actual, sin nueva consulta paga y conservando su fecha.</p>}
    <p>{data.failure ? "Intento guardado pendiente de validación." : data.citation_kind === "SEARCH_SOURCE_REFERENCE" ? "Referencias por campo contrastadas con las URLs registradas por web_search; sin anotación nativa. La coincidencia de URL no prueba que la afirmación sea verdadera." : "Candidatos con citas nativas, sujetos a revisión."} No son documentos archivados, hechos verificados ni permisos de uso de imágenes.</p>
    {data.stored_response_revalidated && <p>Respuesta guardada revalidada sin otra consulta paga. Se conserva la fecha original; no se renovó su vigencia.</p>}
    {data.stored_response_reprocess_available && reprocess && <button disabled={disabled} onClick={reprocess}>Revalidar respuesta guardada · sin nueva consulta paga</button>}
    {data.identity && <p>Identidad encontrada: {data.identity.name || "Nombre pendiente"} · {data.identity.brand || "Marca pendiente"} · {data.identity.presentation || "Presentación pendiente"} · EAN {data.identity.gtin || "no acreditado por la fuente"}. Comparar con la variante Ecomm-App antes de aprobar; no implica vinculación automática.</p>}
    <p>{data.model} · {new Date(data.researched_at).toLocaleString("es-AR")} · {data.response_id}</p>
    <p>{data.usage.search_calls} búsquedas · {data.usage.web_tool_calls} llamadas de herramienta · {data.usage.input_tokens ?? "?"} tokens de entrada · {data.usage.output_tokens ?? "?"} de salida.</p>
    <p>{data.cache_reused ? "Resultado reutilizado, sin nueva consulta paga. Costo del intento original: " : "Costo calculado del intento: "}{data.cost.usd === null ? "no disponible; consultar facturación de OpenAI" : `USD ${data.cost.usd} según consumo y tarifas configuradas; no es factura`}</p>
    {!data.fresh && !data.failure && <p role="status">La investigación conserva su fecha original y está vencida. Podés consultar los candidatos; el guardado con este respaldo sigue bloqueado por vigencia.</p>}
    {data.field_references && <details><summary>Referencias contrastadas por campo</summary>{Object.entries(data.field_references).map(([field, r]) => <section key={field}><b>{field}</b> · {r.kind === "SEARCH_SOURCE_REFERENCE" ? "Referencia registrada por búsqueda; no cita nativa" : r.kind === "CATALOG_CONTEXT" ? "Contexto declarado por Ecomm-App" : "Cita nativa"}{!data.fresh && ` · Candidato sin vigencia: ${r.value}`}{r.fragments?.map((f, i) => <p key={i}>{f.text}<small> · {f.citations.join(" · ")}</small></p>)}{r.references.map(ref => <p key={ref.url}> {ref.url} → registro del proveedor: {ref.provider_urls.join(", ")}</p>)}</section>)}</details>}
    {data.sources_consulted.map(url => <p key={url}><a href={url} target="_blank" rel="noreferrer">{url}</a></p>)}
    {!!data.held_fields.length && <p>Pendientes por campo: {data.held_fields.map(r => `${r.field}: ${r.reason}${r.text ? ` · ${r.text}` : ""}`).join(" · ")}</p>}
    {!!held.length && <details data-testid="held-web-claims"><summary>Afirmaciones técnicas o sanitarias · pendientes de evidencia reforzada</summary>{held.map((r, i) => <section key={i}><b>{r.field} · {r.code}</b><blockquote>{r.text}</blockquote><p>{r.required_evidence}. {r.reason}. No se incorpora al texto comercial ni se aprueba con la ficha.</p><small>Referencias candidatas: {r.citations.join(" · ") || "Sin referencia contrastada"}</small></section>)}</details>}
    {!!notApplicable.length && <details data-testid="web-not-applicable"><summary>No aplicables declarados · requieren revisión humana</summary>{notApplicable.map((r, i) => <p key={i}>{r.field}: {r.text}. Declaración del modelo, no decisión aprobada.</p>)}</details>}
    {!!data.contradictions.length && <p role="status">Diferencias: {data.contradictions.map(r => `${r.field}: ${r.reason}`).join(" · ")}</p>}
    {!!data.missing.length && <p>Pendientes: {data.missing.join(", ")}</p>}
  </details>;
}
