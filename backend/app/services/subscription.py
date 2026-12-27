"""Estado comercial de un negocio: Demo limitada, Activo por pago o Suspendido.

El estado efectivo se calcula siempre en vivo contra la fecha actual y las respuestas de
IA ya consumidas, sin depender de un cron para frenar el gasto de tokens.
"""

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import LLMRun, Tenant
from app.models.enums import LLMRunStatus, SubscriptionStatus


class EffectiveSubscriptionStatus(StrEnum):
    ACTIVE = "active"  # cliente al día por pago
    DEMO = "demo"  # prueba gratis vigente y dentro del tope
    DEMO_EXPIRED = "demo_expired"  # venció la fecha de prueba
    DEMO_LIMIT_REACHED = "demo_limit_reached"  # agotó el tope de respuestas IA de la demo
    PAST_DUE = "past_due"  # venció la fecha de corte (paid_until)
    SUSPENDED = "suspended"  # suspendido manualmente por falta de pago
    BLOCKED = "blocked"  # is_active=False (bloqueo total de cuenta)


@dataclass(frozen=True)
class SubscriptionSnapshot:
    effective_status: EffectiveSubscriptionStatus
    subscription_status: SubscriptionStatus
    bot_allowed: bool
    plan: str | None
    trial_ends_at: datetime | None
    paid_until: datetime | None
    days_left: int | None
    ai_replies_used: int
    demo_ai_limit: int
    billing_contact_url: str | None


def _days_remaining(until: datetime | None, now: datetime) -> int | None:
    if until is None:
        return None
    seconds = (until - now).total_seconds()
    if seconds <= 0:
        return 0
    return math.ceil(seconds / 86_400)


def compute_snapshot(
    *,
    is_active: bool,
    subscription_status: SubscriptionStatus,
    plan: str | None,
    trial_ends_at: datetime | None,
    paid_until: datetime | None,
    demo_ai_limit: int,
    ai_replies_used: int,
    now: datetime | None = None,
    billing_contact_url: str | None = None,
) -> SubscriptionSnapshot:
    now = now or datetime.now(UTC)
    contact_url = (
        billing_contact_url
        if billing_contact_url is not None
        else (get_settings().billing_contact_url.strip() or None)
    )

    if not is_active:
        effective = EffectiveSubscriptionStatus.BLOCKED
        days_left = None
    elif subscription_status is SubscriptionStatus.SUSPENDED:
        effective = EffectiveSubscriptionStatus.SUSPENDED
        days_left = None
    elif subscription_status is SubscriptionStatus.DEMO:
        days_left = _days_remaining(trial_ends_at, now)
        if trial_ends_at is not None and trial_ends_at <= now:
            effective = EffectiveSubscriptionStatus.DEMO_EXPIRED
        elif demo_ai_limit > 0 and ai_replies_used >= demo_ai_limit:
            effective = EffectiveSubscriptionStatus.DEMO_LIMIT_REACHED
        else:
            effective = EffectiveSubscriptionStatus.DEMO
    else:
        days_left = _days_remaining(paid_until, now)
        if paid_until is not None and paid_until <= now:
            effective = EffectiveSubscriptionStatus.PAST_DUE
        else:
            effective = EffectiveSubscriptionStatus.ACTIVE

    bot_allowed = effective in (
        EffectiveSubscriptionStatus.ACTIVE,
        EffectiveSubscriptionStatus.DEMO,
    )
    return SubscriptionSnapshot(
        effective_status=effective,
        subscription_status=subscription_status,
        bot_allowed=bot_allowed,
        plan=plan,
        trial_ends_at=trial_ends_at,
        paid_until=paid_until,
        days_left=days_left,
        ai_replies_used=ai_replies_used,
        demo_ai_limit=demo_ai_limit,
        billing_contact_url=contact_url,
    )


async def count_ai_replies(session: AsyncSession, tenant: Tenant) -> int:
    """Respuestas exitosas de IA del negocio (para controlar el tope de Demo)."""
    total = await session.scalar(
        select(func.count())
        .select_from(LLMRun)
        .where(
            LLMRun.tenant_id == tenant.id,
            LLMRun.status == LLMRunStatus.OK,
            LLMRun.purpose == "reply",
        )
    )
    return int(total or 0)


async def snapshot_for_tenant(
    session: AsyncSession, tenant: Tenant, *, now: datetime | None = None
) -> SubscriptionSnapshot:
    used = (
        await count_ai_replies(session, tenant)
        if tenant.subscription_status is SubscriptionStatus.DEMO
        else 0
    )
    return compute_snapshot(
        is_active=tenant.is_active,
        subscription_status=tenant.subscription_status,
        plan=tenant.plan,
        trial_ends_at=tenant.trial_ends_at,
        paid_until=tenant.paid_until,
        demo_ai_limit=tenant.demo_ai_limit,
        ai_replies_used=used,
        now=now,
    )


async def can_bot_answer(
    session: AsyncSession, tenant: Tenant, *, now: datetime | None = None
) -> bool:
    """True si el estado comercial del negocio permite que el Agente IA responda."""
    snap = await snapshot_for_tenant(session, tenant, now=now)
    return snap.bot_allowed
