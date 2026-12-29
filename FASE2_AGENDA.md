# Fase 2 · Módulo 10 — Agenda y citas

## Alcance de esta primera versión

Agenda independiente de campañas, pedidos, cotizaciones y embudos. Se accede desde /agenda,
el buscador global, la ficha del cliente o su conversación. No se modifica el horario de atención
del agente. La zona IANA se toma de la configuración del negocio; al reservar se almacena también
la zona y el nombre del servicio de ese momento.

- Dueño/administrador: habilitar la agenda y configurar horarios, excepciones, anticipación,
  ventana de reserva y permisos de IA; crear, editar, desactivar y archivar servicios.
- Cualquier miembro vigente: consultar servicios y espacios, crear una cita manual (confirmada),
  consultar citas, reprogramar, confirmar solicitudes, completar, cancelar o marcar no asistencia.
- Capacidad única por negocio: una solicitud o confirmación ocupa el intervalo completo del
  servicio y su separación posterior, incluso frente a servicios diferentes. No hay calendarios
  independientes por empleado, sala o recurso; no hay una estructura de disponibilidad de recursos
  compatible en el producto actual.
- Los horarios empiezan cada 15 minutos desde el inicio de cada tramo. Duración entre 5 y 480
  minutos; separación entre 0 y 180. Hasta 3 tramos por día, 366 excepciones de fecha y 100
  servicios totales (archivados incluidos). Una excepción sin tramos es un día cerrado.
- Las reservas se almacenan en UTC (timestamptz) y se muestran en la zona del negocio. Se excluyen
  horas inexistentes o ambiguas y espacios que atraviesan cambios de horario DST. Las citas
  anteriores conservan su zona. Un cambio de horario, duración, servicio o zona no cancela ni
  modifica retroactivamente las citas existentes.
- Al crear la configuración por primera vez se ofrece el horario comercial existente como punto
  de partida; la agenda permanece deshabilitada hasta que un administrador la activa y guarda.
  Sin horario comercial, se empieza con días cerrados. La anticipación predeterminada es 60 min y
  la ventana 30 días. No se exige configurar la agenda a las empresas que no la necesitan.
- Un servicio archivado permanece en el historial. No se puede volver a activar un archivado
  (se puede crear otro). Un servicio inactivo sí se puede activar de nuevo.
- Los estados terminales no se reabren: se crea otra cita si hace falta. No se completan ni
  marcan ausentes citas que todavía no empezaron. Una solicitud pasada no puede confirmarse.

## IA y mensajes

La empresa debe activar explícitamente la reserva por IA. El worker existente ofrece
consultar_servicios y consultar_horarios; la respuesta utiliza resultados reales del backend.
Para una fecha y un servicio activo, Saint ofrece hasta ocho espacios reales (se puede consultar
otra hora de inicio), con códigos únicos, vinculados al chat y válidos 15 minutos.
Ejemplo de flujo (no son datos de producción):

1. El cliente solicita un servicio y una fecha.
2. Saint consulta el servicio y muestra horarios reales; cada opción dice RESERVAR + código.
3. El cliente escribe exactamente el código y la palabra RESERVAR. El código se procesa sin otra
   consulta al modelo, después de las comprobaciones vigentes del bot (horario comercial,
   suscripción, contacto no bloqueado ni dado de baja, conversación abierta en modo bot).
4. El backend vuelve a validar la disponibilidad, el contacto, el servicio y la conversación.
   Si otro asesor reservó, la oferta caducó o se desactivó la agenda, no crea la cita.
5. Si la creación fue válida, la respuesta generada por el backend indica **confirmada** o
   **solicitada pendiente de confirmación**, según el ajuste de la empresa. La respuesta y la
   cita se guardan en la misma transacción. En una solicitud pendiente se marca la conversación
   para atención humana. La oferta se consume. Las solicitudes pendientes también bloquean el
   espacio; no hay expiración automática de casos pendientes.

El modelo no recibe clientes de otras conversaciones, no puede cambiar la disponibilidad,
cancelar ni reprogramar por su cuenta. Una instrucción de sistema prohíbe confirmar operaciones
sin resultado real; hay una defensa adicional para afirmaciones comunes de reserva en texto libre.
Esta defensa no es un clasificador semántico infalible. Los comprobantes oficiales salen del
servicio de agenda, no del modelo. El simulador y QA no tienen herramientas que creen citas.
Las consultas al agente no envían recordatorios. Las acciones hechas por un asesor tampoco
envían un mensaje automáticamente: puede avisar al cliente por la bandeja.

## Seguridad y concurrencia

Migración 0025_agenda, sobre 0024_support_tickets:
- agenda_settings, agenda_services, appointments, appointment_events (RLS habilitado/forzado).
- Una columna JSONB agenda_offer en conversations, no expuesta a API pública.
- FK compuestas para servicio/contacto y eventos por empresa; la conversación se comprueba
  por empresa y contacto en el servicio. UUID de solicitud único por empresa.
- Los eventos guardan actor, cambios de horario/estado y origen. El rol de aplicación
  no puede modificar ni borrar eventos. No se guardan contenidos de mensajes o PII libre en eventos.
- Toda mutación de agenda toma un SELECT FOR UPDATE de la misma fila agenda_settings del negocio
  y vuelve a comprobar los intervalos [inicio, fin + separación) antes de insertar o reprogramar.
  Esto funciona con el aislamiento READ COMMITTED actual y serializa operaciones incluso entre
  servicios diferentes. No se requiere btree_gist; no hay una restricción EXCLUDE de intervalos:
  cualquier futuro escritor SQL debe reutilizar ese cerrojo y comprobación. La API devuelve 409
  si se pierde el espacio o una edición quedó obsoleta.
- No hay nuevas variables de entorno. Se reutilizan PostgreSQL, autenticación, RLS, IA y la cola
  actual. No se agregan dependencias externas ni se toca la lógica de otros módulos.

## Recordatorios (pendiente)

No se agregan cron ni envíos a la cola para recordatorios. El canal actual permite responder
dentro de su contexto, pero automatizar recordatorios requiere persistir un calendario de
intentos idempotentes, cancelar trabajos obsoletos, consultar el consentimiento y la ventana
de interacción (incluyendo plantillas autorizadas cuando corresponda) antes de enviar y auditar
la confirmación real. Implementar eso aparte, usando appointments.id/updated_at y la cola
existente, sin simular envíos. No se ofrece un control de recordatorios que no funciona.

## Revisión manual (entorno aislado)

1. Crear una BD de prueba con PostgreSQL 16 + pgvector y Redis según README; nunca apuntar
   a las bases de producción. Aplicar las migraciones, incluida 0025_agenda.
2. Abrir Agenda. Con cuenta de dueño, elegir Disponibilidad, habilitarla, configurar al menos
   un día y guardar. Agregar un servicio de 30 min y separación 15 min.
3. En Citas, elegir Nueva cita, buscar un cliente real de prueba, seleccionar conversación
   opcional, servicio, fecha y espacio, y confirmar. Comprobar estado e historial.
4. Abrir dos sesiones del negocio e intentar el mismo espacio. Solo una debe crear la cita;
   la segunda recibe conflicto. Reprogramar y cancelar; comprobar que se liberan los espacios.
5. Probar excepciones, anticipación, ventana máxima, zona horaria, servicio inactivo y archivado.
6. Entrar con rol de asesor: puede gestionar citas, pero no configurar horarios ni servicios.
   Entrar al otro negocio de prueba: no puede ver citas ni usar IDs del primer negocio.
7. Habilitar IA en el entorno aislado; probar herramientas con proveedor simulado o canal de
   pruebas sin envío real. Probar una solicitud pendiente, confirmación manual, modo auto
   confirmar, código caducado, horario ocupado y contacto dado de baja.
8. Verificar que no salen recordatorios ni mensajes externos durante las pruebas.

## Verificaciones

Con las dependencias de desarrollo del backend disponibles (activar .venv):
- ruff check app migrations tests/test_agenda.py
- alembic heads
- alembic upgrade 0024_support_tickets:head --sql
- alembic downgrade 0025_agenda:0024_support_tickets --sql
- pytest -q tests/test_agenda.py tests/test_migracion.py
- alembic check (con DB de prueba migrada)

Frontend: npm run typecheck, npm test, npm run build.
En el entorno de implementación no había instancia PostgreSQL en 127.0.0.1:5432; las pruebas
de integración, concurrencia y RLS reales requieren dicha infraestructura antes de fusionar.
