# Consentimientos

V2_15 vincula cada revisión al dueño de una investigación. ApplicationController genera el alcance versionado, exige coincidencia exacta y limita la vigencia a 15 minutos desde la revisión. Una decisión negativa impide iniciar el envío. Solo se reutilizan monto y plazo. No se aceptan documentos ni credenciales. La eliminación de cuenta conserva la cascada. Falta una política de retención y cifrado específico antes de recibir datos sensibles.

V2_16 agrega empleo cifrado y caducidad al objetivo. Se reutiliza TokenCipher con una clave separada de Gmail y se vincula el texto cifrado al identificador de la tarea. El valor queda fuera del JSON de objetivo, contexto y formulario. El acceso caduca entre 1 y 30 días y se programa limpieza horaria. Se permite borrado desde Mis datos. Antes de rotar la clave, migrar o eliminar los valores con autorización. No existe rotación automática.

### Revisión jurídica pendiente en Perú

Usar como punto de partida el [Reglamento de la Ley 29733 publicado por la ANPD](https://www.gob.pe/institucion/anpd/normas-legales/6554453-n-016-2024-jus). Solicitar evaluación profesional de base legal y finalidad, información al titular, derechos y revocación, datos financieros, terceros, proveedores del modelo y transferencias internacionales, seguridad, incidentes, retención y supresión de evidencia. Revisar por entidad representación, intermediación automatizada, condiciones de uso y autorizaciones separadas para consultas crediticias. La implementación técnica no acredita cumplimiento legal.
