# Enriquecimiento comercial respaldado

Base: `e313ef1961024b5f211a6bdea31d0b29692a2b54`. Una rama; sin migraciones ni nuevas variables productivas.

## Recorrido conservado

1. **Completar productos:** el mismo trabajo persistente investiga hasta 20 variantes exactas. Prioriza referencias permitidas y señales de EAN, marca, nombre y presentación; permite profundizar lotes sin quitar a otros productos su primera consulta. Los resultados reutilizables no consumen otra reserva de búsqueda. Los originales ya archivados se contrastan sin descargarlos nuevamente.
2. **Aprobar fichas:** la misma tarjeta muestra cobertura, contradicciones y citas. El lector aislado incorpora declaraciones Product JSON-LD sólo cuando corresponden al encabezado inequívoco; no ejecuta JavaScript. Conserva originales, identidad, restricciones de acceso y límites del lector. Fabricante, presentación, características, clasificación y SEO se proponen mediante los servicios existentes; los faltantes quedan explícitos.
3. **Enviar a Tiendanube:** no cambia el contrato de envío. La previsualización vuelve a leer la ficha vigente para evitar que una sugerencia de tags para un producto nuevo llegue a una actualización después de una creación en segundo plano. Conserva creación oculta, duplicados, precios, stock y validaciones.

La redacción OpenAI usa el proveedor existente, hechos aprobados y citas validadas. Requiere confirmación y configuración ya existente; no se habilita ni consume automáticamente. Una propuesta no guarda ni aprueba la ficha. La selección humana se aplica con el editor y su control de versiones. Comparte las diez reservas diarias existentes; solicitudes concurrentes o inciertas no se repiten automáticamente.

Imágenes y videos se recuperan del documento archivado del producto exacto. La tarjeta permite incorporarlos y revisar autorización, fragmento literal, variante y vencimiento. Una URL pública no constituye permiso. La vista previa requiere una autorización vigente y abre el recurso en otra pestaña con `noopener,noreferrer`, igual que el visor existente; no se relaja CSP ni se crea un proxy. Ninguna investigación otorga derechos automáticamente.

## Validación reproducible

- Backend y seguridad: `cd backend && ruff check . && pytest -q`.
- PostgreSQL 18: `python -m integration_sandbox.ci_stage4_commercial_smoke`, con los opt-ins y base descartable que exige ese módulo. Incluye persistencia, recuperación, concurrencia, 20 variantes y catálogo sintético de 3.200 variantes.
- Frontend: `cd frontend && npm run typecheck && npm run build && npm run build:production && npm test`.
- Navegador, sólo Docker local sin red y PostgreSQL descartable: ejecutar primero `python integration/run.py build` (reconstruye la imagen del backend) y `npm --prefix frontend run build:production`; luego ejecutar `python integration/run.py browser-test --stage4 --enrichment`. Este perfil sustituye únicamente el transporte IA mediante un doble identificado y valida las respuestas con el mismo verificador de evidencia. No necesita clave real. Nunca usarlo como perfil productivo.
- Regresiones conectadas: `commercial-three-step.spec.ts`, `commercial-flow.spec.ts` y `tiendanube-manual-send.spec.ts`, con el perfil aislado existente y transporte Tiendanube `offline-hidden-only`.

## Resultados locales

- Backend y seguridad: **1.544 aprobadas**, Ruff aprobado. Permanece una advertencia de deprecación de Starlette ya existente.
- PostgreSQL **18.7** descartable: **27 aprobadas**; persistencia, versiones, concurrencia, recuperación, packs, permisos y procesamiento de 20 variantes. Preflight de 20 variantes sobre 3.200: 88 SELECT, aproximadamente 1,24 s en esta ejecución; cero llamadas a proveedores.
- Playwright: **82 aprobadas**: 64 del demo, 16 regresiones comerciales conectadas y 2 recorridos nuevos de enriquecimiento. Escritorio y celular; aprobación, creación oculta, actualización, categorías/tags, licencias, duplicados y resultados inciertos.
- TypeScript, build demostrativo y build productivo aprobados. Siete módulos críticos cotejados por SHA-256 con el contenedor efectivamente ejecutado antes de la aceptación final.
- Capturas sintéticas: [escritorio](../frontend/artifacts/commercial-enrichment-desktop.png), [celular](../frontend/artifacts/commercial-enrichment-mobile.png), [comparación IA](../frontend/artifacts/commercial-enrichment-copy-desktop.png), [recurso autorizado de prueba](../frontend/artifacts/commercial-enrichment-resource-desktop.png).

## Límites y aceptación pendiente

- Sin consultas reales a fabricantes, OpenAI, Ecomm-App, ML o TN durante esta implementación. La prueba de redacción usa transporte simulado; no acredita calidad de una respuesta real ni disponibilidad de cada sitio.
- Se conservan los límites actuales: presupuesto global y de lote de búsquedas, hasta un original automático válido por variante/día y hasta tres intentos ante rechazos confirmados. El contraste adicional usa originales ya disponibles. Una fuente inaccesible no desbloquea acceso a dominios no autorizados.
- Referencias secundarias y dominios permitidos no se convierten en fuentes oficiales verificadas. Persisten las decisiones humanas y los bloqueos de identidad, packs, códigos contradictorios y afirmaciones sin respaldo.
- Campos o recursos sin documentación o licencia permanecen pendientes. No se promete completar los 18 campos de un producto sin hechos suficientes; sigue siendo posible revisar una ficha parcial y enviarla oculta.
- La habilitación de servicios reales y la aceptación comercial requieren revisión posterior. No se modificaron presupuestos, variables, credenciales, publicaciones, Render ni producción.
