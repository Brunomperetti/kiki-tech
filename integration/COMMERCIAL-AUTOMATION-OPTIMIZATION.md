# Optimización final del circuito comercial

Base: `fcfb7e0beb1b5a455a8bc7eb2105fab9ee14b76e` (PR #241). Una rama, sin migraciones ni nuevos servicios o variables.

## Cambios funcionales

- Una referencia URL de cero bytes, con hash y estructura válidos, puede convertirse en original en el mismo documento. Se conservan ID, versiones y original anterior; una revisión concurrente impide sobrescribirlo. Los originales válidos siguen protegidos contra descargas repetidas.
- Antes de buscar, se reutilizan originales y referencias de la identidad exacta. Marca/fabricante del editor, declaraciones documentales, fuentes multimedia y marca de capturas TN ya vinculadas son pistas, nunca aprobaciones. Las fuentes rechazadas/revocadas no se reutilizan.
- Investigación escalonada: EAN exacto; después fabricante/marca o referencia secundaria suficientemente específica. No se paga una consulta genérica sin código válido ni fabricante/marca. Se muestran puntuación, motivos, conflictos y dominio pendiente; ninguna puntuación prueba identidad o procedencia oficial.
- Caché de 24 horas separada por identidad, etapa y contexto. Cada consulta conserva la reserva persistente existente de presupuesto; no aumentan límites ni reintentos. La reserva conservadora puede contar un resultado reutilizado aunque no haya consumo externo.
- Recuperación explícita de referencias internas en lotes bloqueados, con autenticación, CSRF y versión esperada. Conserva intentos, consumo y trazabilidad. No repite resultados de escritura inciertos.
- Acceso desde la ficha individual al mismo `CommercialFlowPanel`, guía contextual y capacidad de investigación consistente con permisos/configuración. Se conservan el editor de 18 campos, revisión conjunta, taxonomía, permisos multimedia y envío selectivo/oculto a TN.

## Pruebas ejecutadas

Todas usan datos sintéticos y transporte simulado. Ninguna consulta al producto, documento o lote real comunicado, a fabricantes, Tavily, OpenAI, Ecomm-App, ML o TN.

- Backend completo: 1.504 aprobadas; una advertencia heredada de `python_multipart`.
- Ruff: aprobado.
- PostgreSQL 18: 24 pruebas, incluyendo referencia convertida en el mismo ID, historial, concurrencia, 20 variantes, recuperación, presupuesto y envíos inciertos.
- Playwright conectado: 12 aprobadas en escritorio/celular; captura sin búsqueda, revisión humana, propuesta, guardado y TN simulado. Se corrigió una espera del test móvil: consultaba la propuesta antes de finalizar la aprobación HTTP.
- Playwright demo: 64 aprobadas. TypeScript y builds demo/productivo: aprobados.
- Preflight de 20 originales cacheados: 88 SELECT tanto con 20 como con 3.200 variantes del catálogo; 0 llamadas a proveedores. En la última medición: 0,114 s y 1,069 s respectivamente. Las pistas secundarias sólo se cargan si no existe un original reutilizable; el catálogo completo todavía influye en tiempo de lectura.
- Capturas nuevas: `frontend/artifacts/commercial-optimization-{desktop,mobile}.png`, `commercial-optimization-batch-{desktop,mobile}.png`, `commercial-optimization-send-{desktop,mobile}.png`.

## Validación productiva posterior, sólo con autorización

1. Revisar y fusionar/desplegar por el procedimiento existente; esta entrega no ejecuta esos pasos. Mantener acceso a la interfaz anterior y registrar versión desplegada.
2. Comprobar lector aislado operativo y configuración ya existente: `kiki_document_explicit_url_intake_enabled`, `kiki_document_source_fetch_hosts`, cola reanudable y, sólo si se autoriza búsqueda, `kiki_research_search_enabled`, clave y límites existentes. No copiar claves a capturas, documentación o logs. Un dominio permitido no equivale a fuente oficial verificada.
3. Abrir la variante auténtica por Ecomm ID y contrastar su identidad, unidad/pack y referencia. No transferir aprobaciones entre variantes. Verificar versión/hash/tamaño actuales del documento antes de actuar.
4. Si el lote está bloqueado, usar «Revisar referencias internas y recuperar este producto». La operación local sólo prepara la recuperación. Confirmar después el alcance y presupuesto antes de continuar capturas; dominios no autorizados requieren decisión administrativa explícita.
5. Comprobar robots, TLS, identidad, permisos de acceso y límites. Descargar únicamente con autorización específica. El ID documental debe conservarse, la versión aumentar y el hash corresponder a bytes reales. Si hay rechazo o cambio concurrente, conservar el documento anterior y revisar el motivo; no borrar ni forzar.
6. Revisar fuente, hechos y citas antes de aprobar. Generar propuestas sólo con hechos aprobados; guardar campos seleccionados con versión esperada. Los faltantes siguen pendientes, los derechos multimedia se deciden separadamente.
7. Revisar categorías/destino/diferencias y previsualizar TN. Cualquier escritura real necesita autorización independiente; creación oculta, selección de campos y confirmación de precios/stock siguen vigentes. Ante resultado incierto, verificar comprobante sin reintentar automáticamente.

## Límites y reversión

El caso productivo informado no fue ejecutado. No se ha demostrado que su sitio permita robots/acceso o que contenga identidad y hechos suficientes. Tampoco se validaron derechos multimedia ni credenciales/configuración de producción. Las pistas y puntuaciones pueden requerir resolución humana; no habilitan dominios ni aprueban hechos automáticamente. OpenAI no se activa; se conserva el generador y presupuesto existentes. La marca de canal reutilizable procede sólo de capturas TN exactas disponibles; no se consultan proveedores para completar contexto.

Antes de desplegar, verificar CI remota y pruebas con la configuración autorizada. Para detener procesamiento usar pausa y los controles existentes de investigación/captura; no eliminar jobs ni borrar documentos. Revertir el commit de código por despliegue controlado si fuera necesario: no hay migración que revertir y se conservan documentos/versiones/dossiers/editor existentes. Los originales ya capturados permanecen auditables. No repetir escrituras TN pendientes o inciertas tras la reversión.
