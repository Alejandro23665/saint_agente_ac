# Auditoría de los bloques 4.5 (RAG) y 4.6 (horario y traspaso)

**Auditor:** OpenCode (modelo `anthropic/claude-sonnet-5.5`) · **Fecha:** 17 de noviembre de 2026, ~10:20
**Quién escribió el código auditado:** el agente DeepSeek (por indicación del usuario).
**Este archivo lo escribió OpenCode.** Los hallazgos de aquí **todavía no están en `RIESGOS.md`**:
se dejaron en un archivo aparte para no pisar las ediciones del otro agente (la carpeta no es un
repositorio git y dos agentes escribiendo el mismo archivo se sobrescriben).

## Alcance y método

- **Qué se revisó:** todo lo que cambió hoy en el backend. Sin git no hay comparación de versiones,
  así que se atribuyó cada cambio por su hora de modificación:

  | Hora | Bloque | Archivos |
  |------|--------|----------|
  | 08:57–08:58 | **4.5 RAG** | `services/knowledge.py` (búsqueda), `services/agents.py` (`build_system`), `services/bot_reply.py` (`retrieve`), `workers/ingest.py` (`embedder`), `tests/test_rag.py` |
  | 10:06–10:09 | **4.6 Horario y traspaso** | `integrations/llm.py` (herramientas), `services/agents.py` (`build_tools`), `services/bot_reply.py` (fuera de horario y traspaso), `services/message_ingest.py` (`_handoff_from_phone`), `workers/ingest.py`, `tests/test_handoff.py`, `tests/test_ai_reply.py` |

- **Cómo:** lectura del código actual, `pytest` y `ruff` completos, y pruebas puntuales contra
  PostgreSQL y contra el cliente de embeddings (los comandos están al final, para repetirlas).
- **Qué NO se verificó:**
  - llamadas reales a OpenRouter ni a Anthropic (solo hay pruebas con clientes simulados);
  - la política real de retención de datos del modelo gratuito de OpenRouter (solo se usó lo que
    dice el propio código);
  - el comportamiento de la búsqueda con muchos negocios y miles de fragmentos;
  - el panel: no muestra nada del traspaso (se comprobó con una búsqueda en `frontend/src`).

## Resultado general

| Revisión | Resultado |
|----------|-----------|
| `uv run pytest` | **285 pasan**, 0 fallan |
| `uv run ruff check . && ruff format --check .` | Limpio |
| API y worker en ejecución | Reiniciados a las 10:12, **después** de la última edición (10:09): ya llevan el código nuevo. El log del worker no tiene errores |

**Veredicto:** el código funciona y está bien probado en el camino feliz, pero hay tres problemas
que conviene resolver **antes de usarlo con clientes reales** (hallazgos 1, 2 y 3).

## Lo que está bien

- La búsqueda usa la sesión del negocio (`tenant_session`), así que respeta RLS; hay una prueba de
  que un negocio no ve los fragmentos de otro.
- Sin conocimiento cargado no se llama a OpenRouter (`has_chunks`).
- El embedding de la pregunta se pide **sin tener una transacción abierta**.
- La fusión de los dos buscadores (RRF) está bien planteada y, si falla el embedding con
  `EmbeddingError`, el bot sigue por palabras.
- Fuera de horario no se llama a la IA: no se gastan tokens.
- El traspaso queda en `handoff_events`; el traspaso desde el teléfono es idempotente (prueba:
  `test_el_handoff_desde_el_telefono_ocurre_una_sola_vez`).
- El worker avisa al panel (`conversation.changed`) en los resultados `HANDOFF` y `AFTER_HOURS`.
- Documentó en `RIESGOS.md` varias limitaciones suyas: el mensaje fuera de horario que se repite por
  ráfaga, la falta de umbral de parecido, la latencia de ~20 s del embedding (medida en local) y
  que `temperature`, `tools` y `handoff_rules` no se aplican.

## Hallazgos

Prioridad: **Alta** (puede afectar a clientes reales), **Media** (falla en casos concretos),
**Baja** (orden y mantenimiento). Las casillas se marcan al resolverlos.

### Alta

- [ ] **1 · Los mensajes de los clientes ahora se mandan a un modelo gratuito que, según el propio
  código, guarda lo que recibe.**
  - **Qué pasa:** `bot_reply.answer_conversation` → `knowledge.retrieve` → `embed_query` →
    `OpenRouterEmbedder.embed([pregunta])`. Cada ráfaga del cliente (nombres, direcciones,
    teléfonos, pedidos) viaja a `nvidia/nemotron-3.5-embed-8b:free`.
  - **Por qué es grave:** `integrations/embeddings.py:11-12` dice "el modelo gratuito guarda los textos
    que se le mandan… nunca datos privados", y el README dice que solo se suba información pública.
    Eso era cierto mientras solo se mandaban documentos del negocio; con el RAG deja de serlo.
    `RIESGOS.md` (líneas ~119-120) solo habla de los documentos subidos, no de las preguntas.
  - **Cómo corregirlo (elegir una):** (a) usar un modelo de pago o con retención cero; (b) no calcular
    embedding de la pregunta y buscar solo por palabras; (c) hacerlo opcional por negocio y
    avisarlo en el panel; (d) como mínimo, avisarlo con claridad en README, `embeddings.py` y en la
    pantalla Conocimiento.

- [ ] **2 · El RAG puede romper la respuesta o bloquearla hasta ~3 minutos.**
  - **Errores que se escapan.** `knowledge.embed_query` solo captura `EmbeddingError`, pero el cliente
    puede lanzar otros. Reproducido (ver "Cómo reproducirlo"):

    | Respuesta de OpenRouter | Excepción | ¿La atrapa `embed_query`? |
    |-------------------------|-----------|---------------------------|
    | 200 con HTML (no JSON) | `JSONDecodeError` | **No** |
    | 200 con `embedding: null` | `TypeError` | **No** |
    | 200 sin la clave `embedding` | `KeyError` | **No** |
    | 429 (límite del plan gratis) | `EmbeddingError` | Sí |

    Si se escapa una, `retrieve` lanza, `answer_conversation` lanza y el job falla. Los mensajes
    quedan sin `processed_at`, y el barrido de cada minuto (`find_conversations_awaiting_reply`) los
    vuelve a encolar durante 1 hora (`MAX_AGE`). El cliente no recibe nada.
  - **Tiempos.** `embeddings.py`: lectura de 60 s × 3 intentos + esperas de 2 s y 4 s =
    **186 s en el peor caso**, por pregunta, con la respuesta del cliente esperando. El worker tiene
    `max_jobs = 10`: si OpenRouter se cuelga, esas respuestas pueden ocupar los cupos de todos los
    negocios. El agente midió ~20 s típicos con el modelo gratuito (documentado), pero no el peor
    caso.
  - **Cómo corregirlo:** envolver `retrieve` en `try/except Exception` dentro de
    `answer_conversation` (registrar y seguir sin fragmentos); dar al embedding de la pregunta un
    tiempo máximo corto (3–5 s, `asyncio.wait_for`) y sin los reintentos largos del flujo de
    subida de documentos.

- [ ] **3 · El traspaso y el "fuera de horario" marcan la conversación, pero nadie la ve.**
  - `conversations.needs_followup` se escribe en tres sitios (`bot_reply.py:133`, `bot_reply.py:373`,
    `message_ingest.py:350`) y **no se lee en ninguno**: ni la API (`ConversationOut`) ni el panel
    lo conocen. Nunca se vuelve a poner en `false`.
  - `inbox._waiting_reply` es `last_inbound_at > last_outbound_at`. Cuando sale el mensaje
    automático (fuera de horario o aviso de traspaso), `last_outbound_at` supera al último mensaje
    del cliente y la conversación **deja de contar como "Espera respuesta"** (la tarjeta de Inicio, la
    insignia del menú y la fila de la bandeja). Si no hay mensaje fuera de horario configurado, sí
    sigue apareciendo; configurarlo la oculta.
  - Fuera de horario, además, los mensajes del cliente se dan por atendidos
    (`_mark_processed`) y el modo se queda en `bot`: por la mañana la conversación parece normal.
  - El texto de fábrica del traspaso (`agents.HANDOFF_MESSAGE`) dice **"ya avisé a una persona del
    equipo"**, pero no existe ningún aviso real: solo el evento `conversation.changed` a los paneles
    que estén abiertos en ese momento.
  - El README (sección del bot) afirma que la conversación queda "marcada (`needs_followup`) para que
    una persona la retome": la marca existe pero no tiene efecto visible.
  - **Cómo corregirlo:** exponer `needs_followup` en la API y en la bandeja (marca visible y filtro),
    contarlo como "espera respuesta", limpiarlo al contestar una persona, tomar o devolver la
    conversación, y cambiar el texto al cliente si no hay un aviso real.

### Media

- [ ] **4 · La búsqueda por palabras exige TODAS las palabras.** `knowledge.search_chunks` usa
  `plainto_tsquery('spanish', …)`, que une los términos con AND. Comprobado en PostgreSQL:

  | Consulta | ¿Encuentra "Abrimos los domingos de 8 a 13."? | Consulta generada |
  |----------|-----------------------------------------------|-------------------|
  | `domingo` | Sí | `'doming'` |
  | `¿A qué hora abren los domingos?` | **No** | `'qu' & 'hor' & 'abren' & 'doming'` |
  | tres mensajes seguidos del cliente | **No** | 7 términos con `&` |
  | `hor \| abr \| doming` (con OR) | Sí | — |

  Con frases naturales el buscador por palabras casi nunca devuelve nada, así que el "sigue
  funcionando si falla el embedding" solo vale para consultas de una palabra. Las pruebas pasan porque
  usan `"domingo"`. **Corrección:** construir una consulta con OR (por ejemplo desde
  `to_tsvector` de la pregunta) o usar `websearch_to_tsquery` con `or`, y añadir una prueba con una
  frase completa.

- [ ] **5 · El riesgo de HNSW + RLS está marcado como resuelto, pero solo se subió `ef_search` a 100.**
  `RIESGOS.md` (~114-118) lo da por mitigado. Con RLS, PostgreSQL filtra por negocio **después** del
  índice: un negocio con pocos fragmentos entre muchos de otros negocios recibe pocos resultados o
  ninguno. Comprobado: la base tiene **pgvector 0.8.0**, que trae `hnsw.iterative_scan` (hoy en
  `off`) y `hnsw.max_scan_tuples = 20000`, el mecanismo previsto para consultas filtradas. No se
  reprodujo con volumen real: hoy hay pocos datos. **Corrección:**
  `SET LOCAL hnsw.iterative_scan = relaxed_order` junto al `ef_search` y reabrir el riesgo hasta
  probarlo con varios negocios.

- [ ] **6 · El motivo del traspaso se pierde.** La herramienta `pasar_a_persona` recibe un `motivo`; en
  `bot_reply.py` solo se escribe en el log a nivel INFO (puede contener datos del cliente). La
  columna `HandoffEvent.note` existe y no se usa, y el panel no muestra por qué se pasó la
  conversación. **Corrección:** guardar el motivo (recortado) en `note` y mostrarlo en la
  conversación; no registrarlo en el log.

- [ ] **7 · Fuera de horario, el mensaje se repite en cada ráfaga.** Ya está en `RIESGOS.md`
  (línea ~53). Se anota aquí porque la prueba `test_fuera_de_horario_no_manda_dos_veces_si_ya_esta_marcada`
  (`tests/test_handoff.py:179-193`) tiene el nombre contrario a lo que comprueba: afirma
  `len(bots) == 2`. Renombrarla para que nadie crea que ese caso está protegido.

### Baja

- [ ] **8 · Tres implementaciones de "pasar a humano":** `inbox._change_mode`, `bot_reply._handoff` y
  `message_ingest._handoff_from_phone`. Conviene una sola (con actor opcional).
- [ ] **9 · La pregunta para el RAG mezcla etiquetas y no usa contexto.** Se arma con
  `agents.message_content` de cada mensaje (incluye "[El cliente envió una foto]") y solo con la
  última ráfaga: un "¿y los domingos?" no sabe de qué se hablaba.
- [ ] **10 · El conocimiento entra al *system prompt* sin delimitar.** Lo escribe el equipo (de
  confianza), pero conviene envolverlo (por ejemplo `<conocimiento>…</conocimiento>`) y decirle al
  modelo que es información, no instrucciones, antes de aceptar contenido de terceros.
- [ ] **11 · Traspaso desde el teléfono:** es permanente hasta que alguien pulse "Devolver al agente".
  Además depende de que `_confirm_our_send` reconozca el eco de los mensajes del bot por texto
  idéntico; si un día WhatsApp normaliza el texto, el bot podría pasarse a humano por error con su
  propia respuesta. Teórico, no reproducido.
- [ ] **12 · `RIESGOS.md` desactualizado:** el punto "modelo gratuito de embeddings guarda lo que se le
  manda" y el de HNSW deberían reflejar los hallazgos 1 y 5.

## Pruebas que faltan

- Búsqueda por palabras con **frases completas** y con varios mensajes (hallazgo 4).
- `retrieve` / `embed_query` cuando el embedder lanza algo que **no** es `EmbeddingError` (hallazgo 2).
- Un tiempo máximo del embedding de la pregunta.
- Fusión RRF cuando los dos buscadores devuelven listas distintas.
- Varios negocios con muchos fragmentos (HNSW + RLS), y `iterative_scan`.
- Fuera de horario con un horario **real** y el negocio **abierto** ahora (las pruebas usan "todos los
  días cerrados" o "sin horario").
- Que `needs_followup` se vea en la API y se limpie (cuando se implemente).

## Orden recomendado

1. **Hallazgo 2** (envolver `retrieve` y poner tiempo máximo): es pequeño y evita que una falla
   externa deje clientes sin respuesta.
2. **Hallazgo 1** (decidir la política de privacidad del embedding de las preguntas).
3. **Hallazgo 4** (OR en la búsqueda por palabras).
4. **Hallazgo 3** (hacer visible el seguimiento en la API y el panel; es el más grande).
5. **Hallazgo 5** (`iterative_scan`) y el 6 (guardar el motivo).
6. El resto.

## Cómo reproducirlo

Desde la raíz del proyecto, con Docker y el backend instalado. Los datos de conexión salen del `.env`
(`POSTGRES_USER` y `POSTGRES_DB`).

**Hallazgo 4 — la búsqueda por palabras (PostgreSQL):**

```bash
docker compose exec -T postgres psql -U <POSTGRES_USER> -d <POSTGRES_DB> -c "
SELECT to_tsvector('spanish','Abrimos los domingos de 8 a 13.')
       @@ plainto_tsquery('spanish','¿A qué hora abren los domingos?') AS con_AND,
       to_tsvector('spanish','Abrimos los domingos de 8 a 13.')
       @@ to_tsquery('spanish','hor | abr | doming') AS con_OR;"
```

**Hallazgo 5 — pgvector y el escaneo iterativo** (hay que cargar el tipo `vector` antes de que
PostgreSQL reconozca los parámetros `hnsw.*`):

```bash
docker compose exec -T postgres psql -U <POSTGRES_USER> -d <POSTGRES_DB> -c "
SELECT '[1,2,3]'::vector; SHOW hnsw.ef_search; SHOW hnsw.iterative_scan;"
```

**Hallazgo 2 — excepciones que se escapan del cliente de embeddings** (desde `backend/`):

```python
# uv run python este_script.py
import asyncio, httpx
from app.integrations.embeddings import OpenRouterEmbedder, EmbeddingError

CASOS = {
    "200 con HTML": lambda r: httpx.Response(200, text="<html>Bad gateway</html>"),
    "embedding nulo": lambda r: httpx.Response(200, json={"data": [{"index": 0, "embedding": None}]}),
    "sin clave embedding": lambda r: httpx.Response(200, json={"data": [{"index": 0}]}),
    "429": lambda r: httpx.Response(429, text="rate limited"),
}

async def main():
    for nombre, handler in CASOS.items():
        e = OpenRouterEmbedder("k", "m", transport=httpx.MockTransport(handler), retry_base_seconds=0)
        try:
            await e.embed(["hola"])
        except Exception as exc:
            print(nombre, "->", type(exc).__name__, "| la atrapa embed_query:", isinstance(exc, EmbeddingError))

asyncio.run(main())
```

**Hallazgo 3 — nadie lee `needs_followup`:**

```powershell
# desde la raíz: solo aparece donde se escribe o en el modelo, nunca en la API ni en el panel
Get-ChildItem backend\app, frontend\src -Recurse -Include *.py,*.ts,*.tsx |
  Select-String "needs_followup" | ForEach-Object { "$($_.Path):$($_.LineNumber)" }
```

**Estado de las pruebas:**

```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check .
```
