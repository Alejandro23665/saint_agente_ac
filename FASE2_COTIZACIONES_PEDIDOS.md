# Fase 2 · Módulo 06 · Cotizaciones y pedidos

## Resumen

Permite generar cotizaciones comerciales versionadas desde el catálogo (vinculadas a clientes, oportunidades y conversaciones), visualizar e imprimir un documento no fiscal y convertir cotizaciones aceptadas en pedidos operativos (**Inicio → Cotizaciones / Pedidos**, `/cotizaciones` y `/pedidos`).

## Capacidades principales

- **Cotizaciones versionadas (`quotes`, `quote_items`, `quote_versions`):**
  - Código consecutivo por empresa (`COT-YYYY-NNNN`), ítems vinculados a `catalog_items` o personalizados, cantidades, descuentos validados, impuesto configurable (%) y vigencia (`valid_until`).
  - Cada edición guarda una instantánea inmutable en `quote_versions` e incrementa `version`.
  - Estados: `draft`, `sent`, `accepted`, `rejected`, `expired`, `cancelled`.
  - **Aprobación humana (`requires_human_approval`):** impide emitir/enviar borradores (incluidos los preparados por el agente mediante `create_automated_draft_quote`) hasta que una persona los apruebe explícitamente.
  - **Vista imprimible / PDF:** incluye datos de empresa y cliente, desglose de ítems y aviso explícito de que **no constituye una factura fiscal**.
- **Pedidos operativos (`sales_orders`):**
  - Código consecutivo (`PED-YYYY-NNNN`), conversión única desde cotización aceptada (índice único `(tenant_id, quote_id)` que impide duplicados) preservando cliente, oportunidad y conversación.
  - Estados operativos (`pending`, `confirmed`, `in_progress`, `ready`, `delivered`, `cancelled`) y notas operativas.
  - `payment_confirmed` nace siempre en `false`: Saint nunca afirma que un pedido está pagado sin confirmación de una pasarela autorizada.

## Migración

`0026_quotes_and_orders` (parte de `0025`) crea `quotes`, `quote_items`, `quote_versions` y `sales_orders` con `ENABLE/FORCE ROW LEVEL SECURITY` y política `tenant_isolation`.
