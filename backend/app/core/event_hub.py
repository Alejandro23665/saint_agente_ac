"""Fan-out Hub en memoria para Server-Sent Events (/events).

Abre UNA única suscripción Redis PubSub (`psubscribe("saint:events:*")`) por proceso
FastAPI y reparte cada evento a las colas locales (`asyncio.Queue`) de las pestañas
conectadas de ese negocio. Así 500 pestañas usan 1 sola conexión a Redis en vez de 500.
"""

import asyncio
import contextlib
import json
import logging
import uuid
from collections import defaultdict
from collections.abc import AsyncIterator

from redis.asyncio import Redis

logger = logging.getLogger(__name__)

CHANNEL_PREFIX = "saint:events:"
CHANNEL_PATTERN = f"{CHANNEL_PREFIX}*"
QUEUE_MAXSIZE = 100
RECONNECT_SECONDS = 1.0


class EventHub:
    """Distribuye avisos de Redis PubSub a suscriptores locales por tenant_id."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis
        self._subscribers: dict[str, set[asyncio.Queue[dict]]] = defaultdict(set)
        self._task: asyncio.Task[None] | None = None
        self._stopped = False

    async def start(self) -> None:
        if self._task is not None:
            return
        self._stopped = False
        self._task = asyncio.create_task(self._run(), name="saint-event-hub")

    async def aclose(self) -> None:
        self._stopped = True
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        self._subscribers.clear()

    @contextlib.asynccontextmanager
    async def subscribe(self, tenant_id: uuid.UUID) -> AsyncIterator[asyncio.Queue[dict]]:
        key = str(tenant_id)
        queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=QUEUE_MAXSIZE)
        self._subscribers[key].add(queue)
        try:
            yield queue
        finally:
            bucket = self._subscribers.get(key)
            if bucket is not None:
                bucket.discard(queue)
                if not bucket:
                    self._subscribers.pop(key, None)

    def _dispatch(self, channel: str, payload: dict) -> None:
        if not channel.startswith(CHANNEL_PREFIX):
            return
        tenant_key = channel[len(CHANNEL_PREFIX) :]
        queues = self._subscribers.get(tenant_key)
        if not queues:
            return
        for queue in list(queues):
            if queue.full():
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(payload)

    async def _run(self) -> None:
        while not self._stopped:
            pubsub = self._redis.pubsub(ignore_subscribe_messages=True)
            try:
                await pubsub.psubscribe(CHANNEL_PATTERN)
                while not self._stopped:
                    message = await pubsub.get_message(timeout=1.0)
                    if message is None:
                        await asyncio.sleep(0)
                        continue
                    if message.get("type") != "pmessage":
                        continue
                    raw_ch = message.get("channel")
                    raw_data = message.get("data")
                    if raw_ch is None or raw_data is None:
                        continue
                    channel = raw_ch if isinstance(raw_ch, str) else raw_ch.decode()
                    try:
                        text = raw_data if isinstance(raw_data, str) else raw_data.decode()
                        payload = json.loads(text)
                    except (UnicodeDecodeError, ValueError):
                        continue
                    if isinstance(payload, dict):
                        self._dispatch(channel, payload)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                logger.warning("EventHub perdió conexión a Redis; reintentando…", exc_info=False)
                await asyncio.sleep(RECONNECT_SECONDS)
            finally:
                with contextlib.suppress(Exception):
                    await pubsub.punsubscribe()
                with contextlib.suppress(Exception):
                    await pubsub.aclose()
