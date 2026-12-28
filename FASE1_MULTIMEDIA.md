# Saint · Comprensión multimedia

La bandeja muestra el estado de los adjuntos entrantes y el texto extraído automáticamente. El asesor puede ampliar una foto o cargar el reproductor de una nota de voz desde el mensaje. La API exige una membresía válida y usa el contexto RLS del negocio y el identificador de la conversación. El encabezado y el cuadro de respuesta quedan visibles mientras se desplaza el historial dentro del chat.

## Flujo

1. El webhook guarda el mensaje y deja el trabajo pendiente en PostgreSQL. El worker rápido programa la extracción en ARQ. Con `SPLIT_WORKER_QUEUES=true` usa la misma cola que las respuestas y los embeddings.
2. Evolution recupera el adjunto de WhatsApp desde el mensaje persistido en su instancia. Instagram descarga el adjunto desde su CDN por HTTPS, usando la IP pública validada y el nombre del servidor para validar el certificado TLS. Las descargas de Meta rechazan redirecciones y destinos fuera de los dominios admitidos.
3. El worker valida el archivo y guarda su contenido como `messages.transcript`. El estado cambia de pendiente a procesando y luego a completado o error. Puede realizar hasta tres intentos para errores temporales. El barrido reencola los trabajos que falten en Redis y recupera los que queden en proceso tras una interrupción.
4. El agente espera a que los archivos recientes del lote tengan un resultado. Usa el texto extraído como contexto del cliente. Si hubo un error, pide reenviar el adjunto o escribir sus datos y marca seguimiento. Las imágenes identificadas como comprobantes generan un aviso de verificación por el equipo. El asesor puede tomar la conversación durante la extracción.

## Formatos y conservación

| Adjuntos | Formatos | Límites |
| --- | --- | --- |
| Voz | Ogg/Opus, MP3, WAV, M4A, AAC, FLAC y WebM según el modelo de transcripción | 15 MiB |
| Imagen | JPG, PNG, WebP | 5 MiB |
| Documentos y hojas de cálculo | PDF con texto seleccionable, DOCX, XLSX y texto UTF-8 (TXT, MD, CSV, TSV) | 15 MiB, 50 páginas de PDF, 16 MiB descomprimidos y 500 entradas para Office |

El extracto del archivo se limita a 12.000 caracteres. Para Excel se extraen hasta diez hojas y se usan valores guardados de fórmulas. Un PDF escaneado puede enviarse como imágenes. En Instagram se procesa el primer adjunto del mensaje, tal como se representa en la bandeja.

El acceso al audio y a las fotos vence a los siete días y la purga diaria elimina sus bytes de PostgreSQL. El resultado del análisis sigue las reglas de conservación del mensaje. Los documentos se procesan en memoria. Los webhooks conservan su política operativa de purga y los proveedores mantienen sus propias políticas.

Si el proveedor de IA rechaza la solicitud, la foto o el audio validados siguen disponibles para el asesor. Por ejemplo, un HTTP 402 de OpenRouter se muestra como un fallo de facturación del proveedor. Una vez restaurado el servicio, el asesor puede reintentar desde la bandeja si el mensaje tiene menos de siete días y se conserva la referencia del canal. Se permiten hasta tres reintentos manuales por mensaje.

## Configuración y consumo

- Aplica las migraciones hasta `0018` mediante Alembic antes de iniciar la API y los workers de esta versión.
- Configura `OPENROUTER_API_KEY`, `TRANSCRIPTION_MODEL` (predeterminado `openai/whisper-1`) y `VISION_MODEL` (predeterminado `google/gemini-3.5-flash`). Los modelos seleccionados deben admitir la modalidad y la política de tratamiento de datos requerida por la cuenta. El idioma de voz se autodetecta cuando el proveedor lo devuelve. [Documentación de transcripción](https://www.openrouter.ai/docs/guides/overview/multimodal/stt)
- Para WhatsApp, Evolution necesita guardar los mensajes entrantes (`DATABASE_SAVE_DATA_NEW_MESSAGE=true`). Usa el endpoint `/chat/getBase64FromMediaMessage/{instance}` con la referencia al mensaje guardado. [Contrato de Evolution](https://github.com/evolution-foundation/evolution-api/blob/main/src/api/dto/chat.dto.ts)
- Para Instagram, el webhook de Meta debe incluir el adjunto con su URL. Se admiten subdominios de `fbcdn.net` y `cdninstagram.com`, y `lookaside.fbsbx.com`. [Webhook de Instagram](https://developers.facebook.com/docs/graph-api/webhooks/reference/instagram/)
- El consumo de audio e imágenes se registra en `llm_runs` con los propósitos `multimedia_audio` y `multimedia_image`, modelo, latencia, estado y las métricas disponibles de tokens, coste y duración. Los tokens se suman al consumo diario. Estas llamadas tienen su propia categoría y el contador de respuestas conserva su significado.

## Verificación

- Backend con PostgreSQL/pgvector y Redis de prueba. Ejecuta `uv run pytest tests/test_inbound_media.py tests/test_inbox.py tests/test_migracion.py` desde `backend`.
- Panel. Ejecuta `npm test -- src/__tests__/multimedia.test.tsx` y `npm run build` desde `frontend`.
- Prueba de aceptación con las cuentas de desarrollo de los canales. Envía una nota de voz, una foto de producto, una foto de comprobante y un documento compatible. Revisa que la respuesta use los datos reales, que el comprobante se derive a verificación, que se pueda reproducir la nota desde la bandeja y que el botón de tomar la conversación siga habilitado durante el procesamiento. Repite con un archivo inválido y verifica el aviso de error.
