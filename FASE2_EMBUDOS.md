# Fase 2 · Módulo 01 · Embudos de ventas

## Resumen

Permite que cada empresa organice prospectos y oportunidades en uno o más embudos comerciales configurables (**Inicio → Embudos**, `/embudos`), con trazabilidad directa desde las fichas de clientes (`/clientes`) y las conversaciones de la bandeja (`/bandeja`).

## Funcionalidades implementadas

- **Embudos y etapas (`sales_pipelines`, `sales_stages`):** crear, editar, ordenar, configurar color sobrio y probabilidad sugerida, y archivar embudos.
- **Oportunidades (`sales_opportunities`):** vinculadas a un contacto (y opcionalmente a conversación y producto/servicio del catálogo), con valor estimado (`Numeric(12, 2)`), moneda ISO (`CHAR(3)`), responsable, origen, probabilidad, fecha prevista de cierre, estado (`open`, `won`, `lost`) y motivo de cierre.
- **Historial trazable (`sales_opportunity_events`):** registra creación, cambios de etapa, reasignación y cierre con origen (`panel`, `agent`, `rule`, `system`) y auditoría en `audit_logs`.
- **Integración con motor de reglas y agente:** acciones autorizadas `create_or_update_opportunity` (idempotente mediante `idempotency_key`) y `move_pipeline_stage`.
- **Restricción de pagos:** marcar una oportunidad como **Ganada** registra únicamente el cierre comercial estimado y **nunca** confirma un pago.

## Migración

`0023_sales_pipelines` (parte de `0022`) crea las 4 tablas con `ENABLE/FORCE ROW LEVEL SECURITY` y política `tenant_isolation`.
