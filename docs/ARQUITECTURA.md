# Arquitectura de Sarela Credit

Angular se sirve como archivos estáticos. La portada se prerenderiza de forma anónima con el script de compilación. Las guías y avisos son HTML independientes. El espacio de cuenta y las métricas administrativas se cargan bajo demanda. La autorización efectiva corresponde a FastAPI.

Google OAuth y las sesiones permanecen en el backend único. El cliente deposita el objetivo opcional en sessionStorage durante el acceso y lo consume una vez. Su validez es de diez minutos. Las búsquedas requieren acción del usuario y sesión. La API consulta rutas públicas conocidas si se configuró memoria o pide citas web al proveedor. Con confirmación e inspección habilitada, Chromium y el intérprete revisan páginas en modo lectura. La API no tramita solicitudes.

PostgreSQL conserva cuentas, privacidad e historial. V2_7 añade la medición mínima de investigaciones y contadores agregados. El campo agent identifica el producto y permite mantener la marca general. No se anuncian otros agentes disponibles.

Ver [contratos](API.md), [lanzamiento](LANZAMIENTO-CREDIT.md) y [observación manual de IA](VISIBILIDAD.md).
