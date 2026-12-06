# Cierre integral comercial — revisión del 04/12/2026

Base verificada: `main` `2f8c12f6378a0df5ad3224a99b1d1b65f7fb63a6` (posterior a #260). Una rama y una PR; sin cambios de esquema, proveedores, cuotas, credenciales, cron ni Render. Ninguna operación productiva ni llamada paga durante esta entrega.

## Qué cambia

- Composición extractiva independiente de cada campo: descripción corta y SEO ya no dependen de que falte la descripción larga. Conserva frases completas, cantidades, negaciones, referencias y marcas explícitas. No rellena un faltante con publicidad genérica. Si hay dos textos idénticos conserva la descripción larga y retiene la repetición corta. La misma deduplicación se aplica al circuito documental anterior; la reconstrucción usa sólo entradas ordinarias y conserva los campos documentales con respaldo reforzado. Una presentación de peso aislada no se usa como nueva metadescripción.
- La cola editorial existente puede completar sus ocho campos de redacción sin proveedor cuando la composición determinista satisface **todas** las validaciones existentes. Usa el comprobante OAICOPY, auditoría y caché existentes, con consumo cero explícito; no reserva cuota ni aprueba fichas. Si no alcanza, conserva el mecanismo OpenAI existente y sus autorizaciones/cuotas.
- Clasificación sobre la jerarquía TN capturada: naturaleza por encima de usos y envases; familias comerciales genéricas. Turrón puede sugerir Dulces y Chocolates sin inventar la categoría Turrones. Empates reales quedan pendientes. Actualizar la captura taxonómica invalida los insumos de la propuesta; no se asignan IDs remotos sin revisión.
- Se revisan los fallbacks antes de combinar con redacción web para conservar los motivos de retención. Continúan los controles transversales de composición, salud, negación, identidad y packs; se refuerzan certificaciones cosméticas. Los «no aplicables» declarados quedan separados, sin convertirse en decisiones humanas.
- Recursos: descubrimiento acotado de imágenes/video **explícitos de variante** en la captura API, y de un producto TN con vínculo exacto y una sola variante compatible; nunca desde Excel o semejanza de código. Se reutilizan metadatos de originales archivados y registro de derechos. Descubrir/incorporar no concede permiso. Selección y orden del borrador usan el editor, versión, CSRF e historial existentes; URLs privadas/firmadas no se proponen para envío.
- Revisión mensual: razones específicas de EAN, categoría, SEO, imagen, identidad, aprobación, contradicciones y cambios multimedia. Reutiliza informes/cola/política y runner opt-in existentes; no activa horarios ni cambios automáticos.
- Diagnóstico exportable: valores/citas, campos canónicos, retenidos/no aplicables, clasificación, fecha, consumo/caché, recursos, aprobación registrada y comprobante de envío por variante. No afirma que un acuse siga vigente ni que exportar valide derechos. Redacta credenciales y parámetros privados de URLs conservando parámetros de producto.
- Dependencias frontend: router 7.18.7 y Vite 7.3.8, React 18 conservado. Auditoría npm: **9 → 0** (antes 1 moderada/8 altas). Véase [informe por dependencia](FINAL-DELIVERY-SECURITY.json). Requiere Node `^20.19.0 || >=22.12.0`; CI usa Node 22. No se usó `audit fix --force`.

## Matriz de aceptación

IV = **IMPLEMENTADO Y VERIFICADO** con pruebas aisladas; AR = **IMPLEMENTADO Y PENDIENTE DE ACEPTACIÓN REAL**; BE = **BLOQUEADO POR AUTORIZACIÓN O DEPENDENCIA EXTERNA**. Ninguna prueba simulada se presenta como verificación de fabricante o publicación real.

| Compromiso | Estado y evidencia / límite |
|---|---|
| Un dashboard, Completar → Aprobar → Enviar, fichas editables/individuales/grupales | IV: Playwright conectado escritorio/móvil; se conserva el circuito existente, herramientas avanzadas y compatibilidad de rutas heredadas por redirección a `/v2/`. La aplicación clásica fue retirada en main antes de esta PR. |
| Catálogo maestro, SKU/EAN, identidad exacta, unidades/packs/combos, duplicados | IV: regresiones backend/PG18; API Ecomm existente, sin CSV maestro ni vínculo automático por EAN. AR: identidad y datos de cada captura auténtica. |
| Investigación SKU/EAN/marca/presentación, fuentes registradas, exclusión de supermercados | IV: servicios existentes y transporte simulado; originales, referencias web y hechos verificados siguen diferenciados. AR: calidad/fuente accesible para cada producto auténtico. |
| JSON parcial, caché, revalidación, lote ajeno/comprobante propio, no repetir consumo incierto | IV: backend/PG18 y pruebas web nativas/referencias; no nueva búsqueda al recuperar. |
| Títulos, corta/larga, características/detalles/presentación, marca/fabricante, SEO/tags | IV: pruebas por campo y familias representativas; composición determinista y redactor existente. AR: aceptación expresiva del cliente sobre fichas auténticas. BE: datos que ninguna fuente aporta. Marca, fabricante, distribuidor/importador no se intercambian. |
| Categorías/subcategorías e IDs/jerarquías reales | IV: matcher genérico, empates, vigencia/versionado y selector existente. AR: captura real de taxonomía vigente y selección comercial del cliente; no se crean categorías. |
| Ingredientes, porcentajes, nutrición, alérgenos, dosis, salud/certificaciones y negaciones | IV: retención por afirmación y transversal en títulos, texto, tags, SEO, fallbacks/caché. BE: afirmación sin documento específico vigente y aprobación humana. |
| Multimedia: descubrir, contrastar identidad, permiso, miniatura, seleccionar/ordenar, video URL | IV: API/TN/originales sintéticos y derechos documentados; editor y pruebas de envío existentes. AR: contratos/datos multimedia realmente devueltos por Ecomm y permisos auténticos. Nunca heredar imagen de padre a packs. |
| Reordenar o borrar imágenes remotas ya existentes / video nativo | BE: contrato externo no acreditado. La entrega ordena el borrador y altas nuevas, conserva las imágenes remotas previas y admite video HTTPS autorizado. No finge soporte remoto no verificado. |
| Lotes 1/5/20, selección, progreso, pausa/reinicio, idempotencia, errores parciales | IV: cola persistente existente, PG18 con nuevo proceso por paso y Playwright de revisión agrupada. Piloto real continúa en 1; ampliar exige aceptación explícita. |
| Envío TN: preview/confirmación, crear/actualizar vinculado, ID, readback, oculto | IV: simulación de Admin API sobre PG18 y cliente/ejecutor existentes. Igualdad ficha aprobada → preview → payload → lectura posterior. AR: envío único oculto autorizado; ningún envío real en desarrollo. |
| Precios, promociones, stock y publicaciones visibles | IV: fuera del enriquecimiento simple; guards de identidad/destino oculto antes de cada escritura. Se preservan herramientas históricas avanzadas con sus permisos explícitos; no se las ejecuta. |
| Ecomm manual/programado, ML capturas/OAuth, TN CSV/API, conexiones | IV: contratos/regresiones conservados, sin sincronizaciones ni renovación de tokens. AR: vigencia, cobertura y conexión auténticas. |
| Revisión mensual, informes/CSV/exportación comercial, tareas/excepciones | IV: servicios existentes, detección específica ampliada, CAS/runner/reinicio y exportaciones en regresión PG18. AR/BE: autorización para activar el runner opt-in en producción y revisar propuestas; no cron nuevo. |
| Editor 18 campos, historial, sesiones/permisos/CSRF y concurrencia | IV: regresión completa y PG18; persistencia y control de versiones reutilizados. Sin migraciones. |
| Escritorio/móvil, aislamiento demo/conectado, dependencias | IV: builds demo/integración/productivo y Playwright; auditoría npm cero. Advertencias de tamaño de bundle permanecen; no implican API productiva en la demo. |
| Entrega real, respaldo, despliegue y reversión | BE: revisión/merge y ventana autorizados, configuración efectiva Render y prueba de copia protegida de base real; no autorizados en este trabajo. |

No se marca «NO IMPLEMENTADO» un mecanismo que ya existe y fue preservado. Los límites de proveedor o evidencia se identifican como tales; esto **no declara aceptadas las fichas auténticas ni terminada la activación productiva**.

## Antes / después y autenticidad

| Caso | Antes | Después comprobado |
|---|---|---|
| Descripción larga ya disponible (fixture reconstruida de alimento) | No se completaban otras funciones | Se conservan larga y respaldo, se obtiene corta de una frase completa y SEO de otra; tags explícitos, sin inventar composición. |
| Texto corto idéntico al largo | La deduplicación podía descartar la larga | Conserva la larga; la corta permanece pendiente si no hay otro contenido independiente. |
| Turrón / Harina para chocolate / Shampoo / pack de pastas / crema facial (fixtures) | Términos secundarios/formatos o coincidencia literal limitaban la selección | Familia principal y jerarquía capturada; duplicar una categoría compatible produce ambigüedad y exige elección. |
| Fallback API con finalidad sanitaria retenida | Podía desaparecer el motivo al superponer propuesta web | Se conserva la retención, aun cuando se aproveche texto web ordinario independiente. |
| Multimedia de captura | Se perdían referencias explícitas de variante | Se conservan como candidatos sin licencia; no se heredan a variantes/packs ni se envían firmadas. |
| Dependencias | 9 advisories npm | 0 en el árbol instalado, con pruebas de compatibilidad. |

**Turrón auténtico:** fixture diagnóstica conservada `backend/tests/fixtures/commercial_quality/turron-diagnostics-authentic.json`, SHA-256 `bf43967de8ac5cea0cdc3be503f26acd565ee9d28bd9b88bcc5968326e4d9319`: 7 campos recuperados frente a 8 claves almacenadas, 12 fuentes y retención del 60% de almendras. Ese archivo **no contiene la respuesta original ni todos los valores comerciales**: no permite certificar nueva redacción auténtica. Los ensayos de composición/clasificación son reconstrucciones explícitas, no una nueva investigación real.

**Ultraflex:** se conservan los contratos y regresiones del incidente histórico, con entradas reconstruidas. No hay respuesta original auténtica disponible localmente para una comparación completa actual. Se debe recuperar por el mecanismo de diagnóstico/revalidación existente, sin modificar SQL productivo ni pagar otra investigación.

## Seguridad, operación y límites

- Pruebas con PostgreSQL 18 descartable, API/lector sin Internet, originales y proveedores locales explícitamente sintéticos; navegador sólo loopback excepto recurso interceptado de prueba. Sin claves reales, escrituras externas ni consumos.
- El lector de documentos mantiene chroot/seccomp/límites/hash y perfil especial por SHA; no hubo cambio de lector ni ampliación de límites. Un 409 por recurso/límite/identidad o versión se informa: no es prueba de falsedad documental ni motivo para reintentar ciegamente. En el original Hileret ya disponible en el contenedor (6.232.081 bytes, SHA-256 `bd99c29548cbf683e57b1fd6f2973f37ccef76477e2f6bc45379017a63599291`), tres intentos predefinidos de extracción pasaron 3/3: 3,328 / 3,431 / 3,217 segundos, EAN `7794940000796`, DUN `97794940000799` y citas de página 2; sin aprobación ni asignación de Ecomm ID. No se descargó el folleto ni se repitió ocultamente hasta pasar. La incidencia intermitente bajo presión no se declara eliminada.
- Caché/editorial/categorías se atan a identidad, política, insumos, versiones y captura. No se transfieren aprobaciones de pilotos o entre packs. Exportar aprobaciones históricas no las renueva; el envío recalcula su vigencia.
- No hay cambios SQL ni variables nuevas. La auditoría npm no constituye una auditoría universal de Python o del sistema operativo; los controles y regresiones existentes se conservan.
- **Horarios:** `.github/workflows/ecomm-api-refresh.yml` conserva cron UTC `25 11,19 * * *`: **08:25 y 16:25 Argentina**. Difiere de 08:00/16:00 indicado en la solicitud. Cambiar un workflow productivo requiere acordar esa discrepancia; no se hizo silenciosamente.
- El lote de 20 limita memoria/trabajo y los listados están paginados; las comparaciones de 3.200 variantes usan capturas cargadas por lote. Las lecturas documentales de inspección crecen con el lote, limitado a 20, no con una petición por cada variante de toda la página. Medición PG18 del preflight existente: 20 seleccionados sobre 20 y sobre 3.200 variantes, **93 SELECT en ambos casos**, 0,204 y 1,542 s respectivamente, cero proveedores. La inspección documental completa de 20 fichas realizó 1.675 SELECT (muchos heredados de validación por documento); es una deuda de reducción de lecturas dentro del lote, no consultas por las 3.200 filas de catálogo ni una garantía de latencia productiva.

## Validación reproducible

Comprobaciones sobre el código final: **1.970 backend** con Ruff aprobado; **38 PostgreSQL 18** (incluidos lotes 1/5/20 con pausa/reinicio y recuperación); **64 Playwright demo**, TypeScript y builds demo/integración/productivo. Las pruebas conectadas y la comprobación remota de CI se detallan al final. Los comandos usan los perfiles existentes, sin proveedores reales:

- Backend: `cd backend && ruff check . && pytest -q` con SQLite temporal, red bloqueada, sin variables productivas.
- PostgreSQL 18: `python -m integration_sandbox.ci_stage4_commercial_smoke --local-synthetic` dentro del arnés comprobado. CI ejecuta además migraciones/backup/restauración/lector/servicios de etapas anteriores.
- Frontend: `npm ci && npm run typecheck && npm run build && npm run build:integration && npm run build:production && npm test`.
- Conectado: arnés `integration/run.py up --stage4 --enrichment`; `commercial-enrichment`, `commercial-production-acceptance`, `openai-web-research`, `semantic-recovery`, `universal-commercial`, `commercial-three-step` sin `@batch20`. Después, en secuencia (no concurrentemente contra el mismo catálogo), `final-resource-order.spec.ts` y `commercial-three-step.spec.ts --grep @batch20`. La aprobación grupal modifica legítimamente las mismas fichas sintéticas que utilizan los escenarios individuales; no se debe ejecutar antes de éstos. No hay fallback Tavily desde OpenAI: los tests documentales seleccionan explícitamente su transporte simulado histórico.

## Despliegue, reversión y aceptación real — sólo procedimiento

Reutilizar [ACTIVATION-CHECKLIST.md](ACTIVATION-CHECKLIST.md); sus resultados y referencias antiguas son históricos, no evidencia de esta activación.

1. Revisar esta PR/CI y autorizar por separado merge y despliegue. Verificar configuración efectiva; congelar auto-deploy de API **y web** antes de main si siguen asociados, y cualquier autosync de Blueprint. No asumir que un merge desplegará sólo un servicio.
2. Responsable autorizado obtiene respaldo cifrado en ubicación privada, verifica restauración sobre copia protegida y preflight de esquema/índices/permisos, preservando fichas, sesiones, versiones, vínculos y cifrados. No usar credenciales/datos productivos en fixtures ni compartir el dump. Esta PR no requiere SQL adicional.
3. Guardar artefactos/SHA/configuración previos, revisar trabajos activos y evitar ventanas de captura. Verificar versión Node compatible. Desplegar backend compatible primero con operaciones nuevas desactivadas por los flags existentes, conservando la disponibilidad actual de la interfaz; comprobar salud, lector aislado, autenticación y las rutas vigentes. No desactivar ciegamente `KIKI_V2_ENABLED`: main ya dirige `/` y las rutas antiguas a `/v2/`. Luego frontend; comprobar rutas `/`, `/v2/`, cookies, CSRF, API del mismo origen y permisos. No autorizar conexiones como efecto del despliegue.
4. Habilitar por separado lo aprobado. Primer ensayo real **un producto**, identidad/pack/EAN contrastados, capturas y taxonomía vigentes, cuotas actuales. Recuperar investigación guardada/diagnóstico antes de cualquier solicitud paga. Comparar ficha y afirmaciones con fuentes exactas; documentar aceptación humana. Revisión de derechos por recurso, sin descargar material no autorizado.
5. Aprobar ficha en editor versionado; preview sin precio/stock, destino nuevo oculto o vínculo exacto previamente oculto. Sólo con autorización específica, un envío y readback. Comprobar contenido, IDs, historial, imágenes autorizadas y estado oculto. No ampliar a cinco/veinte hasta aceptación del piloto. Revisar permisos/contradicciones/campos genuinamente faltantes con el cliente.
6. Ante cambio de identidad, conflicto, producto visible/desconocido, guard incompleto, consumo incierto, falta de backup o regresión de las rutas vigentes: detener nuevas operaciones. Desactivar mediante flags existentes, conservar cola/comprobantes y regresar al artefacto compatible anterior con auto-deploy controlado. **No** ejecutar DOWN ni restaurar encima de trabajo reciente; recuperar operaciones inciertas mediante comprobantes. La interfaz clásica retirada no es una reversión disponible en este main: debe existir un artefacto previo compatible y probado, no basta con deshabilitar `/v2/`. Ensayar rollback en copia antes de producción.

Operación para Mercedes: [manual breve](MERCEDES-QUICKSTART.md). No se creó ni actualizó ningún servicio productivo; la entrega termina en PR para revisión.

## Resultados finales y capturas

- Backend completo: **1.970 aprobadas**, 149,77 s, Ruff aprobado; advertencia heredada de deprecación AnyIO/Starlette.
- PostgreSQL **18.7**, **38 aprobadas**, 82,334 s, schemas sintéticos retirados. Persistencia, concurrencia, derechos, rechazo de packs/GTIN, propuestas, lotes 1/5/20, recuperación y preservación del editor.
- Playwright: **64 demo** y **36 escenarios conectados aprobados**: 14 del circuito comercial (3,8 min), 2 de orden multimedia (25,8 s), 2 de aprobación agrupada de 20 (2,4 min), 16 de compatibilidad y 2 de lotes históricos (19,6 s). La compatibilidad se verificó en tandas: se corrigieron selectores antiguos, el conteo 18 campos + metadatos TN y el recorrido manual del arnés, sin cambiar la aplicación para satisfacerlos. El perfil stage4 deshabilita expresamente el ejecutor histórico permanente; se procesa el lote de revisión en dos pasos acotados de 5 y 1. La recuperación autónoma se prueba por separado en PG18.
- TypeScript y builds demo, integración y producción aprobados. Advertencias de directivas `use client` de React Router y tamaño del bundle demo; no errores de compilación. Auditoría npm **0**; sin `--force`.
- PDF Hileret original: **3/3 extracciones** con EAN/DUN/citas, límites y lector aislado conservados; no es aprobación ni elimina la incidencia intermitente bajo presión.
- CI remoto: consultar los cuatro checks del último SHA de esta PR; sus resultados se confirman en la entrega, no se infieren de pruebas locales.

Todas las capturas son de datos/pruebas **sintéticos** del recorrido conectado; no se presentan como nuevas fichas auténticas del cliente:

| Ficha comercial | Recursos autorizados y orden | Lote de veinte |
|---|---|---|
| [Escritorio](../frontend/artifacts/final-delivery-commercial-desktop.png) | [Escritorio](../frontend/artifacts/final-delivery-resources-desktop.png) | [Escritorio](../frontend/artifacts/final-delivery-batch-desktop.png) |
| [Celular](../frontend/artifacts/final-delivery-commercial-mobile.png) | [Celular](../frontend/artifacts/final-delivery-resources-mobile.png) | [Celular](../frontend/artifacts/final-delivery-batch-mobile.png) |

Archivos por módulo: servicios comerciales/documentales, adaptador de captura API y contrato de recursos; diagnóstico/revisión mensual; los tres componentes existentes del flujo; pruebas backend/PG18/Playwright y arnés; package/lock del frontend. Los commits por módulo de esta PR separan esos módulos y la entrega. La lista exacta está en **Files changed**. No hay archivos de credenciales, dumps privados ni PDF del cliente agregados al repositorio.

## Observaciones de revisión resueltas en la misma PR

- Jabones: familia Higiene independiente de champú/acondicionador. Sólo una formulación explícita «jabón capilar / para el cabello» habilita prioridad capilar; una marca o palabra aislada «Capilar» no alcanza. Regresiones de jabón de manos, corporal, capilar y marca secundaria.
- Multimedia: se renderizan primero los recursos guardados en **orden del workspace**, después los candidatos sin incorporar. La posición/principal son visibles, los extremos deshabilitan subir/bajar. Playwright fuerza deliberadamente un orden de descubrimiento distinto y comprueba DOM, ambos botones, PostgreSQL y recarga en escritorio/móvil. No modifica derechos ni imágenes remotas.
- Revalidación: regresión backend completa de revisión **1.973 aprobadas**, **52 focalizadas** sobre la corrección final, **38 PG18** nuevamente aprobadas (88,671 s), **4 Playwright** de permisos/orden nuevamente aprobadas (1,1 min), TypeScript y tres builds. La colección final incorpora una regresión adicional (total 1.974); el CI del último SHA es la verificación completa de cierre. No se suman ejecuciones repetidas como cobertura nueva.
