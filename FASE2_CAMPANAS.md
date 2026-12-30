# Fase 2 · Módulo 04 · Campañas de WhatsApp

## Resumen

Permite administrar plantillas de WhatsApp, construir audiencias filtradas con consentimiento válido, crear borradores, aprobar, programar, pausar y cancelar campañas con trazabilidad y separación estricta de estados de entrega (**Inicio → Campañas**, `/campanas`).

## Capacidades principales

- **Plantillas (`whatsapp_templates`):**
  - Registro de nombre técnico, idioma, categoría (`marketing`, `utility`, `authentication`), cuerpo con variables `{{1}}`, `{{2}}`...
  - **Restricción de aprobación:** Saint nunca marca una plantilla como `approved` manualmente; solo una sincronización real confirmada por Meta (`apply_meta_template_sync`) actualiza `meta_status = 'approved'` y `meta_template_id`.
- **Audiencia y exclusiones (`POST /campaigns/audience/preview`):**
  - Filtra clientes por estado comercial, etiquetas, responsable y origen.
  - Excluye obligatoriamente contactos sin consentimiento explícito (`opted_in_at IS NULL`), dados de baja (`opted_out_at IS NOT NULL`), bloqueados, grupos, teléfonos inválidos, duplicados y contactos dentro del periodo de enfriamiento (`contact_cooldown_hours`).
  - Muestra el tamaño exacto de audiencia elegible y el desglose de excluidos antes de programar.
- **Ciclo de vida y trazabilidad (`whatsapp_campaigns`, `whatsapp_campaign_recipients`):**
  - Estados de campaña: `draft`, `scheduled`, `running`, `paused`, `completed`, `cancelled`, registrando quién creó, aprobó, programó, pausó y canceló (`audit_logs`).
  - Separación estricta de resultados: `accepted` (aceptado por API), `delivered`, `read`, `replied`, `failed`, `skipped`, `cancelled`.
  - Idempotencia por `(tenant_id, idempotency_key)` y unicidad por `(campaign_id, contact_id)` y `(campaign_id, phone_e164)`, más límite configurable por minuto (`rate_limit_per_minute`).

## Dependencia con Módulo 03 (WhatsApp API oficial)

El envío real de campañas y la sincronización en vivo de estados de plantillas requieren una cuenta oficial de **WhatsApp Cloud API (`provider = 'meta_cloud'`)** configurada con `waba_id` y token cifrado (Módulo 03). Sin esa cuenta configurada, Saint permite crear borradores, gestionar plantillas y previsualizar audiencias, pero bloquea el envío y la sincronización con un aviso claro en lugar de simular operaciones externas.

## Migración

`0025_whatsapp_campaigns` (parte de `0024`) crea `whatsapp_templates`, `whatsapp_campaigns` y `whatsapp_campaign_recipients` con `ENABLE/FORCE ROW LEVEL SECURITY`, política `tenant_isolation` y la función `SECURITY DEFINER` `due_campaign_batches`.
