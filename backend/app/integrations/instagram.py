"""Cliente de Instagram (API con inicio de sesión de Instagram, de Meta).

Con esto Saint conecta la cuenta profesional de un negocio y responde sus mensajes
directos. No usa Página de Facebook: el cliente inicia sesión con su cuenta de Instagram.

Flujo típico:
    # 1) El negocio autoriza en su navegador (ver authorize_url).
    # 2) Vuelve con un código; se cambia por un token largo:
    token = await ig.long_lived_token(await ig.exchange_code(code, redirect_uri))
    # 3) Se guarda el token cifrado y se suscribe la app a los mensajes:
    account = await ig.me(token.access_token)
    await ig.subscribe(token.access_token)
    # 4) Responder un mensaje directo:
    await ig.send_text(token.access_token, igsid, "¡Hola!")

Dos direcciones distintas, como en la documentación de Meta:
- `api.instagram.com` para el código de autorización.
- `graph.instagram.com` para el resto (perfil, suscripción y envío).

Las pruebas usan `transport` para simular a Meta sin llamarlo.
"""

from dataclasses import dataclass
from types import TracebackType
from typing import Any, Self
from urllib.parse import urlencode

import httpx

from app.core.config import Settings, get_settings

AUTHORIZE_URL = "https://www.instagram.com/oauth/authorize"
TOKEN_URL = "https://api.instagram.com/oauth/access_token"
GRAPH_URL = "https://graph.instagram.com"

# Permisos que se piden al conectar: perfil, mensajes directos y comentarios.
SCOPES = (
    "instagram_business_basic",
    "instagram_business_manage_messages",
    "instagram_business_manage_comments",
)

DEFAULT_TIMEOUT = httpx.Timeout(20.0, connect=5.0)


class InstagramError(Exception):
    """Meta respondió con error o no respondió."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class InstagramTimeout(InstagramError):
    """La petición salió pero no llegó la respuesta: no sabemos si Meta la hizo.

    En un envío esto importa: reintentar podría mandar el mensaje dos veces.
    """


@dataclass(frozen=True)
class ShortToken:
    access_token: str
    user_id: str


@dataclass(frozen=True)
class LongToken:
    access_token: str
    expires_in: int  # segundos (unos 60 días)


@dataclass(frozen=True)
class Account:
    user_id: str
    username: str


@dataclass(frozen=True)
class Profile:
    name: str | None
    username: str | None


@dataclass(frozen=True)
class SentMessage:
    message_id: str


def authorize_url(app_id: str, redirect_uri: str, state: str) -> str:
    """La dirección a la que se manda al cliente para que autorice a Saint."""
    query = urlencode(
        {
            "client_id": app_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": ",".join(SCOPES),
            "state": state,
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


class InstagramClient:
    def __init__(
        self,
        app_id: str,
        app_secret: str,
        *,
        graph_version: str = "v27.0",
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: httpx.Timeout = DEFAULT_TIMEOUT,
    ) -> None:
        if not app_id or not app_secret:
            raise ValueError("Faltan INSTAGRAM_APP_ID e INSTAGRAM_APP_SECRET en el .env")
        self._app_id = app_id
        self._app_secret = app_secret
        self._version = graph_version.strip().strip("/")
        # transport permite a las pruebas simular a Meta sin llamarlo.
        self._http = httpx.AsyncClient(timeout=timeout, transport=transport)

    @classmethod
    def from_settings(cls, settings: Settings | None = None, **kwargs: Any) -> Self:
        settings = settings or get_settings()
        return cls(
            settings.ig_app_id,
            settings.ig_app_secret,
            graph_version=settings.meta_graph_version,
            **kwargs,
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    # --- Autorización ----------------------------------------------------------------

    async def exchange_code(self, code: str, redirect_uri: str) -> ShortToken:
        """Cambia el código de la autorización por un token corto (1 hora)."""
        data = await self._request(
            "POST",
            TOKEN_URL,
            data={
                "client_id": self._app_id,
                "client_secret": self._app_secret,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
                "code": code,
            },
        )
        token = data.get("access_token")
        user_id = data.get("user_id")
        if not token or not user_id:
            raise InstagramError("Meta no devolvió el token de acceso")
        return ShortToken(access_token=str(token), user_id=str(user_id))

    async def long_lived_token(self, short_token: str) -> LongToken:
        """Cambia el token corto por uno largo (unos 60 días)."""
        data = await self._request(
            "GET",
            f"{GRAPH_URL}/access_token",
            params={
                "grant_type": "ig_exchange_token",
                "client_secret": self._app_secret,
                "access_token": short_token,
            },
        )
        token = data.get("access_token")
        if not token:
            raise InstagramError("Meta no devolvió el token largo")
        return LongToken(access_token=str(token), expires_in=int(data.get("expires_in") or 0))

    async def refresh_token(self, token: str) -> LongToken:
        """Renueva un token largo por otros ~60 días (se puede a partir de las 24 h)."""
        data = await self._request(
            "GET",
            f"{GRAPH_URL}/refresh_access_token",
            params={"grant_type": "ig_refresh_token", "access_token": token},
        )
        renewed = data.get("access_token")
        if not renewed:
            raise InstagramError("Meta no renovó el token")
        return LongToken(access_token=str(renewed), expires_in=int(data.get("expires_in") or 0))

    # --- Cuenta ----------------------------------------------------------------------

    async def me(self, token: str) -> Account:
        """La cuenta profesional: su id (el que llega en los webhooks) y su @usuario."""
        data = await self._request(
            "GET",
            f"{GRAPH_URL}/{self._version}/me",
            params={"fields": "user_id,username"},
            headers={"Authorization": f"Bearer {token}"},
        )
        user_id = data.get("user_id") or data.get("id")
        if not user_id:
            raise InstagramError("Meta no devolvió el id de la cuenta")
        return Account(user_id=str(user_id), username=str(data.get("username") or ""))

    async def profile(self, token: str, igsid: str) -> Profile:
        """Datos del cliente que escribe (para ponerle nombre a la conversación)."""
        data = await self._request(
            "GET",
            f"{GRAPH_URL}/{self._version}/{igsid}",
            params={"fields": "name,username"},
            headers={"Authorization": f"Bearer {token}"},
        )
        return Profile(name=data.get("name"), username=data.get("username"))

    # --- Webhook y envío -------------------------------------------------------------

    async def subscribe(self, token: str) -> bool:
        """Pide a Meta que mande mensajes y comentarios al webhook de Saint.

        Si la app de Meta aún no tiene permiso de comentarios, hace fallback a 'messages'
        y devuelve False para no romper la conexión de mensajes directos.
        """
        try:
            await self._request(
                "POST",
                f"{GRAPH_URL}/{self._version}/me/subscribed_apps",
                params={"subscribed_fields": "messages,comments"},
                headers={"Authorization": f"Bearer {token}"},
            )
            return True
        except InstagramError:
            await self._request(
                "POST",
                f"{GRAPH_URL}/{self._version}/me/subscribed_apps",
                params={"subscribed_fields": "messages"},
                headers={"Authorization": f"Bearer {token}"},
            )
            return False

    async def unsubscribe(self, token: str) -> None:
        await self._request(
            "DELETE",
            f"{GRAPH_URL}/{self._version}/me/subscribed_apps",
            headers={"Authorization": f"Bearer {token}"},
        )

    async def send_text(self, token: str, igsid: str, text: str) -> SentMessage:
        """Responde un mensaje directo. `igsid` es el id del cliente en Instagram.

        Meta solo acepta responder dentro de las 24 h desde el último mensaje del cliente;
        fuera de esa ventana responde 400 y se traduce a un error permanente.
        """
        data = await self._request(
            "POST",
            f"{GRAPH_URL}/{self._version}/me/messages",
            json={"recipient": {"id": igsid}, "message": {"text": text}},
            headers={"Authorization": f"Bearer {token}"},
        )
        message_id = data.get("message_id")
        if not message_id:
            raise InstagramError("Meta no confirmó el mensaje enviado")
        return SentMessage(message_id=str(message_id))

    async def reply_to_comment(self, token: str, comment_id: str, message: str) -> SentMessage:
        """Publica una respuesta pública a un comentario de Instagram."""
        data = await self._request(
            "POST",
            f"{GRAPH_URL}/{self._version}/{comment_id}/replies",
            json={"message": message},
            headers={"Authorization": f"Bearer {token}"},
        )
        reply_id = data.get("id")
        if not reply_id:
            raise InstagramError("Meta no confirmó la respuesta pública al comentario")
        return SentMessage(message_id=str(reply_id))

    async def send_private_reply(
        self, token: str, ig_user_id: str, comment_id: str, text: str
    ) -> SentMessage:
        """Envía una única respuesta privada (DM) asociada a un comentario (ventana 7 días)."""
        data = await self._request(
            "POST",
            f"{GRAPH_URL}/{self._version}/{ig_user_id}/messages",
            json={"recipient": {"comment_id": comment_id}, "message": {"text": text}},
            headers={"Authorization": f"Bearer {token}"},
        )
        message_id = data.get("message_id") or data.get("id")
        if not message_id:
            raise InstagramError("Meta no confirmó la respuesta privada al comentario")
        return SentMessage(message_id=str(message_id))

    async def get_media(self, token: str, media_id: str) -> dict[str, Any]:
        """Obtiene el contexto disponible de la publicación (caption, permalink, tipo)."""
        data = await self._request(
            "GET",
            f"{GRAPH_URL}/{self._version}/{media_id}",
            params={"fields": "id,caption,permalink,media_type,media_product_type,timestamp"},
            headers={"Authorization": f"Bearer {token}"},
        )
        return data if isinstance(data, dict) else {}

    # --- Interno ---------------------------------------------------------------------

    async def _request(self, method: str, url: str, **kwargs: Any) -> Any:
        try:
            response = await self._http.request(method, url, **kwargs)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
            # No se pudo conectar: la petición no salió, seguro que Meta no hizo nada.
            raise InstagramError(f"No se pudo contactar a Instagram: {exc!r}") from exc
        except httpx.HTTPError as exc:
            # Salió, pero la respuesta no llegó (tardó demasiado o se cortó a mitad).
            raise InstagramTimeout(f"Instagram no respondió: {exc!r}") from exc
        if response.is_error:
            raise InstagramError(
                f"Instagram respondió {response.status_code}: {_error_message(response)}",
                status_code=response.status_code,
            )
        return response.json() if response.content else {}


def _error_message(response: httpx.Response) -> str:
    """Saca el mensaje de error de Meta, que viene como {error: {message: ...}}."""
    try:
        data = response.json()
    except ValueError:
        return response.text[:200]
    error = data.get("error") if isinstance(data, dict) else None
    if isinstance(error, dict):
        return str(error.get("message") or error)
    if error is not None:
        return str(error)
    return response.text[:200]
