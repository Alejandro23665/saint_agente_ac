# Módulo — Comentarios de Instagram

## Resumen

Permite recibir, revisar, asignar y responder comentarios de publicaciones de Instagram desde Saint (**Inicio → Comentarios IG**, `/instagram/comentarios`), con aislamiento multiempresa (RLS), prevención de doble envío y borradores asistidos por IA que siempre requieren revisión humana.

## Permisos y configuración externa de Meta requeridos

La conexión previa de Instagram Direct **no** habilita automáticamente acceso a comentarios. Para operar en producción con una cuenta profesional (Business/Creator) se requiere en Meta Developers:

1. **Permisos OAuth:**
   - **Instagram Login (`graph.instagram.com`):** `instagram_business_basic`, `instagram_business_manage_messages` y **`instagram_business_manage_comments`** (ya añadido a `SCOPES` en `backend/app/integrations/instagram.py`).
   - **Facebook Login (`graph.facebook.com`):** `instagram_basic`, `instagram_manage_messages` y **`instagram_manage_comments`** (ya añadido a `SCOPES` en `backend/app/integrations/facebook.py`).
2. **Webhook de Instagram (`POST /webhooks/meta`):**
   - Suscribir el campo **`comments`** en el producto Instagram de tu app en Meta Developers (además de `messages`).
   - Las cuentas ya conectadas antes de este módulo deberán **reconectar** para conceder el permiso de comentarios.
3. **App Review:** para cuentas fuera de los roles de prueba de la app en Meta, `instagram_business_manage_comments` / `instagram_manage_comments` requiere aprobación en App Review.

## Limitaciones oficiales de la API de Meta respetadas

- **Respuesta privada (DM desde comentario):**
  - Solo válida dentro de los **7 días** posteriores al comentario.
  - Máximo **1 respuesta privada por comentario** hasta que el usuario responda.
  - Requiere permisos activos de comentarios y mensajería.
- **No se eliminan ni ocultan comentarios:** el estado **Ignorado** es estrictamente interno de Saint.
- **Datos de publicación:** si Meta no incluye caption o permalink, Saint muestra el campo como *No disponible* sin inventar contenido.

## Migración

`0027_instagram_comments` (parte de `0026`) crea `instagram_comments`, `instagram_comment_replies` e `instagram_comment_events` con `ENABLE/FORCE ROW LEVEL SECURITY` y política `tenant_isolation`.
