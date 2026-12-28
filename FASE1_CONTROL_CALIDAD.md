# Fase 1 · Módulo 05 · Control de calidad del agente

## Resumen

El módulo de Control de Calidad (`/calidad`, accesible desde **Inicio → Calidad**) amplía el simulador existente con un banco de pruebas persistente, evaluaciones individuales y por lotes, comparación de versiones para detectar regresiones y un ciclo supervisado de mejora continua.

## Capacidades principales

1. **Banco de pruebas (`qa_test_cases`):**
   - Permite definir casos con mensajes de entrada, comportamiento esperado, palabras esperadas/prohibidas, acciones permitidas/prohibidas y canal.
   - Ejecuta pruebas individuales o por lotes contra la versión actual o cualquier versión histórica (`agent_versions`) **sin enviar mensajes reales ni generar efectos sobre clientes reales**.
2. **Evaluación separada: determinista vs. juez IA (`qa_evaluation_runs`, `qa_evaluation_results`):**
   - **Validaciones deterministas (`deterministic_checks`):** presencia de palabras esperadas, ausencia de afirmaciones prohibidas, acciones permitidas/prohibidas (incluyendo simulación en seco del motor de reglas), protección contra fugas de datos/etiquetas del sistema, no vacío, longitud concisa, latencia y tokens.
   - **Evaluación por juez IA (`llm_evaluation`, opcional):** califica exactitud, cumplimiento de instrucciones, uso de conocimiento, calidad de comunicación, políticas y riesgo de invención; su consumo de tokens se contabiliza en `usage_daily`.
3. **Comparación de versiones y restauración:**
   - `GET /qa/compare?version_a=X&version_b=Y` identifica regresiones y mejoras entre dos versiones evaluadas.
   - Integrado con `POST /agent/versions/{n}/restore` para volver atrás ante una regresión.
4. **Mejora continua supervisada (`qa_feedback`, `qa_improvement_proposals`):**
   - Calificación de respuestas por asesores (`good`, `needs_work`, `bad`) y registro de brechas de conocimiento.
   - Las propuestas de mejora nacen en estado `pending` y **nunca modifican producción automáticamente**: requieren aprobación explícita de dueño o administrador (`POST /qa/proposals/{id}/approve`), generando una nueva versión auditable en `agent_versions`.

## Migración

`0021_agent_qa` (parte de `0020`) crea `qa_test_cases`, `qa_evaluation_runs`, `qa_evaluation_results`, `qa_feedback` y `qa_improvement_proposals` con `ENABLE/FORCE ROW LEVEL SECURITY` y política `tenant_isolation`.
