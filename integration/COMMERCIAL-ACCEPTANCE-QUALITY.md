# Calidad comercial y aceptación: corrección posterior a #261

Base: `cc105164b2310ac2c8bb3fb5f63abb5cf64feabf`. Sin cambios de esquema, configuración, cuotas, proveedores ni circuito de envío oculto. La aceptación comercial auténtica sigue pendiente; aprobar CI no la sustituye.

## Evidencia auténtica y límites

Se conserva el diagnóstico adjunto sin alterarlo en `backend/tests/fixtures/commercial_quality/turron-diagnostics-authentic-post261.json`, SHA-256 `8389b9a599ccdc8b002686bd04e2d94c55bb2402592251c721f1c4367240148f`.

El export productivo informa 12 referencias, 11 campos recuperados, 12 pendientes, 10 afirmaciones retenidas y 0 originales/0 hechos aprobados. Sólo enumera una URL normalizada asociada a esos campos: `https://newgarden.com.ar/turron-de-alicante-x-150-g-el-antiguo.html`. No se inventan las otras once. Registrar una URL no demuestra lectura de sus bytes, veracidad ni corroboración independiente. New Garden sigue siendo referencia comercial secundaria, no fabricante oficial.

El export indica que existe una respuesta original en producción, pero **no contiene ese comprobante ni sus bytes originales**. No se accedió a PostgreSQL productivo. Hay dos comprobaciones diferentes:

- Proyección local de los valores y afirmaciones retenidas del export auténtico, sin reconstruir un comprobante: `artifacts/commercial-acceptance-quality-projection.json`.
- Transporte Responses reconstruido para PostgreSQL/navegador, expresamente sintético, con ID `9204149`, una sola URL registrada y cero tokens pagados. Escritorio y celular operan sobre la misma variante: creación oculta y recuperación/actualización posterior, sin forzar la creación de un duplicado. No vincula el Ecomm ID auténtico `6708540` ni constituye investigación real.

La fecha, consumo y costo desconocido históricos se conservan en la proyección auténtica. El transporte simulado tiene sus propios comprobantes, no suplanta los productivos.

## Causas y solución compartida

| Etapa | Pérdida o incoherencia | Corrección |
|---|---|---|
| Separación de afirmaciones | Una oración mixta retenía tipo/consistencia junto con porcentajes | Extraer sólo prefijos independientes ante cláusulas técnicas explícitas. Conservar oración, offsets, citas y cola técnica; condiciones, negaciones, causalidad y comas decimales no se recortan. Los atributos no pierden restricciones como «al calentarse», tampoco al revalidar una redacción guardada |
| Control transversal | Los ingredientes aislados no superaban el umbral de palabras; el orden de campos influía | Recopilar primero las restricciones de la misma variante y filtrar términos individuales/plurales en todos los campos y tags |
| Composición | Varias copias del título o textos de regalos/conservación simulaban completitud | Comparación semántica conservando cantidades/negaciones, extracción de atributos específicos, funciones editoriales diferenciadas y estado parcial; no sustituir atributos existentes válidos |
| Redacción/caché | Una composición posterior podía reutilizar ingredientes retenidos o perder contexto negativo | Mismo límite de seguridad antes y después de composición/redacción, trazas preservadas y políticas versionadas. Una afirmación positiva exige respaldo positivo independiente |
| Tarjeta/diagnóstico | Conteos y referencias no explicaban campos parciales ni URLs repetidas | Conteos de referencias informadas/normalizadas/asociadas, cero verificación implícita, estados por campo y explicación del solapamiento recuperado/pendiente |
| Revalidación guardada | Se usaba la fecha posterior de cierre del comprobante | Conservar el `researched_at` original del resultado; fallback a cierre sólo para intentos que no tuvieron resultado válido |
| Presentación | `X 150 Grs` se interpretaba como cantidad de pack y bloqueaba el borrador | Distinguir peso/volumen de cantidad comercial con el parser existente; conservar bloqueo explícito de packs y multiplicadores |
| Multimedia | Encontrar recurso y tener permiso resultaban difíciles de diferenciar | Registro manual HTTPS en el editor existente, pendiente de identidad/derechos; sin descarga ni autorización automática. El circuito documental y de permisos existente sigue siendo obligatorio |

SKU/Ecomm ID permanecen en identidad, permisos, caché y auditoría locales. No se filtran códigos internos al proveedor; GTIN, nombre, marca candidata y presentación siguen sujetos a validación exacta. No se infiere fabricante a partir de marca ni se relajan controles de packs.

## Antes/después observado y derivado

| Aspecto | Antes auténtico | Después local derivado, pendiente de revisión humana |
|---|---|---|
| Características | Oración completa retenida por 60% almendras/10% miel | `Consistencia dura.`; porcentajes y composición permanecen retenidos |
| Descripción larga | Tableta/regalos/festividades + conservación genérica | Tipo y consistencia + formato de tableta 150 g + conservación explícita, sin inventar nuevos usos/atributos |
| SEO | Repetición y rechazo editorial | Formato + atributo concreto, hasta 160 caracteres; parcial por falta de información |
| Tags | Incluía almendras/miel pese a composición retenida | Se retienen ambos ingredientes individualmente; otros términos citados permanecen revisables |
| Marca / fabricante | Pendientes | Pendientes; no se deducen del nombre |
| Categorías | IDs TN 36135805 → 42181161 | Misma jerarquía disponible para selección humana; no se crean categorías |
| Multimedia | Sin recursos autorizados | Sigue sin recursos auténticos autorizados; ruta manual y revisión existentes accesibles |
| Verificación | 0 originales/0 hechos aprobados | 0 originales/0 hechos aprobados en la proyección; nada se autoaprueba |

Los valores y referencias exactos están en el JSON comparativo. Una descripción corta puede compartir una afirmación con la larga, pero no se copia una ficha entera para simular riqueza. La calidad global sigue `PARTIAL`: once campos con algún candidato no equivalen a once campos completos; recuperados y pendientes se solapan.

## Matriz de aceptación

| Requisito | Evidencia disponible | Estado |
|---|---|---|
| Diagnóstico y causas auténticas | Export original y hash; proyección pura | Demostrado sobre export, no replay del comprobante original |
| Separación segura, ingredientes y contexto | Regresiones de alimentos, cosmética, limpieza, suplementos, bebidas/packs; comas decimales y negaciones | Automatizado offline |
| Composición específica, SEO/tags y parcialidad | Valores comparativos y pruebas por campo | Automatizado; calidad comercial final requiere aceptación humana |
| Conteos y trazabilidad | Referencias por fragmento/campo, única URL, estados, consumo/costo preservados | Automatizado offline |
| Recuperación local sin consumo | Comprobantes sintéticos, propiedad exacta, identidad, versiones y fechas | Automatizado; comprobante auténtico pendiente |
| Taxonomía | Jerarquía copiada del export auténtico en tienda de prueba, selección humana | Sin consulta TN real |
| Multimedia | Alta manual pendiente, orden, denegación sin permiso, licencias/documentos/versiones | Pruebas sintéticas; faltan recursos/permisos auténticos |
| Guardado y tres pasos | FastAPI/editor/PG18 reales de prueba, aprobación humana de prueba y TN simulado oculto | Sin operación externa |
| Lotes 1/5/20, interrupción, concurrencia, revisión mensual | Smoke PG18 y regresiones heredadas | Sintético aislado |
| Aceptación final cliente | Revalidar comprobante auténtico con la acción existente, revisar fuente y ficha; aportar fabricante/permisos si se requieren | Pendiente, sin afirmar entrega comercial completa |

## Validación y operación

Backend: **2008 pruebas completas aprobadas**, más **228 regresiones focalizadas** aprobadas tras ampliar la protección de condiciones (ocho casos nuevos); Ruff aprobado. PostgreSQL 18: **38 pruebas aprobadas**, incluyendo 1/5/20, interrupciones, concurrencia y revisión periódica. TypeScript y builds demo/productivo/integración aprobados. Demo: una carrera de llenado del textarea en la primera ejecución se corrigió en la prueba esperando el valor generado antes de editarlo; no se modificó la demo. Resultados definitivos de Playwright conectado y CI en la PR. Comandos: `pytest -q`, `ruff check .`, `python -m integration_sandbox.ci_stage4_commercial_smoke --local-synthetic`, TypeScript y tres builds, Playwright demo y Playwright conectado con `commercial-acceptance-quality.spec.ts`, regresiones comerciales y multimedia. Sólo base descartable, dobles de proveedores y pasarela loopback; el kernel deniega red externa del backend/lector.

Tras revisión y despliegue autorizado por separado: Mercedes abre el lote original del producto, pulsa «Revalidar respuesta guardada · sin nueva consulta paga», revisa diferencias y pendientes y aprueba los campos admisibles. No editar SQL, transferir comprobantes entre lotes, renovar fechas ni ejecutar de nuevo «Completar» para suplir el comprobante. Un consumidor de caché sin propiedad no ofrece esa acción. Si falta el original, se explica el bloqueo. Los porcentajes, alérgenos, nutrición y certificaciones necesitan documentación reforzada. El piloto real continúa limitado a un producto.


Capturas del recorrido aislado (no operación productiva): [ficha escritorio](../frontend/artifacts/acceptance-quality-desktop.png), [ficha celular](../frontend/artifacts/acceptance-quality-mobile.png), [resultado oculto escritorio](../frontend/artifacts/acceptance-quality-sent-desktop.png), [resultado oculto celular](../frontend/artifacts/acceptance-quality-sent-mobile.png).

Playwright del caso reconstruido: **2/2**, incluyendo coincidencia de valores del diagnóstico/tarjeta, separación de identidad/propiedad del caché, aprobación humana, versiones, recarga y creación/actualización oculta simulada. La prueba preserva el bloqueo de reintentos cuando un comprobante necesita conciliación; los intentos fallidos de depuración se descartaron con la base completa antes de esta aceptación. No se borraron selectivamente comprobantes para saltar ese control.
