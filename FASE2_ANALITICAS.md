# Fase 2 — Módulo 07: Analíticas comerciales

## Resumen

Se implementó el panel de **Analíticas comerciales** (`/analiticas`) respaldado por el endpoint `GET /analytics/commercial`, que consolida métricas reales y rastreables de los módulos comerciales y conversacionales de Saint sin duplicar entidades ni presentar valores estimados como ingresos reales.

## Arquitectura y alcance

- **Sin migración nueva requerida:** el servicio consulta exclusivamente las tablas existentes protegidas por RLS (`sales_pipelines`, `sales_stages`, `sales_opportunities`, `sales_opportunity_events`, `conversations`, `messages`, `channel_instances`, `agents`, `users`, `followup_jobs`, `appointments`, `quotes`, `sales_orders`, `whatsapp_campaigns`, `whatsapp_campaign_recipients`).
- **Aislamiento multiempresa:** todas las consultas se ejecutan dentro de `tenant_session(member.tenant_id, member.user_id)` con RLS forzado en PostgreSQL.
- **Zona horaria del negocio:** los rangos de fechas y la serie diaria se calculan usando `tenants.timezone` (fallback `UTC`).

## Métricas incluidas

1. **Oportunidades y valor estimado:** creadas, abiertas (periodo y snapshot actual), ganadas, perdidas, tasa de cierre, valor estimado abierto y ganado agrupado por moneda, conteo de oportunidades sin monto estimado y aviso explícito de que no representan ingresos reales ni pagos confirmados.
2. **Embudo (conversión y tiempo medio por etapa):** conversión deduplicada por `opportunity_id` y tiempo medio real en horas calculado sobre transiciones cerradas de `sales_opportunity_events`.
3. **Tiempo de primera respuesta:** promedio y mediana entre el primer mensaje entrante del periodo y la primera respuesta saliente posterior por conversación, diferenciando bot vs asesor humano.
4. **Seguimiento automático:** volumen por estado (`pending_review`, `scheduled`, `sent`, `cancelled`, `failed`), disparador y canal.
5. **Agenda y citas:** citas agrupadas por `starts_at` en el periodo, por estado (`requested`, `confirmed`, `completed`, `cancelled`, `no_show`) y origen (`panel` vs `ai`).
6. **Cotizaciones y pedidos:** cotizaciones por estado, tasa de aceptación, montos estimados no fiscales por moneda, y pedidos operativos por estado con advertencia explícita de que no confirman pago.
7. **Campañas de WhatsApp:** separación estricta entre estados reportados por el canal (`accepted`, `delivered`, `read`, `replied`, `failed`, `skipped`, `cancelled`) y declaración explícita `attribution_available: false` (sin atribución causal de ventas).
8. **Desgloses:** por canal/origen, por responsable comercial, por agente IA y serie diaria completa.
9. **Tabla de definiciones y disponibilidad:** cada bloque informa fuente, base de periodo y estado (`complete`, `partial`, `unavailable`).

## Filtros soportados

- `date_from`, `date_to` (máximo 366 días; por defecto últimos 30 días en la zona horaria del negocio).
- `pipeline_id` (embudo comercial).
- `channel` (`whatsapp`, `instagram`, `manual`, `agent`, `rule`).
- `owner_user_id` (responsable).
- `agent_id` (agente IA).

## Riesgos y limitaciones

- Las métricas de tiempo medio por etapa requieren que existan transiciones registradas en `sales_opportunity_events` dentro del periodo; cuando aún no hay transiciones cerradas, el bloque se marca como `partial` o `unavailable` y no inventa tiempos.
- Las pruebas de integración con PostgreSQL (`backend/tests/test_analytics.py`) requieren instancia de PostgreSQL activa para ejecutarse.
