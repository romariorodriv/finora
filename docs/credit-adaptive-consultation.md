# Evaluación de créditos: navegación y consulta web adaptativa

## Qué funciona

- La investigación conserva el modelo de decisión, navegación acotada y evidencia durable.
  Prioriza enlaces de evaluación, observa campos accesibles y puede abrir CTA explícitos
  de crédito fuera de formularios con la red congelada. Una navegación detectada se
  convierte en un enlace observado; el modelo tiene que seleccionarla por separado.
- No hay listado de prestamistas ni rutas de producto en código. Los candidatos
  se descubren mediante búsqueda web y memoria pública; los sitios se agrupan por
  dominio registrable con Public Suffix List empaquetada (incluye sufijos privados).
  Esto no verifica la identidad jurídica. Cada navegación resuelve y fija su IP
  pública. Los POST, autenticación y desafíos siguen bloqueados durante investigación.
  Se distinguen referencias, productos públicos observados y fuentes pendientes.
- El resultado distingue formulario observado de canal de envío autorizado. Los
  requisitos se presentan por entidad, incluido el tipo de documento.
- Hay un adaptador genérico para consultas web nativas (HTML POST estándar). No
  depende de selectores, identificadores ni nombres de campos de una entidad;
  interpreta etiquetas, tipos y opciones, revalida el formulario en vivo, y envía
  solo los campos autorizados al endpoint exacto revisado. Usa el mismo ledger
  PostgreSQL, sin guardar valores de identidad ni respuestas del portal.
- Un formulario descubierto no habilita automáticamente la transmisión: la API exige
  evidencia durable reciente y una política operativa revisada. El usuario autoriza
  cada destinatario y los campos correspondientes. Para CONSULT se permite que el
  monto/plazo todavía no estén publicados; nunca si consta incompatibilidad.
- Un cambio, un campo no reconocido, un desafío, un contrato o una redirección
  detienen el flujo. No hay reintento automático. Una respuesta incierta no es una
  aprobación. Las referencias web del ledger son identificadores internos de intento.

## Habilitación de una institución

No hay políticas reales incluidas ni se ha verificado que un portal de producción
acepte automatización. No usar datos reales hasta comprobar autorización,
finalidad, política de privacidad, endpoint y contrato de respuesta con la entidad.

El backend lee la variable opcional `SARELA_REVIEWED_WEB_CONSULTATIONS` al iniciar.
Es una lista JSON de objetos con estas claves:

- `provider`: nombre del destinatario revisado por el operador.
- `product_source`: URL exacta del producto revisada por el operador.
- `privacy_url`: aviso de privacidad comprobado.
- `page`: URL exacta pública donde se observó el formulario.
- `endpoint`: URL HTTPS exacta de envío nativo.
- `revision`: versión de la revisión operativa.
- `allowed_fields`: máximo autorizado de campos entre document_type (solo DNI),
  dni, phone, email, name, income. Los campos que se solicitan al usuario se derivan
  de la observación, no de esa lista máxima.
- `responses`: diccionario de estado a mensaje textual exacto revisado. Estados
  admitidos: WAITING_EMAIL, NO_OFFER, MORE_DATA, USER_ACTION_REQUIRED,
  PREQUALIFIED, OFFER_AVAILABLE. Nunca deducirlos de publicidad o del mero HTTP 200.

Configurar exclusivamente después de revisar el sitio, sus condiciones de uso y
ejecutar las pruebas de integración correspondientes. La política no contiene
credenciales ni valores del solicitante.

## Límites y siguientes pasos

La primera implementación admite formularios HTML nativos sin sesiones, tokens,
campos ocultos o JavaScript de envío. Un formulario SPA, AJAX, con cookies/CSRF,
desafíos, múltiples pasos, aceptación contractual o campos nuevos no se envía.
Se necesita un adaptador revisado adicional para esos casos; el modelo no puede
decidir por sí mismo qué peticiones transmiten datos personales. Los bloqueos
HTTP 403 no se evaden. La descarga y aceptación de contratos no forman parte de
esta función. No hay cambios de esquema ni bases de datos adicionales.

## Pruebas

```bash
python -m unittest agent_service.test_web_consultation agent_service.test_browser_engine agent_service.api.test_applications -v
python -m unittest discover -t . -s agent_service
cd frontend && npm ci && npx ng build
```

Las pruebas de consulta usan formularios y datos sintéticos. No representan un
endpoint o respuesta real de Caja Arequipa ni de otra entidad.

## Aprendizaje del mercado sin listas fijas

La búsqueda abierta descubre candidatos; los enlaces y dominios no prueban que
sean entidades autorizadas. El motor registra páginas de producto con título,
contexto y señales directas de crédito, y compara monto y plazo de una misma
fuente (no de páginas mezcladas). La interfaz conserva la distinción entre
condiciones públicas, identidad sin confirmar y evaluación personal.

PostgreSQL reutiliza `agent_public_knowledge`: URL exacta, tema, hechos públicos,
marca de producto observado, fecha de verificación/expiración y revisión por
cambios. Las condiciones expiran a las 48 horas; hasta 30 días se pueden
recuperar como pistas de navegación, no como condiciones vigentes. Se priorizan
las fuentes recientes; una comparación con plazo exige monto y plazo de un
producto observado para reutilizar evidencia. Las fuentes guardadas permiten reintentar navegaciones aunque la búsqueda
no devuelva candidatos. Sin referencias nuevas ni memoria aplicable, informa
falta de fuentes, no introduce entidades de respaldo. No guarda DNI ni
credenciales, ni convierte una observación en autorización de envío.
La verificación jurídica de la entidad requiere evidencia independiente (p. ej.,
registro oficial y atribución de su dominio); no se implementa como parte de
la agrupación por DNS. No se agregan tablas ni bases de datos.
