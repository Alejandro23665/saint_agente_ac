"""Pruebas de Comentarios de Instagram: webhooks, firma, idempotencia, RLS, IA y respuestas."""

import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.security import encrypt
from app.db.session import tenant_session
from app.integrations.instagram import InstagramClient
from app.models import ChannelInstance, InstagramComment, WebhookEvent
from app.models.enums import Channel, InstanceStatus, MembershipRole
from app.services import instagram_comments
from app.services.members import Member
from app.services.webhook_processing import process_event
from tests.test_auth import create_user
from tests.test_inbox import AGENT, headers_for, setup
from tests.test_inbox import client as client
from tests.test_inbox import jwt_secret as jwt_secret
from tests.test_inbox import queue as queue


def _meta_sig(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


async def _create_ig_account(app_engine, tenant_id: uuid.UUID, ig_user_id: str) -> ChannelInstance:
    factory = async_sessionmaker(app_engine, expire_on_commit=False, class_=AsyncSession)
    async with tenant_session(tenant_id, factory=factory) as session:
        inst = ChannelInstance(
            tenant_id=tenant_id,
            public_id=f"ig-{uuid.uuid4().hex[:12]}",
            channel=Channel.INSTAGRAM,
            display_identifier="@panaderia_ig",
            status=InstanceStatus.OPEN,
            instance_token_encrypted=encrypt("fake-ig-token-123"),
            settings={
                "ig_user_id": ig_user_id,
                "auth_method": "instagram",
                "comments_enabled": True,
            },
        )
        session.add(inst)
        await session.flush()
        await session.refresh(inst)
        return inst


async def test_ig_comments_webhook_signature_idempotency_rls_ai_draft_and_replies(
    client, owner_engine, app_engine, monkeypatch
):
    secret = "test-meta-secret-123"
    monkeypatch.setenv("INSTAGRAM_APP_SECRET", secret)
    monkeypatch.setenv("META_APP_SECRET", secret)
    monkeypatch.setattr(instagram_comments, "build_llm", lambda: None)
    get_settings.cache_clear()

    tenant, owner = await setup(owner_engine)
    _, outsider = await setup(owner_engine)
    agent = await create_user(owner_engine, (tenant, AGENT))
    owner_headers = await headers_for(client, owner)
    agent_headers = await headers_for(client, agent)
    other_headers = await headers_for(client, outsider)

    ig_user_id = f"1784140{uuid.uuid4().hex[:8]}"
    inst = await _create_ig_account(app_engine, tenant.id, ig_user_id)
    comment_ext_id = f"17999{uuid.uuid4().hex[:10]}"

    payload = {
        "object": "instagram",
        "entry": [
            {
                "id": ig_user_id,
                "time": int(datetime.now(UTC).timestamp()),
                "changes": [
                    {
                        "field": "comments",
                        "value": {
                            "id": comment_ext_id,
                            "text": "¿Cuánto cuesta la caja de 12 croissants?",
                            "from": {"id": "999888777", "username": "sofia_cliente"},
                            "media": {"id": "media_456", "media_product_type": "FEED"},
                        },
                    }
                ],
            }
        ],
    }
    raw = json.dumps(payload).encode()

    # Firma inválida -> 401
    bad = await client.post(
        "/webhooks/meta",
        content=raw,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": "sha256=invalida"},
    )
    assert bad.status_code == 401

    # Firma válida -> guarda evento y reintento duplicado es idempotente
    sig = _meta_sig(raw, secret)
    ok1 = await client.post(
        "/webhooks/meta",
        content=raw,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": sig},
    )
    assert ok1.status_code == 200, ok1.text
    assert ok1.json()["events"] == 1

    ok2 = await client.post(
        "/webhooks/meta",
        content=raw,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": sig},
    )
    assert ok2.status_code == 200

    # Solo 1 webhook_event guardado (idempotencia) y lo procesamos con process_event
    factory = async_sessionmaker(app_engine, expire_on_commit=False, class_=AsyncSession)
    async with tenant_session(tenant.id, factory=factory) as session:
        ev_ids = list(
            (
                await session.scalars(
                    select(WebhookEvent.id).where(
                        WebhookEvent.channel_instance_id == inst.id,
                        WebhookEvent.event_type == "meta:comment",
                    )
                )
            ).all()
        )
    assert len(ev_ids) == 1
    await process_event(ev_ids[0], tenant.id, factory=factory)

    # Aislamiento RLS: otro negocio no ve el comentario
    assert (await client.get("/instagram/comments", headers=other_headers)).json() == []

    # El negocio dueño sí lo ve
    listed = (await client.get("/instagram/comments", headers=owner_headers)).json()
    assert len(listed) == 1
    cid = listed[0]["id"]
    assert listed[0]["author_username"] == "sofia_cliente"
    assert listed[0]["status"] == "pending"

    # Permisos: agente no puede asignar a otro usuario (403)
    assert (
        await client.patch(
            f"/instagram/comments/{cid}",
            json={"assigned_user_id": str(owner.id)},
            headers=agent_headers,
        )
    ).status_code == 403

    # Borrador IA: se guarda para revisión sin publicar automáticamente
    draft_resp = await client.post(
        f"/instagram/comments/{cid}/ai-draft", headers=agent_headers
    )
    assert draft_resp.status_code == 200, draft_resp.text
    draft = draft_resp.json()
    assert draft["ai_draft_text"]
    assert draft["public_reply_count"] == 0
    assert draft["status"] == "in_review"

    # Respuesta pública con cliente Meta simulado + prevención de doble envío
    def _mock_ok(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/replies"):
            return httpx.Response(200, json={"id": "ig_reply_001"})
        if request.url.path.endswith("/messages"):
            return httpx.Response(200, json={"message_id": "ig_dm_001"})
        return httpx.Response(404, json={"error": {"message": "not found"}})

    ig_mock = InstagramClient(
        "app_id", "app_secret", transport=httpx.MockTransport(_mock_ok)
    )
    owner_member = Member(user_id=owner.id, tenant_id=tenant.id, role=MembershipRole.OWNER)
    async with tenant_session(tenant.id, owner.id, factory=factory) as session:
        res = await instagram_comments.send_reply(
            session,
            owner_member,
            uuid.UUID(cid),
            "public",
            instagram_comments.CommentReplyInput(
                text="¡Hola Sofía! Te respondemos por DM.", idempotency_key="idem-pub-1"
            ),
            ig_client=ig_mock,
        )
        assert res.public_reply_count == 1
        assert res.status == "replied"
        assert res.replies[0].status == "sent"
        assert res.replies[0].external_reply_id == "ig_reply_001"

        # Doble envío con misma idempotency_key -> ConflictError
        try:
            await instagram_comments.send_reply(
                session,
                owner_member,
                uuid.UUID(cid),
                "public",
                instagram_comments.CommentReplyInput(
                    text="¡Hola Sofía! Te respondemos por DM.", idempotency_key="idem-pub-1"
                ),
                ig_client=ig_mock,
            )
            raise AssertionError("Debió rechazar doble envío")
        except Exception as exc:
            assert "doble envío" in str(exc).lower()

        # Respuesta privada (permitida 1 sola vez dentro de 7 días)
        priv = await instagram_comments.send_reply(
            session,
            owner_member,
            uuid.UUID(cid),
            "private",
            instagram_comments.CommentReplyInput(
                text="Hola Sofía, la caja cuesta $18.", idempotency_key="idem-priv-1"
            ),
            ig_client=ig_mock,
        )
        assert priv.private_reply_sent is True
        assert priv.can_private_reply is False
    await ig_mock.aclose()

    # Error 401 de Meta (token expirado): marca reply failed y cierra instancia
    def _mock_401(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "Session has expired"}})

    ig_401 = InstagramClient(
        "app_id", "app_secret", transport=httpx.MockTransport(_mock_401)
    )
    async with tenant_session(tenant.id, owner.id, factory=factory) as session:
        failed = await instagram_comments.send_reply(
            session,
            owner_member,
            uuid.UUID(cid),
            "public",
            instagram_comments.CommentReplyInput(
                text="Segundo intento", idempotency_key="idem-pub-401"
            ),
            ig_client=ig_401,
        )
        assert failed.last_error is not None
        assert "401" in failed.last_error
        refreshed_inst = await session.get(ChannelInstance, inst.id)
        assert refreshed_inst is not None
        assert refreshed_inst.status == InstanceStatus.CLOSE
    await ig_401.aclose()

    # Estado interno 'ignored' + historial auditable
    ign = await client.patch(
        f"/instagram/comments/{cid}", json={"status": "ignored"}, headers=owner_headers
    )
    assert ign.status_code == 200
    assert ign.json()["status"] == "ignored"
    event_types = {e["event_type"] for e in ign.json()["events"]}
    expected_events = {
        "received",
        "ai_draft",
        "public_reply",
        "private_reply",
        "error",
        "status_changed",
    }
    assert expected_events <= event_types

    # Ventana > 7 días deshabilita respuesta privada
    async with tenant_session(tenant.id, factory=factory) as session:
        await session.execute(
            update(InstagramComment)
            .where(InstagramComment.id == uuid.UUID(cid))
            .values(
                private_reply_sent=False,
                commented_at=datetime.now(UTC) - timedelta(days=8),
            )
        )
        await session.execute(
            update(ChannelInstance)
            .where(ChannelInstance.id == inst.id)
            .values(status=InstanceStatus.OPEN)
        )
    old_detail = (await client.get(f"/instagram/comments/{cid}", headers=owner_headers)).json()
    assert old_detail["can_private_reply"] is False
    assert "7 días" in (old_detail["private_reply_unavailable_reason"] or "")

    get_settings.cache_clear()
