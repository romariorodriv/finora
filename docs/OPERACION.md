# Operación: limpieza de Credit

**Rama experimental, no desplegar en producción todavía.** La eliminación de
código no elimina datos por sí sola. Se preparó `backend/sql/reset_credit.sql`,
una migración manual irreversible sin restaurar una copia.

## Antes de autorizar un despliegue

1. Mantener `main` y los servicios de producción actuales hasta que el nuevo MVP
   se valide y se apruebe su puesta en producción.
2. Verificar los datos de las 12 tablas que se eliminarán, los trabajos activos
   y si existe alguna solicitud enviada cuyo resultado no se confirmó.
3. Generar una copia restringida del esquema y los datos antes del corte.
   Verificar que la copia es utilizable. No subirla a Git ni compartirla.
4. Durante una ventana de mantenimiento, detener ambos servicios antiguos:
   `sudo systemctl stop sarela-agent sarela-backend`. Confirmar que no hay
   procesos usando las tablas. No borrar ni recrear la base `finora`.
5. Solo una vez acordado el corte, correr desde el checkout de la versión aprobada:
   `sudo -u postgres psql -d finora -v RESET_CREDIT=on -f backend/sql/reset_credit.sql`.
   Se eliminan las tablas específicas del motor anterior y su historial.
   El SQL usa transacción, locks y DROP sin CASCADE. Si encuentra un trabajo
   activo o un envío sin resolver, o dependencias ajenas, aborta. No forzar la
   eliminación ni añadir CASCADE.
6. Validar el esquema de autenticación/privacidad restante, arrancar solo
   `sarela-backend` (puerto 8080), comprobar salud, iniciar/cerrar sesión con
   Google y desplegar el frontend aprobado. El servicio antiguo no debe
   iniciarse con el esquema nuevo.

El reset nunca corre al arrancar el backend. Las pruebas usan una instancia
PostgreSQL descartable del CI. Volver al código anterior después de borrar
tablas requiere restaurar su esquema y datos; no basta un git pull.
