# Calidad del contenido comercial investigado

Base `ae3530d` (main con #256). Rama `fix/commercial-research-content-quality`.

## Cambios funcionales

- Política determinista versionada `commercial-claims-v1`: evalúa afirmaciones completas con patrones de contexto, relaciones de presentación y controles de procedencia. No usa una palabra aislada como «ayuda» o «articulaciones» para descartar un campo. No agrega una llamada clasificadora, proveedor, infraestructura ni presupuesto.
- Se separan oraciones/listas y fragmentos delimitados; se conservan literalmente sólo los fragmentos comerciales independientes, sus referencias y procedencia. Una oración mixta, negada o condicionada que incluye una afirmación crítica se retiene completa: no se quitan calificadores ni se reescribe para eludir el bloqueo. Los decimales se conservan. No se afirma comprensión semántica universal: las reglas contextuales son conservadoras y la revisión humana sigue vigente.
- Ingredientes, nutrición, alérgenos, certificaciones, dosis y beneficios de salud quedan como candidatos diferenciados, con texto original, referencias, motivo y evidencia faltante. No se incorporan al texto aprobado ni se aprueban al guardar la ficha comercial. Una referencia de búsqueda no demuestra por sí sola veracidad, carácter oficial ni licencia multimedia.
- El prompt prioriza fabricante y fuentes especializadas, contraste de identidad y fuentes, oraciones independientes y funciones distintas para título, síntesis, descripción y SEO. Se retienen las descripciones/SEO que sólo repiten otro campo, incluyendo los rellenos deterministas del catálogo cuando existe investigación web (sin borrar contenidos ya guardados); no se rellenan con plantillas o propiedades inventadas.
- Categoría y subcategoría web deben coincidir por nombre único y jerarquía con la captura vigente de categorías Tiendanube existente. Sin captura, con ambigüedad o con nombres inexistentes quedan pendientes. La selección/asignación de IDs y la aprobación siguen siendo humanas; no se consulta el canal durante esta validación.
- Corrección mínima del comparador compartido: una URL **ausente** no puede generar una contradicción de cantidad en packs. Se conservan las comprobaciones de las URLs presentes. Marca/fabricante sin medidas no se confunden con una declaración de unidad; presentaciones y cantidades explícitas incompatibles siguen bloqueadas.
- Investigaciones guardadas: se vuelve a proyectar el texto original conservado con sus fuentes y anotaciones, sin consultas, mutar el comprobante ni renovar fecha, cuota o costo. Al aprobar se guardan la política y los fragmentos/referencias en el historial existente. Se mantiene la concurrencia y el rechazo de investigación vencida. Si no hay trace suficiente, no se inventa una recuperación.
- El flujo muestra por separado fuentes web, originales archivados, campos recuperados, pendientes y referencias por afirmación/campo. Los ceros documentales siguen siendo correctos cuando no hay originales, pero ya no representan una investigación web vacía.

## Evaluación comercial antes/después

Se ejecutaron el validador de main y el nuevo sobre la misma fixture sintética, con citas y datos de producto específicos. **No es una ejecución real de Ultraflex** ni una simulación presentada como investigación auténtica. Fuente y permisos nunca quedan aprobados automáticamente.

| Caso sintético | Campos candidatos antes | Después | Resultado comercial |
|---|---:|---:|---|
| Suplemento | 12 | 13 | Recupera presentación y redacción ordinaria; retiene beneficio articular |
| Alimento | 12 | 13 | Recupera descripción del formato y uso respaldado; retiene composición nutricional |
| Bebida | 12 | 13 | Recupera descripción de botella y formato; retiene beneficio cardiovascular |
| Almacén | 12 | 13 | Recupera descripción del paquete; retiene «sin gluten» |
| Pack | 0 | 13 | Corrige falso conflicto por URL ausente, preserva pack x6/500 ml; retiene beneficio sanitario |

Características y detalles comparten el campo `details` del editor existente: 14 entradas del modelo no se cuentan como 14 campos persistidos. Las pruebas comprueban textos diferenciados para título, descripción corta/larga y SEO; especificidad de presentación, conservación literal de frases y referencias; ausencia de claims sanitarios en los fragmentos editables. No se usa la cantidad de campos como único criterio de calidad. [Resultado detallado](COMMERCIAL-CONTENT-QUALITY-RESULT.json).

Ejemplo (fixture suplemento): antes la descripción completa se retenía por «Ayuda a las articulaciones». Después se conservan «El formato en cápsulas se ofrece en un envase individual. Envase de 60 cápsulas para identificar esta presentación comercial.» La afirmación sanitaria conserva su texto y evidencia pendiente en otra sección; no se transforma en una promesa comercial.

Del incidente real `89bf420c-ef37-4130-9803-4915097dcc84`, Ecomm ID `9445383`, sólo se utilizaron los datos comunicados: 12 fuentes, 13 campos, 3 admitidos/10 retenidos. No se accedió a sus bytes ni a PostgreSQL productivo y no se afirma cuántos campos reales recuperará esta política. Su aceptación comercial requiere revisar la respuesta auténtica después de una integración/despliegue autorizados por separado. El piloto sigue limitado a uno; no se ejecutó OpenAI ni Tavily.

## Validación y capturas

- Backend completo: **1.834 pruebas aprobadas**; cierre focalizado incluye tres casos adicionales de alérgenos/antioxidantes. Ruff aprobado. CI ejecuta nuevamente el backend completo sobre el commit publicado.
- PostgreSQL 18 descartable: **35 aprobadas**, con concurrencia, persistencia de fragmentos/citas e historial y protección de aprobación.
- Playwright: **64 demo y 12 recorridos conectados aprobados**; repetición final de los 4 casos OpenAI escritorio/celular aprobada después del cierre de recuperación, caché y eliminación de rellenos repetidos.
- TypeScript y build productivo aprobados; `git diff --check` aprobado.
- Cero llamadas pagas, proveedores reales, escrituras productivas o publicaciones reales. Los datos y decisiones de pruebas están expresamente identificados como sintéticos.

Los conteos del cuadro anterior corresponden al validador de contenido, antes del contraste con la captura de taxonomía del canal; el test de clasificación valida separadamente nombres, unicidad, jerarquía y rechazo ante captura ausente. No se presentan categorías sintéticas como IDs reales de la tienda.

 [Escritorio](../frontend/artifacts/commercial-quality-desktop.png) · [Celular](../frontend/artifacts/commercial-quality-mobile.png). Capturas del navegador sobre PostgreSQL descartable y fuentes sintéticas identificadas.

Sin migraciones, cambios de credenciales/configuración/Render, stock, precios o ejecutor Tiendanube. Las pruebas de envío usan exclusivamente el proveedor local de productos ocultos. Sin producción, merge ni despliegue.

Archivos: servicios documentales `commercial_claims.py`, `openai_web_research.py`, `openai_research_workflow.py`, `research_diagnostics.py`; `commercial_cards.py`; guard mínimo de `document_reader/product_identity.py`; componentes `CommercialThreeStep`, `CommercialWebResearch` y `CommercialResearchDiagnostics`; fixtures/tests de backend, PostgreSQL y Playwright; este informe, comparación JSON y dos capturas.
