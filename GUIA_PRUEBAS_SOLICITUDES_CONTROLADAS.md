# Pruebas controladas de solicitudes

## Entorno local

Usar una copia de trabajo sin credenciales reales. Requiere Java 21, Maven, Python con agent_service/requirements.txt, navegadores de Playwright Chromium y WebKit, Node y dependencias de frontend. Generar el JAR en backend con mvn package y compilar en frontend con npm run build.

Desde la raíz ejecutar python frontend/scripts/test-credit-integration.py --actions. Por defecto utiliza H2 en memoria. Para PostgreSQL utilizar exclusivamente una instancia desechable nueva enlazada a 127.0.0.1. Crear el usuario temporal qa y una base vacía sarela_disposable. Pasar SARELA_FIXTURE_PORT y PGPASSWORD únicamente al proceso local. Hibernate crea y elimina tablas en esa base. No apuntar a una instancia compartida.

El script usa sesiones, mercado y observaciones sintéticos. Ejecuta dos turnos en Brain, espera la investigación, comprueba el campo requerido, guarda una respuesta, revisa el alcance y autoriza mediante la API autenticada. El worker abre un formulario HTTP efímero con Playwright. El receptor solo acepta un POST de monto y plazo. El script espera la referencia y abre el resultado en Angular con Chromium y WebKit. Las capturas se escriben en .qa. El acceso al host de la API de producción se intercepta y dirige a Spring local.

La prueba del esquema es independiente. En una segunda base aislada con V2_13 aplicada, ejecutar V2_14, V2_15 y V2_16 en orden con ON_ERROR_STOP. Verificar claves foráneas, caducidad y borrado. No confundir el esquema autogenerado del flujo con una actualización completa de producción.

## Comprobaciones manuales locales

1. Probar con dos cuentas sintéticas. Abrir el mismo identificador desde la segunda cuenta y confirmar que no se revelan datos.
2. Revisar monto, plazo, vigencia y destinatario de prueba. Rechazar y comprobar que no existe permiso. En otro objetivo, revocar antes de que el worker registre intención.
3. Detener el worker después de la intención. Al recuperar el servicio, comprobar que no se repite el POST. Conciliar manualmente con el receptor y mantener el estado incierto si falta evidencia.
4. Con el modo desactivado, confirmar que un chat, acceso directo o cuerpo modificado no puede habilitar la ejecución. No usar contraseñas ni códigos en el chat.

## Validación futura de un canal real

Esta versión bloquea CONTROLLED_LIVE. Antes de programar la prueba deben constar aprobación jurídica, autorización del titular y del proveedor, dominio y acción exactos, usuarios habilitados, credenciales con permisos mínimos, presupuesto y responsable de la interrupción. Implementar y revisar el adaptador específico, su comprobante y la conciliación. Repetir la prueba sin datos reales en el sandbox del proveedor.

Solo después de las aprobaciones, verificar de nuevo condiciones y destinatario. Autorizar una única operación de alcance visible. Detenerse ante CAPTCHA, OTP, aceptación de contrato, autenticación o cambios de condiciones. Comparar el identificador devuelto con el registro del proveedor, desactivar la ejecución y documentar el resultado. Ante dudas no repetir la solicitud. No aceptar préstamos, firmar ni disponer de fondos.
