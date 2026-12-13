# Despliegue pendiente de aprobación

No se publicó esta entrega. Mantener el procedimiento base de DESPLIEGUE_SARELA_H5_H6.md y aplicar estos cambios primero en un entorno aislado.

1. Respaldar PostgreSQL, verificar restauración, confirmar V2_13 y detener consumidores durante el cambio de contratos. Aplicar por orden con psql -v ON_ERROR_STOP=1 -f cada archivo de backend/sql. V2_14__brain_reply.sql amplía la respuesta. V2_15__application_consents.sql agrega consentimientos e índice. V2_16__private_requirement.sql agrega datos privados con caducidad. Ejecutarlos una sola vez.
2. Mantener SARELA_INTERNAL_DEBT=false y SARELA_ACTION_MODE=DISABLED en Spring y FastAPI. SIMULATION solo en pruebas aisladas. CONTROLLED_LIVE falla cerrado sin proveedor aprobado. Angular no configura modos. Conservar las credenciales internas independientes SARELA_TASK_WORKER_KEY y SARELA_AGENT_INTERNAL_KEY y los orígenes internos existentes.
3. Para habilitar el dato laboral configurar SARELA_REQUIREMENT_KEY mediante el gestor de secretos con al menos 32 bytes aleatorios codificados. SARELA_REQUIREMENT_DAYS por defecto 7. Sin clave no se recopila el dato. Verificar la limpieza horaria y la eliminación antes de retirar la clave. La retención de consentimientos y pruebas de envío requiere política específica antes de operar en vivo.
4. SARELA_ACTION_LIMIT limita autorizaciones por usuario en 24 horas, por defecto 3. Una revisión por investigación. La cola mantiene los límites existentes de concurrencia. SARELA_ACTION_SECONDS limita cada formulario a 25 segundos por defecto. Instalar Chromium de Playwright en el servicio de prueba.
5. Verificar mvn package, python -m unittest discover -s agent_service -t . y npm run build en los directorios correspondientes. Actualizar Spring, FastAPI y después el frontend. Verificar autenticación, carga de chats y acceso denegado a Debt. Validar la guía controlada antes de solicitar aprobación para otra etapa.

## Desactivación y reversión

Detener workers de acciones, cambiar ambos servicios a DISABLED y reiniciarlos. Conciliar cualquier intención sin confirmación antes de reanudar. El cambio no deshace un envío. Restaurar artefactos compatibles con Debt bloqueado y conservar las tablas nuevas. La versión anterior por sí sola reabre Debt. Reducir la columna reply a 500 perdería respuestas largas. No borrar evidencias ni restaurar una copia antigua sobre nuevos datos sin conciliación.
