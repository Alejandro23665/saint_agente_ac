"""Conectar Instagram a través de Facebook Login (la Página de Facebook).

El negocio autoriza con Facebook, se leen sus Páginas y la cuenta de Instagram vinculada a
cada una. Si tiene una sola Página con Instagram, se conecta directo; si tiene varias, el
panel le pide elegir (por eso las Páginas quedan guardadas 10 minutos en Redis).
"""

import json
import logging
import secrets
import uuid
from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.security import decrypt, encrypt
from app.db.session import SessionFactory, tenant_session
from app.integrations.facebook import FacebookClient, Page
from app.services import instagram
from app.services.instagram import AccountInfo
from app.services.members import InvalidInputError, Member

logger = logging.getLogger(__name__)

CHOOSE_PREFIX = "saint:fb-choose:"
CHOOSE_TTL_SECONDS = 600


@dataclass(frozen=True)
class PageChoice:
    page_id: str
    page_name: str
    ig_username: str  # "@usuario"


@dataclass(frozen=True)
class ConnectResult:
    """Lo que devuelve el callback: la cuenta ya conectada, o las Páginas para elegir."""

    tenant_id: uuid.UUID
    account: AccountInfo | None  # conectada (una sola Página)
    state: str | None  # hay que elegir: el state con las Páginas guardadas
    pages: tuple[PageChoice, ...] = ()


def _choice(page: Page) -> PageChoice:
    return PageChoice(
        page_id=page.page_id,
        page_name=page.page_name,
        ig_username=instagram.username_of(page.ig_username) or "",
    )


def _client(settings: Settings) -> FacebookClient:
    return FacebookClient(
        settings.meta_app_id,
        settings.meta_app_secret.get_secret_value(),
        graph_version=settings.meta_graph_version,
    )


async def start_connect(member: Member, redis: Redis, *, settings: Settings | None = None) -> str:
    """Devuelve la dirección de Facebook a la que hay que mandar al negocio."""
    instagram.require_manage(member)
    settings = settings or get_settings()
    if not settings.facebook_configured:
        raise InvalidInputError(
            "Conectar por Facebook no está configurado: faltan META_APP_ID, META_APP_SECRET "
            "o META_VERIFY_TOKEN"
        )
    state = await instagram.save_state(redis, member)
    async with _client(settings) as fb:
        return fb.authorize_url(settings.meta_fb_redirect_uri, state)


async def _connect_page(
    fb: FacebookClient,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    page: Page,
    *,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> AccountInfo:
    await fb.subscribe_page(page.page_id, page.page_token)
    async with tenant_session(tenant_id, user_id, factory=factory) as session:
        instance = await instagram.save_account(
            session,
            tenant_id=tenant_id,
            user_id=user_id,
            ig_user_id=page.ig_user_id,
            username=page.ig_username,
            token=page.page_token,
            expires_at=None,  # el token de la Página no vence mientras la Página exista
            connect_method="facebook",
            page_id=page.page_id,
        )
        return instagram.info(instance)


async def handle_callback(
    fb: FacebookClient,
    redis: Redis,
    *,
    code: str,
    state: str | None,
    settings: Settings | None = None,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> ConnectResult:
    """Termina la autorización de Facebook Login."""
    settings = settings or get_settings()
    consumed = await instagram.consume_state(redis, state)
    if consumed is None:
        raise InvalidInputError("La autorización venció o no es válida. Intenta de nuevo.")
    tenant_id, user_id = consumed

    user_token = await fb.long_lived_token(
        await fb.exchange_code(code, settings.meta_fb_redirect_uri)
    )
    pages = await fb.pages(user_token.access_token)
    if not pages:
        raise InvalidInputError(
            "No encontramos una cuenta de Instagram profesional vinculada a tus Páginas de Facebook"
        )
    if len(pages) == 1:
        account = await _connect_page(fb, tenant_id, user_id, pages[0], factory=factory)
        return ConnectResult(tenant_id, account, None)

    # Varias Páginas: se guardan cifrando cada page_token con Fernet y usando un token
    # de selección nuevo (distinto al state que viajó por el callback de Meta).
    choose_state = secrets.token_urlsafe(24)
    stored = {
        "tenant_id": str(tenant_id),
        "user_id": str(user_id),
        "pages": [
            {
                "page_id": p.page_id,
                "page_name": p.page_name,
                "page_token_enc": encrypt(p.page_token).decode("ascii"),
                "ig_user_id": p.ig_user_id,
                "ig_username": p.ig_username,
            }
            for p in pages
        ],
    }
    await redis.set(f"{CHOOSE_PREFIX}{choose_state}", json.dumps(stored), ex=CHOOSE_TTL_SECONDS)
    return ConnectResult(tenant_id, None, choose_state, tuple(_choice(p) for p in pages))


async def list_pages(
    redis: Redis, state: str | None, *, tenant_id: uuid.UUID | None = None
) -> tuple[PageChoice, ...]:
    """Las Páginas guardadas para elegir (sin tokens)."""
    stored = await _stored(redis, state)
    if stored is None:
        return ()
    if tenant_id is not None and stored.get("tenant_id") != str(tenant_id):
        return ()
    return tuple(
        PageChoice(
            page_id=str(item["page_id"]),
            page_name=str(item.get("page_name") or ""),
            ig_username=instagram.username_of(item.get("ig_username")) or "",
        )
        for item in stored["pages"]
    )


async def finish_connect(
    fb: FacebookClient,
    redis: Redis,
    *,
    state: str | None,
    page_id: str,
    tenant_id: uuid.UUID | None = None,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> tuple[uuid.UUID, AccountInfo]:
    """Conecta la Página que el negocio eligió."""
    stored = await _stored(redis, state)
    if stored is None:
        raise InvalidInputError("La selección venció. Vuelve a conectar Instagram.")
    if tenant_id is not None and stored.get("tenant_id") != str(tenant_id):
        raise InvalidInputError("La selección venció. Vuelve a conectar Instagram.")
    chosen = next((item for item in stored["pages"] if str(item["page_id"]) == str(page_id)), None)
    if chosen is None:
        raise InvalidInputError("Esa Página no está entre las que autorizaste.")
    await redis.delete(f"{CHOOSE_PREFIX}{state}")

    resolved_tenant_id, user_id = uuid.UUID(stored["tenant_id"]), uuid.UUID(stored["user_id"])
    raw_token = (
        decrypt(str(chosen["page_token_enc"]).encode("ascii"))
        if "page_token_enc" in chosen
        else str(chosen["page_token"])
    )
    page = Page(
        page_id=str(chosen["page_id"]),
        page_name=str(chosen.get("page_name") or ""),
        page_token=raw_token,
        ig_user_id=str(chosen["ig_user_id"]),
        ig_username=str(chosen.get("ig_username") or ""),
    )
    return resolved_tenant_id, await _connect_page(
        fb, resolved_tenant_id, user_id, page, factory=factory
    )


async def _stored(redis: Redis, state: str | None) -> dict | None:
    if not state:
        return None
    raw = await redis.get(f"{CHOOSE_PREFIX}{state}")
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    return data if isinstance(data, dict) and "pages" in data else None
