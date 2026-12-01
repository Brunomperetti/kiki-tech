# Investigación comercial con OpenAI Web Search

Base: `ec37b789697b72215dd3edbe69a4029621946857`, incluye #253. Rama: `feat/openai-product-research`.

## Resultado y límite real

Implementación funcional sobre la cola, la ficha, el editor, las sesiones y PostgreSQL existentes. Sin tablas/migraciones, dependencias, servicios o claves nuevas. No cambia el ejecutor de envíos ocultos ni precios, stock, visibilidad u OAuth.

**El piloto comercial auténtico no se ejecutó desde Codex.** La configuración efectiva de red está restringida a gestores de paquetes/GitHub, sin credenciales vinculadas. La comprobación sin clave a `https://api.openai.com/v1/models` fue rechazada por el proxy con CONNECT 403; no llegó a OpenAI. No hubo consultas pagas reales, búsqueda web auténtica, acceso a producción, despliegues ni cambios de variables en Render. Los ejemplos y capturas de pruebas dicen SINTÉTICO y no acreditan calidad comercial real.

## Contrato implementado

Una sola petición `POST https://api.openai.com/v1/responses`, reutilizando `KIKI_AI_API_KEY`. Modelo configurable, por defecto el `KIKI_AI_MODEL` existente (`gpt-4.1-mini` si no se configuró otro). La disponibilidad del modelo para la cuenta debe comprobarse con el piloto; no se finge haberla verificado.

- `tools: [{type: "web_search", external_web_access: true, search_context_size: "medium", user_location: {type: "approximate", country: "AR"}}]`.
- `tool_choice: "required"`, con web_search como única herramienta. Se exige además un `web_search_call` completado con acción de búsqueda en la respuesta. No basta con pedir búsqueda en el prompt.
- `include: ["web_search_call.action.sources"]`, `max_tool_calls`, `max_output_tokens`, `store: false`.
- TLS verificado, endpoint fijo, redirecciones desactivadas, timeout de 90 s, respuesta máxima 1 MiB. Sin SDK/reintentos/fallback pagos automáticos.
- Sólo envía nombre, marca conocida, GTIN, presentación y descripción pública de variante. No envía Ecomm ID, SKU interno, stock, precios, sesiones ni otros productos.

Se conserva respuesta/fecha/modelo/contenido, anotaciones nativas, fuentes consultadas, campos candidatos y retenidos, identidad, contradicciones, faltantes, medición y cálculo de costos. No se almacenan encabezados Authorization ni cuerpos de errores HTTP. Las respuestas rechazadas también conservan su comprobante acotado y metering disponible.

## Evidencia y aprobación

`OPENAI_WEB_RESEARCH` es una procedencia propia, conservada en la cola y `CatalogSnapshot` existentes. No crea `Document`, bytes originales, SHA documental ni hechos verificados. El fingerprint de respuesta es un control de concurrencia, no el hash de una página supuestamente descargada.

Para proponer un campo se requieren URL nativa anotada, fuente presente en acciones de búsqueda/navegación y anotación dentro del objeto JSON de ese campo. Una lista de URLs escrita por el modelo no es suficiente; tampoco una cita prestada de otro campo. Se exige contraste de identidad/presentación y se bloquean códigos, cantidades o productos contradictorios. Las fuentes permanecen candidatas: no se certifica al fabricante por su dominio o por el texto del modelo.

Los campos ordinarios citados se comparan y seleccionan en la misma ficha. La aprobación humana explícita guarda DRAFT mediante el editor existente, conserva las URLs con `verified: false` y registra decisiones por campo/respuesta. Puede confirmar también texto ya existente que coincide exactamente con el candidato vigente; no hereda una aprobación de otro lote ni simula modificaciones. Se preservan CAS, identidad exacta, versiones e historial.

Ingredientes, alérgenos, nutrición, certificaciones, salud, dosis y campos contradictorios requieren evidencia reforzada. No se admiten como tales por este nuevo camino. Los controles de formato y patrones críticos son filtros conservadores, **no una prueba semántica automática**: el operador debe contrastar las afirmaciones antes de aprobar. La vía documental previa sigue disponible para información crítica. Características textuales se integran en `details`, sin inventar otro campo del editor.

No se exige autorización previa del scraper para cada cita de la herramienta administrada por OpenAI ni una descarga manual universal. Si KIKI descarga un original o imagen directamente, continúan las protecciones, políticas y límites anteriores. Una cita nunca concede derechos multimedia.

## Cuotas, costo y recuperación

Configuración nueva, desactivada por defecto:

| Variable | Valor inicial |
|---|---|
| `KIKI_OPENAI_RESEARCH_ENABLED` | `false` |
| `KIKI_COMMERCIAL_RESEARCH_PROVIDER` | `TAVILY` (alternativa `OPENAI_WEB_SEARCH`) |
| `KIKI_OPENAI_RESEARCH_MODEL` | vacío: reutiliza `KIKI_AI_MODEL` |
| `KIKI_OPENAI_RESEARCH_MAX_ITEMS` | 20 como techo; la etapa inicial persistida permite **1** |
| `KIKI_OPENAI_RESEARCH_MAX_TOOL_CALLS` | 4 por respuesta |
| `KIKI_OPENAI_RESEARCH_MAX_OUTPUT_TOKENS` | 5.000 por respuesta |
| `KIKI_OPENAI_RESEARCH_DAILY_RESPONSES` | 50 |
| `KIKI_OPENAI_RESEARCH_DAILY_TOOL_CALLS` | 200 |
| `KIKI_OPENAI_RESEARCH_DAILY_OUTPUT_TOKENS` | 250.000 |
| `KIKI_OPENAI_RESEARCH_CACHE_HOURS` | 24 |
| `KIKI_OPENAI_RESEARCH_PRICING_JSON` | `{}`: costo USD desconocido |

No se aplica la cuota Tavily de 20 consultas. Se reserva conservadoramente una respuesta y sus máximos de herramienta/salida **antes** del HTTP, bajo el mutex transaccional existente. No se reembolsan reservas inciertas. Los contadores son diarios UTC. La respuesta registra consumo real informado por OpenAI; la reserva no debe confundirse con uso efectivo ni factura.

Cache por identidad Ecomm completa, modelo y parámetros, sin transferir aprobaciones. Fallos/rechazos no se convierten en cache útil. Un intento interrumpido o de resultado incierto no se ejecuta dos veces por recuperar/reiniciar el servidor. Se conserva su ledger; la recuperación sólo lee comprobantes locales. Un nuevo intento pago requiere una nueva autorización explícita del operador.

OpenAI no devuelve una factura USD por respuesta. El cálculo requiere tarifas vigentes declaradas con `model`, `source` (URL oficial de pricing), `checked_at`, `input_per_million`, `output_per_million`, `web_search_per_thousand`, `additional_search_input_tokens_per_call` y, si hubo tokens cacheados, `cached_input_per_million`. Debe verificarse si el modelo cobra un bloque fijo adicional de contexto de búsqueda y evitar contarlo dos veces. No se incluyen valores monetarios inventados como tarifas actuales. Con datos incompletos se muestra costo desconocido; con datos completos, cálculo a partir del metering y tarifas fijadas, expresamente **sin afirmar factura verificada**. El escenario previo de 2.000 tokens de entrada es estimativo; los parámetros de herramientas/salida no garantizan un techo de facturación total.

## Ejecutar exactamente el primer piloto desde Render

Esto queda preparado, **no desplegado ni ejecutado por Codex**. Requiere aprobar por separado la integración/despliegue del código; la autorización de consumo no se interpreta como permiso de deploy.

1. Conservar la conexión OpenAI existente. Un administrador habilita `KIKI_OPENAI_RESEARCH_ENABLED=true` en el servicio actual, verifica `KIKI_AI_ENABLED` y que la clave existente esté disponible **sin mostrarla ni sustituirla**. No cambia Tavily ni su presupuesto. El modelo es configurable si la cuenta rechaza el existente.
2. Mantener la etapa persistida en 1 y las protecciones/flags existentes del dashboard, cola, autenticación y escrituras internas. No hace falta habilitar descargas por dominio ni disponer del PDF reader para que Responses investigue. Si el executor no está activo, la interfaz utiliza los pasos manuales existentes; no crear otro worker.
3. En `/v2/`, buscar Ecomm ID **9445383**, verificar SKU **1505**, GTIN **7795371459443** y nombre/presentación **SUPLEMENTO DIETARIO X 300 GRS ULTRAFLEX** contra la captura actual. Si difieren, detenerse; no inventar identidad ni actualizar catálogos.
4. Seleccionar sólo esa variante. Elegir **OpenAI · búsqueda web real**, pulsar **Completar productos**, revisar proveedor/cuotas y confirmar una vez. No activar el proveedor documental simultáneamente. El worker usa la misma cola, con un único paso en curso.
5. Abrir **Investigación web OpenAI** en la ficha: comprobar response ID, búsquedas realmente ejecutadas, fuentes, identidad encontrada, citas por campo, faltantes/contradicciones, consumo y costo disponible. Referencia candidata conocida: `https://www.centraloeste.com.ar/7795371459443-ultraflex-colageno-x-300-hidrolizado.html`; no acredita por sí sola composición oficial.
6. Comparar identidad, marca y 300 g, abrir las fuentes si hace falta y revisar redacción. Rechazar contradicciones o afirmaciones críticas sin respaldo adicional. Aprobar sólo campos ordinarios respaldados mediante la ficha existente, guardar y reabrir. Esto no publica ni modifica proveedores.
7. Evaluar calidad comercial, exactitud de citas, metering y ausencia de descargas obligatorias para esos campos. Si falla HTTP/formato/citas/identidad o el resultado es pobre, conservar el diagnóstico y **no ampliar** ni repetir automáticamente.
8. Si resulta satisfactorio, usar **Herramientas avanzadas · ampliar piloto OpenAI**, registrar una revisión humana de al menos 30 caracteres y habilitar 5. Se exige un piloto vigente, investigación web completada, uso reportado y aprobación humana de campos citados; fixtures sintéticos no lo habilitan. Repetir con hasta cinco variantes auténticas seleccionadas/autorizadas; después revisar y habilitar 20 del mismo modo. Tratenfu `7798290581059` y Castillo de Jijona `8411994015284` son candidatos para la siguiente evaluación, siempre sobre sus variantes auténticas de Ecomm-App.

Contrato de inicio desde la sesión autenticada existente (no se ejecutó en producción):

```http
POST /api/ecomm-app/workspace/commercial-flow
X-Kiki-UI: v2
X-CSRF-Token: <token de la sesión; no copiar a logs>
Content-Type: application/json

{"request_key":"<UUID nuevo>","ecomm_ids":["9445383"],"research_provider":"OPENAI_WEB_SEARCH","simple":true,"background":true,"confirm":true}
```

`GET /api/ecomm-app/workspace/commercial-flow/research-options` informa disponibilidad, modelo, etapa y cuota reservada sin revelar credenciales. El detalle del lote conserva la respuesta/medición/diagnóstico exportable existentes; no equivale a un original descargado. Ante HTTP 400/401/403/429 o error incierto no hay cambio automático de modelo/proveedor ni reintento pago.

## Documentación consultada y límites

Las tres páginas solicitadas (`tools-web-search`, `responses/methods/create`, `pricing`) del sitio oficial no están accesibles desde esta red; se comprobó CONNECT 403 en la guía. Se consultaron los contratos generados de la especificación oficial del SDK OpenAI en `https://raw.githubusercontent.com/openai/openai-python/main/src/openai/types/responses/`: `web_search_tool_param.py`, `response_create_params.py`, `response_output_text.py`, `response_function_web_search.py`, `tool_choice_types_param.py`.

De allí se verificaron `web_search`, acceso externo, fuentes incluidas, anotaciones URL, estados, límites y elección obligatoria de herramienta. Se utiliza `tool_choice: "required"` porque el tipo forzado `{type:"web_search"}` no figura en el enum actual consultado. No se afirma haber verificado tarifas vigentes ni disponibilidad del modelo de esta cuenta.

## Validación

| Validación aislada | Resultado |
|---|---|
| Suite backend completa | 1.732 aprobadas |
| Proveedor y contratos finales | 45 aprobadas, incluidos 7 casos adicionales de HTTP/redirecciones/TLS |
| Regresión focalizada de cola, revisión y comercial | 153 aprobadas |
| PostgreSQL 18.7 | 33 casos aprobados, incluidos consumo concurrente, cache/reinicio y CAS de guardado con citas sin originales |
| Navegador conectado, escritorio/celular | 6 casos: investigación citada, enriquecimiento existente y creación/actualización oculta; además 2 repeticiones focalizadas con comprobación de ausencia de desbordamiento |
| Demo estática, catálogo/editor | 8 Playwright aprobadas |
| TypeScript, build producción/demo y Ruff | Aprobados |

La suite completa precedió los siete casos adicionales de transporte; éstos están incluidos en la pasada final de 45 del proveedor. No se suman pruebas solapadas como nuevos casos. Advertencia no bloqueante: deprecación Starlette/anyio. Los schemas PG de prueba se retiraron; no se ejecutó SQL sobre bases auténticas.

Capturas de datos **sintéticos**, no del piloto Ultraflex real: [escritorio](../frontend/artifacts/openai-research-desktop.png) y [celular](../frontend/artifacts/openai-research-mobile.png). Muestran citas, procedencia, identidad candidata, consumo simulado, campos críticos retenidos y guardado en el editor. No acreditan investigación auténtica ni facturación.

Repetir con `python integration/run.py browser-test --stage4 --enrichment` (incluye la nueva prueba en el runner existente), y el smoke PG habitual `python -m integration_sandbox.ci_stage4_commercial_smoke --local-synthetic` dentro del backend descartable. Backend: `pytest -q` con `DATABASE_URL` exclusivamente de pruebas. No ejecutar estas suites con configuración productiva.

Archivos principales: `openai_web_research.py` (cliente/contrato/citas/costo), `openai_research_workflow.py` (cola, reservas/cache/etapas), configuración, rutas y flujo comercial, `commercial_cards.py`, procedencia incremental, resumen de cola/diagnóstico, `CommercialWebResearch.tsx` y selector integrado. Fixtures/pruebas independientes de producción en backend, PostgreSQL y Playwright.

Reversión funcional: desactivar `KIKI_OPENAI_RESEARCH_ENABLED` y seleccionar el motor documental existente para **nuevos** lotes. No convertir automáticamente un lote OpenAI en Tavily. Se conservan los comprobantes y las fichas/historial ya guardados; no hay migración que deshacer. El circuito Tiendanube sigue exclusivamente oculto y sujeto a su confirmación separada.
