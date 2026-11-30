# Recorrido comercial de tres pasos

Base: `main` en `d7e8867` (incluye #242). Sin migraciones, credenciales, variables o servicios nuevos.

1. **Completar productos**: seleccionar hasta 20 variantes en la tabla y confirmar una vez el alcance. La misma cola recupera originales/referencias y fuentes autorizadas. Los datos originales de la variante permiten un borrador parcial cuando falta documentación. No se aprueban hechos al completar.
2. **Aprobar fichas**: revisar tarjetas editables, faltantes, fuentes y citas; aprobar una o todas. La acción humana reúne la revisión de procedencia y hechos seleccionados y el guardado como borrador, con los servicios documentales y el editor versionado existentes. Si falla una validación, se revierte toda esa ficha; las otras pueden continuar.
3. **Enviar a Tiendanube**: revisar el destino y confirmar los envíos. Se crea oculto o se actualiza el vínculo exacto existente. Se muestran comprobantes y pendientes; no se repiten resultados inciertos.

## Preservación

- Editor único y sus campos/historial, generador determinista, evidencias, propuestas anteriores, cola/ejecutor, taxonomías y contratos TN existentes. Las herramientas anteriores permanecen desplegables en la misma pantalla.
- El borrador usa datos de captura Ecomm-App claramente diferenciados de hechos documentales. Un hecho pendiente sólo se incorpora después de la confirmación humana y las validaciones reales de fuente, cita, identidad, contradicciones, vigencia y versión. No se aprueban certificados o derechos multimedia por esta acción.
- Las ediciones respaldadas pueden quitar o reordenar frases. Nuevas afirmaciones requieren evidencia; el editor avanzado sigue disponible para la gestión completa.
- Se conservan las categorías múltiples anteriores. El formulario de categoría/subcategoría valida sólo nuevas selecciones; los valores no elegidos no se borran.
- Las fuentes alternativas requieren dominio ya permitido, misma identidad y ausencia de conflictos. Sólo se continúa tras rechazo de acceso confirmado; no se reinician intentos, cuotas ni presupuestos. Los originales y errores previos se conservan.
- La aprobación queda vinculada a identidad, versiones de ficha/documentos y contexto de revisión. Se comprueba al previsualizar, confirmar y despachar. Una captura nueva sin cambios de identidad no elimina por sí sola la aprobación.
- Precio, stock y medidas conservan sus controles avanzados. El flujo simple sólo admite contenido disponible/autorizado. SEO demasiado largo o categorías sin captura vigente quedan pendientes y se omiten del envío parcial, conservando el editor y el destino. Multimedia sin permiso no se envía.
- Recuperación automática del trabajo persistente al volver; reserva idempotente al repetir una creación cuya respuesta se perdió. Ante pérdida de respuesta de envío se consulta su comprobante, sin repetir la escritura.

## Validación local

Datos sintéticos, PostgreSQL 18 descartable, HTTP/DNS/TN simulados y lector aislado sin red. Pruebas completas de backend y demo; regresiones del circuito avanzado; Playwright del recorrido individual, edición, recarga, creación/actualización oculta y aprobación conjunta de 20 variantes; PostgreSQL con 19 guardados y una excepción, y dos operadores compitiendo por la misma ficha. Los resultados finales se informan en la PR y la entrega.

Resultado: **1.515 backend**, **25 PostgreSQL 18**, **16 Playwright conectado** y **64 demo**, aprobados. Ruff, TypeScript y builds frontend aprobados. Una advertencia heredada de AnyIO/Starlette, no bloqueante.

Se corrigieron durante la validación la conservación de categorías múltiples antiguas y un 502 reproducible: el resumen avanzado de 20 variantes devolvía 2.120.010 bytes al duplicar historiales/documentos. Ahora entrega un resumen con citas y versiones, sin copiar los cuerpos históricos completos. Los originales e historiales siguen íntegros en sus servicios; no se aumentó el límite de respuesta. La regresión de escritorio/celular terminó aprobada.

Comandos: `pytest -q`, `ruff check .`, módulo protegido `integration_sandbox.ci_stage4_commercial_smoke --local-synthetic` sobre la base/rol sintéticos verificados; `npm run build:production`, `npm run build`, `npm test`; Playwright con `commercial-three-step.spec.ts`, `commercial-flow.spec.ts` y `tiendanube-manual-send.spec.ts`, perfil `KIKI_STAGE4_SCENARIO=synthetic-commercial` y transporte TN explícitamente simulado. Nunca ejecutar estas pruebas con configuración productiva.

Capturas: `frontend/artifacts/commercial-three-step-{desktop,mobile}.png`, `commercial-three-step-batch-{desktop,mobile}.png` y `commercial-three-step-send-{desktop,mobile}.png`.

## Activación y límites

No se ha consultado ni modificado producción o proveedores auténticos. La comprobación con datos reales necesita autorización y configuración existente validada: captura API completa, escrituras internas, espacio documental/ejecutor, dominios permitidos y permisos TN. El modo demo conserva su aislamiento; no representa operaciones reales.

Faltantes, identidad ambigua, derechos sin acreditar, credenciales/configuración ausentes y rechazos del proveedor siguen requiriendo intervención; no se inventan soluciones. Los packs y códigos compartidos conservan sus restricciones de identidad. La creación oculta no equivale a publicación.

Tras revisión y despliegue autorizado, verificar primero la interfaz anterior, seleccionar una variante auténtica, completar/revisar/guardar y contrastar el comprobante de una operación expresamente autorizada. No ejecutar envíos masivos iniciales. Para revertir, pausar trabajos y usar el procedimiento de despliegue/reversión existente; revertir el commit no requiere deshacer migraciones. Conservar documentos, fichas, trabajos y comprobantes; nunca repetir una escritura incierta.
