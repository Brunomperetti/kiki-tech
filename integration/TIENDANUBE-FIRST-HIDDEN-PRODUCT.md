# Crear y actualizar desde KIKI — Tiendanube 2025-03

Se conserva #236 y el enlace administrativo de `0a4eb04`. Los contratos adicionales
son los aportados y verificados externamente por el usuario el 28/11/2026, no una
consulta real realizada desde Codex. No se hicieron escrituras ni pruebas en producción.

## Recorrido único

Ficha → datos generales, fotos/videos y «Datos comerciales para Tiendanube» →
consultar categorías/depósitos reales → elegir equivalencias → guardar borrador →
Canales → Tiendanube → elegir crear oculto o actualizar destino registrado →
seleccionar campos → revisar previsualización → confirmar.

Los datos exclusivos del canal se conservan en `fields.tiendanube` del mismo
editor PostgreSQL, con versiones, CSRF e historial. No se cuentan como campos
editoriales ni se agregan a los atributos comerciales. Clientes anteriores que
omiten este objeto lo conservan al guardar con una versión válida. Sin tablas ni
migraciones nuevas. Las opciones reales se cachean en CatalogSnapshot por tienda.

## Contratos implementados

- POST `/products`: nombre, descripción HTML escapada, marca, categorías reales,
  tags, SEO (título ≤70, descripción ≤320), video externo autorizado, SKU y EAN
  originales; siempre `published:false`, sin mezclar `visibility`.
- PUT `/products/{id}`: únicamente campos elegidos; sin arrays variants/images.
  Categorías vacías sólo con eliminación explícita guardada y seleccionada.
- GET/PUT variante individual: SKU, barcode, precio, promoción, stock, peso kg,
  dimensiones cm. Nunca se reemplaza la colección de variantes.
- GET `/categories` y `/locations`, paginados y limitados: desplegables reales.
  Con varios depósitos se exige el location_id consultado y se usa inventory_levels.
- GET/POST imágenes: sólo recursos de la ficha con permiso vigente para ese Ecomm
  ID, URL y presentación. Se añaden con alt y sin borrar las anteriores. El ID
  remoto por URL impide volver a subir una copia cuyo src remoto fue transformado.
- `video_url`: sólo un recurso VIDEO externo HTTPS autorizado. No hay carga nativa.
- Visibilidad: al actualizar se conserva salvo selección explícita. Hacer visible
  exige enviar antes precio positivo y stock positivo, con sus autorizaciones.
- Handle/URL pública y eliminación de medios: no se editan; no se inventaron contratos.

## Seguridad y resultados parciales

Precio/stock no se toman automáticamente del stock capturado, ni de Excel. Se
exigen valores explícitos y fuente/autorización del responsable, confirmando que
no los administra otra integración. Sin cero de precio ni stock infinito por
defecto. La promoción debe ser positiva y menor que el precio de venta enviado.

Los destinos de actualización provienen de recibos exitosos/parciales con IDs de
producto y variante de la misma tienda/Ecomm ID. Se revalidan contra el catálogo
remoto antes de PUT; siguen bloqueados packs, SKU/EAN ambiguos y productos con
varias variantes que afectarían otra presentación.

Cada escritura tiene intención y resultado persistidos en TN_CONTROLLED. Se
conservan IDs aun si luego falla stock o una imagen. PARTIAL informa lo completado
y pendiente; UNKNOWN/RUNNING nunca se reintentan automáticamente. Después de un
rechazo cierto puede prepararse una actualización humana de los campos pendientes;
los resultados inciertos requieren conciliación antes de otra escritura.

No cambian flags ni credenciales. `TIENDANUBE_ADMIN_DOMAIN` debe configurarse por
separado como `kikimarket.mitiendanube.com` para esa tienda: el enlace se construye
como `https://<dominio>/admin/products/<id>`. Sin hostname o para otra tienda se omite.

## Próxima prueba autorizada

Después de revisar/desplegar por separado: buscar Ecomm ID 9439204, verificar que
el destino registrado sea 384303454 y su variante del recibo #7; completar y guardar
la ficha; consultar categorías/depósitos reales con autorización de lectura;
seleccionar «Actualizar», elegir sólo los campos acordados, comprobar que precio,
stock y visibilidad estén desmarcados salvo autorización específica; previsualizar
y confirmar una única vez. Revisar cada paso y el producto oculto mediante el enlace.
No se ejecutó esta prueba ni se alteró su expediente desde Codex.
