# Calidad comercial transversal — informe operativo

Base `515235a84aaabbdef562fe7a500648749407c081` (main posterior a #259). Sin nuevas consultas pagas, lecturas/escrituras productivas, cambios de cuotas, infraestructura, precios, stock o visibilidad. Una sola rama/PR; sin merge ni despliegue.

## Evidencia auténtica y límites de observación

El cliente suministró `kiki-investigacion-diagnostico.json`; se conserva sin modificar en `backend/tests/fixtures/commercial_quality/turron-diagnostics-authentic.json`.

SHA-256: `bf43967de8ac5cea0cdc3be503f26acd565ee9d28bd9b88bcc5968326e4d9319`.

El archivo identifica Turrón de Alicante El Antiguo, Ecomm ID `6708540`, SKU `4149`, EAN `8410771100649`, 12 fuentes consultadas, siete campos recuperados y ocho claves almacenadas. Contiene la alegación del 60% de almendras como **retenida**, no como composición verificada. También conserva composición, alérgenos, nutrición y certificaciones pendientes. No contiene los valores originales de descripción corta/larga, la respuesta OpenAI completa ni las 12 URLs individuales. Por eso no se afirma haber reproducido sus bytes originales ni medido cuántos campos adicionales recupera hoy ese producto en producción.

Las afirmaciones del archivo son datos de un diagnóstico auténtico; no se convierten en hechos comerciales aprobados. Las descripciones y respuestas usadas en regresiones funcionales son reconstrucciones sintéticas identificadas, incluyendo alimentos, suplementos, bebidas, almacén y packs.

## Causas y correcciones

1. **Composición:** la regla anterior detectaba encabezados y verbos («ingredientes», «elaborado con»), pero no porcentajes sin esos verbos. Ahora porcentajes numéricos, decimales y expresados en palabras se retienen en títulos, descripciones, detalles, presentación, SEO y tags. Los fragmentos técnicos de ingredientes retenidos tampoco pueden migrar a otro campo quitando el encabezado o recombinando sus palabras descriptivas. Se conserva la oración íntegra retenida; no se transforma en una promesa alternativa.
2. **Fronteras:** el filtro final de fallbacks antes requería una fase editorial. Se aplica ahora a todos los candidatos de un recorrido web, incluso caché antiguo sin texto original. La política de afirmaciones versionada fuerza la revalidación local de investigaciones antiguas cuando conservan la traza. La construcción de insumos de redacción, las propuestas y la tarjeta vuelven a comprobar los datos; el editor guardado y su historial no se reescriben silenciosamente.
3. **Tags:** se separan y validan por término, preservando decimales. Los términos críticos/no respaldados se retienen; los restantes conservan referencias. El modo candidato de redacción aplica la misma separación y el control léxico por término. No se relaja el contrato histórico de hechos aprobados.
4. **Entidades y fuentes:** no se rellena fabricante desde marca/distribuidor/importador. Etiquetas que declaran un rol distinto quedan retenidas. Las raíces genéricas de catálogo/portadas no respaldan datos específicos. Se mantienen las verificaciones de identidad, EAN, presentación y cantidad, y la prohibición de supermercados conocidos también en sugerencias secundarias de marca y descubrimiento multimedia. Una URL registrada no demuestra veracidad ni convierte al dominio en fabricante oficial.
5. **Clasificación:** se reutiliza el selector conservador de la taxonomía capturada, con normalización de plurales y prioridad de coincidencia directa frente a asociaciones comerciales. Se contemplan familias como turrones/dulces sin crear etiquetas ni IDs. Se conserva el padre real, las ambigüedades siguen pendientes y la selección es humana. La propuesta editorial de clasificación no necesita que una web externa repita literalmente la categoría de Tiendanube.
6. **Redacción:** se conservan textos útiles. Cuando falta descripción larga, se compone de forma extractiva con fragmentos comerciales independientes de descripción corta, detalles y presentación, conservando citas y cláusulas por fragmento. El campo compuesto se identifica como referencia derivada, no como una nueva anotación nativa. Un título o dato aislado no se infla en una descripción. Se corrige capitalización de conectores sin añadir hechos. Si no hay contenido suficiente para una función comercial o SEO, sigue pendiente; no se rellena repitiendo el título. Las redacciones guardadas mantienen sus controles de identidad, versiones, vigencia y respaldo. No se inicia otra llamada para esta recuperación; la eventual redacción OpenAI sigue bajo la autorización explícita y cuotas existentes.
7. **Multimedia:** se reutiliza el descubrimiento sobre originales HTML/JSON-LD guardados y contrastados con identidad, códigos y hash. La tarjeta conserva procedencia documental, presentación y estado de identidad separados de la licencia. Los candidatos sin licencia vigente muestran su URL/pendiente, sin abrir un enlace directo de descarga desde la tarjeta; la revisión de acceso y permisos utiliza las herramientas existentes. No se descargan ni publican recursos nuevos y una imagen pública no se vuelve autorizada.
8. **Interfaz:** la tarjeta de un producto ocupa toda la fila, aun cuando el acceso a fuentes comparte el grid. Descripciones y características disponen de ancho completo y áreas de edición mayores. Se conserva el flujo Completar → Aprobar → Enviar y el responsive.

## Antes/después

| Caso | Antes | Después demostrado en regresión |
|---|---|---|
| «Con 60% de almendras» sin encabezado de composición | Podía sobrevivir en otra descripción | Retenida transversalmente; no entra al guardado propuesto |
| Tag válido junto a «sin gluten» | Retención del campo completo | Tags válidos conservados; afirmación crítica separada |
| Ingrediente técnico trasladado/recombinado | El cambio de campo podía evitar un encabezado disparador | Retenido con la misma necesidad de evidencia reforzada |
| Falta descripción larga y hay varios fragmentos seguros | Campo vacío o fallback repetitivo | Composición extractiva trazable, sin nuevos atributos |
| Categoría capturada con plural | Podía faltar coincidencia nominal | Coincidencia morfológica/jerárquica conservadora; ambigüedades pendientes |
| Una tarjeta y controles compartiendo grid | Tarjeta en una columna parcial | Tarjeta a todo el ancho disponible; edición de descripción ampliada |
| Siete recuperados frente a ocho claves | Conteo de propuestas vigentes y lista de campos almacenados mezclados | `cited_web_fields`, `commercial_values` y contador usan la misma colección; claves antiguas separadas |

La diferencia 7/8 no demuestra por sí sola un alias: el código contaba después de filtrar propuestas y enumeraba antes los campos guardados. Sin los valores ausentes del diagnóstico no se identifica cuál fue descartado en ese caso real.

## Diagnóstico exportado

Se reutiliza el botón existente de exportación, sin endpoint ni persistencia paralelos. Incluye valores comerciales propuestos, referencias por campo/fragmento, claves almacenadas separadas, motivos de retención, afirmaciones retenidas deduplicadas, faltantes declarados, candidatos no aplicables no verificados (incluyendo nuevas declaraciones estructuradas con sus referencias), clasificación sobre taxonomía capturada, exclusiones y advertencias. `count_scope=VALIDATED_WEB_PROPOSALS` explicita el alcance; una propuesta no es una ficha aprobada ni un campo guardado. Los candidatos sin vigencia se separan como datos sólo para revisión. Se conservan consumo y costo informado, sin inventar facturación ni sumar documentos a las fuentes web. No se exportan credenciales, cabeceras ni el texto completo del proveedor.

## Validación y capturas

- Backend completo: 1.942 aprobadas; control focalizado final: 227 aprobadas, incluida la regresión adicional de recombinación. CI vuelve a ejecutar todo sobre el commit publicado.
- PostgreSQL 18 descartable: 36 regresiones; se amplió el recorrido de fragmentos para comprobar porcentaje retenido, tags parciales, auditoría, persistencia y conteos.
- Playwright: 64 demo, 12 conectadas escritorio/celular y comprobación final de cuatro casos OpenAI sobre el código final.
- Ruff, TypeScript y builds demo/integración/producción. Se conserva el aviso no bloqueante de tamaño de bundles y la deprecación Starlette/AnyIO.
- Backend local sin red de proveedores, fuentes montadas en solo lectura; lector aislado existente sin modificaciones. Usuarios, PostgreSQL, decisiones y transportes de aceptación explícitamente sintéticos. No se probaron envíos reales ni servicios pagos.

Capturas de navegador sobre el entorno sintético aislado: [escritorio](../frontend/artifacts/commercial-quality-desktop.png) · [celular](../frontend/artifacts/commercial-quality-mobile.png).

## Limitaciones y aceptación posterior

No se certifica verdad o autoridad por coincidencia de URL ni se promete clasificación universal de todos los dominios: fuentes desconocidas requieren revisión. La detección semántica es determinista y conservadora, no una demostración formal de cualquier paráfrasis posible. Composición, salud, alérgenos, nutrición y certificaciones siguen necesitando evidencia específica y vigente y revisión humana. Marca/fabricante ausentes no se inventan. Los permisos multimedia siguen requiriendo una autorización documentada; sin original guardado no se fabrican candidatos.

Después de revisar y desplegar por separado, el operador podrá abrir el lote auténtico y revisar sus propuestas bajo la política actual. El reprocesamiento original conserva las restricciones de pertenencia de #259; los lotes que sólo usan caché no pueden reprocesar comprobantes ajenos. La fecha de la investigación no se renueva. Esta PR no ejecuta ese recorrido en producción ni amplía pilotos o presupuestos.
