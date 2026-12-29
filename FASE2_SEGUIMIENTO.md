# Fase 2 · Módulo 02 · Seguimiento automático

## Resumen

Permite programar seguimientos comerciales controlados para **conversaciones sin respuesta** y **oportunidades sin actividad** (**Inicio → Seguimientos**, `/seguimientos`), respetando consentimiento, bajas, horario del negocio, ventana de 24 h de Instagram y límites por contacto.

## Capacidades principales

- **Reglas configurables (`followup_rules`):**
  - Disparadores: `conversation_no_reply` (conversación abierta en modo bot cuyo último mensaje es saliente) y `opportunity_inactive` (oportunidad abierta sin actividad, filtrable por embudo y etapa).
  - Espera configurable (`15 min` a `30 días`), respeto de `tenants.business_hours` en `tenants.timezone` y ventana horaria opcional (`HH:MM`–`HH:MM`).
  - Plantilla editable con variables seguras (`{nombre}`, `{empresa}`, `{oportunidad}`, `{etapa}`).
  - **Revisión previa (`requires_review`):** deja el seguimiento en estado `pending_review` para que un asesor edite y apruebe el texto antes de enviarlo.
  - **Límites anti-insistencia:** máximo por caso (`1`–`3`), espera entre envíos al mismo contacto (`cooldown_hours`) y tope de reintentos transitorios (`max_attempts`).
  - Pausa individual por regla o pausa global de emergencia (`POST /followups/pause-all`).
- **Cola persistente e idempotente (`followup_jobs`):**
  - Estados: `pending_review`, `scheduled`, `sending`, `sent`, `cancelled`, `failed`.
  - Clave única `(tenant_id, idempotency_key)` para evitar duplicados.
  - Trazabilidad completa a regla, contacto, conversación, oportunidad y mensaje saliente (`outbound_message_id`), más auditoría en `audit_logs`.
- **Cancelación automática inmediata:**
  - Se cancelan seguimientos pendientes si el cliente responde (`customer_replied`), pide baja (`contact_opted_out`), un asesor toma o cierra el chat (`human_taken` / `conversation_closed`), la oportunidad cambia de etapa o se cierra (`opportunity_changed` / `opportunity_closed`), o la regla se pausa/elimina (`rule_disabled`).
  - El worker revalida consentimiento, ventana de 24 h en Instagram, horario y suscripción justo antes de encolar el mensaje en el *outbox* (`outbound.py`).

## Migración

`0024_automatic_followups` (parte de `0023`) crea `followup_rules` y `followup_jobs` con `ENABLE/FORCE ROW LEVEL SECURITY`, política `tenant_isolation` y las funciones `SECURITY DEFINER` `active_followup_tenants` y `due_followup_jobs`.
