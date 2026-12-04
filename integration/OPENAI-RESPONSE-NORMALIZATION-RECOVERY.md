# Normalización y recuperación comercial de OpenAI

Base: `73b3225586369a4bc7f1f4dc3b64a45a7a01100e` (main posterior a #258).

## Diagnóstico demostrado

`validate_response` cortaba `(data.get("missing") or [])[:30]`. Un objeto JSON no admite ese corte: provocaba `TypeError`, registrado como `OPENAI_RESEARCH_REJECTED`, después de validar campos citados útiles. El reprocesamiento existente sólo admitía `OPENAI_NO_NATIVE_CITATIONS`. Además, adjuntar un resultado recuperado podía programar otra redacción paga en los lotes automáticos.

La redacción candidata rechazaba tags respaldados por fragmentos `seo_keywords`: el ámbito histórico sólo admitía identidad/categorías. Se permite ahora el propio campo exclusivamente en modo candidato, conservando referencias, vocabulario, identidad y revisión humana. La validación histórica de hechos aprobados no cambia.

No se encontraron los bytes auténticos de las respuestas de Turrón ni Ultraflex en este entorno. Los datos históricos comunicados por el cliente no permiten demostrar el motivo de cada campo retenido ni una cantidad auténtica recuperada. No se consultó producción ni OpenAI para sustituir esa ausencia.

## Implementación y límites

- Política estructural versionada y acotada. `missing` acepta listas, mapas campo/motivo y texto; son diagnósticos, nunca hechos. Los tipos irrelevantes no invalidan las propuestas independientes.
- Contradicciones como mapa se normalizan sin ignorarlas. Contradicciones de identidad, EAN, marca, presentación, pack o cantidad bloquean; estructuras imposibles de interpretar siguen rechazándose.
- Candidatos técnicos mal formados se diagnostican y no se promueven. Ingredientes, nutrición, alérgenos, certificaciones, dosis y salud conservan sus controles reforzados.
- Alias explícitos de descripción y tags. Arrays de tags acotados se convierten sin inventar términos. Alias en colisión quedan retenidos. Marcadores como «Pendiente» no se guardan como marca u otro dato comercial.
- Las citas nativas siguen comprobándose contra los offsets de los campos originales, incluso con alias o Markdown. Ninguna normalización crea referencias ni hereda marca de una identidad declarada por el modelo.
- URLs de supermercados conocidos y dominios que se identifican como supermercados se excluyen del respaldo; la consulta original permanece en auditoría. El prompt prohíbe esas fuentes. La lista no certifica la naturaleza de todos los dominios desconocidos: ninguno se convierte en fabricante oficial por aparecer en una búsqueda.
- Categorías/subcategorías siguen pasando por la taxonomía Tiendanube capturada. No se crean IDs ni categorías externas.
- La proyección de investigaciones antiguas aplica la política nueva sin red. La revalidación explícita acepta recibos completos y fallos conocidos posteriores al control de respuesta completa. HTTP, interrupciones, resultados inciertos o `status=incomplete` no son recuperables por esta vía.
- Recibos históricos sin status se reconstruyen únicamente para rechazos conocidos que atravesaron el control de finalización; se identifican como sobres derivados, no bytes HTTP originales. Las trazas nuevas conservan explícitamente `provider_status`.
- Se preservan recibo original, fecha, tokens, costo, decisiones anteriores y procedencia; nueva auditoría con actor, hash de entrada, versión de política y cero solicitudes nuevas. CAS de revisión, identidad exacta e idempotencia existentes continúan activos.
- Recuperar no inicia redacción paga. Una redacción anterior sólo se reutiliza si su recibo pertenece a la variante y sus candidatos citados son idénticos a los actuales; se revalida con las reglas vigentes. Si no, quedan los candidatos de investigación seguros para revisión. No se renueva la vigencia.
- No hay migraciones, modelos nuevos, proveedor nuevo, cambios de cuotas, credenciales, stock, precios ni visibilidad. El envío oculto y el circuito Completar → Aprobar → Enviar se conservan.

## Antes/después — reconstrucciones sintéticas

| Contrato reproducido | Antes | Después |
|---|---|---|
| Tres campos citados + `missing` como objeto dentro de Markdown | Error completo por corte de dict | Campos independientes conservados y faltantes legibles |
| Descripción larga con alias explícito | Campo desconocido | Descripción validada con citas nativas del campo original |
| Tags como lista citada | Tipo inválido | Tags acotados, con sus referencias |
| Redacción que cita un candidato `seo_keywords` | Ámbito incompatible | Campo propio permitido, sin palabras nuevas ni aprobación |
| Marcador «Pendiente» como marca | Podía convertirse en contenido | Retenido; no inventa la marca |
| Recuperación de fallo de formato o resultado completo | No disponible | Replay auditado, sin otra consulta paga |
| Recuperación en lote automático | Podía programar redacción paga | Candidatos para revisión o redacción guardada revalidada |
| Supermercado registrado por el buscador | Podía respaldar un campo | Excluido y mostrado como motivo de retención |

Las reconstrucciones nominales de Turrón (EAN `8410771100649`) y Ultraflex (`7795371459443`) prueban estructura e identidad; sus textos/URLs son fixtures, no investigaciones auténticas. El EAN repetido por el modelo sigue marcado como **no verificación independiente**. No se afirma haber recuperado resultados comerciales reales.

## Recuperación auténtica posterior, sin otra búsqueda paga

1. Tras revisar y desplegar por separado esta PR, entrar con un operador autorizado al flujo comercial existente. No habilitar nuevos lotes ni ampliar el piloto.
2. Abrir el lote original y la ficha de su Ecomm ID exacto. Para Ultraflex, identificar el lote guardado correspondiente a la investigación del cliente; no seleccionar por EAN/SKU únicamente. Obtener el lote de Turrón desde el historial existente, sin inventar un ID.
3. En Investigación web, utilizar **Revalidar respuesta guardada · sin nueva consulta paga**. El botón usa el endpoint existente `POST /api/ecomm-app/workspace/commercial-flow/{job_id}/research-revalidate/{ecomm_id}` con `{expected_revision, confirm:true}`, sesión, CSRF, permisos y transacción existentes. No ejecutar SQL manual ni exportar respuestas completas o credenciales.
4. Confirmar registro de auditoría `OPENAI_STORED_RESPONSE_REVALIDATED_NO_NETWORK`: `network_requests=0`, `new_paid_requests=0`, fecha/consumo original y política nueva. Repetir la solicitud no duplica cambios. Si faltan traza, búsqueda completada o identidad exacta, detenerse con el motivo mostrado.
5. Comparar campos recuperados, referencias, faltantes y bloqueos. Revisar marca, presentación y contradicciones. Una investigación vencida puede inspeccionarse, pero no se vuelve vigente por reprocesarla.
6. La aprobación continúa siendo humana y explícita; la recuperación no guarda una ficha ni envía productos. El envío posterior conserva los controles históricos de duplicados, permisos multimedia y producto oculto.

Estas acciones requieren ejecución posterior en el entorno autorizado; **no se ejecutaron en producción durante el desarrollo**. Si sólo se conserva un resultado transformado sin traza suficiente, no se inventará el original ni se repetirá una llamada automáticamente.

## Validación

- Backend completo: 1.891 pruebas aprobadas; último control focalizado: 157 aprobadas (incluye la prueba adicional de cambio de referencias).
- PostgreSQL 18 descartable: 36 aprobadas; concurrencia, historial, permisos, recuperación y editor. Medición sintética: 20 seleccionadas sobre 3.200 variantes, 92 SELECT, 2,600 s, cero llamadas a proveedores.
- Playwright demo: 64 aprobadas; conectado: 12 aprobadas, escritorio y celular. Comprobación adicional sobre la imagen final: cuatro casos OpenAI aprobados, con etiqueta sintética preservada después de recuperar.
- Ruff y TypeScript aprobados; builds demo, integración y producción aprobados. Persiste el aviso no bloqueante de tamaño de bundles y la deprecación de Starlette/AnyIO.
- CI ejecuta otra vez la suite completa del commit publicado.

Capturas de navegador del backend aislado con transporte **sintético**, no resultados auténticos de Turrón o Ultraflex: [escritorio](../frontend/artifacts/response-normalization-desktop.png) · [celular](../frontend/artifacts/response-normalization-mobile.png).

 Las pruebas de navegador conectan exclusivamente con la pasarela HTTPS local y el backend sin red de proveedores, usando transportes sintéticos identificados. Se prueba recuperar → revisar → aprobar → persistir conservando documentos originales separados de fuentes web.
