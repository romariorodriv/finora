# Seguridad y privacidad

OAuth de Google, validación de identidad, cookies seguras HttpOnly, verificación
de origen en mutaciones, protección de sesiones y eliminación de cuenta se
mantienen. No se exponen secretos ni datos de autenticación. Se conserva la
revocación de permisos Gmail anteriores.

No se procesa información personal de solicitudes durante la reconstrucción.
No se ejecuta código de navegación ni se llama a proveedores de IA. La migración
de limpieza es manual y transaccional; no elimina usuarios ni sesiones.
En la reconstrucción, las protecciones de destino, límites y consentimiento
deberán probarse desde el primer paso. No autorizar destinos por instrucciones
de páginas ni por el resultado de un modelo.
