# Redacción automática dentro de Completar productos

Base `3b2357e` (main con #257). Rama `feat/automatic-commercial-editorial-pipeline`.

## Recorrido implementado

La entrada simple del dashboard propone OpenAI por defecto. Con la conexión habilitada, un único «Confirmar y completar» autoriza investigación y redacción con sus cuotas existentes. No cambia configuración de Render ni credenciales. Si OpenAI no está disponible no hay fallback automático. El motor documental anterior sigue accesible mediante selección explícita en opciones avanzadas.

1. El catálogo maestro conserva la variante Ecomm ID y sus controles de identidad/pack/GTIN.
2. La cola reutiliza investigación vigente o ejecuta la búsqueda autorizada existente.
3. Prepara candidatos ordinarios, separa información crítica y contrasta clasificación con la captura vigente de Tiendanube.
4. Ejecuta una redacción **previa a la aprobación**, con el cliente y validador léxico existentes de OpenAI, sin herramientas web adicionales.
5. Revalida referencias por ID, vocabulario respaldado, cantidades, composición del pack, afirmaciones sanitarias, campos permitidos, duplicación, tags y límites SEO.
6. Presenta la ficha para revisión humana. El guardado usa el mismo editor versionado e historial; el envío conserva el circuito existente de productos ocultos.

Durante la etapa editorial la ficha no puede aprobarse. Los resultados son candidatos, no hechos certificados. No hay edición comercial, aprobación documental, autorización multimedia ni envío automático. Si faltan datos, la ficha permanece parcial y muestra pendientes.

## Contratos y controles reutilizados

- `CommercialFlow` / `CatalogAutomation` / `SourceIntakeJob`: una fase adicional, sin otra cola ni scheduler. La API activa `editorial_pipeline` para nuevos lotes simples OpenAI; los lotes anteriores no empiezan a consumir al abrirlos.
- `evidence_ai.call_openai` y su validador léxico: el modo documental existente conserva su contrato de hechos aprobados. El nuevo modo de candidatos exige `CANDIDATE`, `verified=false`; no fabrica aprobaciones. Admite encabezados editoriales neutros, nunca características nuevas. Conserva HTTPS, límites de respuesta, timeout y cero reintentos; las redirecciones del modo candidato se rechazan.
- `KIKI_V2_AI_GENERATION_ENABLED` continúa controlando la herramienta histórica de redacción sobre hechos aprobados. **No es necesaria una aprobación ficticia ni activar esa herramienta para la nueva etapa:** su autorización es el lote simple OpenAI confirmado, con `KIKI_OPENAI_RESEARCH_ENABLED`, `KIKI_AI_ENABLED`, conexión y permisos de escritura del backoffice existentes. Deshabilitar la IA global o investigación impide nuevas llamadas. No se agregan variables ni se modifican sus valores.
- Investigación: mismos límites `OAIWEB` de respuestas, herramientas y tokens. Redacción: mismos **10 intentos diarios UTC compartidos** de `KikiEcommAiDailySlot`, modelo configurado del editor y máximo de **900 tokens de salida**, hasta 30 candidatos / 16.000 caracteres de entrada. No se elevan presupuestos.
- Cada fase conserva consumo separado. `OAICOPY` registra autorización, insumos candidatos, hash completo, política, ID de respuesta cuando lo informa el proveedor, slot, tokens, costo calculable o desconocido y fallos. No incluye claves. La respuesta web original se conserva; su fecha no se renueva.
- Caché por identidad exacta, investigación, taxonomía semántica y modelo. Cambiar sólo la fecha de captura de las mismas categorías no dispara otro consumo. El hash abreviado cabe en el `VARCHAR(30)` existente; también se contrastan hash completo y Ecomm ID. **Sin migraciones ni nueva persistencia de fichas.**
- Se persiste el claim antes de llamar; dos operadores no duplican el paso. Un resultado completado puede recuperarse sin consumir. Un resultado incierto, cuota agotada o fallo no se reintenta automáticamente. Si la identidad, fuentes, taxonomía o edición cambian durante la llamada, se conserva el comprobante y no se aplica el resultado a la ficha.

## Calidad comercial y trazabilidad

Los campos de marca, fabricante, presentación y clasificación siguen viniendo de datos disponibles; el redactor no los inventa. La clasificación reutiliza el matcher de categorías, exige IDs/nombres/jerarquías del catálogo actual y no elige una subcategoría sólo por formato (cápsula, caja, pack). Puede proponer sólo la categoría padre y dejar la subcategoría pendiente. Se mantiene la confirmación humana de la clasificación.

Los campos editoriales distinguen título, síntesis, párrafos de descripción, SEO y tags. SEO generado se limita a 70/160 caracteres; una alternativa fuera del límite queda pendiente, no se envía silenciosamente. Los tags se separan, deduplican y no aceptan un título completo como etiqueta. La longitud depende de los hechos disponibles: no hay mínimo artificial ni relleno.

Se mantienen separados los resúmenes candidatos, las citas nativas, las referencias de búsqueda y los originales archivados. Una URL consultada no demuestra una afirmación. La redacción conserva IDs de insumos, URLs y correspondencias del registro original. No reutiliza afirmaciones retenidas para hacerlas aprobables. La política contextual v2 bloquea expresamente «diseñado para nutrir internamente las articulaciones y huesos» y «para la salud de articulaciones y huesos», también al revalidar caché.

[Comparación ejecutada](AUTOMATIC-EDITORIAL-QUALITY.json): fixtures identificadas de suplementos, alimentos, bebidas, almacén y packs. Antes: texto de investigación candidato. Después: síntesis diferenciada, descripción estructurada con encabezados y presentación, y SEO dentro del límite, sin nuevos hechos ni pérdida de referencias. Las dos frases sanitarias eran admitidas por la política de main y ahora requieren evidencia reforzada. **Estos resultados son simulados explícitos, no una ejecución auténtica de OpenAI ni una exportación de Ultraflex.**

## Validación y entrega

- Backend: 1.862 pruebas completas aprobadas; cierre focalizado añade la comprobación de SEO/tags, afirmaciones recombinadas y conservación de negaciones y rechazo de fallbacks sanitarios del catálogo. Ruff aprobado.
- PostgreSQL 18 descartable: 36 aprobadas; incluye dos operadores, un slot, persistencia, aprobación humana y recuperación. El límite de `source` se comprobó sobre PostgreSQL, sin alterar esquema.
- Playwright: 64 demo y 12 conectadas del perfil de enriquecimiento, escritorio/celular, aprobadas. Las regresiones usan explícitamente el modo documental anterior; las pruebas OpenAI no activan herramientas ni hacen aprobaciones previas. Se comprobó investigación → redacción → aprobación → recuperación y conservación del envío oculto.
- TypeScript/build productivo aprobados. Datos sintéticos, cero conexiones a proveedores reales, consumos pagos o modificaciones productivas. CI ejecuta el commit publicado nuevamente.

[Escritorio](../frontend/artifacts/automatic-editorial-desktop.png) · [Celular](../frontend/artifacts/automatic-editorial-mobile.png). Las capturas muestran el navegador real sobre PostgreSQL aislado, con transporte OpenAI simulado y rotulado.

La aplicación productiva, presupuestos, modelos configurados, credenciales, stock, precios y publicaciones no se tocaron. Falta la aceptación comercial de **un único producto auténtico**, después de revisión e integración autorizadas: seleccionar el producto y usar Completar; si su investigación sigue vigente, se reutiliza. Revisar la ficha y los consumos separados. No se ejecutó ni amplió el piloto; sin merge ni despliegue.

Archivos principales: `automatic_editorial.py`, adaptaciones en `evidence_ai.py`, `openai_research_workflow.py`, `commercial_flow.py` y su ruta; validación/mezcla en `commercial_cards.py`, política clínica en `commercial_claims.py`; dos componentes del flujo existente, tests/fixtures aislados, comparación y capturas. Sin cambios en integraciones de Ecomm-App/ML/TN ni en el ejecutor de envíos.
