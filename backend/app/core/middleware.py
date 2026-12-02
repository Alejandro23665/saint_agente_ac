"""Middlewares ASGI de endurecimiento: límites de tamaño en streaming y cabeceras HTTP.

Escritos como ASGI puros (sin BaseHTTPMiddleware) para no interferir con SSE (/events)
ni cargar cuerpos completos en RAM antes de rechazarlos.
"""

from collections.abc import Awaitable, Callable
from typing import Any

from starlette.responses import JSONResponse

ASGIReceive = Callable[[], Awaitable[dict[str, Any]]]
ASGISend = Callable[[dict[str, Any]], Awaitable[None]]
ASGIApp = Callable[[dict[str, Any], ASGIReceive, ASGISend], Awaitable[None]]

WEBHOOK_MAX_BYTES = 1_000_000
UPLOAD_MAX_BYTES = 20 * 1024 * 1024
DEFAULT_MAX_BYTES = 2 * 1024 * 1024


class _BodyTooLargeError(Exception):
    pass


def _limit_for(path: str) -> int:
    if path.startswith("/knowledge/files"):
        return UPLOAD_MAX_BYTES
    if path.startswith("/webhooks/"):
        return WEBHOOK_MAX_BYTES
    return DEFAULT_MAX_BYTES


class BodySizeLimitMiddleware:
    """Rechaza cuerpos demasiado grandes por Content-Length o contando chunks en streaming."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(
        self,
        scope: dict[str, Any],
        receive: Callable[[], Awaitable[dict[str, Any]]],
        send: Callable[[dict[str, Any]], Awaitable[None]],
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = _limit_for(scope.get("path", ""))
        headers = dict(scope.get("headers") or [])
        raw_cl = headers.get(b"content-length")
        if raw_cl is not None:
            try:
                if int(raw_cl) > limit:
                    resp = JSONResponse({"detail": "Petición demasiado grande"}, status_code=413)
                    await resp(scope, receive, send)
                    return
            except ValueError:
                pass

        received = 0
        response_started = False

        async def limited_receive() -> dict[str, Any]:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                body = message.get("body") or b""
                received += len(body)
                if received > limit:
                    raise _BodyTooLargeError
            return message

        async def tracking_send(message: dict[str, Any]) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _BodyTooLargeError:
            if not response_started:
                resp = JSONResponse({"detail": "Petición demasiado grande"}, status_code=413)
                await resp(scope, receive, send)


class SecurityHeadersMiddleware:
    """Agrega cabeceras defensivas a todas las respuestas HTTP."""

    def __init__(self, app: ASGIApp, *, enable_hsts: bool = False) -> None:
        self.app = app
        self._extra: list[tuple[bytes, bytes]] = [
            (b"x-content-type-options", b"nosniff"),
            (b"x-frame-options", b"DENY"),
            (b"referrer-policy", b"strict-origin-when-cross-origin"),
        ]
        if enable_hsts:
            self._extra.append(
                (b"strict-transport-security", b"max-age=31536000; includeSubDomains")
            )

    async def __call__(
        self,
        scope: dict[str, Any],
        receive: Callable[[], Awaitable[dict[str, Any]]],
        send: Callable[[dict[str, Any]], Awaitable[None]],
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                existing = {k.lower() for k, _ in headers}
                for key, value in self._extra:
                    if key not in existing:
                        headers.append((key, value))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)
