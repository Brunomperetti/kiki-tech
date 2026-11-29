# Preparar fichas comerciales — entrega integrada

Base: `main` en `f2efdb260c30bcdd03483b245dc2e00b007593ff`, incluidas #236–#239.
Una rama, un agente y una aplicación. Sin tablas, migraciones, proveedores ni variables nuevas.

## Recorrido para Mercedes

1. En **Mi catálogo**, seleccionar hasta 20 variantes API. Usar los filtros de fichas incompletas, sin coincidencia en la captura TN o ficha modificada después del envío. Este último indica cambios internos, no diferencias remotas comprobadas.
2. **Generar fichas** → revisar alcance/presupuesto → confirmar la investigación. Se reutilizan originales actuales y referencias recientes de la misma identidad; las excepciones no detienen otras variantes.
3. **Revisar resultados del lote**: identidad, cobertura de los 18 campos, documentos/citas, información pendiente, propuestas, clasificación, recursos y destinos. Revisar procedencia y hechos explícitamente. La investigación nunca los aprueba.
4. Comparar propuestas y citas; aceptar/rechazar/editar campos. El botón de aceptación conjunta exige confirmar que se revisaron los respaldos. Guardar como borrador en el editor versionado; no publica.
5. Confirmar categorías y subcategorías con IDs de las opciones reales consultadas. Las sugerencias cruzan hechos aprobados con el vocabulario versionado y sus equivalencias; no acreditan categorías del fabricante ni reemplazan valores sin confirmación.
6. Incorporar recursos candidatos y revisar sus permisos individualmente o en conjunto. Los candidatos de Product JSON-LD conservan hash/original/producto; una URL pública no acredita licencia. Recursos sin permiso no impiden guardar los textos.
7. Seleccionar variantes/campos para TN, revisar destinos y cambios, confirmar el lote. Se crea oculto o se actualiza un destino vinculado; los productos nativos requieren revisión de identidad contra captura API vigente. CSV histórico no autoriza un vínculo nativo. Packs, códigos contradictorios, SKU compartidos y destinos con múltiples variantes conservan sus bloqueos.
8. Consultar comprobantes individuales, diferencias capturadas y revisión mensual. **Actualizar tabla e indicadores** recupera los cambios internos sin sincronizar proveedores.

## Reutilización y persistencia

- `CatalogAutomation` + `SourceIntakeQueue`: mismo lote persistente `kiki_source_intake_jobs`, recibos de originales, exclusión/leases, CAS y límites existentes. La autorización explícita y el estado de envíos se añaden al JSON del mismo lote.
- `Research`, `LocalDocuments`, `Proposals`, `CommercialReview`, taxonomías y permisos existentes: ninguna segunda ficha ni aprobación factual/licencia implícita. Edición de los 18 campos y metadatos TN mediante el editor PostgreSQL e historial existentes.
- Mismo `Executor` del backend; reparte trabajo editorial y documental. Revisa autorizaciones por lote. Deshabilitado por defecto según configuración existente; ningún job se crea al abrir la página.
- Mismo ledger `TN_CONTROLLED`, cliente 2025-03, planes por campo, permisos y revalidación remota antes de escribir. Cada comprobante se confirma y reclama duraderamente. No se reintentan escrituras inciertas ni se repiten pasos ya acreditados.
- `TiendanubeMatchDecision`: perfil separado `TN_API_VARIANT_REVIEW_V1` para decisiones humanas por tienda/producto/variante. No convierte decisiones históricas de CSV ni cambia el catálogo maestro.
- Comparación detallada en capturas `TN_DETAIL`: valores de producto, variante y recursos; fecha visible. Las URLs CDN distintas no disparan borrados o duplicaciones automáticas.
- Diagnóstico mensual existente: se agregan cambios del maestro y diferencias de textos/SEO capturados. Las comparaciones masivas se hacen en SQL sin cargar HTML remoto. No hace consultas externas ni modifica fichas.

## Activación posterior: configuración existente, sin ejecutarla en esta entrega

- Esquemas ya existentes y revisados: editor, evidencias, propuestas, lotes editoriales y cola de fuentes. No instalar DDL automáticamente.
- Acceso autenticado `/v2/`, CSRF, `KIKI_V2_WRITES_ENABLED` y espacio documental habilitados para las operaciones internas.
- Investigación: proveedor existente (`KIKI_RESEARCH_SEARCH_PROVIDER=TAVILY` si corresponde), credencial suministrada por el operador de forma segura, opt-in de búsqueda, dominios explícitos, incorporación por URL exacta/reanudable y lector kernel disponibles. Se conservan TLS, DNS/SSRF, robots, límites y restricciones del recolector existente. No se cambió ninguna configuración real.
- Segundo plano: habilitar y supervisar el **ejecutor existente**, con sus esquemas y flags editoriales/documentales. La autorización sigue siendo por lote. Sin ejecutor, el panel ejecuta pasos incrementales mientras está abierto y permite recuperar el avance guardado; cerrar el panel detiene el siguiente paso. Los envíos ya confirmados también pueden continuarse explícitamente sin repetir resultados inciertos.
- TN: cuenta y permisos existentes, captura API y opciones recientes, lectura/escritura autorizadas. Consultar categorías, depósitos o detalles del destino requiere una acción explícita. Ninguna lectura/sincronización se inicia al abrir la página.
- No se habilita OpenAI ni se altera su presupuesto. La generación automática de esta entrega es determinista sobre hechos aprobados.

## Costos y límites reales

- Máximo 20 variantes por lote; límites de búsquedas por lote/diarios **existentes**, sin aumentarlos. Al agotarlos se pausa conservando el progreso. El límite total de un lote no se reinicia al reanudar.
- Las cifras visibles son intentos reservados, no facturación inventada. Reutilizar una referencia puede consumir una reserva conservadora aunque no se consulte al proveedor. Precio monetario: depende del plan contratado, no demostrado aquí.
- Sin infraestructura paga nueva. El ejecutor consume CPU/memoria del servicio actual; debe supervisarse antes de habilitarlo.
- Medición PG18 del circuito completo de revisión: 20 seleccionadas sobre 3.200 variantes, **1.671 SELECT, 4,333 s**, cero proveedores. Es una medición local, no un SLA de Render. La revisión comercial existente mide 88 SELECT/0,797 s con el mismo tamaño de catálogo; son operaciones distintas.
- Originales/citas y metadatos conservan sus límites. Descubrimiento multimedia automático limitado a Product JSON-LD con identidad y hash válidos; otros formatos se incorporan mediante las herramientas documentales existentes. No se afirma haber encontrado todos los recursos de un fabricante.
- La captura Ecomm utilizada conserva stock y fecha. No se demostró allí una fuente autorizada para precios o dimensiones: se requieren valores/autorizaciones explícitos del editor. Nunca se infieren desde páginas del fabricante.
- Un envío `DISPATCHING`/`RUNNING`/`UNKNOWN` tras interrupción requiere inspección humana de su comprobante. No se convierte en reintento. Un rechazo confirmado de imágenes conserva la recuperación selectiva existente.
- Faltan permisos/documentos/datos comerciales cuando la fuente no los acredita; quedan pendientes, no se completan artificialmente. La activación real y las decisiones humanas del cliente siguen pendientes de autorización.

## Aceptación automatizada con fuentes y proveedores simulados

| Criterio | Prueba/evidencia |
|---|---|
| 1–4 Selección, investigación, original, propuesta | Playwright `commercial-flow.spec.ts`, `test_commercial_flow.py`: HTML de proveedor doble, lector real aislado, citas pendientes → revisión humana → propuesta → editor/historial |
| 5 Categorías | Cruce con equivalencias versionadas, IDs de categorías simuladas reales del doble y confirmación; regresión de formularios TN |
| 6 Multimedia | `test_commercial_flow_media.py`, candidatos con SHA/GTIN, permisos originales y pruebas existentes de revocación/vencimiento; revisión agrupada atómica |
| 7 Revisión | Aceptación por campo/conjunta explícita; no aprueba hechos ni licencias; CAS/historial existentes |
| 8–9 Crear oculto/actualizar | Playwright central y `tiendanube-manual-send.spec.ts`; producto nativo revisado en `test_commercial_flow_tiendanube.py` |
| 10 Lote de 20 | Playwright y PG18: originales reutilizados, cobertura 18 por variante, propuestas persistentes, recreación del ejecutor entre pasos |
| 11–13 Excepciones, recuperación, presupuesto | Playwright pack + unidad; pruebas de pausa, leases, reinicio, fuente insuficiente y presupuesto diario/lote |
| 14 No sobrescribir no seleccionados | Regresiones de creación/actualización selectiva y editor |
| 15 Parciales/inciertos | Recepciones persistentes; incertidumbre no reintentada; recuperación de imágenes ya existente preservada |
| 16 Revisión mensual | Pruebas de política, cambios, revocaciones y comparación capturada, sin escrituras comerciales |
| 17 Escritorio/móvil | Capturas `frontend/artifacts/commercial-flow*.png` y Playwright en ambas resoluciones |

Comandos: `pytest -q`, `ruff check .`, `npm run build:production`, `npm run build`, `npm test`;
PG18: módulo protegido `integration_sandbox.ci_stage4_commercial_smoke` contra rol/base descartables verificados;
navegador privado: `python integration/run.py browser-test --stage4` (doble TN explícito `offline-hidden-only` como en las pruebas existentes).
Los logs de ejecución locales distinguen pruebas pasadas de intentos fallidos durante el desarrollo. No se ejecutaron proveedores reales, publicaciones, OpenAI ni migraciones productivas.

## Resultado de ejecución

- Backend completo: **1.483 aprobadas**. Ruff aprobado. Aviso no bloqueante de depreciación de AnyIO/Starlette.
- PostgreSQL 18: **23 aprobadas**, incluidas persistencia, concurrencia, recuperación del ejecutor y medición con 3.200 variantes.
- Playwright conectado: **12 aprobadas** (6 del circuito central y 6 de regresión de envíos TN; escritorio y celular).
- Demo sin backend: **64 aprobadas**. TypeScript y builds demostrativo/productivo aprobados.
- La regresión heredada del `<option disabled>` ahora comprueba su propiedad DOM nativa: el matcher de Playwright seguía el `<label>` hacia el `<select>` habilitado. No se cambió el bloqueo funcional de creación.
- Capturas nuevas: vista central, lote de 20 y comprobante de envío en escritorio/celular. Todas corresponden a pruebas sintéticas reales del navegador.

## Archivos modificados

- `backend/app/api/routes/commercial_flow.py`
- `backend/app/main.py`
- `backend/app/services/commercial_flow.py`
- `backend/app/services/documental/media_candidates.py`
- `backend/app/services/documental/search_cache.py`
- `backend/app/services/documental/source_intake_queue.py`
- `backend/app/services/ecomm_api_work_queue_service.py`
- `backend/app/services/editorial_batches/executor.py`
- `backend/app/services/monthly_catalog_reports.py`
- `backend/app/services/tiendanube_native_link.py`
- `backend/app/services/tiendanube_product_fields.py`
- `backend/integration_sandbox/bootstrap.py`
- `backend/integration_sandbox/ci_stage4_commercial_smoke.py`
- `backend/integration_sandbox/stage4_policy.py`
- `backend/integration_sandbox/tiendanube_submission_fixture.py`
- `backend/tests/test_commercial_flow.py`
- `backend/tests/test_commercial_flow_media.py`
- `backend/tests/test_commercial_flow_tiendanube.py`
- `backend/tests/test_periodic_review_policy.py`
- `frontend/artifacts/commercial-flow-batch-desktop.png`
- `frontend/artifacts/commercial-flow-batch-mobile.png`
- `frontend/artifacts/commercial-flow-desktop.png`
- `frontend/artifacts/commercial-flow-mobile.png`
- `frontend/artifacts/commercial-flow-send-desktop.png`
- `frontend/artifacts/commercial-flow-send-mobile.png`
- `frontend/integration-tests/commercial-flow.spec.ts`
- `frontend/integration-tests/tiendanube-manual-send.spec.ts`
- `frontend/src/integration/CommercialBulkReview.tsx`
- `frontend/src/integration/CommercialFlowPanel.tsx`
- `frontend/src/integration/IntegrationCatalog.tsx`
- `frontend/src/integration/catalog-adapter.ts`
- `frontend/src/integration/integration.css`
- `integration/UNIFIED-COMMERCIAL-FLOW.md`
