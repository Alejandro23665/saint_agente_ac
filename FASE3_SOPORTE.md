# Fase 3 · Módulo 01 · Soporte y tickets

## Estado y alcance

El módulo se apoya en la bandeja omnicanal, el CRM de contactos, el conocimiento,
los roles existentes y las oportunidades de Fase 2. La base de trabajo es el commit
`9dd10ed30ab4421cb8fe65e0f4f08428de9a4023` de main, con Alembic en revisión `0023`.
No requiere campañas, agenda, pedidos, cotizaciones ni nuevas integraciones.

## Uso en el panel

1. Abre **Soporte** desde el buscador de Saint, o **Casos de soporte** en la ficha
   de una conversación o de un cliente. Pulsa **Nuevo ticket**.
2. Selecciona el cliente, asunto, descripción, categoría, prioridad, responsable
   y una conversación si existe. Puedes vincular una oportunidad del mismo cliente.
   Si el cliente ya tiene un caso activo, abre ese caso para continuarlo.
3. En el detalle, guarda cambios de estado, prioridad y asignación. El historial
   indica autor, fecha y valores anteriores y nuevos. Para consultar más eventos
   utiliza **Ver eventos anteriores**.
4. Escribe las **notas internas** en su campo específico. No aparecen como mensajes
   del chat ni se envían al modelo de IA.
5. Para responder, vincula una conversación abierta. Escribe el mensaje en
   **Respuesta al cliente**, pulsa **Revisar y enviar** y confirma. El estado de
   entrega se consulta en el historial y en la conversación. No se presenta una
   respuesta en cola como enviada.
6. En **Adjuntos del caso**, selecciona un audio o imagen disponible de los mensajes
   recientes de la conversación vinculada. Se guarda una referencia, no otra copia:
   el archivo sigue sujeto al acceso autenticado y a su caducidad original.
7. En **Asistencia de Saint**, solicita un análisis. La IA propone categoría,
   resumen y, si dispone de información, un borrador. El borrador se puede copiar
   al campo de respuesta y editar. Solo una confirmación explícita en el flujo de
   envío puede encolar un mensaje. Si detecta una decisión sensible, petición de
   una persona, información insuficiente o fallo del modelo, deriva el caso al equipo.
   También puedes escalarlo manualmente indicando el motivo.
8. Resuelve el caso al terminar la atención. Una vez resuelto, se puede cerrar
   o reabrir. Un caso cerrado se reabre a En progreso. Si otro caso del cliente
   sigue activo, debes continuar ese caso antes de reabrir el anterior.
9. Desde Soporte, busca por asunto, descripción, nombre o teléfono y filtra por estado,
   prioridad, categoría, responsable y fecha de creación (zona horaria del negocio).

## Diseño técnico

- `support_tickets`: empresa, contacto, conversación opcional, oportunidad opcional,
  asunto, descripción, categoría, prioridad, responsable, estado y fechas.
- `support_events`: historial privado de creación, cambios, notas, respuestas,
  archivos, escalación y asistencia IA. Es de solo inserción y lectura para
  `saint_app`. El log general registra la acción sin copiar texto de notas.
- Una única fila activa por contacto y empresa, protegida por el índice parcial
  `uq_support_active_contact`. Las creaciones, notas y respuestas tienen claves
  de idempotencia. Las actualizaciones comparan `expected_updated_at` para evitar
  sobrescribir una edición de otra persona.
- Los tickets se crean manualmente; no se crea un ticket al recibir cada mensaje.
  Nuevo, En progreso, Esperando al cliente y Esperando al equipo son estados
  activos. Solo un caso resuelto puede pasar a Cerrado.
- Las rutas `/support` requieren un miembro activo del negocio. RLS se habilita y
  fuerza en ambas tablas. Las referencias a conversación, oportunidad y archivo
  se validan en el backend dentro de la sesión RLS, exigiendo el mismo contacto.
  Un agente puede crear casos, tomar los que están libres, actualizar, anotar y
  responder; dueño o administrador asignan casos a otras personas.
- Las respuestas usan la misma lógica transaccional que la bandeja
  (`inbox.queue_panel_reply`), con registro en el historial en esa transacción.
  Después del commit se encola con el mecanismo existente. No se añade un
  trabajador ni otro proveedor de mensajería.
- La escalación cambia el ticket a Esperando al equipo. Si hay una conversación
  abierta en modo bot, la pasa a humano por el mecanismo de handoff de la bandeja;
  marca que necesita seguimiento y respeta el modo pausado.
- La consulta IA es explícita, limitada por frecuencia y suscripción. Utiliza el
  cliente LLM configurado y búsqueda léxica del conocimiento existente, con hasta
  cinco fragmentos de fuentes listas y doce mensajes recientes. Omite notas, ficha
  CRM y archivos binarios, y enmascara patrones comunes de datos privados. No
  garantiza eliminar cualquier posible dato sensible de texto libre: el operador
  debe evitar incluir secretos en la descripción. No se envía el borrador al
  cliente desde el endpoint de IA. Se registra consumo y resultado de revisión.
- Las sugerencias de IA son orientativas y no verifican pagos, devoluciones,
  cancelaciones ni cambios de cuenta. Se bloquean borradores sobre esas materias
  y se deriva la decisión a un asesor. La persona debe validar hechos en una
  fuente autorizada antes de confirmar una respuesta real.

## Rutas de API

| Método | Ruta | Operación |
| --- | --- | --- |
| GET | /support | Listado y filtros con paginación |
| POST | /support | Crear caso manual |
| GET | /support/{id} | Detalle e historial paginado (events_offset) |
| PATCH | /support/{id} | Editar, asignar, cambiar estado o relación |
| POST | /support/{id}/notes | Nota interna idempotente |
| POST | /support/{id}/reply | Encolar texto revisado por una persona |
| POST | /support/{id}/attachments | Referenciar archivo autenticado |
| POST | /support/{id}/escalate | Derivar a equipo |
| POST | /support/{id}/suggest | Análisis IA sin envío |

## Verificación antes de integrar

En un entorno de desarrollo o pruebas aislado, con PostgreSQL y pgvector, Redis,
roles de aplicación y variables de prueba:

```sh
cd backend
uv sync --frozen
uv run ruff check app migrations
uv run alembic heads
uv run alembic upgrade head
uv run pytest tests/test_support.py tests/test_migracion.py tests/test_rls.py tests/test_inbox.py tests/test_pipelines.py
```

Usa una base desechable local: los fixtures recrean las bases de pruebas.
Las pruebas de mensajería utilizan una cola ficticia y la prueba de escalación
no consulta un proveedor real. No conectes canales o clientes de producción.

```sh
cd frontend
npm ci
npm run typecheck
npm test
npm run build
```

Revisa Soporte y los accesos desde Conversaciones y Clientes en móvil y escritorio,
incluyendo un negocio sin casos. Comprueba que las dos áreas de interacción
(nota y respuesta) quedan claramente separados y que una respuesta solo se encola
tras confirmación.

## Límites pendientes de revisión

- La revisión `0024_support_tickets` desciende de `0023`. Otras ramas de trabajo de
  Fase 2 pueden incorporar migraciones en paralelo. Antes de integrar, actualizar
  la rama y conciliar el grafo de Alembic, verificando un solo head.
- En esta tarea no se aplicó la migración a PostgreSQL porque el servicio de pruebas
  local no estaba disponible. Se generaron SQL de subida y bajada y se comprobó el
  registro de modelos y rutas. Las pruebas de integración de RLS, permisos, archivos
  y mensajes están añadidas y deben ejecutarse antes de publicar.
- La selección de un único ticket activo por cliente es deliberada; varios casos
  simultáneos de un mismo cliente requerirían otro criterio de deduplicación.
- La creación es manual. La bandeja conserva el handoff automático existente
  ante solicitudes humanas. La escalación específica del ticket se realiza al
  solicitar asistencia IA o manualmente desde el caso. No hay reglas automáticas
  de cierre, SLA, envíos autónomos, cargas de archivos nuevos ni automatizaciones
  basadas en campañas o pedidos.
- La vista de adjuntos lista los mensajes recientes de la conversación. Los
  adjuntos caducados se marcan como no disponibles. Para archivos de otros tipos
  o almacenamiento independiente se necesitaría una extensión futura.
- No se probó contra Meta, Evolution ni un LLM real; tampoco se desplegó.
