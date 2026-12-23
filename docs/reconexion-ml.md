# Reconexión de Mercado Libre en KIKI 2.0

## Revisión previa

Render mostró activos kiki-tech-web en 6604847, kiki-tech-api en c74c437 y la demo separada en 235b4f0. La pantalla de producción usaba un texto de pruebas cuando recibía connected. El aviso de bloqueo requiere el build de producción. No se inspeccionó la sesión de Guillermo.

En una sesión autorizada de la web, comprobar únicamente los booleanos de GET /api/ui/v2 y GET /api/connections/status con X-Kiki-UI v2. Verificar enabled, synthetic, writes, connections, actions_enabled y ml.connected. No compartir cabeceras, cookies, URLs de autorización ni respuestas completas. Si synthetic es true, detenerse. Render muestra KIKI_V2_WRITES_ENABLED entre las claves directas y no muestra KIKI_V2_CONNECTIONS_ENABLED (por defecto false). Verificar los grupos heredados. Mantener las actualizaciones generales deshabilitadas. Si ya hay permisos generales, revisar por separado antes de considerar que el entorno permite exclusivamente reconexión.

Comprobar en la configuración actual que FRONTEND_URL vuelve a la web de KIKI y que ML_REDIRECT_URI coincide exactamente con el callback registrado en Mercado Libre, con ruta /api/mercadolibre/callback. Verificar que los registros de acceso no retengan parámetros OAuth. No cambiar claves, scopes ni URI para activar el permiso.

## Activación propuesta, pendiente de aprobación

1. Desplegar la API de la rama revisada con KIKI_V2_ML_RECONNECT_ENABLED ausente o false y la web con npm run build:production. No requiere migraciones. Comprobar que el permiso ml_reconnect está apagado.
2. En Render, kiki-tech-api, Environment, agregar únicamente KIKI_V2_ML_RECONNECT_ENABLED=true y aplicar el reinicio o despliegue. Conservar KIKI_V2_ENABLED activo y los demás valores sin cambios.
3. Recargar la web. Confirmar synthetic=false, ml_reconnect=true y ml.connected=true. Verificar visualmente que no se habilitaron nuevas acciones de captura. El permiso alcanza a todas las sesiones autorizadas de KIKI, sin restricción individual por nombre. El endpoint exige sesión, CSRF y cabecera v2. La vía histórica conserva sus controles previos.
4. Solo tras autorización operativa, Guillermo entra en https://kiki-tech-web.onrender.com/v2/ con su acceso a KIKI. Abre Configuración → Centro de conexiones → Mercado Libre. Si la autorización está vigente, abre Opciones de autorización. Pulsa Reconectar Mercado Libre y confirma. En el sitio oficial inicia sesión personalmente con la cuenta del vendedor vinculado, revisa la aplicación y permisos y acepta. Si es otra cuenta, cancelar. De vuelta en KIKI, revisar el mismo vendedor y vencimiento futuro sin pulsar Actualizar publicaciones. Si venció la solicitud, iniciar otra desde KIKI.
5. Al terminar, desactivar la opción y recargar. No hace falta mantenerla encendida para conservar la conexión. La operación guarda estado OAuth de un solo uso, canjea el código, consulta /users/me y solo reemplaza credenciales cifradas para el mismo vendedor. No valida el acceso al catálogo por EAN.

## Reversión

Quitar la variable nueva o ponerla en false y aplicar el cambio en la API. Esto impide nuevos inicios y retornos pendientes por la ruta nueva. Para revertir código, restaurar los despliegues previos de web y API. No recupera credenciales anteriores ni revoca una autorización completada en Mercado Libre. No restaurar la base de datos.

## Verificación local

- Desde backend ejecutar ../.venv/bin/python -m pytest -q tests/test_mercadolibre.py tests/test_v2_ecomm_manual_refresh_permission.py -k 'reconnect or oauth or token_exchange or manual_refresh or manual_ecomm'
- Desde frontend ejecutar node scripts/test-ml-reconnect.mjs y npm run build:production.

Se utilizaron SQLite, respuestas simuladas y renderizado local. No hubo autorización real.
