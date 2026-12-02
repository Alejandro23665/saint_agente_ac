"""Endpoints que reciben los avisos de los canales:

- POST /webhooks/evolution/{public_id}: Evolution (WhatsApp).
- GET  /webhooks/meta: verificación del webhook de Meta.
- POST /webhooks/meta: mensajes y lecturas de Instagram (Meta).
"""

import hmac
import json
import logging
from typing import Annotated

from arq.connections import ArqRedis
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.queue import enqueue_webhook_event
from app.core.rate_limit import enforce_rate_limit, redis_from
from app.models.enums import WebhookEventStatus
from app.services.channel_registration import WEBHOOK_SECRET_HEADER
from app.services.webhook_ingest import (
    InvalidSecretError,
    UnknownInstanceError,
    store_meta_events,
    store_webhook_event,
    verify_meta_signature,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks", tags=["webhooks"])

# Sin imágenes en base64 (base64=false), un aviso normal pesa unos pocos KB.
# Por encima de esto lo rechazamos para que nadie pueda llenarnos la base.
MAX_BODY_BYTES = 1_000_000


def get_session_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    """La fábrica de sesiones que creó la app al arrancar (las pruebas la reemplazan)."""
    return request.app.state.session_factory


def get_queue(request: Request) -> ArqRedis:
    """Conexión a la cola ingest (ARQ) creada al arrancar."""
    return request.app.state.queue


def error(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": detail})


@router.post("/evolution/{public_id}")
async def evolution_webhook(
    public_id: str,
    request: Request,
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)],
    queue: Annotated[ArqRedis, Depends(get_queue)],
) -> JSONResponse:
    await enforce_rate_limit(redis_from(request), scope="wh_evo", key=public_id, limit=300)
    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        return error(413, "Aviso demasiado grande")
    try:
        payload = json.loads(body)
    except ValueError:
        return error(400, "JSON no válido")
    if not isinstance(payload, dict) or not isinstance(payload.get("event"), str):
        return error(400, "Falta el campo event")

    try:
        stored = await store_webhook_event(
            public_id, request.headers.get(WEBHOOK_SECRET_HEADER), payload, factory
        )
    except UnknownInstanceError:
        # 404: Evolution no reintenta, y así un número borrado deja de insistir.
        return error(404, "Número desconocido")
    except InvalidSecretError:
        logger.warning("Webhook con secreto inválido para public_id=%s", public_id)
        return error(401, "Secreto inválido")

    if stored.event_id is not None and stored.status == WebhookEventStatus.PENDING:
        try:
            await enqueue_webhook_event(queue, stored.event_id, stored.tenant_id)
        except Exception:  # noqa: BLE001
            # El aviso ya está guardado: si Redis falla, el barrido del worker lo
            # encolará más tarde. A Evolution le respondemos 200 igualmente.
            logger.exception("No se pudo encolar el aviso %s", stored.event_id)

    return JSONResponse(
        {"status": "duplicate" if stored.duplicate else "stored", "event": stored.event_type}
    )


@router.get("/meta")
async def meta_verify(
    hub_mode: Annotated[str | None, Query(alias="hub.mode")] = None,
    hub_verify_token: Annotated[str | None, Query(alias="hub.verify_token")] = None,
    hub_challenge: Annotated[str | None, Query(alias="hub.challenge")] = None,
) -> PlainTextResponse:
    """Verificación del webhook de Meta: responde el challenge si el token coincide."""
    expected = get_settings().meta_verify_token.get_secret_value()
    if (
        hub_mode == "subscribe"
        and expected
        and hub_verify_token is not None
        and hmac.compare_digest(hub_verify_token, expected)
        and hub_challenge
    ):
        return PlainTextResponse(hub_challenge)
    return PlainTextResponse("No autorizado", status_code=403)


@router.post("/meta")
async def meta_webhook(
    request: Request,
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)],
    queue: Annotated[ArqRedis, Depends(get_queue)],
) -> JSONResponse:
    """Avisos de Instagram. Meta firma el cuerpo con la clave de la app (la de Instagram
    para Instagram Login, la de Meta para Facebook Login): vale cualquiera de las dos."""
    ip = request.client.host if request.client else "unknown"
    await enforce_rate_limit(redis_from(request), scope="wh_meta", key=ip, limit=300)
    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        return error(413, "Aviso demasiado grande")
    signature = request.headers.get("X-Hub-Signature-256")
    if not any(
        verify_meta_signature(body, signature, secret)
        for secret in get_settings().meta_webhook_secrets
    ):
        logger.warning("Webhook de Meta con firma inválida")
        return error(401, "Firma inválida")
    try:
        payload = json.loads(body)
    except ValueError:
        return error(400, "JSON no válido")
    if not isinstance(payload, dict) or payload.get("object") != "instagram":
        return JSONResponse({"status": "ignored"})

    stored = await store_meta_events(payload, factory)
    for event in stored:
        if event.event_id is not None and event.status == WebhookEventStatus.PENDING:
            try:
                await enqueue_webhook_event(queue, event.event_id, event.tenant_id)
            except Exception:  # noqa: BLE001 — el aviso ya está guardado; el barrido lo encola
                logger.exception("No se pudo encolar el aviso de Meta %s", event.event_id)
    return JSONResponse({"status": "stored", "events": len(stored)})
