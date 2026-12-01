# Cierre del circuito comercial — aceptación técnica aislada

Base: main `5903a31c6e74cd6a34b797493318a6d29a9ca0a1` (incluye #251). Rama única: `feat/commercial-production-acceptance`.

## Causas y correcciones

1. `commercial_cards.card()` descartaba propuestas para campos no vacíos. Ahora compara valor anterior/propuesto, evidencia, cláusulas y decisiones: COMPLETAR, ENRIQUECER, REVISAR, CONSERVAR y SIN CAMBIOS. Las mejoras de campos existentes requieren selección explícita; conservar o descartar no aprueba sus hechos. Se conserva el editor y su historial, sin segunda persistencia.
2. Aprobar atributos no cambiaba la descripción enviada. El compositor determinista propone una descripción que incorpora datos respaldados; sólo se guarda si se acepta. La vista previa avisa de los datos internos que no aparecen en los textos. El ejecutor nunca agrega hechos nuevos durante el envío.
3. El modo simple excluía tags de productos vinculados. Ahora su agregado es explícito: se leen los términos remotos, se conservan, se normalizan duplicados y se muestra el resultado. Cambios posteriores del destino invalidan el envío.
4. Existían escrituras de visibilidad y se confundía `published=false` con oculto. Se eliminó la selección de visibilidad, el backend rechaza ese campo y el cliente valida `visibility=hidden` sin un `published` contradictorio. Productos, variantes, imágenes, precios y stock pasan por el mismo control inmediatamente antes de escribir. Una captura antigua no autoriza una actualización.
5. Un resultado HTTP exitoso se trataba como aceptación comercial. Ahora se lee el producto exacto después de escribir y se comparan los valores. Las imágenes seleccionadas también requieren lectura de su colección. Un fallo detiene los pasos posteriores; nunca se repite una escritura incierta.
6. La lectura verificada actualiza el caché de detalle `TN_DETAIL` existente, ligado al mismo Ecomm ID y comprobante, sin otra descarga. No se refresca artificialmente la fecha de toda la captura del canal ni se considera una fuente independiente del fabricante. Las comparaciones reutilizan la equivalencia de HTML y el agregado de tags.
7. El efecto React borraba el error de miniaturas al actualizar los recursos. El error persiste y ofrece una acción. Los fallos de lectura se registran por original/política/día: un segundo clic sin cambios no consume otro intento. Los permisos comerciales siguen siendo independientes y su ausencia no bloquea textos.

Se reutilizan `card_proposals`, `Proposals`, documentos, hechos, cola, editor PostgreSQL, versiones, permisos multimedia, `TN_CONTROLLED` y cliente Tiendanube existentes. No hay migraciones, nuevas variables productivas, proveedores ni infraestructura paga. Ecomm-App conserva la identidad maestra; ML, importaciones TN, precios y stock no se sincronizan durante las pruebas.

## Transformación KIKI → Tiendanube

| KIKI | Tiendanube | Transformación y autorización |
|---|---|---|
| title / short_title | name.es | Título seleccionado; presentación y marca sólo con respaldo, sin repetirlas. El título corto es alternativa editorial, no otro atributo remoto. |
| description | description.es | Texto aprobado escapado, saltos convertidos a HTML seguro. La vista previa y el payload usan la misma transformación. |
| short_description | Sin campo remoto independiente | Resumen editorial; no reemplaza silenciosamente la descripción larga. |
| presentation, ingredientes, alérgenos, characteristics, details, attributes, conservación, nutrición | description.es, mediante propuesta | Se componen antes de aprobar. Nutrición conserva unidad/base; lo no incluido se informa como omisión. No se anexan datos durante la ejecución. |
| brand | brand | Marca revisada; no se infiere fabricante ni origen. |
| manufacturer | Sin campo independiente utilizado | Se conserva internamente; sólo puede formar parte de un texto respaldado que el operador apruebe. |
| category / subcategory | categories | IDs reales de la captura de opciones del canal, elegidos explícitamente. Nombres compatibles completan clasificación interna vacía; clasificaciones humanas se conservan. No se convierten nombres internos en IDs. |
| seo_title | seo_title.es | Máximo 70 caracteres; sin recortar afirmaciones a mitad. |
| seo_description | seo_description.es | Límite editorial de 160, más estricto que el máximo comunicado de la API. Resumen respaldado, sin tabla nutricional duplicada. |
| seo_keywords / tags revisados | tags | Agregado explícito al conjunto remoto, sin eliminar términos previos ni inventar claims. Límite editorial combinado de 1000 caracteres. |
| SKU, GTIN original | variants[].sku/barcode al crear; endpoint de variante al actualizar | Ecomm ID conserva identidad. Códigos compartidos/contradictorios y packs incompatibles bloquean; no se usa GTIN como MPN. |
| images | POST /products/{id}/images | Sólo recursos con permiso vigente y seleccionados. Agregado sin eliminar imágenes; historial de IDs evita duplicados. |
| video | video_url | URL externa autorizada. Sin carga nativa improvisada. |
| Peso/dimensiones logísticas | weight/width/height/depth en variante | Sólo campos explícitos por el flujo existente. No se convierten gramos del alimento en peso logístico. |
| Precio/stock | Fuera del envío simplificado | Se conservan. El flujo avanzado mantiene fuentes/autorizaciones, depósitos y validaciones existentes, y ahora también exige destino oculto. |
| sources / note / historial | Persistencia KIKI existente | Trazabilidad y versiones; no se fabrican campos remotos ni se publican evidencias o credenciales. |

## Consistencia y seguridad

La aprobación queda ligada al fingerprint de ficha, identidad, documentos y propuestas. Registra valores previos, digest guardado, decisiones, respaldo y origen: documental, texto inicial de KIKI, edición/conservación humana o procedencia no trazada. La falta de traza exige revisión.

Cuando el destino no devuelve tags verificables, se omite su escritura y se informa el pendiente; los otros textos pueden continuar. No se interpreta un campo ausente como un conjunto vacío.

El comprobante liga versión editorial, evidencias, destino leído, plan de campos y payload previsualizado. Cada paso guarda intención durable y respuesta. Se vuelven a comprobar las evidencias después de la espera de red y antes de la escritura. No se envían permisos, campos ni valores recalculados fuera del manifiesto aprobado.

Se conserva `state` histórico del ledger para compatibilidad y se expone `result_state`/`verification`: `SUCCEEDED_VERIFIED`, `PENDING_VERIFICATION`, `MISMATCH`, además de PARTIAL, BLOCKED y UNKNOWN. SUCCEEDED histórico sin lectura no se presenta como verificado. El lote requiere revisión si el contenido no quedó verificado.

La comparación admite sólo equivalencias acotadas: texto de HTML seguro, IDs de categorías y representación decimal de medidas autorizadas. Rechaza HTML activo. No toma un HTTP 200 como comprobación del contenido.

**Límite de concurrencia externa:** el adaptador existente no tiene un contrato condicional acreditado para las escrituras Tiendanube. No se inventa soporte If-Match ni se afirma atomicidad entre GET y PUT. Se verifica el estado inmediatamente antes y después; ante diferencias se detienen operaciones posteriores. Una edición externa en esa ventana sigue siendo una limitación real. La activación requiere coordinar las ediciones externas de los destinos durante cada envío.

## Evidencia reproducible, exclusivamente simulada

El nuevo recorrido de aceptación utiliza variantes sintéticas 9104015/9104016, documentos de ensayo y un proveedor local que almacena productos y los devuelve en GET posteriores. No se accedió al producto real 9439526/384596533 ni al trabajo productivo comunicado. El resultado no demuestra despliegue ni aceptación comercial en producción.

Los JSON [escritorio](../frontend/artifacts/production-acceptance-desktop.json) y [celular](../frontend/artifacts/production-acceptance-mobile.json) contienen antes, aprobado, vista previa, pasos enviados y lectura posterior. Demuestran actualización del mismo producto, oculto, descripción enriquecida, categorías, identidad y SEO; sin precios/stock enviados ni imágenes sin autorización. Las variantes de escritorio y celular tienen IDs remotos sintéticos separados.

Capturas de [comparación escritorio](../frontend/artifacts/production-acceptance-comparison-desktop.png), [comparación celular](../frontend/artifacts/production-acceptance-comparison-mobile.png), [feedback escritorio](../frontend/artifacts/production-acceptance-feedback-desktop.png), [feedback celular](../frontend/artifacts/production-acceptance-feedback-mobile.png), [bloqueo escritorio](../frontend/artifacts/production-acceptance-blocked-desktop.png) y [bloqueo celular](../frontend/artifacts/production-acceptance-blocked-mobile.png).

El piloto histórico procesó además el PDF Hileret original disponible localmente, SHA-256 `bd99c29548cbf683e57b1fd6f2973f37ccef76477e2f6bc45379017a63599291`. Se comprobaron bytes, citas, persistencia y separación del pack; sus decisiones están identificadas como automatizadas de prueba, sin vinculación Ecomm auténtica ni descarga externa. No se incorpora el PDF al commit.

El 409 de navegador es un doble HTTP explícito, no un rechazo real de fabricante. Los tests backend comprueban además robots, formato y red con cache negativa, ausencia de nuevos intentos y ausencia de derechos concedidos. Los modos de visibilidad del navegador están contenidos en el fixture privado, protegido por URL/rol/base sintéticos, sin endpoint nuevo ni variable productiva.

## Validación

| Comprobación | Resultado |
|---|---|
| Backend completo y Ruff, contenedor sin red | 1655 aprobadas; una advertencia de deprecación de Starlette |
| PostgreSQL 18, persistencia, historial y concurrencia | 30 aprobadas; 20 seleccionadas: 89 SELECT con 20 y con 3200 variantes; 0 llamadas al proveedor |
| Playwright demo completo | 64 aprobadas |
| Playwright integrado: envío verificado, enriquecimiento, recuperación semántica y contradicciones | 8 aprobadas |
| Playwright regresión tres pasos, flujo comercial y envíos manuales | 16 aprobadas |
| Playwright revisión comercial, automatización, revisión mensual y seguridad de canales | 22 aprobadas |
| Playwright integración general completa (escritorio/celular) | 152 aprobadas; 170 omitidas por exigir otros perfiles de fixtures; los perfiles comerciales ejecutados se detallan arriba |
| Piloto PDF Hileret original, escritorio y celular | 2 aprobadas; decisiones automatizadas TEST, no aprobación comercial del cliente |
| TypeScript, build productivo y build demo | Aprobados |

Se actualizaron las aserciones de creación de `published=false` a `visibility=hidden`, los conteos de GET posteriores y la antigua prueba que permitía publicación visible: ahora comprueba su rechazo incluso con precio/stock autorizados. La suite general detectó además selectores históricos incompatibles con la interfaz ya existente: botones ausentes en algunas pestañas, dos desplegables con la misma clase y la antigua acción de investigación. Ahora verifica ausencia de operaciones externas habilitadas, selecciona los datos Ecomm-App inequívocamente y utiliza «Revisar fuentes y documentos existentes» en los pilotos. Se conservan sus aserciones documentales y de permisos; no se omitieron casos para corregir esos fallos. No se retiraron controles de identidad, derechos, CSRF, inventario, duplicados o concurrencia. Los IDs de la aceptación nueva se separaron de los del contraste universal para mantener ambas regresiones sin contaminación entre casos.

Comandos: `ruff check .`; `pytest -q`; `python -m integration_sandbox.ci_stage4_commercial_smoke --local-synthetic` en el contenedor aislado y PG18 verificado; `npm run typecheck`; `npm run build:production`; `npm run build`; `npm test`; Playwright con configuración de integración y perfil sintético.

Una primera invocación adicional del perfil stage4 se rechazó al iniciar `/v2/`: la limpieza del proceso de pruebas anterior desactivó sus marcadores mientras arrancaba el siguiente. Se esperó la finalización completa y se repitió secuencialmente sobre una base nueva: 22/22, sin cambiar aserciones ni código comercial.

El runner `integration/run.py browser-test --stage4 --enrichment` incluye el nuevo recorrido y activa únicamente el doble local de Tiendanube. No sirve como comando de activación productiva.

Casos de aceptación: nuevo y existente (ID conservado), texto humano retenido, todos los caminos de escritura ocultos, tags vacíos/existentes/desconocidos, concurrencia remota, permisos multimedia, error 409 persistente, HTML H5 recuperado, contradicciones y revocación, respuesta incorrecta con HTTP 200 y lectura posterior inconclusa. Backend/PG verifican las condiciones de carrera; el navegador verifica el recorrido real contra el backend aislado. No se simula aceptación humana productiva.

## Archivos modificados

- Motor comercial y trazabilidad: `commercial_cards.py`, `commercial_incremental.py`, `commercial_enrichment_operations.py`, `documental/commercial_enrichment.py`, `commercial_flow.py`.
- Tiendanube: cliente existente, `tiendanube_consistency.py`, `tiendanube_controlled_submission.py`, `tiendanube_product_execution.py`, `tiendanube_product_fields.py`, `tiendanube_native_link.py`.
- Interfaz: `CommercialThreeStep.tsx`, `CommercialResourceReview.tsx`, `ControlledSubmissionPanel.tsx`, `TiendanubeProductFields.tsx` y estilos comerciales.
- Pruebas: nueva aceptación backend y Playwright; regresiones Tiendanube/flujo/editor; fixtures de integración; smoke PostgreSQL; runners privados.
- Evidencias: este informe, seis capturas y dos JSON de aceptación simulada. No se incluyen originales del cliente ni respuestas productivas.

## Pendientes reales

Validar, tras autorización y despliegue independiente, el expediente y destino auténticos con su documentación y decisiones humanas. No usar estos ejemplos sintéticos como hechos comerciales. El acceso a fabricantes, aprobación de claims, derechos multimedia y publicación definitiva siguen sujetos a sus controles. Mercedes publica exclusivamente desde el administrador de Tiendanube; KIKI no ofrece publicación visible/no listada ni ocultamiento automático de productos existentes.

Los contenedores de pruebas son descartables. No se modificaron producción, Render, credenciales, OAuth, proveedores reales, stock, precios ni publicaciones.
