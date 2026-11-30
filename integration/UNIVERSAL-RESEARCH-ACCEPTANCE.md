# Enriquecimiento universal: implementación y aceptación

Base: `origin/main` `7a6e3a58f5e98e7f34d964dfb67a2488652941fb` (incluye #247). Una rama, sin migraciones ni servicios nuevos. Se conserva el circuito Completar → Aprobar → Enviar, el editor de 18 campos y los contratos de Tiendanube.

## Cambios funcionales

- Se amplía el lector existente con Schema.org Product JSON-LD, microdatos, Open Graph de producto y atributos/descripciones visibles del producto exacto. BeautifulSoup trabaja **dentro del lector aislado**, sin ejecutar JavaScript ni descargar recursos. FastAPI consume sus metadatos acotados; conserva la compatibilidad con originales JSON-LD anteriores.
- PDF con filas nativas EAN/DUN y APIs públicas JSON de producto explícito: citas y originales conservados, sin heredar códigos ni interpretar cantidades logísticas como packs comerciales.
- Búsqueda existente por código o nombre específico/presentación, marcas/fabricantes explícitos de la captura API, referencias previas y fuentes secundarias. Un dominio parecido a una marca es sólo candidato; no acredita oficialidad.
- Políticas humanas de acceso versionadas y revocables en `CatalogSnapshot`, sin nueva persistencia: dominio exacto, rutas, referencia de condiciones, motivo, operador y vencimiento de hasta 30 días. La autorización se vuelve a comprobar al adquirir y bajo bloqueo antes de guardar. Nunca concede derechos multimedia ni aprueba procedencia oficial. HTTPS, IP pública fijada, DNS, TLS, robots, noarchive, ausencia de redirecciones y límites siguen vigentes. No se eluden bloqueos.
- Contraste incremental de hasta tres fuentes ya descubiertas por variante. Reutiliza la cola, sus intentos y recibos; no genera búsquedas pagas extra para ese contraste. Una fuente adicional fallida conserva el original anterior; no se reintentan respuestas inciertas.
- Un código repetido puede investigarse como candidato, manteniendo bloqueada su aprobación/envío mientras la identidad siga ambigua. Unidad, presentación y combo conservan sus controles.
- `100 sobres` y `80 g` se consideran dimensiones complementarias, con ambas citas. Tamaños/cantidades incompatibles siguen siendo conflictos. Bag in Box no se considera multipack por su nombre.
- Una descripción documental permite redactar descripciones comerciales y SEO con contenido adicional al título. Las diferencias entre fuentes pueden resolverse **en la misma ficha**, seleccionando una alternativa y confirmando el rechazo de los hechos incompatibles. Editor, decisiones e historial se guardan atómicamente con CAS; una falla revierte también las decisiones.
- Candidatos de imágenes/videos desde el original exacto, identificables antes del permiso. Incorporación, licencia, vencimiento y envío siguen usando los controles existentes. No se obtiene una licencia por encontrar un recurso público.
- OpenAI, Tavily, caché y límites de consumo existentes reutilizados. La IA continúa requiriendo configuración, hechos aprobados y confirmación; no se habilitó ni consumió durante esta entrega. Se sugieren categorías de producto antes que la navegación «Marcas».

## Adquisición auténtica: resultados y límites

Los SKU siguientes son **referencias comunicadas por el usuario**, no identificadores Ecomm inventados. No se consultó Ecomm-App ni se vinculó ningún expediente auténtico a un Ecomm ID simulado.

Original disponible: folleto Hileret facilitado por el usuario, 6.232.081 bytes, SHA-256 `bd99c29548cbf683e57b1fd6f2973f37ccef76477e2f6bc45379017a63599291`. Procedencia oficial declarada por el usuario; no se descargó de nuevo ni se verificó su vigencia editorial mediante Internet.

| Caso solicitado | Resultado del original auténtico | Decisión pendiente |
| --- | --- | --- |
| 6305, Hileret **Forte** 100 sobres, 7790490998064 | Página 1 identifica **Hileret Clásico**, 100 sobres, EAN 7790490998064; caja logística 8 y DUN 17790490998061, con coordenadas/citas separadas | Conflicto Forte/Clásico. No aprobar ni convertirlos en alias por compartir EAN |
| 603, Hileret Clásico líquido 250 ml, código repetido | Página 1: Clásico 250 ml, EAN documental 7790490998231; caja logística 9 | Es candidato documental, no asignación al SKU ni a una variante real. Contrastar la captura API y las variantes que comparten código |
| 1098, Dr Cacao 80 %, UPC 606110439800 | No hay original auténtico local de este producto | Adquisición autorizada externa e identidad API; no inventar composición, marca/fabricante oficial ni medios |
| 100000999, Laur Clásico Bag in Box 5 litros | No hay original auténtico local. El análisis de nombre distingue el envase de un pack | Documento/captura auténticos y derechos multimedia; no inventar GTIN ni características |

La política de red de este entorno no permite los dominios de fabricantes ni los proveedores de búsqueda/IA. El intento normal de HTTPS a `hileret.com.ar/robots.txt` recibió **CONNECT 403 del proxy del entorno antes de llegar al sitio**, no una denegación atribuible a Hileret. No hay credenciales de búsqueda configuradas. No se intentó eludir la política ni usar credenciales productivas. Tampoco se presentan pruebas sintéticas de distribuidores como adquisición auténtica alternativa.

**Cobertura real medible:** dos filas documentales recuperadas entre cuatro casos pedidos; una contradice la identidad solicitada y la otra necesita vinculación auténtica/revisión. **Cero de cuatro fichas comerciales auténticas aprobadas o enviadas**, cero asignaciones de Ecomm ID y cero recursos con permisos reales inventados. Esto no demuestra todavía enriquecimiento online completo de los cuatro productos. Los resultados reproducibles están en `artifacts/universal-authentic-acceptance.json` y `artifacts/universal-native-reader.json`.

Antes, el perfil del folleto estaba limitado a Stevia en página 2; ahora el mismo original permite seleccionar la tabla de Clásico en página 1 por código o identidad nominal, conservando EAN/DUN y cantidades logísticas. En HTML se recuperan además descripciones y medios desde microdatos/OG/tablas; esa mejora se demuestra con documentos **sintéticos**, separada de las cifras auténticas anteriores.

## Límites documentales que siguen activos

Lector: raíz separada sin backend, `/proc`, credenciales, red ni procesos externos; 192 MiB por hijo, 4 segundos CPU, alarma de 8 segundos y respuesta acotada. Se conserva el límite general PDF de 512 KiB, controles de objetos/streams/acciones y el perfil excepcional **exclusivamente para el SHA-256 Hileret ya autorizado**. La selección de Clásico en ese perfil recorre sólo la tabla de página 1; no presume que la fila no aparezca en otras páginas/documentos ni prueba una identidad comercial. Sin selector sigue intacto el perfil histórico Stevia/página 2. Otro producto/página fuera de ese perfil requiere revisión, sin ampliar límites silenciosamente.

Una prueba a través del lector real excedió el límite cuando se recorrían cuatro páginas densas para seleccionar una tabla. Se acotó ese recorrido del original conocido en lugar de aumentar recursos. Archivos arbitrarios grandes, OCR, tablas sin estructura contrastable y sitios que requieren JavaScript permanecen bloqueados o pendientes; no hay promesa de extracción universal de cualquier documento.

Las políticas de acceso guardan una **declaración humana auditable** de revisión de condiciones. No son un dictamen legal automático. Autorizar acceso no modifica por sí mismo la configuración de red/feature flags del entorno ni habilita proveedores.

## Bibliotecas evaluadas

Se consultaron metadatos públicos de PyPI: BeautifulSoup4 4.15.0 (MIT), Trafilatura 2.4.0 (Apache-2.0), Scrapy 2.20.0 (BSD-3) y extruct 0.18.0 (la expresión de licencia no estaba informada en ese campo de metadatos; no se incorporó). Se eligió `beautifulsoup4==4.15.0` para microdatos/DOM pasivo, junto a JSON-LD y pypdf existentes: evita otra infraestructura crawler y ejecución remota. No se copió código de terceros ni se añadieron proveedores pagos. No se afirma que sólo instalar una biblioteca verifique las fuentes o sus permisos.

## Validación y capturas

Resultados observados:

- Ruff y regresión completa de backend: **1.570 aprobadas**. Después se agregaron y aprobaron dos comprobaciones específicas de acceso/revocación; el módulo nuevo suma **28 casos**.
- PostgreSQL **18** real, descartable y sin red: **28 pruebas aprobadas**, incluidos CAS concurrente de políticas, persistencia, concurrencia editorial, original revocado, lotes de 20, taxonomías, derechos y recuperación. El caso de 3.200 variantes/20 seleccionadas midió **4,360 s y 1.671 SELECT**, con cero llamadas a proveedores. Es una medición de ensayo, no SLA ni medición productiva; sigue habiendo trabajo posible de reducción de consultas SQL.
- Playwright conectado: **4 aprobadas** (escritorio/móvil) para contraste de originales, decisión humana, rechazo de alternativas, guardado, recarga, IA simulada y permisos. Regresión de tres pasos/Tiendanube: **16 aprobadas** adicionales, incluyendo lote de 20, creación oculta, actualización, duplicados, respuesta incierta y persistencia en ambos tamaños de pantalla.
- Demo aislado: **64 aprobadas**; sin conexiones de catálogo reales.
- TypeScript y builds demostrativo/productivo aprobados. Se compiló también la imagen con el lector real y BeautifulSoup; la prueba de salud verifica denegación de red nativa y ausencia de backend, `/proc` y secretos en su raíz.
- PDF auténtico: dos selecciones satisfactorias a través de `parse_local`/socket del lector con kernel guard, no sólo importación directa de Python. Ver `universal-native-reader.json`.

Comandos: `ruff check .`; `pytest -q`; `pytest -q tests/test_universal_commercial_research.py`; `python -m integration_sandbox.ci_stage4_commercial_smoke --local-synthetic` dentro del contenedor sin red y con socket de la base marcada; `npm run build`; `npm run build:production`; `npm test`; Playwright con `playwright.integration.config.ts` sobre PostgreSQL descartable y transportes locales. Capturas `frontend/artifacts/universal-sources-{desktop,mobile}.png`: **datos sintéticos de PostgreSQL descartable**, no las cuatro fichas auténticas. La aprobación y el envío a Tiendanube se prueban con transporte local y creación oculta, nunca con cuentas reales.

Reproducir la aceptación documental offline: `cd backend && python -m document_reader.acceptance_universal ../integration/fixtures/hileret-original.pdf`. Para límites nativos, ejecutar mediante el lector incluido en `backend/Dockerfile`, no tomar esa invocación directa como prueba de aislamiento.

## Pendientes de aceptación comercial

Hace falta acceso de red autorizado a fuentes públicas y a la búsqueda existente, documentos suficientes para Dr Cacao/Laur y referencias auténticas API para los cuatro casos; revisión humana de identidad, procedencia, hechos y derechos. No exige una migración ni reconstruir integraciones. No se puede declarar la entrega comercial completa basándose en fixtures o en una coincidencia de EAN.

## Archivos incluidos

- `backend/app/api/routes/catalog_automation.py`
- `backend/app/api/routes/commercial_flow.py`
- `backend/app/api/routes/documental_workspace.py`
- `backend/app/integrations/ecomm_app/api_catalog_browser.py`
- `backend/app/integrations/ecomm_app/catalog_stage.py`
- `backend/app/services/commercial_cards.py`
- `backend/app/services/commercial_enrichment_operations.py`
- `backend/app/services/commercial_flow.py`
- `backend/app/services/documental/catalog_automation.py`
- `backend/app/services/documental/commercial_enrichment.py`
- `backend/app/services/documental/contracts.py`
- `backend/app/services/documental/evidence_ai.py`
- `backend/app/services/documental/explicit_url_intake.py`
- `backend/app/services/documental/fields.py`
- `backend/app/services/documental/identity_candidate.py`
- `backend/app/services/documental/local_documents.py`
- `backend/app/services/documental/media_candidates.py`
- `backend/app/services/documental/proposals.py`
- `backend/app/services/documental/research.py`
- `backend/app/services/documental/research_strategy.py`
- `backend/app/services/documental/search_provider.py`
- `backend/app/services/documental/source_access.py`
- `backend/app/services/documental/source_comparison.py`
- `backend/app/services/documental/source_fetch.py`
- `backend/app/services/documental/source_intake_pipeline.py`
- `backend/app/services/documental/source_intake_queue.py`
- `backend/document_reader/acceptance_universal.py`
- `backend/document_reader/parser.py`
- `backend/document_reader/product_catalog.py`
- `backend/document_reader/product_dom.py`
- `backend/document_reader/product_measures.py`
- `backend/document_reader/product_structured.py`
- `backend/document_reader/worker.py`
- `backend/integration_sandbox/ci_stage4_commercial_smoke.py`
- `backend/integration_sandbox/stage4_policy.py`
- `backend/requirements-reader.txt`
- `backend/tests/test_universal_commercial_research.py`
- `frontend/artifacts/universal-sources-desktop.png`
- `frontend/artifacts/universal-sources-mobile.png`
- `frontend/integration-tests/commercial-enrichment.spec.ts`
- `frontend/integration-tests/universal-commercial.spec.ts`
- `frontend/src/integration/CommercialSourceAccess.tsx`
- `frontend/src/integration/CommercialThreeStep.tsx`
- `integration/UNIVERSAL-RESEARCH-ACCEPTANCE.md`
- `integration/artifacts/universal-authentic-acceptance.json`
- `integration/artifacts/universal-native-reader.json`
