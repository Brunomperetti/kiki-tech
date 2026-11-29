import { useEffect, useState } from "react";
import { request } from "./catalog-adapter";
import { production, canWrite } from "./runtime";
export function CommercialResearchStatus() {
  const [value, setValue] = useState<{
    search_configured: boolean;
    download_authorized: boolean;
    real_external_calls_enabled: boolean;
  }>();
  const [error, setError] = useState("");
  useEffect(() => {
    if (!production) return;
    const c = new AbortController();
    request("/api/ecomm-app/workspace/research/automation/capabilities", {
      signal: c.signal,
    })
      .then((r) => r.json())
      .then((v) => {
        if (!c.signal.aborted) setValue(v);
      })
      .catch(() => {
        if (!c.signal.aborted)
          setError(
            "No se pudo comprobar la configuración. No se inicia ninguna consulta.",
          );
      });
    return () => c.abort();
  }, []);
  if (!production) return null;
  return (
    <p role="status" aria-label="Disponibilidad de investigación comercial">
      {error ||
        (!value
          ? "Comprobando investigación comercial…"
          : !canWrite()
            ? "Investigación no disponible para esta sesión de solo lectura."
            : value.real_external_calls_enabled
              ? "Investigación comercial disponible bajo confirmación y presupuesto. Los dominios y la identidad se verifican antes de cada captura."
              : !value.search_configured
                ? value.download_authorized
                  ? "Captura de referencias internas autorizada; búsqueda externa sin configurar. Se reutilizan fuentes conocidas sin Tavily."
                  : "Búsqueda y captura pendientes de configuración. Un administrador debe comprobar proveedor, dominios y lector."
                : "Captura documental pendiente de configuración: comprobar dominios autorizados, lector aislado y cola reanudable. No se habilita tráfico automáticamente.")}
    </p>
  );
}
