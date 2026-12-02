"""Conectar la cuenta de Instagram del negocio activo: /instagram/...

Dos métodos, el negocio elige en el panel:

- Instagram Login (entra a Instagram):
    GET    /instagram/connect             la dirección de Instagram para autorizar
    GET    /instagram/callback            a donde vuelve Instagram (sin sesión: usa el state)
- Facebook Login (usa la Página de Facebook, sin entrar a Instagram):
    GET    /instagram/facebook/connect    la dirección de Facebook para autorizar
    GET    /instagram/facebook/callback   a donde vuelve Facebook (sin sesión: usa el state)
    GET    /instagram/facebook/pages      las Páginas para elegir (si tiene varias)
    POST   /instagram/facebook/connect    conectar la Página elegida

Y para las dos:
    GET    /instagram                     las cuentas conectadas
    DELETE /instagram/{id}                desconectar la cuenta (solo el dueño)

Los callbacks los abre el navegador tras autorizar en Meta, así que no llevan el pase de
Saint: se apoyan en el "state" de un solo uso guardado al empezar (services/instagram.py).
"""

import logging
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from redis.asyncio import Redis

from app.api.auth import Factory, client_ip, current_member, get_redis
from app.core import events
from app.core.config import get_settings
from app.integrations.facebook import FacebookClient, FacebookError
from app.integrations.instagram import InstagramClient, InstagramError
from app.services import facebook as facebook_service
from app.services import instagram, members
from app.services.members import Member

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/instagram", tags=["Instagram"])

CurrentMember = Annotated[Member, Depends(current_member)]
RedisDep = Annotated[Redis, Depends(get_redis)]
META_DOWN = "No se pudo hablar con Meta en este momento. Intenta de nuevo en un rato."


async def get_instagram() -> AsyncIterator[InstagramClient]:
    """Un cliente de Instagram por petición; las pruebas lo cambian por uno simulado."""
    try:
        client = InstagramClient.from_settings()
    except ValueError as exc:  # faltan META_APP_ID o META_APP_SECRET
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, META_DOWN) from exc
    async with client:
        yield client


async def get_facebook() -> AsyncIterator[FacebookClient]:
    """Un cliente de Facebook por petición; las pruebas lo cambian por uno simulado."""
    try:
        client = FacebookClient.from_settings()
    except ValueError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, META_DOWN) from exc
    async with client:
        yield client


Instagram = Annotated[InstagramClient, Depends(get_instagram)]
Facebook = Annotated[FacebookClient, Depends(get_facebook)]


class ConnectUrlOut(BaseModel):
    url: str


class AccountOut(BaseModel):
    id: uuid.UUID
    username: str | None
    status: str  # created | open | close | banned
    connected_at: datetime | None
    token_expires_at: datetime | None
    connect_method: str  # instagram | facebook


class PageChoiceOut(BaseModel):
    page_id: str
    page_name: str
    ig_username: str


class FacebookConnectIn(BaseModel):
    state: str
    page_id: str = Field(min_length=1, max_length=64)


def _out(account: instagram.AccountInfo) -> AccountOut:
    return AccountOut(
        id=account.id,
        username=account.username,
        status=account.status.value,
        connected_at=account.connected_at,
        token_expires_at=account.token_expires_at,
        connect_method=account.connect_method,
    )


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (InstagramError, FacebookError)):
        return HTTPException(status.HTTP_502_BAD_GATEWAY, META_DOWN)
    if isinstance(exc, members.PermissionDeniedError):
        return HTTPException(status.HTTP_403_FORBIDDEN, str(exc))
    if isinstance(exc, members.ConflictError):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, members.InvalidInputError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))
    return HTTPException(
        status.HTTP_404_NOT_FOUND, "Esa cuenta de Instagram no existe en este negocio"
    )


ERRORS = (
    InstagramError,
    FacebookError,
    members.PermissionDeniedError,
    members.ConflictError,
    members.InvalidInputError,
    members.NotFoundError,
)


def _panel_redirect(
    *, ok: bool = False, error: str | None = None, extra: str = "", fragment: str = ""
) -> RedirectResponse:
    """Vuelve al panel con el resultado de la conexión."""
    base = get_settings().panel_url.rstrip("/")
    if ok:
        suffix = "?ok=1"
    elif fragment:
        suffix = f"#{fragment}"
    elif extra:
        suffix = f"?{extra}"
    else:
        suffix = f"?error={quote(error or 'No se pudo conectar')}"
    return RedirectResponse(
        f"{base}/cuenta/instagram{suffix}", status_code=status.HTTP_303_SEE_OTHER
    )


# --- Instagram Login ----------------------------------------------------------------


@router.get("/connect", response_model=ConnectUrlOut)
async def connect(member: CurrentMember, redis: RedisDep) -> ConnectUrlOut:
    """Devuelve la dirección de Instagram para que el negocio autorice a Saint."""
    try:
        return ConnectUrlOut(url=await instagram.start_connect(member, redis))
    except ERRORS as exc:
        raise _http_error(exc) from exc


@router.get("/callback")
async def callback(
    ig: Instagram,
    redis: RedisDep,
    factory: Factory,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
) -> RedirectResponse:
    """Instagram/Meta manda aquí al negocio tras autorizar (o cancelar)."""
    if error:
        return _panel_redirect(error=error_description or error)
    if not code:
        return _panel_redirect(error="Instagram no devolvió el código de autorización")
    try:
        if get_settings().unified_login_configured:
            async with FacebookClient.from_settings() as fb:
                tenant_id, _account = await instagram.complete_unified_connect(
                    fb, redis, code=code, state=state, factory=factory
                )
        else:
            tenant_id, _account = await instagram.complete_connect(
                ig, redis, code=code, state=state, factory=factory
            )
    except ERRORS as exc:
        logger.info("No se pudo conectar Instagram: %s", exc)
        return _panel_redirect(error=str(exc))
    await events.publish(redis, tenant_id, events.NUMBERS_CHANGED)
    return _panel_redirect(ok=True)


# --- Facebook Login -----------------------------------------------------------------


@router.get("/facebook/connect", response_model=ConnectUrlOut)
async def facebook_connect(member: CurrentMember, redis: RedisDep) -> ConnectUrlOut:
    """Devuelve la dirección de Facebook para que el negocio autorice a Saint."""
    try:
        return ConnectUrlOut(url=await facebook_service.start_connect(member, redis))
    except ERRORS as exc:
        raise _http_error(exc) from exc


@router.get("/facebook/callback")
async def facebook_callback(
    fb: Facebook,
    redis: RedisDep,
    factory: Factory,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
) -> RedirectResponse:
    """Facebook manda aquí al negocio tras autorizar (o cancelar)."""
    if error:
        return _panel_redirect(error=error_description or error)
    if not code:
        return _panel_redirect(error="Facebook no devolvió el código de autorización")
    try:
        result = await facebook_service.handle_callback(
            fb, redis, code=code, state=state, factory=factory
        )
    except ERRORS as exc:
        logger.info("No se pudo conectar Instagram por Facebook: %s", exc)
        return _panel_redirect(error=str(exc))
    await events.publish(redis, result.tenant_id, events.NUMBERS_CHANGED)
    # Varias Páginas: el panel pide elegir (el token va tras '#' para no filtrarlo en logs).
    return (
        _panel_redirect(ok=True)
        if result.account
        else _panel_redirect(fragment=f"facebook={result.state}")
    )


@router.get("/facebook/pages", response_model=list[PageChoiceOut])
async def facebook_pages(
    state: str, member: CurrentMember, redis: RedisDep
) -> list[PageChoiceOut]:
    """Las Páginas para elegir, tras autorizar con Facebook (si tiene varias)."""
    pages = await facebook_service.list_pages(redis, state, tenant_id=member.tenant_id)
    if not pages:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "La selección venció. Vuelve a conectar Instagram."
        )
    return [
        PageChoiceOut(page_id=p.page_id, page_name=p.page_name, ig_username=p.ig_username)
        for p in pages
    ]


@router.post("/facebook/connect", response_model=AccountOut)
async def facebook_finish(
    body: FacebookConnectIn,
    member: CurrentMember,
    fb: Facebook,
    redis: RedisDep,
    factory: Factory,
) -> AccountOut:
    """Conecta la Página que el negocio eligió."""
    try:
        tenant_id, account = await facebook_service.finish_connect(
            fb,
            redis,
            state=body.state,
            page_id=body.page_id,
            tenant_id=member.tenant_id,
            factory=factory,
        )
    except ERRORS as exc:
        raise _http_error(exc) from exc
    await events.publish(redis, tenant_id, events.NUMBERS_CHANGED)
    return _out(account)


# --- Listar y desconectar -----------------------------------------------------------


class MethodsOut(BaseModel):
    instagram: bool  # Instagram Login (INSTAGRAM_APP_ID/SECRET)
    facebook: bool  # por la Página de Facebook (META_APP_ID/SECRET)


@router.get("/methods", response_model=MethodsOut)
async def methods(member: CurrentMember) -> MethodsOut:
    """Qué métodos de conexión están configurados, para que el panel muestre solo esos."""
    settings = get_settings()
    return MethodsOut(
        instagram=settings.instagram_configured,
        # Con Inicio de sesión unificado basta un solo botón (acepta Instagram o Facebook).
        facebook=settings.facebook_configured and not settings.unified_login_configured,
    )


@router.get("", response_model=list[AccountOut])
async def list_accounts(member: CurrentMember, factory: Factory) -> list[AccountOut]:
    return [_out(a) for a in await instagram.list_accounts(member, factory=factory)]


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect(
    account_id: uuid.UUID,
    member: CurrentMember,
    factory: Factory,
    ig: Instagram,
    request: Request,
    redis: RedisDep,
) -> Response:
    try:
        await instagram.disconnect(member, ig, account_id, ip=client_ip(request), factory=factory)
    except ERRORS as exc:
        raise _http_error(exc) from exc
    await events.publish(redis, member.tenant_id, events.NUMBERS_CHANGED)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
