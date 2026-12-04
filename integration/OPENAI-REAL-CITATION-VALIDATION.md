# Validación de referencias reales de OpenAI

Base: `960c0dea6d5a687e33fdd6e7bef01890b4ee16df` (main, #254/#255). Rama: `fix/openai-real-citation-validation`.

## Corrección

El validador rechazaba antes de leer el JSON si no había anotaciones nativas, aunque hubiera una búsqueda completada y referencias por campo. También comparaba URLs literalmente: `?utm_source=openai` impedía reconocer la misma página.

Ahora hay dos caminos explícitos:

- **NATIVE_URL_CITATION:** conserva la validación de anotación nativa y su ubicación dentro del campo JSON. No permite tomar una anotación de otro campo o del bloque de identidad.
- **SEARCH_SOURCE_REFERENCE:** si no hay anotaciones URL nativas, requiere referencias explícitas por campo y coincidencia de URL completa normalizada con fuentes registradas en acciones completadas de `web_search`. Una URL escrita sólo por el modelo, la portada del dominio, otra ruta o una variante distinta no alcanzan.

Sólo se eliminan `utm_source`, `utm_medium`, `utm_campaign`, `utm_term`, `utm_content`, `utm_id`, `utm_source_platform`, `utm_creative_format`, `utm_marketing_tactic`. Se conservan `id`, SKU, variante, presentación, `ref`, `source`, parámetros desconocidos y valores repetidos/ceros iniciales. No se equiparan sitios sólo por dominio ni se alteran rutas o fragmentos. Se conserva tanto la URL propuesta como la registrada por el proveedor y su correspondencia normalizada.

**La coincidencia de URL acredita procedencia, no verdad de la afirmación, lectura íntegra de una página, condición oficial, documento original ni permisos multimedia.** La UI y la decisión humana conservan esta distinción. No se crean originales, bytes o hashes documentales ficticios.

Se mantienen la búsqueda realmente completada, identidad Ecomm exacta, GTIN, marca, presentación, cantidades, packs y contradicciones. Repetir el EAN en la salida del modelo no verifica independientemente la identidad: se exigen también señales nominales y se rechazan referencias con EAN/presentación incompatibles. Se filtran afirmaciones críticas en títulos, descripciones, características y SEO, incluyendo resultados guardados en cache. Composición, alérgenos, nutrición, dosis, beneficios de salud y certificaciones requieren evidencia reforzada.

El prompt pide información específica, fabricantes/fuentes especializadas, contraste entre fuentes, referencias explícitas y faltantes en lugar de relleno. No se modifica el modelo, conexión, presupuesto ni configuración de Render. Tavily no interviene.

## Incidente Ultraflex: alcance comprobable

Identificadores y metering comunicados por el cliente:

- Job `e986cfd9-ac6a-49d6-805f-9de615f079c5`, Ecomm ID `9445383`, SKU `1505`, GTIN `7795371459443`.
- Respuesta `resp_031de0852c851c88016b11fd8e926887d0b5acd9c1e934a142`, registro `OAIWEB:894b4355ef0e4bb7983848`.
- 12 URLs, 13 campos, una búsqueda completada, 9.316 tokens de entrada y 987 de salida; rechazo `OPENAI_NO_NATIVE_CITATIONS`.

No se encontró una copia local de los bytes de esa respuesta ni se accedió a producción. `backend/tests/fixtures/openai-ultraflex-no-native.json` es una **reconstrucción estructural declarada**, no una exportación auténtica: replica JSON en Markdown, ausencia de anotaciones, UTM, conteos e identificadores comunicados. Sus textos y once dominios example.org son de prueba; no se presentan como contenido devuelto por OpenAI ni hechos comerciales aprobados.

En esa reconstrucción, el validador anterior rechaza por ausencia de anotaciones. El nuevo conserva 11 campos candidatos y retiene 2 (ingredientes y una afirmación sanitaria en SEO). Ningún campo queda aprobado o documentalmente verificado. El resultado no permite afirmar cuántos campos exactos de la respuesta productiva serán utilizables hasta revalidar su contenido original.

## Revalidar el registro existente sin pagar otra llamada

Después de revisión e integración/despliegue autorizados por separado, entrar al lote existente desde `/v2/` y abrir **Investigación web OpenAI**. Para el rechazo histórico aparece **Revalidar respuesta guardada · sin nueva consulta paga**. Requiere sesión, CSRF, escrituras internas y confirmación; usa la misma ficha y cola.

```http
POST /api/ecomm-app/workspace/commercial-flow/e986cfd9-ac6a-49d6-805f-9de615f079c5/research-revalidate/9445383
X-Kiki-UI: v2
X-CSRF-Token: <de la sesión; no copiar en logs>
Content-Type: application/json

{"expected_revision": <revisión actual>, "confirm": true}
```

No ejecutar desde Codex contra producción. No hace falta una clave ni una llamada a OpenAI para esta operación local. No inicia pasos de otros productos, no cambia Tavily, no amplía el piloto y no modifica fichas hasta una aprobación humana separada.

El servicio exige el comprobante del mismo lote/Ecomm ID/identidad, sin operación en curso, y el rechazo original conocido `OPENAI_NO_NATIVE_CITATIONS`. Debe conservar texto, fuentes, estados y respuesta ID suficientes. La versión anterior había validado que la búsqueda estaba completada antes de ese rechazo. Se deriva y etiqueta un sobre de validación desde ese trace: no se afirma disponer de un original HTTP íntegro si sólo quedó el diagnóstico. Si falta información, rechaza sin consultar proveedores.

El comprobante original FAILED, trace, uso, modelo y costo permanecen intactos. Se agrega historial de revalidación con versión de política, digest del insumo (no un hash documental), actor, fecha, resultado y **0 nuevas solicitudes pagas/0 solicitudes de red**. Control transaccional y clave de política+insumo garantizan idempotencia, incluso con dos operadores simultáneos. Un reenvío idéntico no duplica resultados ni borra revisiones.

La fecha de investigación sigue siendo la original: revalidar no renueva la vigencia. Si venció el respaldo según la política existente, la ficha permite consultar candidatos en lectura, muestra el motivo y no habilita guardar con ese respaldo vencido. No se eluden conflictos de identidad, versiones o permisos.

## Validación y entrega

- Backend completo: **1.802 pruebas aprobadas**; Ruff aprobado. Una advertencia heredada de deprecación Starlette/AnyIO.
- PostgreSQL 18 descartable: **34 pruebas aprobadas**, incluyendo doble operador, CAS, persistencia, historial e idempotencia del reprocesamiento. Esquemas de prueba retirados.
- Playwright demo: **64 aprobadas**.
- Playwright conectado: **12 casos aprobados** (8 de enriquecimiento/aceptación/recuperación y 4 específicos OpenAI, nativo y referencias, escritorio/celular). En la repetición focalizada se corrigieron sólo los dobles de prueba para incluir la cabecera de contrato y el selector del desplegable; no se relajó el control de contrato de la aplicación.
- TypeScript y build productivo aprobados; `git diff --check` aprobado.
- [Captura escritorio](../frontend/artifacts/openai-citation-fix-desktop.png) · [Captura celular](../frontend/artifacts/openai-citation-fix-mobile.png). Ambas muestran datos sintéticos identificados, no una consulta auténtica de Ultraflex.
- [Resultado antes/después](OPENAI-CITATION-REPRO-RESULT.json): ejecutado con el validador de main anterior y el nuevo, sobre la misma reconstrucción local.

Pruebas aisladas sin conexiones a proveedores reales ni escrituras productivas. No se modificaron credenciales, variables, precios, stock, publicaciones ni el piloto 1→5→20. La ejecución contra la respuesta auténtica almacenada y CI remoto quedan sujetos a revisión/publicación; no se presentan como ejecutados.

Archivos principales: `openai_web_research.py`, `openai_research_workflow.py`, `commercial_cards.py`, ruta comercial, `CommercialWebResearch.tsx` y callback en el flujo existente. Tests de proveedor/fixture, recorrido Playwright (nativo y referencias registradas), idempotencia concurrente PostgreSQL y perfil aislado.
