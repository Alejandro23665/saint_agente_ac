# Saint · Inteligencia conversacional

## Bandeja y configuración

Abre los detalles de una conversación para consultar la intención, el sentimiento y la confianza estimada. El panel también muestra el resumen, las necesidades expresadas, las preguntas pendientes, las posibles oportunidades y las señales para revisión humana. El panel identifica las inferencias del modelo y distingue la baja de comunicaciones, que se registra como una preferencia del contacto.

En **Agente → Intenciones**, dueños y administradores pueden activar, desactivar y cambiar el nombre visible de las categorías. El identificador de cada categoría es estable. La categoría desconocida sirve de respaldo. La configuración aplica a los análisis siguientes y las solicitudes de baja y atención humana se atienden aunque sus categorías estén desactivadas.

## Flujo de análisis

- La cola de IA reutiliza la espera del worker de respuestas. El análisis se actualiza con los mensajes entrantes y con la actividad de asesores, incluida la atención humana. Los adjuntos se incorporan tras su procesamiento. La clasificación usa el proveedor ya configurado para el agente.
- La memoria utiliza el resumen y el último mensaje incorporado. El worker avanza en lotes de hasta 24 mensajes y vuelve a tomar los pendientes desde PostgreSQL tras interrupciones. El barrido incorpora hasta 20 conversaciones anteriores por minuto. El agente recibe el resumen, los mensajes recientes, hasta tres fragmentos anteriores relacionados con la pregunta y la fecha y hora en la zona del negocio.
- La salida del modelo se valida antes de guardarla. El worker reintenta una vez un fallo de análisis y conserva la memoria anterior. Si el modelo sigue sin responder, puede registrar las señales explícitas y atender la conversación con el flujo habitual. Las inferencias quedan en la conversación y se presentan como estimaciones.
- Los tokens, la latencia y los errores de clasificación se registran en `llm_runs` con el propósito `conversation_analysis`. Las llamadas de análisis se excluyen del contador de respuestas de IA. PostgreSQL aplica las políticas existentes de RLS.

## Comunicaciones y derivación

- Órdenes explícitas como **BAJA**, **STOP** o «No me envíen más mensajes» registran la baja para el contacto en ese canal, incluso cuando se transcriben desde una nota de voz. Los envíos de la bandeja y los envíos que todavía esperan en cola se bloquean. **ALTA**, **START** o «Quiero volver a recibir mensajes» permiten reanudar la comunicación. La preferencia sigue vigente en conversaciones nuevas del mismo contacto y canal.
- Una solicitud explícita de hablar con un asesor utiliza el traspaso existente. El sentimiento y otras señales del modelo quedan visibles para revisión. El sistema conserva la decisión humana sobre el seguimiento.
- Saint omite un aviso automatizado cuando combina una cabecera de automatización o de bot con una indicación como «no respondas» o una instrucción de menú. Si el contacto también escribe mensajes ordinarios en el mismo lote, Saint puede atenderlos por separado.

## Operación y verificación

Aplica la migración `0017` sobre `0016` en el entorno de prueba antes de arrancar la API y los workers de esta rama. El módulo usa la configuración existente de OpenRouter o Anthropic. Si el proveedor falta o la suscripción no permite llamadas, las señales explícitas siguen disponibles.

- Backend desde `backend`, con PostgreSQL/pgvector y Redis locales. Ejecuta `uv run pytest`.
- Panel desde `frontend`. Ejecuta `npm test -- src/__tests__/conversation-intelligence.test.tsx` y `npm run build`.
- En cuentas de desarrollo de los canales, verifica una consulta de precio, una conversación prolongada, una solicitud de asesor y una baja por texto o voz. Revisa el resultado en la bandeja y la restauración de los envíos tras una orden de alta.
