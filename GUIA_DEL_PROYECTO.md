# Guía del Proyecto — Saint Agente IA

Esta guía resume **cómo funciona el sistema de punta a punta**, dónde vive cada parte del código y cómo operarlo en **Railway** sin necesidad de memorizar todo el repositorio.

---

## 1. Arquitectura general

```mermaid
flowchart LR
    WA["WhatsApp (Clientes)"] <--> EVO["Evolution API (Railway)"]
    IG["Instagram Direct (Clientes)"] <--> META["Meta / Instagram API"]

    EVO <-->|Webhooks + Envíos| API["api (FastAPI + Panel React)"]
    META <-->|Webhooks + Envíos| API
    USER["Dueños / Agentes / Superadmin"] <-->|HTTPS + SSE /events| API

    API <-->|RLS saint_app| PG[("PostgreSQL 16 + pgvector")]
    API <-->|Colas + PubSub + Rate Limit| RD[("Redis 8")]

    RD <-->|Cola ARQ| WK["worker (ARQ)"]
    WK <-->|RLS saint_app| PG
    WK <-->|LLM + Embeddings + Visión| OR["OpenRouter IA"]
    WK -->|Enviar respuesta| EVO
    WK -->|Enviar respuesta| META
```

### Los 5 servicios en Railway (`ingenious-gentleness` / `production`)
| Servicio | Qué hace | ¿Tiene URL pública? |
| :--- | :--- | :---: |
| **`api`** | Sirve el **Panel React** y toda la **API FastAPI** bajo el mismo origen (`https://api-production-36ce715b.up.railway.app`). Al arrancar ejecuta `bootstrap_prod_db` y `alembic upgrade head`. | Sí |
| **`worker`** | Ejecuta tareas en segundo plano (ARQ): procesar webhooks, esperar el *debounce* de 15 s, consultar RAG + IA, enviar mensajes salientes, renovar tokens de Instagram y purgar tablas viejas a las 04:00 UTC. | No (interno) |
| **`evolution`** | Puente de WhatsApp (`evoapicloud/evolution-api:v2.3.7`) con volumen persistente en `/evolution/instances` y su propia base de datos aislada `evolution`. | No (interno) |
| **`Postgres`** | Base de datos principal (`pgvector`, `pg_trgm`, `citext`, `pgcrypto`) con **Row-Level Security (RLS)** para aislar cada negocio. | No (interno) |
| **`Redis`** | Colas de trabajo ARQ, eventos en tiempo real (`EventHub` SSE), caché de Evolution y *rate limiting*. | No (interno) |

---

## 2. Ciclo de vida de un mensaje (qué pasa cuando escribe un cliente)

1. **Llegada:** el cliente escribe por WhatsApp o Instagram. Evolution/Meta envía un webhook a `POST /webhooks/evolution/{public_id}` o `POST /webhooks/meta`.
2. **Guardado y cola:** la API valida la firma/secreto, guarda el evento en `webhook_events` y encola un job en Redis (`process_webhook_event`).
3. **Agrupación (*debounce* de 15 s):** el `worker` guarda el mensaje, avisa al panel en vivo por SSE (`EventHub`) y programa `reply_to_conversation` con 15 s de espera para agrupar si el cliente manda varios mensajes seguidos.
4. **Verificaciones antes de responder:**
   - ¿El negocio tiene suscripción activa o Demo vigente con cuota IA disponible? (`subscription.py`)
   - ¿La conversación está en modo `bot` (no tomada por un humano)?
   - ¿El negocio está dentro de su horario de atención? (`hours.py`)
5. **Contexto + IA:** el `worker` busca información relevante en la base de conocimiento (`knowledge.py` con búsqueda híbrida vectorial + léxica `OR`), arma el prompt con la personalidad, reglas, datos del negocio y guardia anti-inyección (`agents.py`), y llama a OpenRouter (`llm.py`, con `data_collection: deny`).
6. **Envío o Traspaso (*Handoff*):**
   - Si la IA decide derivar a una persona (`pasar_a_persona`), marca `needs_followup = true`, guarda el motivo (`handoff_note`) y muestra la alerta en la Bandeja.
   - Si responde, encola el envío (`outbound.py`) por Evolution o Meta y actualiza el panel en tiempo real.

---

## 3. Mapa rápido del código

### Backend (`backend/app/`)
- **`main.py`** — Arranque de FastAPI, middlewares de seguridad, `EventHub` SSE y servido del SPA compilado.
- **`core/`** — Configuración (`config.py`), cifrado Fernet (`security.py`), JWT/Argon2 (`auth_tokens.py`), colas ARQ (`queue.py`), Hub SSE (`event_hub.py`), límites de body y cabeceras (`middleware.py`), *rate limiting* (`rate_limit.py`).
- **`api/`** — Endpoints HTTP:
  - `auth.py` (login, refresh, invitaciones) · `registration.py` (registro público / enlaces + onboarding)
  - `admin.py` (Panel Superadmin: negocios, usuarios, superadmins, enlaces)
  - `tenant.py` (negocio, miembros) · `agent.py` (personalidad, versiones, horario, simulador `/agent/simulate`)
  - `conversations.py` (bandeja, historial, responder, tomar/liberar/cerrar)
  - `knowledge.py` (textos y archivos PDF/imagen) · `numbers.py` (WhatsApp) · `instagram.py` (OAuth Meta/FB)
  - `webhooks.py` (Evolution/Meta) · `events.py` (stream SSE) · `usage.py` (consumo IA)
- **`services/`** — Lógica de negocio (misma organización que `api/` + `subscription.py`, `bot_reply.py`, `outbound.py`, `agents.py`, `files.py`).
- **`integrations/`** — Clientes HTTP externos: `llm.py`, `embeddings.py`, `vision.py`, `evolution/`, `instagram.py`, `facebook.py`.
- **`workers/ingest.py`** — Worker ARQ (`WorkerSettings` unificado y `AIWorkerSettings` para escalar con colas separadas).
- **`migrations/versions/`** — Historial lineal de base de datos (`0001` a `0015`).
- **`scripts/bootstrap_prod_db.py`** — Crea idempotente los roles `saint_app` (RLS) / `evolution`, la BD `evolution` y promueve los correos de `SUPERADMIN_EMAILS`.

### Frontend (`frontend/src/`)
- **`App.tsx`** — Rutas del panel y pantalla de carga animada (`Splash`).
- **`layout/`** — `AppLayout.tsx` (menú lateral, barra superior omnicanal, banner de suscripción, indicador SSE) y `dashboard.tsx` (estado compartido + conexión única SSE).
- **`pages/`** — Pantallas principales (`Home`, `Inbox`, `History`, `Agent`, `Knowledge`, `Numbers`, `Usage`, `Team`, `AccountHub`, `AdminConsole`, `RegistrationLinks`, `Register`, `Setup`, `Login`).
- **`components/`** — Piezas reutilizables (`ConversationPane`, `AgentEditor`, `AgentSimulator`, `BusinessSettings`, `PaymentMethodsEditor`, `DeliveryMethodsEditor`, `Feedback`, `Modal`).

---

## 4. Operación diaria y Superadmin

- **Panel Superadmin:** accesible en `/admin` para cuentas con `is_platform_admin = true` (configurable también por variable `SUPERADMIN_EMAILS` en Railway).
  - **Negocios (`/admin`):** cambiar estado comercial (`demo`, `active`, `suspended`), extender fechas, ajustar límite de respuestas IA y ver canales conectados.
  - **Usuarios (`/admin/usuarios`):** buscar usuarios, restablecer contraseñas temporales, otorgar/quitar rol Superadmin y agregar nuevos Superadmins.
  - **Enlaces (`/admin/enlaces`):** generar enlaces de registro de un solo uso (con plan y estado inicial `demo` o `active`).
- **Ciclo comercial automático:**
  - Registro público sin enlace → entra en **Demo** (7 días o 150 respuestas IA).
  - Al vencer o suspenderse, el agente IA se pausa automáticamente, pero los mensajes siguen entrando a la bandeja para atención humana.

---

## 5. Qué revisar si algo falla en Railway

| Síntoma | Dónde mirar | Causa más común |
| :--- | :--- | :--- |
| La web no abre o da `502` | Logs de **`api`** en Railway y `/health` | Error de variable de entorno en `check_startup()` o migración pendiente. |
| Los mensajes llegan a la bandeja pero el bot no responde | Logs de **`worker`** en Railway | Suscripción en `demo_expired` / `suspended`, negocio fuera de horario, conversación tomada por humano (`mode=human`) o saldo agotado en `OPENROUTER_API_KEY`. |
| WhatsApp no genera QR o aparece desconectado | Logs de **`evolution`** en Railway | Verificar que `evolution` esté Online y que `EVOLUTION_API_KEY` coincida entre `api`, `worker` y `evolution`. |
| Instagram da error al conectar | Meta Developers + logs de **`api`** | Verificar que las URLs `META_REDIRECT_URI` y `META_FB_REDIRECT_URI` estén autorizadas en tu app de Meta. |

---

## 6. Desarrollo local y despliegues

- **Cada `git push origin main`** dispara automáticamente:
  1. **GitHub Actions (CI):** valida `ruff`, TypeScript (`tsc -b`), pruebas frontend (`vitest`) y build de producción.
  2. **Railway:** recompila y despliega **`api`** y **`worker`** automáticamente, aplicando nuevas migraciones si existen.
- **Al crecer de plan en Railway:** cambia `SPLIT_WORKER_QUEUES=true` en `api` y `worker`, y crea un segundo worker con Start Command `arq app.workers.ingest.AIWorkerSettings` para aislar la carga pesada de IA.
