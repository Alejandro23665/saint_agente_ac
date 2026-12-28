"""Flujo de Instagram: webhook de Meta, procesamiento y envío. Meta se simula."""

import hashlib
import hmac
import json
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.webhooks import get_queue, get_session_factory
from app.core.config import get_settings
from app.core.security import encrypt
from app.db.session import tenant_session
from app.integrations.inbound_media import OpenRouterMedia
from app.integrations.instagram import SentMessage
from app.main import create_app
from app.models import ChannelInstance, Contact, Conversation, Message, WebhookEvent
from app.models.enums import (
    Channel,
    ChannelProvider,
    ContentType,
    ConversationMode,
    ConversationStatus,
    InstanceStatus,
    MessageDirection,
    MessageStatus,
    SenderType,
    TranscriptionStatus,
)
from app.services import inbound_media
from app.services import instagram as instagram_service
from app.services.meta_ingest import parse_message
from app.services.outbound import Senders, SendOutcome, send_queued_message
from app.services.webhook_processing import Outcome, process_event
from tests.test_auth import new_tenant

APP_SECRET = "secreto-meta"
IG_USER_ID = "17841400000000000"
CUSTOMER = "customer-igsid-1"


@pytest.fixture(autouse=True)
def settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("FERNET_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("META_APP_ID", "123456")
    monkeypatch.setenv("META_APP_SECRET", APP_SECRET)
    monkeypatch.setenv("META_VERIFY_TOKEN", "verifica")
    get_settings.cache_clear()
    monkeypatch.setattr(get_settings(), "jwt_secret", SecretStr("x" * 40))
    yield
    get_settings.cache_clear()


@pytest.fixture
def factory(app_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(app_engine, expire_on_commit=False)


class FakeQueue:
    default_queue_name = "saint:ingest"

    def __init__(self) -> None:
        self.jobs: list[tuple] = []

    async def enqueue_job(self, name: str, *args, **kwargs):
        self.jobs.append((name, args, kwargs))
        return object()


@pytest.fixture
async def client(factory, app_engine) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()
    app.dependency_overrides[get_session_factory] = lambda: factory
    app.dependency_overrides[get_queue] = lambda: FakeQueue()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def instagram_account(owner_engine: AsyncEngine, *, token: str = "token-ig") -> tuple:
    tenant = await new_tenant(owner_engine, "Panaderia")
    ig = f"1784{uuid.uuid4().hex[:12]}"  # único por prueba: la base es compartida
    async with AsyncSession(owner_engine) as s, s.begin():
        instance = ChannelInstance(
            tenant_id=tenant.id,
            public_id=f"ig-{uuid.uuid4().hex[:8]}",
            channel=Channel.INSTAGRAM,
            provider=ChannelProvider.META_CLOUD,
            display_identifier="@panaderia",
            status=InstanceStatus.OPEN,
            instance_token_encrypted=encrypt(token),
            settings={
                "ig_user_id": ig,
                "connect_method": "instagram",
                "token_expires_at": None,
            },
        )
        s.add(instance)
        await s.flush()
        instance_id = instance.id
    return tenant, instance_id, ig


def messaging(
    ig: str, mid: str, text: str | None = None, *, echo: bool = False, attachments=None
) -> dict:
    sender = ig if echo else CUSTOMER
    recipient = CUSTOMER if echo else ig
    message: dict = {"mid": mid}
    if text is not None:
        message["text"] = text
    if echo:
        message["is_echo"] = True
    if attachments:
        message["attachments"] = attachments
    return {
        "sender": {"id": sender},
        "recipient": {"id": recipient},
        "timestamp": int(datetime.now(UTC).timestamp() * 1000),
        "message": message,
    }


def sign(body: bytes) -> str:
    return "sha256=" + hmac.new(APP_SECRET.encode(), body, hashlib.sha256).hexdigest()


async def post(client, payload: dict, *, signature: str | None = None) -> httpx.Response:
    body = json.dumps(payload).encode()
    return await client.post(
        "/webhooks/meta", content=body, headers={"X-Hub-Signature-256": signature or sign(body)}
    )


async def events(owner_engine: AsyncEngine, tenant_id) -> list[WebhookEvent]:
    async with AsyncSession(owner_engine) as s:
        return list(
            await s.scalars(
                select(WebhookEvent)
                .where(WebhookEvent.tenant_id == tenant_id)
                .order_by(WebhookEvent.received_at)
            )
        )


def test_parsear_texto_adjunto_y_eco() -> None:
    text = parse_message(messaging(IG_USER_ID, "m1", "Hola"))
    assert text and text.external_id == "m1" and text.remote_jid == CUSTOMER
    assert text.content_type == ContentType.TEXT and text.from_me is False

    photo = parse_message(
        messaging(IG_USER_ID, "m2", attachments=[{"type": "image", "payload": {"url": "http://x"}}])
    )
    assert photo and photo.content_type == ContentType.IMAGE and photo.remote_jid == CUSTOMER

    echo = parse_message(messaging(IG_USER_ID, "m3", "Respuesta", echo=True))
    assert (
        echo and echo.from_me is True and echo.remote_jid == CUSTOMER
    )  # el cliente es el destinatario


async def test_verificacion_y_firma_del_webhook(client) -> None:
    ok = await client.get(
        "/webhooks/meta",
        params={"hub.mode": "subscribe", "hub.verify_token": "verifica", "hub.challenge": "123"},
    )
    assert ok.status_code == 200 and ok.text == "123"
    bad = await client.get(
        "/webhooks/meta",
        params={"hub.mode": "subscribe", "hub.verify_token": "otro", "hub.challenge": "123"},
    )
    assert bad.status_code == 403

    payload = {"object": "instagram", "entry": []}
    assert (await post(client, payload, signature="sha256=malo")).status_code == 401


async def test_el_webhook_acepta_la_firma_con_la_clave_de_instagram(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Con Instagram Login, Meta firma con la clave de la app de Instagram (no la de Meta).
    ig_secret = "secreto-instagram"
    monkeypatch.setattr(get_settings(), "instagram_app_id", "999")
    monkeypatch.setattr(get_settings(), "instagram_app_secret", SecretStr(ig_secret))
    body = json.dumps({"object": "instagram", "entry": []}).encode()
    firma_ig = "sha256=" + hmac.new(ig_secret.encode(), body, hashlib.sha256).hexdigest()
    ok = await client.post(
        "/webhooks/meta", content=body, headers={"X-Hub-Signature-256": firma_ig}
    )
    assert ok.status_code == 200
    # La de Meta (Facebook Login) sigue sirviendo.
    assert (await post(client, {"object": "instagram", "entry": []})).status_code == 200


async def test_un_mensaje_llega_se_guarda_y_se_procesa(client, owner_engine, factory) -> None:
    tenant, _, ig = await instagram_account(owner_engine)
    payload = {
        "object": "instagram",
        "entry": [{"id": ig, "messaging": [messaging(ig, "m1", "Hola")]}],
    }
    response = await post(client, payload)
    assert response.status_code == 200 and response.json()["events"] == 1

    [event] = await events(owner_engine, tenant.id)
    assert event.event_type == "meta:message" and event.external_id == "m1"
    # El mismo aviso otra vez no se guarda dos veces.
    await post(client, payload)
    assert len(await events(owner_engine, tenant.id)) == 1

    result = await process_event(event.id, tenant.id, factory=factory)
    assert result.outcome == Outcome.PROCESSED and result.reply_conversation_id is not None
    async with AsyncSession(owner_engine) as s:
        [contact] = await s.scalars(select(Contact).where(Contact.tenant_id == tenant.id))
        [message] = await s.scalars(select(Message).where(Message.tenant_id == tenant.id))
    assert contact.channel is Channel.INSTAGRAM and contact.external_id == CUSTOMER
    assert contact.phone_e164 is None
    assert (
        message.direction is MessageDirection.INBOUND and message.sender_type is SenderType.CONTACT
    )


async def test_una_imagen_de_meta_se_analiza_y_se_descarta_su_url(
    client, owner_engine, factory, monkeypatch
) -> None:
    tenant, _, ig = await instagram_account(owner_engine)
    url = "https://static.cdninstagram.com/asset?token=simulado"
    item = messaging(ig, "m-image", attachments=[{"type": "image", "payload": {"url": url}}])
    received = await post(client, {
        "object": "instagram", "entry": [{"id": ig, "messaging": [item]}],
    })
    assert received.status_code == 200
    [event] = await events(owner_engine, tenant.id)
    result = await process_event(event.id, tenant.id, factory=factory)
    assert result.media_message_id is not None

    async def download(target, limit):
        assert target == url and limit == 5 * 1024 * 1024
        return b"\x89PNG\r\n\x1a\n" + bytes(20), "image/png", "foto.png"

    async def notify(conversation_id):
        assert conversation_id == result.reply_conversation_id

    def vision(request):
        assert request.url.path == "/api/v1/chat/completions"
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "Una caja de té"}}],
            "usage": {"prompt_tokens": 10},
        })

    monkeypatch.setattr(inbound_media, "download_meta", download)
    ai = OpenRouterMedia("test", "whisper", "vision", transport=httpx.MockTransport(vision))
    try:
        await inbound_media.process_media(
            result.media_message_id, tenant.id, None, ai, notify, factory=factory
        )
    finally:
        await ai.aclose()
    async with tenant_session(tenant.id, factory=factory) as session:
        message = await session.get(Message, result.media_message_id)
        assert message.transcription_status == TranscriptionStatus.DONE
        assert message.transcript == "Una caja de té"
        assert "url" not in message.media


async def test_el_eco_de_nuestro_bot_no_pasa_a_humano(client, owner_engine, factory) -> None:
    """Meta devuelve un mid distinto en POST /messages que en el eco: no debe apagar el bot."""
    tenant, instance, ig = await instagram_account(owner_engine)
    # 1) Llega mensaje del cliente.
    await post(
        client,
        {
            "object": "instagram",
            "entry": [{"id": ig, "messaging": [messaging(ig, "m-in", "Hola")]}],
        },
    )
    evs = await events(owner_engine, tenant.id)
    await process_event(evs[0].id, tenant.id, factory=factory)

    # 2) El bot envía su respuesta (guardada con el id que devolvió POST /messages).
    async with AsyncSession(owner_engine) as s:
        conv = await s.scalar(select(Conversation).where(Conversation.tenant_id == tenant.id))
        s.add(
            Message(
                tenant_id=tenant.id,
                conversation_id=conv.id,
                channel_instance_id=instance,
                direction=MessageDirection.OUTBOUND,
                sender_type=SenderType.BOT,
                content_type=ContentType.TEXT,
                text="¡Hola! ¿En qué te ayudo?",
                external_id="new_ig_dm_item_id_distinto",
                status=MessageStatus.SENT,
            )
        )
        await s.commit()

    # 3) Meta manda el eco del mismo mensaje con otro mid (`ig_dm_item...`).
    await post(
        client,
        {
            "object": "instagram",
            "entry": [
                {
                    "id": ig,
                    "messaging": [
                        messaging(ig, "ig_dm_item_otro_id", "¡Hola! ¿En qué te ayudo?", echo=True)
                    ],
                }
            ],
        },
    )
    evs = await events(owner_engine, tenant.id)
    await process_event(evs[-1].id, tenant.id, factory=factory)

    async with AsyncSession(owner_engine) as s:
        conv = await s.scalar(select(Conversation).where(Conversation.tenant_id == tenant.id))
        msgs = list(await s.scalars(select(Message).where(Message.conversation_id == conv.id)))
    assert conv.mode == ConversationMode.BOT
    assert len(msgs) == 2  # solo el del cliente y el del bot, sin duplicado


async def test_el_eco_del_dueno_pasa_a_humano(client, owner_engine, factory) -> None:
    tenant, _, ig = await instagram_account(owner_engine)
    for mid, text, echo in (("m1", "Hola", False), ("m2", "Te atiendo yo", True)):
        payload = {
            "object": "instagram",
            "entry": [{"id": ig, "messaging": [messaging(ig, mid, text, echo=echo)]}],
        }
        await post(client, payload)
    for event in await events(owner_engine, tenant.id):
        await process_event(event.id, tenant.id, factory=factory)

    async with AsyncSession(owner_engine) as s:
        [conversation] = await s.scalars(
            select(Conversation).where(Conversation.tenant_id == tenant.id)
        )
        messages = list(
            await s.scalars(
                select(Message).where(Message.tenant_id == tenant.id).order_by(Message.created_at)
            )
        )
    assert conversation.mode is ConversationMode.HUMAN and conversation.needs_followup is True
    assert messages[-1].sender_type is SenderType.HUMAN_PHONE


class FakeInstagram:
    def __init__(self, *, fail: Exception | None = None) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.fail = fail

    async def send_text(self, token: str, igsid: str, text: str) -> SentMessage:
        if self.fail:
            raise self.fail
        self.sent.append((token, igsid, text))
        return SentMessage(message_id="mid-enviado")


async def queued(owner_engine, tenant_id, instance_id, text, *, last_inbound=None) -> uuid.UUID:
    async with AsyncSession(owner_engine) as s, s.begin():
        contact = Contact(tenant_id=tenant_id, channel=Channel.INSTAGRAM, external_id=CUSTOMER)
        s.add(contact)
        await s.flush()
        conversation = Conversation(
            tenant_id=tenant_id,
            channel_instance_id=instance_id,
            contact_id=contact.id,
            last_inbound_at=last_inbound or datetime.now(UTC),
        )
        s.add(conversation)
        await s.flush()
        message = Message(
            tenant_id=tenant_id,
            conversation_id=conversation.id,
            channel_instance_id=instance_id,
            direction=MessageDirection.OUTBOUND,
            sender_type=SenderType.BOT,
            content_type=ContentType.TEXT,
            text=text,
            status=MessageStatus.QUEUED,
        )
        s.add(message)
        await s.flush()
        return message.id


async def test_enviar_por_instagram_recorta_y_guarda_el_id(owner_engine, factory) -> None:
    tenant, instance_id, _ = await instagram_account(owner_engine, token="token-largo")
    message_id = await queued(owner_engine, tenant.id, instance_id, "x" * 1200)

    fake = FakeInstagram()
    result = await send_queued_message(
        message_id, tenant.id, Senders(instagram=fake), factory=factory
    )
    assert result.outcome == SendOutcome.SENT
    token, igsid, text = fake.sent[0]
    assert token == "token-largo" and igsid == CUSTOMER and len(text) == 1000  # recortado
    async with AsyncSession(owner_engine) as s:
        message = await s.get(Message, message_id)
    assert message.status is MessageStatus.SENT and message.external_id == "mid-enviado"


async def test_fuera_de_las_24h_no_se_envia(owner_engine, factory) -> None:
    tenant, instance_id, _ = await instagram_account(owner_engine)
    old = datetime.now(UTC) - timedelta(hours=30)
    message_id = await queued(owner_engine, tenant.id, instance_id, "Hola", last_inbound=old)

    fake = FakeInstagram()
    result = await send_queued_message(
        message_id, tenant.id, Senders(instagram=fake), factory=factory
    )
    assert result.outcome == SendOutcome.FAILED and "24 h" in (result.error or "")
    assert fake.sent == []
    async with AsyncSession(owner_engine) as s:
        message = await s.get(Message, message_id)
    assert message.status is MessageStatus.FAILED


class FakeRefresh:
    def __init__(self) -> None:
        self.refreshed: list[str] = []

    async def refresh_token(self, token: str):
        self.refreshed.append(token)
        from app.integrations.instagram import LongToken

        return LongToken(access_token="token-nuevo", expires_in=5_000_000)


async def test_renovar_tokens_por_vencer(owner_engine, factory) -> None:
    tenant, instance_id, _ = await instagram_account(owner_engine, token="token-viejo")
    soon = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    async with AsyncSession(owner_engine) as s, s.begin():
        row = await s.get(ChannelInstance, instance_id)
        row.settings = {**row.settings, "token_expires_at": soon}

    fake = FakeRefresh()
    touched = await instagram_service.refresh_due_tokens(fake, factory=factory)
    assert touched == [tenant.id] and fake.refreshed == ["token-viejo"]
    async with AsyncSession(owner_engine) as s:
        row = await s.get(ChannelInstance, instance_id)
    assert instagram_service.decrypt(row.instance_token_encrypted) == "token-nuevo"
    assert row.settings["token_expires_at"] > soon

    # Uno que vence lejos no se toca.
    async with AsyncSession(owner_engine) as s, s.begin():
        row = await s.get(ChannelInstance, instance_id)
        row.settings = {
            **row.settings,
            "token_expires_at": (datetime.now(UTC) + timedelta(days=50)).isoformat(),
        }
    fake.refreshed.clear()
    assert await instagram_service.refresh_due_tokens(fake, factory=factory) == []


def test_el_filtro_de_pruebas_para_instagram(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from app.services import bot_reply

    contact = SimpleNamespace(
        blocked=False,
        opted_out_at=None,
        is_group=False,
        channel=Channel.INSTAGRAM,
        external_id="123",
        display_name="@ana",
        phone_e164=None,
    )
    conversation = SimpleNamespace(status=ConversationStatus.OPEN, mode=ConversationMode.BOT)
    tenant = SimpleNamespace(is_active=True, deleted_at=None)

    monkeypatch.setattr(get_settings(), "bot_test_instagram", "")
    assert bot_reply._bot_answers(tenant, conversation, contact) is True  # noqa: SLF001
    monkeypatch.setattr(get_settings(), "bot_test_instagram", "@otro")
    assert bot_reply._bot_answers(tenant, conversation, contact) is False  # noqa: SLF001
    for value in ("123", "@ana"):
        monkeypatch.setattr(get_settings(), "bot_test_instagram", value)
        assert bot_reply._bot_answers(tenant, conversation, contact) is True  # noqa: SLF001
