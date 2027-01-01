"""Bandeja de conversaciones del panel (bloque 5.4)."""

import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from pydantic import SecretStr
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.auth import get_redis
from app.api.webhooks import get_queue, get_session_factory
from app.core.config import get_settings
from app.main import create_app
from app.models import Contact, Conversation, HandoffEvent, Message, WebhookEvent
from app.models.enums import (
    ContentType,
    ConversationMode,
    ConversationStatus,
    MembershipRole,
    MessageDirection,
    MessageStatus,
    SenderType,
    TranscriptionStatus,
)
from tests.factories import create_contact, create_conversation, create_instance
from tests.test_auth import SECRET, Person, bearer, create_user, login, new_tenant

OWNER, ADMIN, AGENT = MembershipRole.OWNER, MembershipRole.ADMIN, MembershipRole.AGENT


@pytest.fixture(autouse=True)
def jwt_secret(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(get_settings(), "jwt_secret", SecretStr(SECRET))
    yield


class FakeQueue:
    default_queue_name = "test"

    def __init__(self) -> None:
        self.jobs: list[tuple] = []

    async def enqueue_job(self, *args, **kwargs):
        self.jobs.append(args)
        return object()


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
async def client(app_engine: AsyncEngine, queue: FakeQueue) -> AsyncIterator[httpx.AsyncClient]:
    factory = async_sessionmaker(app_engine, expire_on_commit=False)
    redis = Redis.from_url(get_settings().redis_url)
    app = create_app()
    app.dependency_overrides[get_session_factory] = lambda: factory
    app.dependency_overrides[get_redis] = lambda: redis
    app.dependency_overrides[get_queue] = lambda: queue
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://panel.test") as c:
        yield c
    keys = [k async for k in redis.scan_iter("saint:login-fail:*")]
    if keys:
        await redis.delete(*keys)
    await redis.aclose()


async def headers_for(client: httpx.AsyncClient, person: Person) -> dict[str, str]:
    return bearer(await login(client, person.email))


async def chat(owner_engine: AsyncEngine, tenant, texts=("Hola", "¿Tienen pan?"), name="María"):
    """Una conversación con mensajes del cliente, el más nuevo al final."""
    async with AsyncSession(owner_engine, expire_on_commit=False) as s, s.begin():
        instance = await create_instance(s, tenant)
        contact = await create_contact(s, tenant)
        contact.display_name = name
        contact.phone_e164 = "+58412" + uuid.uuid4().hex[:7].translate(
            str.maketrans("abcdef", "123456")
        )
        conversation = await create_conversation(s, tenant, instance, contact)
        start = datetime.now(UTC) - timedelta(minutes=10)
        for i, text in enumerate(texts):
            s.add(
                Message(
                    tenant_id=tenant.id,
                    conversation_id=conversation.id,
                    channel_instance_id=instance.id,
                    direction=MessageDirection.INBOUND,
                    sender_type=SenderType.CONTACT,
                    text=text,
                    status=MessageStatus.RECEIVED,
                    created_at=start + timedelta(minutes=i),
                )
            )
        conversation.last_inbound_at = start + timedelta(minutes=len(texts))
        conversation.last_message_at = conversation.last_inbound_at
        return conversation


async def setup(owner_engine: AsyncEngine, role: MembershipRole = OWNER):
    tenant = await new_tenant(owner_engine, "Panaderia")
    person = await create_user(owner_engine, (tenant, role))
    return tenant, person


async def test_bandeja_y_mensajes(client, owner_engine) -> None:
    tenant, owner = await setup(owner_engine)
    older = await chat(owner_engine, tenant, ("Buenas",), name="Pedro")
    newer = await chat(owner_engine, tenant)
    async with AsyncSession(owner_engine) as s, s.begin():
        row = await s.get(Conversation, older.id)
        row.last_message_at = datetime.now(UTC) - timedelta(hours=1)
    headers = await headers_for(client, owner)

    inbox = (await client.get("/conversations", headers=headers)).json()
    assert [c["id"] for c in inbox] == [str(newer.id), str(older.id)]
    first = inbox[0]
    assert first["contact"]["name"] == "María"
    assert first["last_message"] == {"text": "¿Tienen pan?", "direction": "inbound"}
    assert first["waiting_reply"] is True and first["mode"] == "bot"

    page2 = await client.get(
        "/conversations",
        params={"limit": 1, "before": inbox[0]["last_message_at"]},
        headers=headers,
    )
    assert [c["id"] for c in page2.json()] == [str(older.id)]
    found = await client.get("/conversations", params={"q": "pedr"}, headers=headers)
    assert [c["id"] for c in found.json()] == [str(older.id)]

    messages = (await client.get(f"/conversations/{newer.id}/messages", headers=headers)).json()
    assert [m["text"] for m in messages] == ["Hola", "¿Tienen pan?"]  # el más viejo arriba
    earlier = await client.get(
        f"/conversations/{newer.id}/messages",
        params={"before": messages[1]["created_at"]},
        headers=headers,
    )
    assert [m["text"] for m in earlier.json()] == ["Hola"]


async def test_audio_es_privado_caduca_y_no_se_incluye_en_el_listado(client, owner_engine) -> None:
    tenant, owner = await setup(owner_engine)
    _, outsider = await setup(owner_engine)
    conversation = await chat(owner_engine, tenant, ("Audio",))
    async with AsyncSession(owner_engine) as s, s.begin():
        message = await s.scalar(select(Message).where(Message.conversation_id == conversation.id))
        message.content_type = ContentType.AUDIO
        message.transcription_status = TranscriptionStatus.DONE
        message.transcript = "Dos panes"
        message.audio_data = b"OggS"
        message.audio_mime = "audio/ogg"
        message.audio_expires_at = datetime.now(UTC) + timedelta(days=1)
        message_id = message.id

    headers = await headers_for(client, owner)
    base = f"/conversations/{conversation.id}/messages"
    [entry] = (await client.get(base, headers=headers)).json()
    assert entry["audio_available"] and entry["transcription_status"] == "done"
    assert entry["transcript"] == "Dos panes" and "audio_data" not in entry
    path = f"{base}/{message_id}/audio"
    audio = await client.get(path, headers=headers)
    assert audio.status_code == 200 and audio.content == b"OggS"
    assert audio.headers["Cache-Control"] == "private, no-store"
    assert (await client.get(path, headers=await headers_for(client, outsider))).status_code == 404
    async with AsyncSession(owner_engine) as s, s.begin():
        message = await s.get(Message, message_id)
        message.audio_expires_at = datetime.now(UTC) - timedelta(days=1)
    assert (await client.get(path, headers=headers)).status_code == 404


async def test_foto_privada_y_reintento_de_adjunto_conservan_el_estado_del_chat(
    client, owner_engine, queue,
) -> None:
    tenant, owner = await setup(owner_engine)
    _, outsider = await setup(owner_engine)
    conversation = await chat(owner_engine, tenant, ("Foto",))
    image = b"\x89PNG\r\n\x1a\n"
    async with AsyncSession(owner_engine) as s, s.begin():
        message = await s.scalar(select(Message).where(Message.conversation_id == conversation.id))
        message.content_type = ContentType.IMAGE
        message.external_id = "foto-reintento"
        message.image_mime = "image/png"
        message.image_data = image
        message.image_expires_at = datetime.now(UTC) + timedelta(days=1)
        message.processed_at = datetime.now(UTC)
        message.transcription_status = TranscriptionStatus.FAILED
        message.media_error = "openrouter_402"
        event = WebhookEvent(
            tenant_id=tenant.id, channel_instance_id=message.channel_instance_id,
            event_type="messages.upsert", external_id=message.external_id,
            payload={"data": {"key": {"id": message.external_id}}},
        )
        s.add(event)
        await s.flush()
        message_id, event_id = message.id, event.id

    headers = await headers_for(client, owner)
    other = await headers_for(client, outsider)
    base = f"/conversations/{conversation.id}/messages"
    path = f"{base}/{message_id}"
    [entry] = (await client.get(base, headers=headers)).json()
    assert entry["image_available"] and entry["media_retry_available"]
    assert entry["media_error"] == "openrouter_402" and "image_data" not in entry
    photo = await client.get(f"{path}/image", headers=headers)
    assert photo.content == image and photo.headers["Content-Type"] == "image/png"
    assert photo.headers["Cache-Control"] == "private, no-store"
    assert (await client.get(f"{path}/image", headers=other)).status_code == 404
    assert (await client.post(f"{path}/retry-media", headers=other)).status_code == 404
    assert (await client.post(f"{path}/retry-media", headers=headers)).status_code == 202
    assert (await client.post(f"{path}/retry-media", headers=headers)).status_code == 409
    assert len(queue.jobs) == 1 and queue.jobs[0][0] == "process_message_media"
    async with AsyncSession(owner_engine) as s, s.begin():
        message = await s.get(Message, message_id)
        assert message.processed_at and message.media_event_id == event_id
        assert message.transcription_status == TranscriptionStatus.PENDING
        message.image_expires_at = datetime.now(UTC) - timedelta(days=1)
    assert (await client.get(f"{path}/image", headers=headers)).status_code == 404


async def test_intenciones_y_analisis_respetan_membresia_y_empresa(client, owner_engine) -> None:
    tenant, owner = await setup(owner_engine)
    advisor = await create_user(owner_engine, (tenant, AGENT))
    _, other = await setup(owner_engine)
    owner_headers = await headers_for(client, owner)
    agent_headers = await headers_for(client, advisor)
    outsider_headers = await headers_for(client, other)
    updated = await client.put(
        "/agent/intents", headers=owner_headers, json={"enabled": {"price": "Cotización"}},
    )
    assert updated.status_code == 200
    [price] = [x for x in updated.json()["categories"] if x["id"] == "price"]
    assert price == {"id": "price", "label": "Cotización", "enabled": True}
    denied = await client.put("/agent/intents", headers=agent_headers, json={"enabled": {}})
    assert denied.status_code == 403
    unknown = await client.put(
        "/agent/intents", headers=owner_headers, json={"enabled": {"inventada": "Inválida"}},
    )
    assert unknown.status_code == 422
    other_categories = (await client.get("/agent/intents", headers=outsider_headers)).json()
    assert "Cotización" not in [row["label"] for row in other_categories["categories"]]

    profile = await client.post("/agents", headers=owner_headers, json={"name": "Soporte"})
    assert profile.status_code == 201
    profile_path = "/agent/intents"
    profile_params = {"agent_id": profile.json()["id"]}
    removed = await client.put(
        profile_path, headers=owner_headers, params=profile_params,
        json={"enabled": {}, "removed": ["price"]},
    )
    assert removed.status_code == 200
    assert removed.json()["removed"] == ["price"]
    # A save from a client with older settings must not reactivate a removed category.
    stale = await client.put(
        profile_path, headers=owner_headers, params=profile_params,
        json={"enabled": {"price": "Precio"}},
    )
    assert stale.status_code == 200
    reloaded = await client.get(profile_path, headers=owner_headers, params=profile_params)
    assert reloaded.json()["removed"] == ["price"]
    assert not next(row for row in reloaded.json()["categories"] if row["id"] == "price")["enabled"]
    assert not (await client.get(profile_path, headers=owner_headers)).json()["removed"]
    protected = await client.put(
        profile_path, headers=owner_headers, params=profile_params,
        json={"enabled": {}, "removed": ["unknown"]},
    )
    assert protected.status_code == 422
    restored = await client.put(
        profile_path, headers=owner_headers, params=profile_params,
        json={"enabled": {}, "restored": ["price"]},
    )
    assert restored.status_code == 200
    assert restored.json()["removed"] == []
    assert not next(row for row in restored.json()["categories"] if row["id"] == "price")["enabled"]

    custom_id = "custom_0123456789abcdef0123456789abcdef"
    custom = {
        "label": "Demostración", "description": "El cliente pide ver el producto en acción.",
        "example": "¿Pueden mostrarme cómo funciona?", "enabled": True,
    }
    created = await client.put(
        profile_path, headers=owner_headers, params=profile_params,
        json={"enabled": {"price": "Precio"}, "custom": {custom_id: custom}},
    )
    assert created.status_code == 200
    reloaded = await client.get(profile_path, headers=owner_headers, params=profile_params)
    assert {"id": custom_id, **custom} in reloaded.json()["categories"]
    default = await client.get(profile_path, headers=owner_headers)
    assert custom_id not in [row["id"] for row in default.json()["categories"]]
    options = await client.get("/rules/intent-options", headers=owner_headers)
    assert options.json()[custom_id] == "Demostración (Soporte)"
    outsider_options = await client.get("/rules/intent-options", headers=outsider_headers)
    assert custom_id not in outsider_options.json()

    thread = await chat(owner_engine, tenant)
    async with AsyncSession(owner_engine) as session, session.begin():
        row = await session.get(Conversation, thread.id)
        row.summary = "Le interesa el café."
        row.intelligence = {
            "intent": "price", "intent_label": "Cotización", "source": "model",
            "updated_at": datetime.now(UTC).isoformat(),
        }
        contact = await session.get(Contact, row.contact_id)
        contact.opted_out_at = datetime.now(UTC)
    path = f"/conversations/{thread.id}"
    view = (await client.get(path, headers=agent_headers)).json()
    assert view["intelligence"]["summary"] == "Le interesa el café."
    assert view["opted_out_at"]
    assert (await client.get(path, headers=outsider_headers)).status_code == 404
    blocked = await client.post(f"{path}/messages", headers=agent_headers, json={"text": "Hola"})
    assert blocked.status_code == 409


async def test_contadores_de_inicio(client, owner_engine) -> None:
    """Cuenta todas las abiertas, sin el tope de 100 de la bandeja."""
    tenant, owner = await setup(owner_engine)
    other = await create_user(owner_engine, (tenant, MembershipRole.AGENT))
    chats = [await chat(owner_engine, tenant, (f"Hola {i}",)) for i in range(102)]
    async with AsyncSession(owner_engine) as s, s.begin():
        answered = await s.get(Conversation, chats[0].id)
        answered.last_outbound_at = datetime.now(UTC)  # ya le contestaron
        human = await s.get(Conversation, chats[1].id)
        human.mode = ConversationMode.HUMAN
        human.assigned_user_id = owner.id
        other_one = await s.get(Conversation, chats[2].id)
        other_one.assigned_user_id = other.id
        closed = await s.get(Conversation, chats[3].id)
        closed.status = ConversationStatus.CLOSED
    headers = await headers_for(client, owner)

    response = await client.get("/conversations/counts", headers=headers)
    assert response.status_code == 200
    assert response.json() == {"open": 101, "waiting": 100, "human": 1, "mine": 1}
    # Otro negocio no ve estas conversaciones.
    _, stranger = await setup(owner_engine)
    other_h = await headers_for(client, stranger)
    counts = (await client.get("/conversations/counts", headers=other_h)).json()
    assert counts == {"open": 0, "waiting": 0, "human": 0, "mine": 0}
    assert (await client.get("/conversations/counts")).status_code == 401


async def test_contestar_toma_la_conversacion(client, owner_engine, queue) -> None:
    tenant, agent = await setup(owner_engine, AGENT)
    conversation = await chat(owner_engine, tenant)
    headers = await headers_for(client, agent)

    response = await client.post(
        f"/conversations/{conversation.id}/messages",
        json={"text": "  Sí, ¡recién salido!  "},
        headers=headers,
    )
    assert response.status_code == 202
    message_id = response.json()["message_id"]
    assert queue.jobs and queue.jobs[0][1] == message_id  # se encoló el envío

    detail = (await client.get(f"/conversations/{conversation.id}", headers=headers)).json()
    assert detail["mode"] == "human"
    assert detail["assigned"]["user_id"] == str(agent.id)
    assert detail["waiting_reply"] is False
    messages = (
        await client.get(f"/conversations/{conversation.id}/messages", headers=headers)
    ).json()
    assert messages[-1]["text"] == "Sí, ¡recién salido!"
    assert messages[-1]["sender_type"] == "human_panel" and messages[-1]["sender_name"] == "Andre"
    assert messages[-1]["status"] == "queued"

    async with AsyncSession(owner_engine) as s:
        pending = await s.scalar(
            select(Message.id).where(
                Message.conversation_id == conversation.id,
                Message.direction == MessageDirection.INBOUND,
                Message.processed_at.is_(None),
            )
        )
        handoffs = list(
            await s.scalars(
                select(HandoffEvent.reason).where(HandoffEvent.conversation_id == conversation.id)
            )
        )
    assert pending is None  # el bot ya no contesta esos mensajes
    assert [h.value for h in handoffs] == ["panel"]


async def test_tomar_y_devolver_al_bot(client, owner_engine) -> None:
    tenant, owner = await setup(owner_engine)
    conversation = await chat(owner_engine, tenant)
    headers = await headers_for(client, owner)

    assert (
        await client.post(f"/conversations/{conversation.id}/take", headers=headers)
    ).status_code == 204
    mine = (await client.get("/conversations", params={"mine": True}, headers=headers)).json()
    assert [c["id"] for c in mine] == [str(conversation.id)]
    human = (await client.get("/conversations", params={"mode": "human"}, headers=headers)).json()
    assert len(human) == 1

    assert (
        await client.post(f"/conversations/{conversation.id}/release", headers=headers)
    ).status_code == 204
    detail = (await client.get(f"/conversations/{conversation.id}", headers=headers)).json()
    assert detail["mode"] == "bot" and detail["assigned"] is None
    async with AsyncSession(owner_engine) as s:
        rows = await s.execute(
            select(HandoffEvent.from_mode, HandoffEvent.to_mode, HandoffEvent.reason)
            .where(HandoffEvent.conversation_id == conversation.id)
            .order_by(HandoffEvent.created_at)
        )
        events = [(a.value, b.value, r.value) for a, b, r in rows]
    assert events == [("bot", "human", "panel"), ("human", "bot", "returned")]


async def test_asignar_solo_dueno_o_administrador(client, owner_engine) -> None:
    tenant, owner = await setup(owner_engine)
    agent = await create_user(owner_engine, (tenant, AGENT))
    outsider = await create_user(owner_engine, (await new_tenant(owner_engine, "Otro"), OWNER))
    conversation = await chat(owner_engine, tenant)
    owner_h, agent_h = await headers_for(client, owner), await headers_for(client, agent)
    url = f"/conversations/{conversation.id}/assign"

    assert (
        await client.post(url, json={"user_id": str(agent.id)}, headers=agent_h)
    ).status_code == 403
    assert (
        await client.post(url, json={"user_id": str(agent.id)}, headers=owner_h)
    ).status_code == 204
    detail = (await client.get(f"/conversations/{conversation.id}", headers=agent_h)).json()
    assert detail["assigned"]["user_id"] == str(agent.id)
    assert detail["mode"] == "bot"  # asignar no le quita la conversación al bot
    bad = await client.post(url, json={"user_id": str(outsider.id)}, headers=owner_h)
    assert bad.status_code == 422
    assert (await client.post(url, json={"user_id": None}, headers=owner_h)).status_code == 204


async def test_cerrar(client, owner_engine) -> None:
    tenant, owner = await setup(owner_engine)
    conversation = await chat(owner_engine, tenant)
    headers = await headers_for(client, owner)

    assert (
        await client.post(f"/conversations/{conversation.id}/close", headers=headers)
    ).status_code == 204
    assert (await client.get("/conversations", headers=headers)).json() == []
    closed = (
        await client.get("/conversations", params={"status": "closed"}, headers=headers)
    ).json()
    assert [c["id"] for c in closed] == [str(conversation.id)]
    reply = await client.post(
        f"/conversations/{conversation.id}/messages", json={"text": "hola"}, headers=headers
    )
    assert reply.status_code == 409
    assert (
        await client.post(f"/conversations/{conversation.id}/take", headers=headers)
    ).status_code == 409


async def test_mensajes_invalidos(client, owner_engine) -> None:
    tenant, owner = await setup(owner_engine)
    conversation = await chat(owner_engine, tenant)
    headers = await headers_for(client, owner)
    url = f"/conversations/{conversation.id}/messages"
    assert (await client.post(url, json={"text": "   "}, headers=headers)).status_code == 422
    assert (await client.post(url, json={"text": "x" * 5000}, headers=headers)).status_code == 422
    missing = await client.post(
        f"/conversations/{uuid.uuid4()}/messages", json={"text": "hola"}, headers=headers
    )
    assert missing.status_code == 404


async def test_un_negocio_no_ve_la_bandeja_de_otro(client, owner_engine) -> None:
    tenant_a, owner_a = await setup(owner_engine)
    tenant_b, _ = await setup(owner_engine)
    conversation_b = await chat(owner_engine, tenant_b)
    await chat(owner_engine, tenant_a)
    headers = await headers_for(client, owner_a)

    assert str(conversation_b.id) not in {
        c["id"] for c in (await client.get("/conversations", headers=headers)).json()
    }
    for method, path, body in (
        ("GET", f"/conversations/{conversation_b.id}", None),
        ("GET", f"/conversations/{conversation_b.id}/messages", None),
        ("POST", f"/conversations/{conversation_b.id}/messages", {"text": "hola"}),
        ("POST", f"/conversations/{conversation_b.id}/take", None),
        ("POST", f"/conversations/{conversation_b.id}/close", None),
    ):
        response = await client.request(method, path, json=body, headers=headers)
        assert response.status_code == 404, path
    async with AsyncSession(owner_engine) as s:
        row = await s.get(Conversation, conversation_b.id)
    assert row.mode is ConversationMode.BOT


async def test_historial_por_canal_dias_y_texto(client, owner_engine) -> None:
    from app.models import ChannelInstance
    from app.models.enums import Channel

    tenant, owner = await setup(owner_engine)
    whatsapp = await chat(owner_engine, tenant, ("Hola",), name="Pedro")
    instagram = await chat(owner_engine, tenant, ("Precio de la torta?",), name="Lucia")
    old = await chat(owner_engine, tenant, ("Mandame la factura",), name="Carlos")
    async with AsyncSession(owner_engine) as s, s.begin():
        row = await s.get(Conversation, instagram.id)
        instance = await s.get(ChannelInstance, row.channel_instance_id)
        instance.channel = Channel.INSTAGRAM
        closed = await s.get(Conversation, old.id)
        closed.status = ConversationStatus.CLOSED
        closed.last_message_at = datetime.now(UTC) - timedelta(days=5)
    headers = await headers_for(client, owner)

    async def ids(**params) -> set[str]:
        response = await client.get("/conversations", params=params, headers=headers)
        assert response.status_code == 200, response.text
        return {c["id"] for c in response.json()}

    # La bandeja normal: solo abiertas, de los dos canales, con su canal.
    inbox = (await client.get("/conversations", headers=headers)).json()
    assert {c["id"]: c["channel"] for c in inbox} == {
        str(whatsapp.id): "whatsapp",
        str(instagram.id): "instagram",
    }
    assert await ids(channel="instagram") == {str(instagram.id)}
    assert await ids(channel="whatsapp") == {str(whatsapp.id)}

    # Historial: todas, abiertas y cerradas.
    everything = {str(whatsapp.id), str(instagram.id), str(old.id)}
    assert await ids(status="all") == everything
    assert await ids(status="closed") == {str(old.id)}

    # Por días (calendario del negocio, ambos incluidos).
    local = ZoneInfo("America/Caracas")
    today = datetime.now(local).date()
    five_days_ago = (datetime.now(local) - timedelta(days=5)).date()
    assert await ids(status="all", date_from=str(today)) == {str(whatsapp.id), str(instagram.id)}
    assert await ids(
        status="all",
        date_from=str(five_days_ago - timedelta(days=1)),
        date_to=str(five_days_ago + timedelta(days=1)),
    ) == {str(old.id)}

    # Texto: por nombre, y con in_messages también dentro de los mensajes.
    assert await ids(status="all", q="factura") == set()
    assert await ids(status="all", q="factura", in_messages="true") == {str(old.id)}
    assert await ids(status="all", q="torta", in_messages="true", channel="instagram") == {
        str(instagram.id)
    }

    assert (
        await client.get("/conversations", params={"status": "otra"}, headers=headers)
    ).status_code == 422
