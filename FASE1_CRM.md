# Fase 1 · Módulo 03 · CRM de clientes

## Uso en el panel

Desde **Inicio → Clientes** se puede buscar por nombre, teléfono, correo o empresa y filtrar por estado comercial, origen, responsable y etiqueta. El botón **Nuevo cliente** registra una ficha manual o de WhatsApp. Para abrir una ficha sin salir de una conversación, usa **Detalles del cliente → Abrir ficha del cliente**.

Cada ficha contiene datos de contacto, estado comercial, responsable, etiquetas, campos personalizados, preferencias de comunicación y cuatro secciones de trabajo.

- **Ficha** muestra los datos, el consentimiento y las posibles coincidencias por teléfono o correo.
- **Notas** guarda observaciones internas del equipo.
- **Tareas** guarda pendientes con fecha de vencimiento (indicando si están vencidas) y permite completarlos o reabrirlos.
- **Historial** enlaza las conversaciones existentes de esa ficha (abiertas hacia `/bandeja/{id}` y cerradas hacia `/historial/{id}`).

El dueño y los administradores pueden asignar responsables, crear/renombrar/eliminar etiquetas, definir o archivar campos personalizados, registrar el consentimiento y autorizar el uso de datos básicos por el agente. Los integrantes del equipo pueden consultar las fichas, editar sus datos operativos y registrar notas o tareas. Archivar un campo conserva sus valores.

## Actualizaciones automáticas y puntos de extensión

Para que el agente o el futuro motor de reglas (Módulo 04) actualicen fichas sin exponer campos sensibles, `backend/app/services/crm.py` provee `apply_automated_update` y `add_automated_activity`:

- Solo admiten campos operativos autorizados (`AutomatedCustomerPatch`), bloqueando cualquier cambio automático sobre consentimiento, evidencia o `ai_context_allowed`.
- Por defecto (`overwrite_existing=False`) preservan los datos ya confirmados en la ficha y solo completan campos vacíos.
- Toda operación registra auditoría (`crm.auto.*`) con el origen (`agent`, `rule` o `system`) y el motivo.

La restricción compuesta `uq_contacts_tenant_id_id` (`tenant_id, id`) y el modelo `crm_activities` dejan preparada la clave foránea multiempresa con RLS para futuras tablas de oportunidades (`crm_deals`), embudos (`crm_pipelines`) y cotizaciones (`crm_quotes`) sin duplicar contactos.

## Identidades y privacidad

El CRM extiende la tabla `contacts`. Los datos comerciales se conservan al actualizarse el nombre que llega del canal. Una ficha de WhatsApp con teléfono internacional utiliza la identidad que el canal reconoce. Las fichas manuales tienen identidad propia. Las coincidencias se señalan para revisión y cada identidad conserva su historial. Los grupos de WhatsApp se excluyen del CRM.

Las altas y bajas explícitas del canal se reflejan en la ficha. Al registrar un alta desde el panel, se requiere indicar cómo la confirmó el cliente. Los cambios se auditan con el usuario y el tipo de acción. Las notas y tareas se usan para seguimiento interno del equipo.

Al habilitar el permiso de personalización de una ficha, el agente recibe el primer nombre y la empresa de esa ficha para la conversación actual. El permiso comienza desactivado. Los envíos siguen respetando las bajas registradas.

## Migración y verificación

`0019_customer_crm` parte de `0018`. Añade los campos de CRM a `contacts` y cuatro tablas para etiquetas, campos personalizados y actividades. Las tablas tienen aislamiento por negocio con RLS. Se aplican con `alembic upgrade head` usando el procedimiento del entorno de destino. Si ya hay fichas manuales, un intento de volver a `0018` se detiene para conservar sus datos. Una reversión del esquema requiere respaldar los datos nuevos antes de evaluarla.

Las pruebas de `backend/tests/test_crm.py` cubren permisos, aislamiento, historial, notas, tareas, duplicados, registro de consentimiento y contexto del agente. Las pruebas del panel comprueban el acceso desde la bandeja y el uso de los filtros y fichas.
