# Recuperación comercial con comprobantes auténticos

Se reprodujeron las dos trazas seleccionadas exportadas del Turrón de Alicante Español El Antiguo x 150 gramos (Ecomm `6708540`, SKU `4149`, EAN `8410771100649`) usando el código integrado en `d86f76a691b851187eb8600cc03c4bb70dc149b6` y la rama propuesta. El SHA-256 del adjunto original es `5b52b51b07642b8f274d969376ef9daa6bc2b07633057d9ef7a0f971d16d9cd4`. El archivo compara valores, fuentes por fragmento, estados y motivos por campo. [Comparación completa](artifacts/authentic-commercial-quality-recovery.json)

| Investigación | Propuestas web antes → después | Pendientes antes → después | Referencias originales |
| --- | --- | --- | --- |
| Original | 9 → 9 | 13 → 13 | 12 |
| Reciente | 6 → 9 | 13 → 13 | 12 |

Los conteos aplican la jerarquía de la captura de Tiendanube. En la investigación original, el texto del proveedor proponía «Dulces y Chocolates» como raíz y «Turrones» como subcategoría. La captura identifica **Alimentos y Bebidas** (`36135805`) → **Dulces y Chocolates** (`42181161`). El diagnóstico ofrece esa jerarquía para selección humana desde la identidad y el contenido comercial, por fuera del conteo web citado. El diagnóstico histórico de #262 se obtuvo de otro estado editorial. [Captura usada](../backend/tests/fixtures/commercial_quality/turron-diagnostics-authentic-post261.json)

## Cambios en la investigación reciente

| Campo | Base | Resultado candidato | Respaldo y revisión |
| --- | --- | --- | --- |
| Descripción extensa | Una frase sobre tipo y consistencia | Agrega «Presentado en una tableta de 150 gramos.» | Fragmento de la descripción citada. La cláusula sobre gluten y certificaciones queda íntegra en revisión |
| Descripción corta | Retenida | «Presentado en tableta de 150 gramos.» | Fragmento de la descripción corta. Se conserva la frase técnica original y sus offsets |
| Descripción SEO | Retenida | «Presentado en una tableta de 150 gramos. Consistencia dura.» | Empareja dos fragmentos citados. La consistencia requiere revisión comercial |
| Tags | Retenidos | «Turrón De Alicante, El Antiguo, 150 gramos» | Cada término identifica el fragmento citado del título o la presentación. Gluten, ingredientes y expresiones sin respaldo específico quedan fuera |

La referencia asociada a estos candidatos es la ficha registrada de New Garden. Los doce enlaces informados se conservan en el orden original. La repetición de una URL no aporta corroboración y ninguna de estas trazas aporta un documento original archivado. Los enlaces de Lider quedan registrados entre las referencias históricas y se excluyen del respaldo comercial como supermercado. Marca y fabricante siguen pendientes de evidencia específica. Los candidatos sobre nutrición, alérgenos, porcentajes, ingredientes y certificaciones requieren evidencia reforzada y revisión humana.

## Límites de verificación

- La red del entorno devolvió HTTP 403 al intentar consultar el fabricante y las fichas adicionales de Padano y Alimentos Villares. La traza ya registra las dos fichas comerciales. El sitio institucional requeriría un vínculo explícito entre fabricante, marca y SKU para respaldar la variante exacta. [Fabricante](https://turronesjgarrigos.com/quienes-somos/) · [Padano](https://www.padano.com.ar/catalogo/turron-de-alicante-150g-el-antiguo-06630) · [Alimentos Villares](https://alimentosvillares.com.ar/turron-alicante-superior-17-x-150-gr.html)
- La posible discrepancia entre consistencia dura y semidura queda para revisión. La mención de «17 x 150 g» en la URL de Villares requiere distinguir caja y unidad. El EAN de la respuesta coincide con el esperado, pero el propio comprobante lo registra como identidad declarada por el proveedor y requiere contraste independiente. Ninguna referencia nueva se agregó a los comprobantes.
- El export contiene las trazas guardadas, con texto, referencias y medición. El reproductor forma la entrada local del validador a partir de esos datos y conserva las fechas y el consumo. Se comprueba la elegibilidad a la fecha de cierre y la pérdida de vigencia después del plazo predeterminado de 24 horas. La repetición devuelve los mismos resultados. El archivo original se usa localmente y la PR publica el resultado por campo.
- Los ensayos de navegador y PostgreSQL usan datos de prueba y Tiendanube simulada. Un recurso de imagen o video descubierto necesita confirmar identidad y acreditar derechos antes de usarlo. El envío exige aprobación humana y verifica visibilidad oculta.

## Ejecución y aceptación

Desde la raíz, instalar las dependencias de desarrollo de backend y ejecutar el reproductor sobre el archivo recibido. Se bloquean las conexiones de red y las llamadas al proveedor durante el replay. Las dos mediciones históricas suman 23.485 tokens y dos búsquedas. La intervención agregó **cero consultas pagas**. El costo histórico permanece desconocido.

```sh
PYTHONPATH=backend python integration/replay_commercial_receipts.py \
  /ruta/kiki-turron-comprobantes-autenticos.json \
  backend/tests/fixtures/commercial_quality/turron-diagnostics-authentic-post261.json
```

- [x] Trazas auténticas, comparación por campo y vigencia comprobada.
- [x] Presentación independiente, condiciones y negaciones, tags con citas y separación de afirmaciones críticas.
- [x] Jerarquía de la captura y candidatos sujetos a revisión humana.
- [x] Backend completo y Ruff. CI ejecutó 2.027 pruebas.
- [x] PostgreSQL 18 descartable. Las 38 pruebas comerciales verificaron concurrencia, revalidación, taxonomía, multimedia y lotes con cero llamadas externas.
- [x] TypeScript y builds de demo, integración y producción.
- [x] Playwright demo. CI ejecutó 64 pruebas en escritorio y móvil.
- [x] Playwright conectado. El escenario de aceptación pasó en escritorio y móvil con FastAPI, PostgreSQL 18.7 descartable, contenedores de aplicación sin red y Tiendanube simulada. Se verificó el guardado, el envío oculto y la actualización sin duplicar el producto en el destino de prueba. [Ficha escritorio](../frontend/artifacts/acceptance-quality-desktop.png) · [Ficha móvil](../frontend/artifacts/acceptance-quality-mobile.png) · [Envío escritorio](../frontend/artifacts/acceptance-quality-sent-desktop.png) · [Envío móvil](../frontend/artifacts/acceptance-quality-sent-mobile.png)
- [ ] Aceptación comercial de Bruno, incluida la discrepancia de textura y el respaldo de fabricante y multimedia.
