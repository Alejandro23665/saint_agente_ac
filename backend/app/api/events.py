"""GET /events: avisos en tiempo real del negocio activo (Server-Sent Events).

El panel abre esta conexión y la deja abierta. Por ella llegan avisos así:

    event: conversation.changed
    data: {"type": "conversation.changed", "conversation_id": "..."}

y cada 15 segundos una línea ": ping" para que nada en el camino corte la conexión.

Se pide con el pase de acceso en la cabecera Authorization, como el resto de la API (el
panel usa fetch con streaming, no EventSource, que no deja mandar cabeceras). Así el
pase nunca va en la dirección y no queda en los registros.

La conexión se cierra sola, con un aviso "session.expired", cuando vence el pase de
acceso o cuando la persona pierde el acceso al negocio. El panel renueva el pase y
vuelve a conectarse.
"""

import asyncio
import json
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.auth import Factory, current_member, current_tenant_claims, get_redis
from app.core import events
from app.core.auth_tokens import AccessClaims
from app.core.event_hub import EventHub
from app.core.rate_limit import enforce_rate_limit
from app.services import members
from app.services.members import Member

router = APIRouter(tags=["tiempo real"])

PING_SECONDS = 15.0
MEMBER_CHECK_SECONDS = 60.0
POLL_SECONDS = 1.0  # cada cuánto se mira la cola / Redis


def _sse(event_type: str, data: dict) -> str:
    return f"event: {event_type}\ndata: {json.dumps(data)}\n\n"


def _revoked_for(data: dict, member: Member) -> bool:
    return data.get("type") == "member.revoked" and data.get("user_id") == str(member.user_id)


async def event_stream(
    member: Member,
    expires_at: datetime,
    redis: Redis,
    factory: async_sessionmaker[AsyncSession],
    is_disconnected: Callable[[], Awaitable[bool]],
    *,
    hub: EventHub | None = None,
    ping_seconds: float = PING_SECONDS,
    member_check_seconds: float | None = None,
    poll_seconds: float = POLL_SECONDS,
) -> AsyncIterator[str]:
    """Los avisos del negocio, en formato SSE, hasta que se corte o venza el pase."""
    check_every = ping_seconds if member_check_seconds is None else member_check_seconds

    async def _check_access() -> bool:
        if datetime.now(UTC) >= expires_at:
            return False
        still = await members.get_member(member.user_id, member.tenant_id, factory=factory)
        return still is not None

    if hub is not None:
        async with hub.subscribe(member.tenant_id) as queue:
            yield _sse("ready", {"type": "ready"})
            now = time.monotonic()
            last_ping = now
            last_check = now
            while True:
                if await is_disconnected():
                    return
                try:
                    data = await asyncio.wait_for(queue.get(), timeout=poll_seconds)
                except TimeoutError:
                    data = None
                if data is not None:
                    if _revoked_for(data, member):
                        yield _sse("session.expired", {"type": "session.expired"})
                        return
                    yield _sse(data.get("type", "message"), data)
                now = time.monotonic()
                if now - last_check >= check_every:
                    last_check = now
                    if not await _check_access():
                        yield _sse("session.expired", {"type": "session.expired"})
                        return
                if now - last_ping >= ping_seconds:
                    last_ping = now
                    yield ": ping\n\n"
        return

    # Fallback directo por Redis PubSub (usado por tests unitarios sin lifespan).
    pubsub = redis.pubsub(ignore_subscribe_messages=True)
    await pubsub.subscribe(events.channel(member.tenant_id))
    try:
        yield _sse("ready", {"type": "ready"})
        now = time.monotonic()
        last_ping = now
        last_check = now
        while True:
            if await is_disconnected():
                return
            message = await pubsub.get_message(timeout=poll_seconds)
            if message is not None and message.get("type") == "message":
                raw = message["data"]
                data = json.loads(raw if isinstance(raw, str) else raw.decode())
                if _revoked_for(data, member):
                    yield _sse("session.expired", {"type": "session.expired"})
                    return
                yield _sse(data.get("type", "message"), data)
            now = time.monotonic()
            if now - last_check >= check_every:
                last_check = now
                if not await _check_access():
                    yield _sse("session.expired", {"type": "session.expired"})
                    return
            if now - last_ping >= ping_seconds:
                last_ping = now
                yield ": ping\n\n"
            if message is None:
                await asyncio.sleep(0)
    finally:
        await pubsub.unsubscribe()
        await pubsub.aclose()


@router.get("/events")
async def stream_events(
    request: Request,
    member: Annotated[Member, Depends(current_member)],
    claims: Annotated[AccessClaims, Depends(current_tenant_claims)],
    redis: Annotated[Redis, Depends(get_redis)],
    factory: Factory,
) -> StreamingResponse:
    await enforce_rate_limit(redis, scope="sse_events", key=str(member.user_id), limit=60)
    hub: EventHub | None = getattr(request.app.state, "event_hub", None)
    return StreamingResponse(
        event_stream(
            member,
            claims.expires_at,
            redis,
            factory,
            request.is_disconnected,
            hub=hub,
            member_check_seconds=MEMBER_CHECK_SECONDS,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            # Caddy/nginx: no guardar la respuesta, mandarla tal cual va saliendo.
            "X-Accel-Buffering": "no",
        },
    )
