# Recuperación semántica y circuito comercial

## Alcance comprobado

Base: `5d9e2af30376dafc49c5ee5fc0510e15590122f6` de main, incluidas las PR #248 y #249. Una rama: `feat/semantic-product-recovery`.

- El lector aislado reconoce el producto dentro de main/article con encabezados H1–H6, descripciones DIV, párrafos, listas, atributos, galerías y tablas nutricionales inequívocas. Excluye cabecera, navegación, relacionados y recursos ambiguos. Conserva JSON-LD, microdatos y OpenGraph y contrasta presentaciones contradictorias.
- La nutrición conserva unidad y base de porción; esa base se valida al transcribir, comparar, generar propuestas y redactar con el servicio IA existente. Las dimensiones documentadas se incorporan sin inferir medidas ausentes.
- Se reutiliza `LocalDocuments.reparse_saved_html`: mismos bytes y SHA-256, nueva versión y citas, sin descargar ni aprobar hechos. Una relectura diferente invalida las decisiones dependientes de la versión anterior. La repetición sin cambios es idempotente.
- En la ficha existente: agregar una URL sin descargar, releer originales, comparar identidad y citas, confirmar correspondencia humana y continuar mediante la cola existente. Los conflictos hacen rollback de la operación completa; no se cambian códigos de Ecomm-App.
- Miniaturas candidatas bajo confirmación explícita, autenticación, CSRF, versión documental, política de acceso, robots, HTTPS/TLS y DNS fijado. Sólo PNG/JPEG/WebP con MIME, firma y dimensiones compatibles; máximo 512 KiB, 8192 píxeles por lado y 16 MP. Hasta ocho intentos diarios por variante/lote; los resultados inciertos consumen intento. Sin SVG, redirecciones ni almacenamiento de las imágenes. La vista previa no concede licencia ni incorpora el recurso al editor.
- Formulario de condiciones de acceso vertical, responsive; se mantienen separados acceso a la fuente, identidad documental y derechos comerciales de los recursos.
- Prioridad de investigación: fabricante, distribuidor, especialista y otras referencias. Esta prioridad no acredita oficialidad ni derechos. Se reutilizan resultados, presupuestos, comparación, editor, propuestas, cola y envío manual existente.

No hay migraciones, variables nuevas, otro proveedor, base comercial ni infraestructura de pago. Se conserva COMPLETAR → APROBAR → ENVIAR A TIENDANUBE, creación oculta, actualización, controles de duplicados, permisos, precios y stock.

## Caso comunicado y reproducción

El HTML de producción `local-a5fd05bb40e94ec8b8ebec45939a1b3b` no estaba disponible localmente. No se leyó PostgreSQL productivo ni se descargó ese original. La solicitud pública de robots fue rechazada por el proxy del entorno (CONNECT 403 antes del servidor), lo que **no demuestra un bloqueo del fabricante**.

`backend/tests/fixtures/product-h5-synthetic.html` reproduce exclusivamente la estructura comunicada: H1 de marca, H5 de producto, descripción DIV, ingredientes/alérgenos P, cuatro imágenes y modal nutricional. Sus contenidos son sintéticos, no información comercial comprobada del fabricante.

El lector nativo aislado produjo `TEXT_EXTRACTED`, ocho hechos candidatos con citas y cuatro imágenes candidatas; no encontró ni inventó EAN, fabricante o marca y no aprobó hechos. Evidencia reproducible: [resultado JSON](artifacts/semantic-structure-synthetic-native.json), con SHA-256 del fixture y procedencia sintética explícita. PostgreSQL y Playwright comprueban además la recuperación de originales sintéticos guardados como `INSUFFICIENT_DATA`, conservación del SHA, revisión humana, propuesta, guardado y recarga.

El antes/después del producto auténtico sigue pendiente de releer su original en un entorno autorizado. No se afirma validación comercial real ni correspondencia automática con Ecomm ID 9439526.

## Pruebas

| Validación | Resultado |
|---|---|
| Backend completo y Ruff, contenedor sin red y filesystem de código de sólo lectura | 1604 aprobadas; una advertencia de deprecación de Starlette |
| PostgreSQL 18 descartable, persistencia, concurrencia e identidad | 29 aprobadas |
| Playwright semántico, enriquecimiento y fuentes universales, escritorio/celular | 6 aprobadas |
| Playwright del demo | 64 aprobadas |
| Playwright tres pasos, lotes de 20 y Tiendanube, escritorio/celular | 16 aprobadas |
| TypeScript | Aprobado |
| Build productivo y build demostrativo | Aprobados |

Las pruebas PostgreSQL incluyen dos operadores que releen la misma versión (un único ganador), conservación del original e inexistencia de escrituras editoriales accidentales. Una correspondencia física incorrecta no deja aprobada la procedencia. Las pruebas de backend incluyen encabezados alternativos, JSON-LD, galerías, relacionados, alérgenos, presentaciones contradictorias, códigos compartidos, límites, DNS, TLS, MIME y permisos.

Las 16 regresiones del circuito de tres pasos y envío manual a Tiendanube aprobaron creación oculta, actualización, duplicados y resultados inciertos sin reenvío automático. Se usan exclusivamente proveedores simulados, documentos y usuarios sintéticos. No hubo llamadas a Ecomm-App, ML, TN, OpenAI o búsqueda paga.

Capturas: [escritorio](../frontend/artifacts/semantic-recovery-desktop.png) · [celular](../frontend/artifacts/semantic-recovery-mobile.png). Ambas muestran productos sintéticos, no fotografías autorizadas del cliente.

## Límites pendientes

Los sitios que requieren JavaScript, documentos sin identidad suficiente, modalidades nutricionales ambiguas y campos sin fuente siguen pendientes. No se omiten robots ni controles de acceso para completar fichas. Detectar una imagen no acredita su permiso comercial. La revisión de identidad sin EAN exige correspondencia humana y controles de presentación/cantidad; nunca modifica el EAN del catálogo. Categorías, SEO y contenido se preparan con los servicios existentes sobre información respaldada, sin completar hechos ausentes.

La aceptación comercial final requiere el original auténtico guardado y revisión humana de identidad, fuentes, hechos y derechos. No requiere crear un lector paralelo ni otra ficha.

## Archivos principales

- Lector: `backend/document_reader/{product_semantic,product_dom,product_structured,product_measures,parser}.py`.
- Documentos, fuentes, propuestas y seguridad: `backend/app/services/documental/{local_documents,research,source_fetch,research_strategy,source_comparison,catalog_automation,explicit_url_intake,evidence_ai,fields,proposals}.py`.
- Adaptación a la ficha: `backend/app/services/{commercial_document_operations,commercial_enrichment_operations,commercial_cards}.py` y `backend/app/api/routes/commercial_flow.py`.
- UI: `frontend/src/integration/{CommercialDocumentTools,CommercialSourceAccess,CommercialResourceReview,CommercialThreeStep}.tsx` y `commercial-three-step.css`.
- Pruebas: `backend/tests/test_semantic_product_recovery.py`, fixture HTML, actualización de relectura, `integration_sandbox/{ci_stage4_commercial_smoke,enrichment_fixtures,stage4_policy}.py`, gateway aislado y `frontend/integration-tests/semantic-recovery.spec.ts`.

Sin cambios de producción, credenciales, precios, stock, OAuth, publicaciones, merge ni despliegue.
