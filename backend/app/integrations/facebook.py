"""Cliente de Facebook Login (Meta): conectar Instagram a través de la Página de Facebook.

Es el segundo método de conexión. Sirve cuando la persona administra la cuenta de Instagram
desde una Página de Facebook y no entra a Instagram: se autoriza con Facebook, se lee la
cuenta de Instagram vinculada a la Página y se responde con el token de la Página.

Flujo:
    # 1) El negocio autoriza en Facebook (ver authorize_url).
    # 2) Vuelve con un código; se cambia por un token de usuario y luego por uno largo:
    user_token = await fb.long_lived_token(await fb.exchange_code(code, redirect_uri))
    # 3) Se leen sus Páginas y la cuenta de Instagram de cada una:
    pages = await fb.pages(user_token)
    # 4) Se suscribe la Página a los mensajes y se responde con su token:
    await fb.subscribe_page(pages[0].page_id, pages[0].page_token)
    await fb.send_text(pages[0].ig_user_id, pages[0].page_token, igsid, "¡Hola!")

Todo va por graph.facebook.com. Las pruebas usan `transport` para simular a Meta.
"""

from dataclasses import dataclass
from types import TracebackType
from typing import Any, Self
from urllib.parse import urlencode

import httpx

from app.core.config import Settings, get_settings

DIALOG_URL = "https://www.facebook.com/{version}/dialog/oauth"
GRAPH_URL = "https://graph.facebook.com"

# Permisos de Facebook Login para leer la Página, su cuenta de Instagram, mensajes y comentarios.
SCOPES = (
    "instagram_basic",
    "instagram_manage_messages",
    "instagram_manage_comments",
    "pages_show_list",
    "pages_manage_metadata",
    "business_management",
)

DEFAULT_TIMEOUT = httpx.Timeout(20.0, connect=5.0)


class FacebookError(Exception):
    """Meta respondió con error o no respondió."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class FacebookTimeout(FacebookError):
    """La petición salió pero no llegó la respuesta: no sabemos si Meta la hizo."""


@dataclass(frozen=True)
class LongToken:
    access_token: str
    expires_in: int


@dataclass(frozen=True)
class Page:
    page_id: str
    page_name: str
    page_token: str  # token de la Página: con él se lee su Instagram y se responde
    ig_user_id: str
    ig_username: str


@dataclass(frozen=True)
class AssignedAccount:
    """Cuenta de Instagram autorizada mediante inicio de sesión unificado (SUAT)."""

    ig_user_id: str
    username: str


@dataclass(frozen=True)
class SentMessage:
    message_id: str


def authorize_url(app_id: str, redirect_uri: str, state: str, version: str = "v27.0") -> str:
    """La dirección de Facebook a la que se manda al negocio para que autorice a Saint."""
    query = urlencode(
        {
            "client_id": app_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": ",".join(SCOPES),
            "state": state,
        }
    )
    return f"{DIALOG_URL.format(version=version)}?{query}"


def unified_authorize_url(
    app_id: str, redirect_uri: str, config_id: str, state: str, version: str = "v27.0"
) -> str:
    """Dirección de inicio de sesión unificado (Instagram o Facebook, sin Página obligatoria)."""
    del version  # Meta genera esta URL sin versión en el path (www.facebook.com/dialog/oauth).
    query = urlencode(
        {
            "client_id": app_id,
            "config_id": config_id,
            "display": "popup",
            "override_default_response_type": "true",
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "state": state,
            "prompt": "login",
        }
    )
    return f"https://www.facebook.com/dialog/oauth?{query}"


class FacebookClient:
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
            raise ValueError("Faltan META_APP_ID o META_APP_SECRET en el .env")
        self._app_id = app_id
        self._app_secret = app_secret
        self._version = graph_version.strip().strip("/")
        self._http = httpx.AsyncClient(timeout=timeout, transport=transport)

    @classmethod
    def from_settings(cls, settings: Settings | None = None, **kwargs: Any) -> Self:
        settings = settings or get_settings()
        return cls(
            settings.meta_app_id,
            settings.meta_app_secret.get_secret_value(),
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

    def authorize_url(self, redirect_uri: str, state: str) -> str:
        return authorize_url(self._app_id, redirect_uri, state, self._version)

    # --- Autorización ----------------------------------------------------------------

    async def exchange_code(self, code: str, redirect_uri: str) -> str:
        """Cambia el código por un token de usuario."""
        data = await self._request(
            "GET",
            f"{GRAPH_URL}/{self._version}/oauth/access_token",
            params={
                "client_id": self._app_id,
                "client_secret": self._app_secret,
                "redirect_uri": redirect_uri,
                "code": code,
            },
        )
        token = data.get("access_token")
        if not token:
            raise FacebookError("Meta no devolvió el token de acceso")
        return str(token)

    async def long_lived_token(self, user_token: str) -> LongToken:
        """Cambia el token de usuario por uno largo (unos 60 días)."""
        data = await self._request(
            "GET",
            f"{GRAPH_URL}/{self._version}/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": self._app_id,
                "client_secret": self._app_secret,
                "fb_exchange_token": user_token,
            },
        )
        token = data.get("access_token")
        if not token:
            raise FacebookError("Meta no devolvió el token largo")
        return LongToken(access_token=str(token), expires_in=int(data.get("expires_in") or 0))

    # --- Páginas y su Instagram ------------------------------------------------------

    async def pages(self, user_token: str) -> list[Page]:
        """Las Páginas del usuario y la cuenta de Instagram vinculada a cada una.

        Solo se devuelven las Páginas que tienen una cuenta de Instagram profesional.
        """
        data = await self._request(
            "GET",
            f"{GRAPH_URL}/{self._version}/me/accounts",
            params={
                "fields": "id,name,access_token,instagram_business_account{id,username}",
                "access_token": user_token,
            },
        )
        pages: list[Page] = []
        for item in data.get("data") or []:
            ig = item.get("instagram_business_account") or {}
            if not item.get("access_token") or not ig.get("id"):
                continue
            pages.append(
                Page(
                    page_id=str(item["id"]),
                    page_name=str(item.get("name") or ""),
                    page_token=str(item["access_token"]),
                    ig_user_id=str(ig["id"]),
                    ig_username=str(ig.get("username") or ""),
                )
            )
        return pages

    async def subscribe_page(self, page_id: str, page_token: str) -> None:
        """Pide a Meta que mande los mensajes de esa Página al webhook de Saint."""
        await self._request(
            "POST",
            f"{GRAPH_URL}/{self._version}/{page_id}/subscribed_apps",
            params={"subscribed_fields": "messages", "access_token": page_token},
        )

    async def unsubscribe_page(self, page_id: str, page_token: str) -> None:
        await self._request(
            "DELETE",
            f"{GRAPH_URL}/{self._version}/{page_id}/subscribed_apps",
            params={"access_token": page_token},
        )

    # --- Inicio de sesión unificado (SUAT) -------------------------------------------

    async def assigned_instagram_accounts(self, token: str) -> list[AssignedAccount]:
        """Cuentas de Instagram asignadas al token de usuario del sistema (Unified Login)."""
        data = await self._request(
            "GET",
            f"{GRAPH_URL}/{self._version}/me/assigned_instagram_accounts",
            params={"fields": "id,username", "access_token": token},
        )
        accounts: list[AssignedAccount] = []
        for item in data.get("data") or []:
            if not item.get("id"):
                continue
            accounts.append(
                AssignedAccount(
                    ig_user_id=str(item["id"]),
                    username=str(item.get("username") or ""),
                )
            )
        return accounts

    async def subscribe_instagram(self, ig_user_id: str, token: str) -> None:
        """Suscribe la cuenta de Instagram (Unified Login) al webhook de mensajes."""
        await self._request(
            "POST",
            f"{GRAPH_URL}/{self._version}/{ig_user_id}/subscribed_apps",
            params={"subscribed_fields": "messages", "access_token": token},
        )

    async def unsubscribe_instagram(self, ig_user_id: str, token: str) -> None:
        await self._request(
            "DELETE",
            f"{GRAPH_URL}/{self._version}/{ig_user_id}/subscribed_apps",
            params={"access_token": token},
        )

    async def send_text(
        self, ig_user_id: str, page_token: str, igsid: str, text: str
    ) -> SentMessage:
        """Responde un mensaje directo usando el token de la Página."""
        data = await self._request(
            "POST",
            f"{GRAPH_URL}/{self._version}/{ig_user_id}/messages",
            params={"access_token": page_token},
            json={"recipient": {"id": igsid}, "message": {"text": text}},
        )
        message_id = data.get("message_id")
        if not message_id:
            raise FacebookError("Meta no confirmó el mensaje enviado")
        return SentMessage(message_id=str(message_id))

    async def reply_to_comment(
        self, page_token: str, comment_id: str, message: str
    ) -> SentMessage:
        """Publica una respuesta pública a un comentario de Instagram vía Graph API."""
        data = await self._request(
            "POST",
            f"{GRAPH_URL}/{self._version}/{comment_id}/replies",
            params={"access_token": page_token},
            json={"message": message},
        )
        reply_id = data.get("id")
        if not reply_id:
            raise FacebookError("Meta no confirmó la respuesta pública al comentario")
        return SentMessage(message_id=str(reply_id))

    async def send_private_reply(
        self, ig_user_id: str, page_token: str, comment_id: str, text: str
    ) -> SentMessage:
        """Envía una única respuesta privada (DM) asociada a un comentario (ventana 7 días)."""
        data = await self._request(
            "POST",
            f"{GRAPH_URL}/{self._version}/{ig_user_id}/messages",
            params={"access_token": page_token},
            json={"recipient": {"comment_id": comment_id}, "message": {"text": text}},
        )
        message_id = data.get("message_id") or data.get("id")
        if not message_id:
            raise FacebookError("Meta no confirmó la respuesta privada al comentario")
        return SentMessage(message_id=str(message_id))

    async def get_media(self, page_token: str, media_id: str) -> dict[str, Any]:
        """Obtiene el contexto disponible de la publicación (caption, permalink, tipo)."""
        data = await self._request(
            "GET",
            f"{GRAPH_URL}/{self._version}/{media_id}",
            params={
                "fields": "id,caption,permalink,media_type,media_product_type,timestamp",
                "access_token": page_token,
            },
        )
        return data if isinstance(data, dict) else {}

    # --- Interno ---------------------------------------------------------------------

    async def _request(self, method: str, url: str, **kwargs: Any) -> Any:
        try:
            response = await self._http.request(method, url, **kwargs)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
            raise FacebookError(f"No se pudo contactar a Facebook: {exc!r}") from exc
        except httpx.HTTPError as exc:
            raise FacebookTimeout(f"Facebook no respondió: {exc!r}") from exc
        if response.is_error:
            raise FacebookError(
                f"Facebook respondió {response.status_code}: {_error_message(response)}",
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
