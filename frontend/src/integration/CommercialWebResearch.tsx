export type WebResearch = {
  synthetic?: boolean; response_id: string; model: string; researched_at: string; fresh: boolean; cache_reused: boolean;
  usage: { input_tokens: number | null; output_tokens: number | null; search_calls: number; web_tool_calls: number };
  cost: { usd: string | null; kind: string; reason?: string };
  failure?: { code: string; message: string };
  identity?: { name?: string; brand?: string; gtin?: string; presentation?: string };
  sources_consulted: string[]; held_fields: { field: string; reason: string }[];
  contradictions: { field: string; reason: string }[]; missing: string[];
};
export function CommercialWebResearch({ data }: { data: WebResearch }) {
  return <details className="commercial-citations commercial-web-research" data-testid="openai-web-research">
    <summary>Investigación web OpenAI · {data.sources_consulted.length} fuentes · {data.failure ? "Intento sin propuesta válida" : data.fresh ? "Para revisar" : "Revisión vencida"}</summary>
    {data.failure && <p role="alert">{data.failure.code}: {data.failure.message}. No hay reintento pago automático.</p>}
    {data.synthetic && <p role="status"><b>PRUEBA SINTÉTICA · sin búsqueda web real ni consumo.</b></p>}
    <p>Candidatos con citas nativas. No son documentos archivados, hechos verificados ni permisos de uso de imágenes.</p>
    {data.identity && <p>Identidad encontrada: {data.identity.name || "Nombre pendiente"} · {data.identity.brand || "Marca pendiente"} · {data.identity.presentation || "Presentación pendiente"} · EAN {data.identity.gtin || "no acreditado por la fuente"}. Comparar con la variante Ecomm-App antes de aprobar; no implica vinculación automática.</p>}
    <p>{data.model} · {new Date(data.researched_at).toLocaleString("es-AR")} · {data.response_id}</p>
    <p>{data.usage.search_calls} búsquedas · {data.usage.web_tool_calls} llamadas de herramienta · {data.usage.input_tokens ?? "?"} tokens de entrada · {data.usage.output_tokens ?? "?"} de salida.</p>
    <p>{data.cache_reused ? "Resultado reutilizado, sin nueva consulta paga. Costo del intento original: " : "Costo calculado del intento: "}{data.cost.usd === null ? "no disponible; consultar facturación de OpenAI" : `USD ${data.cost.usd} según consumo y tarifas configuradas; no es factura`}</p>
    {data.sources_consulted.map(url => <p key={url}><a href={url} target="_blank" rel="noreferrer">{url}</a></p>)}
    {!!data.held_fields.length && <p>Requieren evidencia reforzada: {data.held_fields.map(r => `${r.field}: ${r.reason}`).join(" · ")}</p>}
    {!!data.contradictions.length && <p role="status">Diferencias: {data.contradictions.map(r => `${r.field}: ${r.reason}`).join(" · ")}</p>}
    {!!data.missing.length && <p>Pendientes: {data.missing.join(", ")}</p>}
  </details>;
}
