# Motor de investigación comercial — entrega del 01/12/2026

Base verificada: `fe3f66b5414c845ddd84e4bfc932bad145ca2a3c` (incluye #252). Rama única: `feat/universal-product-intelligence`. Sin cambios en producción, proveedores, credenciales, precios, stock, visibilidad ni presupuesto. No se ejecutó OpenAI ni Tavily reales.

## Implementación

Se reutilizan `CatalogAutomation`, la cola documental, PostgreSQL, documentos originales, propuestas, editor versionado, permisos multimedia y el recorrido de tres pasos. Sin tablas, migraciones, infraestructura o dependencias nuevas.

- Investigación escalonada por EAN, EAN/nombre, nombre/presentación, fabricante y comercio especializado. Hasta cuatro etapas distintas por resolución, bajo las reservas y límites diarios/por lote existentes. Se detiene la repetición de referencias útiles ya obtenidas. Cache por identidad/contexto/etapa, incluidos resultados vacíos; no se vuelve a cobrar una reutilización.
- Alternativas después de rechazos definitivos, robots o fallos de adquisición: conserva intentos y originales, prueba otra referencia autorizada y continúa con otras variantes. Hasta tres intentos de recuperación por variante; no evade restricciones ni reintenta indefinidamente.
- Comparador común para descubrimiento y benchmark: medidas equivalentes (`300GRS`, `300 g`; `1L`, `1000ml`; cápsulas), cantidades comerciales, códigos del producto principal frente a relacionados, marca, sabor y formulación. `17 × 200 g` no es una unidad de 200 g. Los combos pueden investigarse; permanecen sujetos a los bloqueos existentes de asociación, aprobación y envío.
- Políticas por dominio/ruta, organización, alias, tipo y plataforma declarada; vigencia configurable de 1–365 días, renovación/revocación con CAS e historial inmutable. Inventario acotado a 1.000 dominios/16 MiB, paginado. Revisión humana atómica de hasta 20 dominios con condiciones y motivos individuales, desde herramientas avanzadas del mismo flujo.
- Cuota durable por dominio: 20 capturas/día por defecto, configurable entre 1 y 200 mediante revisión. Cada captura puede usar hasta dos solicitudes HTTP (robots + documento). El contador no se reinicia al renovar. `429` conserva espera mínima de 24 horas y respeta un `Retry-After` posterior. Revocar una política prevalece sobre la lista heredada de dominios.
- Memoria de marca reutiliza ubicaciones y alias revisados, nunca hechos ni aprobaciones de otras variantes. Las políticas caducan; la cache de búsqueda dura 24 horas y los originales reutilizados conservan la revisión de vigencia de 30 días existente. Una ubicación histórica sirve de pista, no de autorización ni evidencia actual.
- Adaptadores pasivos para JSON de Shopify, Tiendanube, WooCommerce y VTEX, además de JSON propio y HTML JSON-LD/microdatos/semántico/PDF existentes. Selección inequívoca de variante, citas con ruta JSON y plataforma detectada como indicio, sin heredar EAN del padre ni peso logístico como contenido neto. Sin ejecución de JavaScript ni sondeo de endpoints privados.
- Redacción determinista sobre datos respaldados: elimina consignas, llamados de compra y poesía; ordena datos existentes según alimento, suplemento, bebida o venta suelta. No inventa dosis, usos botánicos, nutrición o certificaciones. Las propuestas derivadas no refuerzan automáticamente «sin gluten» sin evidencia aprobada; el nombre original de Ecomm-App se conserva. Se reutilizan SEO, clasificación, tags y permisos existentes.
- Diagnóstico por variante y exportación JSON: referencias, fuentes permitidas, documentos con bytes/hash, datos extraídos/aprobados, campos documentales, consultas, cache, uso informado por proveedor, causas y advertencias. Una URL registrada con cero bytes no cuenta como documento. Los listados de trabajos no disparan estas consultas detalladas. La aprobación sin cambios muestra que se conservaron valores; no simula enriquecimiento.

Se conservan HTTPS/TLS, DNS fijado, SSRF, bloqueo de destinos privados, redirecciones, robots, límites de bytes/tiempo y aislamiento del lector nativo. Revisar acceso no certifica fabricante, identidad, hechos ni derechos de imágenes. Los permisos y la autorización humana de #252 siguen siendo obligatorios. No se cambió el ejecutor Tiendanube.

## Siete casos reales: límites del resultado

Las identidades comunicadas se conservan literalmente en `backend/tests/fixtures/universal-product-identities.json`; no son un seed productivo. Las pruebas usan respuestas y documentos explícitamente sintéticos.

| Caso / Ecomm ID | Comportamiento probado offline | Resultado documental auténtico de esta ejecución |
|---|---|---|
| Dicomeré / 9439069 | Alerta visible; no reforzar certificación sin respaldo | No consultado; 350 g sigue candidato |
| Yerba buena / 9445205 | Fallback nominal específico; sin inferir fabricante/botánica/país | No consultado |
| Yerba meona / 9445212 | Venta suelta identificada; sin beneficios medicinales inventados | No consultado |
| Ultraflex / 9445383 | 300GRS equivale a 300 g, no pack de 300 | No consultado |
| Tratenfu / 9669492 | 1 litro equivale a 1000 ml; el GTIN secundario distinto no sirve | No consultado |
| Natufarma / 9762897 | Descubrimiento permitido; combo no queda aprobado ni enviable | No consultado |
| Castillo / 9823007 | Unidad de 200 g distinta de caja 17 × 200 g | No consultado |

Antes: el cliente informó 7 productos, 8 consultas, 0 documentos, 7 bloqueos. Después: **no se ejecutó un nuevo lote auténtico**. Documentos reales nuevos recuperados: **0**; campos auténticos nuevos extraídos: **0**; fichas auténticas nuevas generadas: **0**; consultas reales nuevas a fabricantes/Tavily/OpenAI: **0**. No se atribuye ese cero a una búsqueda nueva ni se declara una mejora porcentual demostrada.

La política efectiva del entorno restringe la red a gestores de paquetes y GitHub; no permite fabricantes ni Tavily. No se cambiaron permisos ni se solicitaron credenciales para sortearla. Se pudo validar implementación, extracción de documentos de prueba, persistencia y UI aislada, no eficacia en Internet.

No se amplió la muestra a 30: no se recibieron otras identidades auténticas autorizadas. Los objetivos 95% identidad/90% referencias/80% fichas útiles **siguen pendientes de aceptación real**. El benchmark incluye todos los casos, también fallos, y no convierte similitud en prueba de identidad.

## Fuentes y licencias

Los enlaces comerciales suministrados por el cliente son referencias candidatas, no páginas descargadas por Codex. No se afirma haber obtenido sus HTML/PDF ni imágenes. Se revisaron únicamente estas referencias técnicas accesibles en GitHub, sin copiar código ni añadir paquetes:

- `https://raw.githubusercontent.com/openfoodfacts/openfoodfacts-python/develop/README.md`
- `https://raw.githubusercontent.com/openfoodfacts/openfoodfacts-python/develop/REUSE.md`
- `https://raw.githubusercontent.com/rapidfuzz/RapidFuzz/main/LICENSE`

El SDK de Open Food Facts y su base tienen condiciones distintas (MIT frente a ODbL). La integración de datos OFF queda explícitamente deshabilitada hasta revisar atribución, combinación de bases, límites y condiciones actuales. No se promueve una referencia secundaria a fabricante oficial. Los adaptadores JSON añadidos extraen campos textuales y códigos; los candidatos multimedia se siguen obteniendo mediante los recursos HTML existentes, con sus permisos. No se añadió un mapeo multimedia específico para cada plataforma JSON. No se implementó un adaptador XML de datos de producto nuevo; sigue disponible el descubrimiento de sitemap XML existente. Extractores pagos adicionales permanecen desactivados.

## Repetición autorizada del benchmark

1. Tras revisión/despliegue autorizado por separado, utilizar la aplicación habitual, sin herramientas ni credenciales nuevas. Verificar disponibilidad del proveedor existente, cuotas y acceso autorizado a cada dominio/ruta.
2. Seleccionar las siete variantes exactas del manifiesto y usar **Completar productos**. Revisar conjuntamente políticas pendientes en herramientas avanzadas; no otorgar derechos multimedia ni confirmar identidad por ese acto.
3. Dejar terminar el lote y exportar **Diagnóstico de investigación**. Conservar originales y hashes; contrastar documentos, medidas, GTIN principal, citas y alertas. Revisar hechos antes de generar/aprobar contenido; no enviar productos durante la medición.
4. Ejecutar offline `python tools/benchmark_product_intelligence.py --observations diagnostico.json > resultado.json`. Sin argumentos prepara la evaluación con estado `NOT_EXECUTED_LIVE` para los siete casos. No consulta red, base ni credenciales.
5. Adjudicar relevancia, identidad y utilidad comercial contra originales; calcular tasas con los siete casos como denominador y registrar intervenciones, fallos y consumo real informado. No confundir número de consultas con costo monetario. La extensión a 30 requiere identidades auténticas autorizadas.

## Validación y archivos

Validación ejecutada:

| Comprobación | Resultado |
|---|---|
| Backend completo, red deshabilitada y bind de sólo lectura | 1.693 pruebas aprobadas |
| Contratos finales tras metadatos de adaptador y pasarela | 95 pruebas aprobadas, Ruff aprobado |
| PostgreSQL 18.7 descartable | 31 pruebas aprobadas; esquemas retirados |
| Demo estática, escritorio/celular | 64 Playwright aprobadas |
| Recorrido conectado, escritorio/celular | 8 casos validados; repetición focalizada de los 2 casos de envío tras corregir la espera del test |
| TypeScript y builds producción/demo | Aprobados |

Capturas de la ejecución aislada (datos y documentos sintéticos):

- [Investigación, escritorio](../frontend/artifacts/intelligence-research-desktop.png) y [celular](../frontend/artifacts/intelligence-research-mobile.png).
- [Revisión agrupada, escritorio](../frontend/artifacts/intelligence-policies-desktop.png) y [celular](../frontend/artifacts/intelligence-policies-mobile.png).
- [Ficha con fuentes, escritorio](../frontend/artifacts/intelligence-card-desktop.png) y [celular](../frontend/artifacts/intelligence-card-mobile.png).

La única advertencia backend es una deprecación de Starlette/anyio; no hay pruebas omitidas para ocultar fallos. Se actualizaron expectativas antiguas: medidas equivalentes dejan de ser contradicción, dos fuentes autorizadas permiten adquirir un candidato y una aprobación sin cambios no se presenta como enriquecimiento. Se corrigió el simulador de miniaturas para admitir varios dominios autorizados conservando únicamente URLs de imágenes sintéticas exactas; la prueba de envío espera la selección documental antes de continuar. Los fixtures positivos de búsqueda ahora incluyen el nombre del producto; una URL sin señales de identidad no basta para adquirirlo.

PostgreSQL comprobó auditoría inmutable dentro de VARCHAR(30), renovación, revocación, cuotas concurrentes, recuperación, CAS del editor, derechos multimedia y conservación de aprobaciones. Preflight de 20 seleccionadas: 92 SELECT tanto con 20 como con 3.200 variantes; 0,256/2,338 s en esta ejecución bajo carga. El recorrido completo existente de 20 todavía realiza 1.674 SELECT: su optimización adicional queda pendiente, no se atribuye ese costo al diagnóstico (dos consultas agregadas, sin originales).

Repetición con las herramientas existentes: `python integration/run.py browser-test --stage4 --enrichment`; para PostgreSQL, iniciar `python integration/run.py up --stage4 --enrichment` y ejecutar en su backend `python -m integration_sandbox.ci_stage4_commercial_smoke --local-synthetic`. Pruebas públicas: `cd frontend && npm test`. Se usaron transportes de proveedores simulados y gateway HTTPS privado, no producción.

Grupos modificados: investigación/cola (`catalog_automation`, `research_strategy`, `search_provider`, `search_cache`, intake e identidad); acceso (`source_access`, `source_fetch`, rutas comerciales); extracción (`document_reader/product_identity`, `product_adapters`, `product_catalog`, `product_measures`, `product_structured`, `parser`); composición (`commercial_enrichment`, `commercial_cards`); diagnóstico (`research_diagnostics`, `commercial_flow`); UI (`CommercialThreeStep`, `CommercialResearchDiagnostics`, `CommercialSourceBatchAccess`, tipos y CSS); pruebas backend/PG18/Playwright, perfil aislado `stage4_policy`, manifiesto y benchmark.

No hay migración. Auditoría y cuotas usan `CatalogSnapshot` existente; claves de auditoría tienen 29 caracteres, compatibles con VARCHAR(30). Una reversión a software antiguo con límite de 100 políticas necesitaría revisar el inventario si se autorizan más de 100 dominios; no se modifica ni trunca automáticamente.

La aprobación humana, derechos multimedia, validación de identidad y habilitación productiva siguen siendo bloqueos deliberados. La publicación de rama no es un despliegue ni una aceptación de eficacia real. SHA remoto y estado final del repositorio se informan con la entrega para no introducir un hash autorreferente en el commit.
