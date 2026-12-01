export type ResearchDiagnostics = {
  schema: string; total_variants: number;
  totals: { openai_response_reserved?: number; openai_tool_calls?: number; openai_cache_hits?: number; references_found: number; accessible_candidates: number; documents_recovered: number; facts_extracted: number; facts_approved: number; search_requests: number; cache_hits: number };
  items: Array<{ ecomm_id: string; label: string; state: string; references_found: number; documents_recovered: number; documentary_fields: string[]; failure_code?: string; search_requests: number; warnings?: string[] }>;
};
export function CommercialResearchDiagnostics({ data }: { data?: ResearchDiagnostics }) {
  if (!data) return null;
  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = document.createElement("a"); a.href = url; a.download = "kiki-investigacion-diagnostico.json"; a.click(); URL.revokeObjectURL(url);
  }
  return <details className="commercial-citations" data-testid="research-diagnostics">
    <summary>Resultado de investigación · {data.totals.documents_recovered} documentos · {data.totals.facts_extracted} datos extraídos</summary>
    <p>{data.total_variants} variantes · {data.totals.references_found} referencias · {data.totals.accessible_candidates} fuentes permitidas · {data.totals.search_requests} consultas documentales · {data.totals.cache_hits} reutilizaciones de búsqueda</p>
    {!!data.totals.openai_response_reserved && <p>OpenAI: {data.totals.openai_response_reserved} respuestas reservadas · {data.totals.openai_tool_calls || 0} llamadas de herramienta informadas. Cuota independiente del motor documental.</p>}
    {!!data.totals.openai_cache_hits && <p>OpenAI: {data.totals.openai_cache_hits} resultados reutilizados, sin nueva solicitud paga.</p>}
    <p>Las referencias no son documentos. Los datos extraídos requieren revisión; no se aprobaron automáticamente.</p>
    {data.items.map(row => <p key={row.ecomm_id}><b>{row.ecomm_id} · {row.label}</b> · {row.documents_recovered} documentos · {row.documentary_fields.length} campos documentales · {row.search_requests} consultas{row.failure_code && ` · ${row.failure_code}`}{row.warnings?.map(w => <span key={w}> · {w}</span>)}</p>)}
    <button onClick={download}>Exportar diagnóstico de investigación</button>
  </details>;
}
