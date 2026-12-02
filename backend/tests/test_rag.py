"""RAG (bloque 4.5): el bot busca en el conocimiento del negocio y lo usa al contestar.

OpenRouter se simula con un embedder de prueba que devuelve un vector fijo (el de la
pregunta), así la búsqueda por significado es determinista. Ninguna prueba llama a
OpenRouter de verdad.
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.db.base import EMBEDDING_DIM
from app.db.session import tenant_session
from app.integrations.embeddings import EmbeddingError, Embeddings, shorten
from app.models import KnowledgeChunk, KnowledgeSource
from app.models.enums import KnowledgeSourceType, ProcessingStatus
from app.services import agents, knowledge
from app.services.bot_reply import ReplyOutcome
from app.workers import ingest
from tests import test_bot_reply
from tests.factories import create_tenant
from tests.test_ai_reply import FakeLLM
from tests.test_bot_reply import Chat, FakeQueue
from tests.test_message_ingest import upsert

factory = test_bot_reply.factory
chat = test_bot_reply.chat


def vec(*head: float) -> list[float]:
    """Un vector de EMBEDDING_DIM números, normalizado, con esos primeros valores."""
    return shorten([*head, *([0.0] * (EMBEDDING_DIM - len(head)))])


class QueryEmbedder:
    """Devuelve siempre el mismo vector (el de la pregunta) para cualquier texto."""

    model = "modelo-falso"

    def __init__(self, vector: list[float], fail: EmbeddingError | None = None) -> None:
        self.vector = vector
        self.fail = fail
        self.calls: list[list[str]] = []

    async def embed(self, texts: list[str]) -> Embeddings:
        self.calls.append(texts)
        if self.fail:
            raise self.fail
        return Embeddings([self.vector] * len(texts), self.model, tokens=0)


async def seed(
    owner_engine: AsyncEngine, tenant_id: uuid.UUID, items: list[tuple[str, list]]
) -> None:
    """Guarda fragmentos ya listos (con embedding), como si el worker los hubiera calculado."""
    async with AsyncSession(owner_engine) as s, s.begin():
        source = KnowledgeSource(
            tenant_id=tenant_id,
            title="doc",
            source_type=KnowledgeSourceType.TEXT,
            checksum=uuid.uuid4().hex,
            status=ProcessingStatus.READY,
            chunk_count=len(items),
        )
        s.add(source)
        await s.flush()
        for index, (content, vector) in enumerate(items):
            s.add(
                KnowledgeChunk(
                    tenant_id=tenant_id,
                    source_id=source.id,
                    chunk_index=index,
                    content=content,
                    token_count=1,
                    embedding=vector,
                )
            )


async def test_busca_por_significado(owner_engine: AsyncEngine, factory) -> None:
    async with AsyncSession(owner_engine) as s, s.begin():
        tenant = (await create_tenant(s, "RAG")).id
    await seed(
        owner_engine,
        tenant,
        [
            ("Tenemos pan dulce a 2 dólares.", vec(1.0, 0.0)),
            ("Abrimos a las 7 de la mañana.", vec(0.0, 1.0)),
        ],
    )
    # La pregunta queda más cerca del segundo fragmento.
    found = await knowledge.retrieve(
        tenant, "xyz", embedder=QueryEmbedder(vec(0.0, 1.0)), factory=factory
    )
    assert [c.content for c in found] == [
        "Abrimos a las 7 de la mañana.",
        "Tenemos pan dulce a 2 dólares.",
    ]


async def test_busca_por_palabras_sin_embedder(owner_engine: AsyncEngine, factory) -> None:
    async with AsyncSession(owner_engine) as s, s.begin():
        tenant = (await create_tenant(s, "RAG")).id
    await seed(
        owner_engine,
        tenant,
        [
            ("Abrimos los domingos de 8 a 13.", vec(1.0, 0.0)),
            ("El pan dulce cuesta 2 dólares.", vec(0.0, 1.0)),
        ],
    )
    found = await knowledge.retrieve(tenant, "domingo", embedder=None, factory=factory)
    assert [c.content for c in found] == ["Abrimos los domingos de 8 a 13."]


async def test_no_ve_el_conocimiento_de_otro_negocio(owner_engine: AsyncEngine, factory) -> None:
    async with AsyncSession(owner_engine) as s, s.begin():
        mine = (await create_tenant(s, "Mío")).id
        other = (await create_tenant(s, "Otro")).id
    await seed(owner_engine, other, [("Secreto del otro negocio.", vec(1.0, 0.0))])
    assert (
        await knowledge.retrieve(
            mine, "secreto", embedder=QueryEmbedder(vec(1.0, 0.0)), factory=factory
        )
        == []
    )

    await seed(owner_engine, mine, [("Mi horario.", vec(1.0, 0.0))])
    found = await knowledge.retrieve(
        mine, "horario", embedder=QueryEmbedder(vec(1.0, 0.0)), factory=factory
    )
    assert [c.content for c in found] == ["Mi horario."]


async def test_sin_conocimiento_no_llama_al_embedder(owner_engine: AsyncEngine, factory) -> None:
    async with AsyncSession(owner_engine) as s, s.begin():
        tenant = (await create_tenant(s, "Vacío")).id
    embedder = QueryEmbedder(vec(1.0, 0.0))
    assert await knowledge.retrieve(tenant, "hola", embedder=embedder, factory=factory) == []
    assert embedder.calls == []


async def test_si_falla_el_embedding_sigue_buscando_por_palabras(
    owner_engine: AsyncEngine, factory
) -> None:
    async with AsyncSession(owner_engine) as s, s.begin():
        tenant = (await create_tenant(s, "RAG")).id
    await seed(owner_engine, tenant, [("Abrimos los domingos.", vec(1.0, 0.0))])
    embedder = QueryEmbedder(vec(1.0, 0.0), fail=EmbeddingError("OpenRouter caído"))
    found = await knowledge.retrieve(tenant, "domingo", embedder=embedder, factory=factory)
    assert [c.content for c in found] == ["Abrimos los domingos."]
    assert embedder.calls  # se intentó, pero el fallo no rompió nada


def test_el_prompt_incluye_el_conocimiento() -> None:
    chunk = KnowledgeChunk(content="Abrimos de lunes a sábado de 7:00 a 19:00.")
    system = agents.build_system("Instrucciones base.", [chunk])
    assert system.startswith("Instrucciones base.")
    assert agents.KNOWLEDGE_HEADER in system
    assert "Abrimos de lunes a sábado" in system
    # Sin conocimiento, no se agrega ese bloque pero se mantiene la guardia de seguridad.
    empty_system = agents.build_system("Instrucciones base.", [])
    assert empty_system.startswith("Instrucciones base.")
    assert agents.KNOWLEDGE_HEADER not in empty_system
    assert agents.PROMPT_INJECTION_GUARD in empty_system


async def test_el_bot_usa_el_conocimiento(chat: Chat) -> None:
    await seed(
        chat.owner_engine,
        chat.tenant_id,
        [("Abrimos de lunes a sábado de 7:00 a 19:00.", vec(1.0, 0.0))],
    )
    await chat.receive(upsert("M1", text="¿A qué hora abren?"))
    await chat.age(16)
    llm = FakeLLM()
    result = await test_bot_reply.answer_conversation(
        await chat.conversation_id(),
        chat.tenant_id,
        llm=llm,
        embedder=QueryEmbedder(vec(1.0, 0.0)),
        factory=chat.factory,
    )
    assert result.outcome == ReplyOutcome.REPLIED
    [call] = llm.calls
    assert "Abrimos de lunes a sábado de 7:00 a 19:00." in call["system"]


async def test_sin_embedder_el_prompt_no_lleva_conocimiento(chat: Chat) -> None:
    await seed(chat.owner_engine, chat.tenant_id, [("Tenemos wifi gratis.", vec(1.0, 0.0))])
    await chat.receive(upsert("M1", text="¿Tienen pan dulce?"))
    await chat.age(16)
    llm = FakeLLM()
    result = await test_bot_reply.answer_conversation(
        await chat.conversation_id(), chat.tenant_id, llm=llm, factory=chat.factory
    )
    assert result.outcome == ReplyOutcome.REPLIED
    assert agents.KNOWLEDGE_HEADER not in llm.calls[0]["system"]


async def test_el_worker_pasa_el_embedder(chat: Chat) -> None:
    await seed(chat.owner_engine, chat.tenant_id, [("Abrimos de lunes a sábado.", vec(1.0, 0.0))])
    await chat.receive(upsert("M1", text="¿A qué hora abren?"))
    await chat.age(16)
    llm = FakeLLM()
    ctx = {
        "factory": chat.factory,
        "redis": FakeQueue(),
        "job_try": 1,
        "llm": llm,
        "embedder": QueryEmbedder(vec(1.0, 0.0)),
    }
    result = await ingest.reply_to_conversation(
        ctx, str(await chat.conversation_id()), str(chat.tenant_id)
    )
    assert result == "replied"
    assert "Abrimos de lunes a sábado." in llm.calls[0]["system"]


async def test_los_fragmentos_llegan_por_negocio_con_rls(
    owner_engine: AsyncEngine, factory
) -> None:
    """La búsqueda usa la sesión del negocio: nunca devuelve fragmentos ajenos."""
    async with AsyncSession(owner_engine) as s, s.begin():
        tenant = (await create_tenant(s, "RAG")).id
    await seed(owner_engine, tenant, [("Horario de la tienda.", vec(1.0, 0.0))])
    async with tenant_session(tenant, factory=factory) as s:
        found = await knowledge.search_chunks(s, "horario", vec(1.0, 0.0))
    assert [c.content for c in found] == ["Horario de la tienda."]
