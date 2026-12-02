"""Limitador de peticiones de ventana fija respaldado por Redis (fail-open).

Si Redis no está disponible o devuelve un error de red, se deja pasar la petición
para no tumbar rutas críticas por un fallo pasajero de caché.
"""

from fastapi import HTTPException, Request, status
from redis.asyncio import Redis
from redis.exceptions import RedisError

DEFAULT_DETAIL = "Demasiadas peticiones seguidas. Espera un momento e inténtalo de nuevo."


def redis_from(request: Request) -> Redis | None:
    """Devuelve la instancia de Redis del estado de la app, o None si no existe."""
    return getattr(request.app.state, "redis", None)


async def enforce_rate_limit(
    redis: Redis | None,
    *,
    scope: str,
    key: str,
    limit: int,
    window_seconds: int = 60,
    detail: str = DEFAULT_DETAIL,
) -> None:
    """Incrementa el contador para (scope, key) y lanza HTTP 429 si excede `limit`."""
    if redis is None or not key:
        return
    redis_key = f"saint:rl:{scope}:{key}"
    try:
        count = int(await redis.incr(redis_key))
        if count == 1:
            await redis.expire(redis_key, window_seconds)
        if count > limit:
            ttl = int(await redis.ttl(redis_key))
            retry_after = max(ttl, 1)
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                detail,
                headers={"Retry-After": str(retry_after)},
            )
    except HTTPException:
        raise
    except RedisError:
        return
