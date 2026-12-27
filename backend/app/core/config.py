"""Configuración de la aplicación, leída de variables de entorno o del archivo .env."""

from functools import lru_cache
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    # "development" en tu PC; cualquier servidor real es "production". Si falta en el .env
    # se asume producción: es lo seguro (sin /docs y con la cookie solo por HTTPS).
    app_env: Literal["development", "production"] = "production"

    # Conexión de la aplicación: usuario sin privilegios, sujeto a RLS.
    database_url: str = "postgresql+asyncpg://saint_app:saint_app@127.0.0.1:5432/saint"
    # Conexión de administración: dueño de las tablas (migraciones, tareas globales).
    database_admin_url: str = "postgresql+asyncpg://saint_owner:saint_owner@127.0.0.1:5432/saint"
    # Nombre del usuario de la app, para que la migración le dé permisos.
    app_db_user: str = "saint_app"

    redis_url: str = "redis://127.0.0.1:6379/0"

    # Evolution API. SecretStr evita que la clave aparezca si se imprime la configuración.
    evolution_base_url: str = "http://127.0.0.1:8080"
    evolution_api_key: SecretStr = SecretStr("")

    # Dirección con la que Evolution llega a esta API para mandar los webhooks.
    # En desarrollo Evolution corre dentro de Docker y la API en tu computadora:
    # host.docker.internal es "la computadora" vista desde un contenedor.
    public_webhook_base_url: str = "http://host.docker.internal:8000"

    # Instagram (Meta). Dos métodos para conectar la cuenta profesional, con claves DISTINTAS
    # en la misma app de developers.facebook.com:
    # - Inicio de sesión unificado (apps nuevas de Meta): META_APP_ID, META_APP_SECRET y
    #   META_LOGIN_CONFIG_ID (el "Identificador de configuración" en Casos de uso -> Instagram
    #   -> Configuración de la API con inicio de sesión unificado). No necesita Página de Facebook.
    # - Instagram Login (apps anteriores): INSTAGRAM_APP_ID / INSTAGRAM_APP_SECRET.
    # - Facebook Login (opcional, por Página): META_APP_ID / META_APP_SECRET sin config_id.
    instagram_app_id: str = ""
    instagram_app_secret: SecretStr = SecretStr("")
    meta_app_id: str = ""
    meta_app_secret: SecretStr = SecretStr("")
    meta_login_config_id: str = ""
    # Texto secreto que Meta manda en la verificación del webhook; lo inventas tú.
    meta_verify_token: SecretStr = SecretStr("")
    # Versión de la Graph API (Meta publica una nueva cada pocos meses; apps nuevas usan la actual).
    meta_graph_version: str = "v27.0"
    # A dónde vuelve Instagram tras autorizar. Debe coincidir con la app en Meta.
    meta_redirect_uri: str = "http://127.0.0.1:8000/instagram/callback"
    # Facebook Login (segundo método): se conecta la cuenta de Instagram a través de la
    # Página de Facebook vinculada, sin entrar a Instagram. Otro redirect en la misma app.
    meta_fb_redirect_uri: str = "http://127.0.0.1:8000/instagram/facebook/callback"

    # Clave para cifrar los tokens guardados en la base (Fernet, 32 bytes en base64).
    # Si se pierde, los tokens cifrados ya no se pueden leer.
    fernet_key: SecretStr = SecretStr("")

    # Solo para pruebas: si tiene teléfonos (separados por coma), el bot contesta
    # únicamente a esos números. Vacío = contesta a todos los clientes.
    bot_test_phones: str = ""
    # Igual, para Instagram: @usuarios o ids de cliente (separados por coma). Vacío = todos.
    bot_test_instagram: str = ""

    # Clave de Anthropic (modelo de IA del bot). Sin clave, el bot contesta con un eco.
    # Qué escribe las respuestas del bot: "openrouter" (OPENROUTER_API_KEY + LLM_MODEL) o
    # "anthropic" (Claude directo, ANTHROPIC_API_KEY). Sin la clave, el bot contesta con un eco.
    llm_provider: Literal["openrouter", "anthropic"] = "openrouter"
    llm_model: str = "google/gemini-3.5-flash"
    anthropic_api_key: SecretStr = SecretStr("")

    # Inicio de sesión del panel (bloque 5.1). JWT_SECRET firma los pases de 15 minutos:
    # quien la tenga puede fabricar pases, así que va solo en el .env (32+ caracteres).
    jwt_secret: SecretStr = SecretStr("")
    # Direcciones desde las que el panel web llama a la API (separadas por coma).
    panel_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    # Dirección del panel con la que se arman los enlaces de invitación (bloque 5.2).
    panel_url: str = "http://127.0.0.1:5173"
    # OpenRouter: convierte el conocimiento del negocio en embeddings (bloque 4.4).
    openrouter_api_key: SecretStr = SecretStr("")
    # Gemini Embedding 2 devuelve 3072 números; embeddings.shorten los recorta a 1024.
    # Si se cambia de modelo, hay que volver a cargar el conocimiento (los vectores de
    # modelos distintos no se pueden comparar).
    embedding_model: str = "google/gemini-embedding-2"
    # Modelo con visión de OpenRouter: lee el texto y describe las imágenes que sube el negocio.
    vision_model: str = "google/gemini-3.5-flash"
    transcription_model: str = "openai/whisper-1"

    # Precio del modelo de IA en dólares por millón de tokens, para estimar el costo en la
    # pantalla Consumo (bloque 6.10). Sin precios, el panel muestra los tokens y no el costo:
    # Saint no inventa tarifas. Revisa los precios vigentes de tu proveedor.
    llm_input_usd_per_million: float | None = None
    llm_output_usd_per_million: float | None = None

    # Ciclo comercial (Demo automática en registro público y contacto para activar plan).
    default_demo_days: int = 7
    default_demo_ai_limit: int = 150
    billing_contact_url: str = ""

    # En producción separa webhooks/envíos (cola rápida) de respuestas IA/embeddings (cola pesada).
    split_worker_queues: bool = False

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"

    @property
    def ig_app_id(self) -> str:
        """El id para Instagram Login: INSTAGRAM_APP_ID, o META_APP_ID si falta."""
        if self.instagram_app_id and self.instagram_app_secret.get_secret_value():
            return self.instagram_app_id
        return self.meta_app_id

    @property
    def ig_app_secret(self) -> str:
        """La clave para Instagram Login: INSTAGRAM_APP_SECRET, o META_APP_SECRET si falta."""
        if self.instagram_app_id and self.instagram_app_secret.get_secret_value():
            return self.instagram_app_secret.get_secret_value()
        return self.meta_app_secret.get_secret_value()

    @property
    def instagram_configured(self) -> bool:
        """Instagram Login está listo: su id, su clave y el token del webhook."""
        return bool(
            self.ig_app_id and self.ig_app_secret and self.meta_verify_token.get_secret_value()
        )

    @property
    def facebook_configured(self) -> bool:
        """Facebook Login (conectar por la Página) está listo: META_APP_ID/SECRET y el token."""
        return bool(
            self.meta_app_id
            and self.meta_app_secret.get_secret_value()
            and self.meta_verify_token.get_secret_value()
        )

    @property
    def unified_login_configured(self) -> bool:
        """Inicio de sesión unificado de Meta (apps nuevas): META_APP_ID/SECRET + config_id."""
        return bool(self.facebook_configured and self.meta_login_config_id)

    @property
    def meta_webhook_secrets(self) -> list[str]:
        """Claves con las que Meta puede firmar los avisos del webhook.

        Los avisos de cuentas conectadas con Instagram Login llegan firmados con la clave de
        la app de Instagram; los de Facebook Login, con la de Meta. Se acepta cualquiera.
        """
        secrets = [self.ig_app_secret, self.meta_app_secret.get_secret_value()]
        return [s for i, s in enumerate(secrets) if s and s not in secrets[:i]]

    def startup_problems(self) -> list[str]:
        """Lo que impide arrancar la API o el worker con esta configuración.

        Así una clave que falta se ve al arrancar, con un mensaje claro, y no como un
        error 500 la primera vez que alguien inicia sesión o conecta un número.
        """
        problems = []
        if len(self.jwt_secret.get_secret_value()) < MIN_JWT_SECRET_LENGTH:
            problems.append(
                f"JWT_SECRET falta o tiene menos de {MIN_JWT_SECRET_LENGTH} caracteres. "
                'Genera una con: python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )
        fernet_key = self.fernet_key.get_secret_value()
        try:
            Fernet(fernet_key.encode())
        except ValueError:
            problems.append(
                "FERNET_KEY falta o no es válida. Genera una con: python -c "
                '"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
            )
        # Instagram es opcional, pero a medias no sirve: la conexión fallaría de forma
        # confusa en el navegador del cliente. Cada par de claves va completo o vacío, y
        # con cualquiera de los dos hace falta META_VERIFY_TOKEN.
        ig_pair = (bool(self.instagram_app_id), bool(self.instagram_app_secret.get_secret_value()))
        fb_pair = (bool(self.meta_app_id), bool(self.meta_app_secret.get_secret_value()))
        if any(ig_pair) and not all(ig_pair):
            problems.append(
                "Instagram: INSTAGRAM_APP_ID e INSTAGRAM_APP_SECRET van juntos (los dos o ninguno)"
            )
        if any(fb_pair) and not all(fb_pair):
            problems.append(
                "Instagram: si lo configuras, hacen falta META_APP_ID, "
                "META_APP_SECRET y META_VERIFY_TOKEN"
            )
        has_verify = bool(self.meta_verify_token.get_secret_value())
        if (all(ig_pair) or all(fb_pair)) and not has_verify:
            problems.append("Instagram: falta META_VERIFY_TOKEN (el texto que pide el webhook)")
        if has_verify and not (all(ig_pair) or all(fb_pair)):
            problems.append(
                "Instagram: con META_VERIFY_TOKEN hacen falta INSTAGRAM_APP_ID/SECRET "
                "(o META_APP_ID y META_APP_SECRET)"
            )
        if self.is_development:
            return problems

        # En producción, además, nada de valores de ejemplo ni direcciones sin HTTPS.
        for name in ("database_url", "database_admin_url"):
            url = getattr(self, name)
            if url == Settings.model_fields[name].default or "cambia-esta-clave" in url:
                problems.append(
                    f"{name.upper()} usa la contraseña de ejemplo: pon la real en el .env"
                )
        if not self.evolution_api_key.get_secret_value():
            problems.append("Falta EVOLUTION_API_KEY")
        if self.instagram_configured and not self.meta_redirect_uri.startswith("https://"):
            problems.append("META_REDIRECT_URI debe empezar por https:// en producción")
        if self.facebook_configured and not self.meta_fb_redirect_uri.startswith("https://"):
            problems.append("META_FB_REDIRECT_URI debe empezar por https:// en producción")
        if not self.public_webhook_base_url.startswith("https://"):
            problems.append("PUBLIC_WEBHOOK_BASE_URL debe empezar por https:// en producción")
        if not self.panel_url.startswith("https://"):
            problems.append("PANEL_URL debe empezar por https:// en producción")
        origins = [o.strip() for o in self.panel_origins.split(",") if o.strip()]
        if not origins or any(not o.startswith("https://") for o in origins):
            problems.append("PANEL_ORIGINS debe tener solo direcciones https:// en producción")
        return problems

    def check_startup(self) -> None:
        """Detiene el arranque si la configuración no sirve (ver startup_problems)."""
        problems = self.startup_problems()
        if problems:
            lines = "\n".join(f"  - {p}" for p in problems)
            raise ConfigError(
                f"Saint no puede arrancar (APP_ENV={self.app_env}). Revisa el .env:\n{lines}"
            )


# Igual que auth_tokens.MIN_SECRET_LENGTH.
MIN_JWT_SECRET_LENGTH = 32


class ConfigError(RuntimeError):
    """Configuración incompleta o insegura para arrancar."""


@lru_cache
def get_settings() -> Settings:
    return Settings()
