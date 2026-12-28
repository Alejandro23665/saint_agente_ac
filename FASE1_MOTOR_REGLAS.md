# Fase 1 · Módulo 04 · Motor de reglas y acciones

## Resumen

El motor de reglas extiende las capacidades del agente conversacional con automatizaciones empresariales controladas bajo el modelo visual **CUANDO** (combinación `Y` / `O` de condiciones) **→ ENTONCES** (acciones autorizadas), disponible en **Inicio → Reglas** (`/reglas`).

## Disparadores y condiciones soportados

- Primer mensaje del cliente (`first_message`)
- Palabras clave (`keyword`)
- Intención detectada (`intent`)
- Sentimiento (`sentiment`)
- Etiquetas del cliente (`tag`)
- Canal de comunicación (`channel`: WhatsApp / Instagram)
- Horario del negocio (`business_hours`: abierto / cerrado)
- Datos del cliente en CRM (`customer_data`)
- Estado de la conversación (`conversation_status`)
- Tiempo de inactividad (`inactivity` con temporizador persistente y cancelable en `rule_timers`)

## Herramientas autorizadas

Solo se exponen acciones respaldadas por servicios reales de Saint:

- `send_predefined_reply`, `reply_with_knowledge`, `ask_customer_info`, `no_reply`
- `update_crm_field`, `add_tag`, `remove_tag`, `create_note`, `create_task` (delegadas al servicio validado y auditado del CRM)
- `assign_owner`, `handoff_to_human`, `pause_automation`

Los puntos de extensión futuros (`schedule_appointment`, `create_quote`, `move_pipeline_stage`, `trigger_campaign`) están reservados en `FUTURE_TOOL_EXTENSION_POINTS` y rechazados por validación hasta ser implementados.

## Seguridad, prioridad e idempotencia

- **Prioridad determinista:** `priority ASC, created_at ASC, id ASC`. Las acciones de respuesta no se duplican (gana la de mayor prioridad).
- **Idempotencia:** clave única `(tenant_id, idempotency_key)` en `rule_executions` antes de ejecutar efectos secundarios.
- **Guardia anti-recursión:** `MAX_RULE_DEPTH = 1`.
- **Restricciones innegociables:** las reglas nunca anulan bajas (`opted_out_at`), bloqueos (`blocked`), grupos, suscripción inactiva ni atención humana (`mode = human`).
- **Simulación y confirmación humana:** `POST /rules/{id}/simulate` prueba sin efectos reales; acciones marcadas con `requires_confirmation` quedan en `pending_confirmation` hasta aprobación/rechazo de un administrador (`/rules/executions/{id}/approve|reject`).

## Migración

`0020_rule_engine` (parte de `0019`) crea `automation_rules`, `rule_executions` y `rule_timers` con `ENABLE/FORCE ROW LEVEL SECURITY`, política `tenant_isolation` y la función `SECURITY DEFINER` `due_rule_timers()` para el barrido del worker.
