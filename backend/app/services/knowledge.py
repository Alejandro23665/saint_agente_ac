"""Conocimiento del negocio: guardar un texto partido en fragmentos con su embedding.

El negocio da un texto (horarios, productos, precios, preguntas frecuentes...). Se guarda
como un documento (knowledge_sources) y se parte en fragmentos de unos 500 tokens (unas
350 palabras, en knowledge_chunks). Cada fragmento lleva su embedding para buscarlo por
significado, y PostgreSQL le calcula solo la columna tsv para buscarlo por palabras
(bloque 4.5).

Pasos:
1. prepare_text (rápido, lo hace la API): crea el documento (o lo reutiliza si el mismo
   texto ya se cargó), lo parte y guarda los fragmentos todavía sin embedding, en
   'processing'.
2. embed_source (lo hace el worker, bloque 5.7): pide los embeddings a OpenRouter, que
   tarda, sin tener la base bloqueada mientras tanto.
3. Guarda los embeddings y marca 'ready'. Si OpenRouter falló (o falta la clave), marca
   'failed' con el error; los fragmentos quedan y se puede reintentar.

load_text hace los tres pasos de una vez (el script de la terminal lo usa así).

Si ya había otro documento con el mismo título, se borra al final: así "actualizar los
horarios" es cargar el texto nuevo con el mismo título, sin que queden los viejos.
"""

import asyncio
import hashlib
import logging
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import SessionFactory, tenant_session
from app.integrations.embeddings import Embedder, EmbeddingError
from app.models import KnowledgeChunk, KnowledgeSource
from app.models.enums import KnowledgeSourceType, ProcessingStatus

logger = logging.getLogger(__name__)

# En español un token son unos 4 caracteres: 500 tokens ~ 2000 caracteres.
CHARS_PER_TOKEN = 4
CHUNK_TOKENS = 500
# Cada fragmento repite el final del anterior, para no cortar una idea por la mitad.
OVERLAP_TOKENS = 60
MAX_TEXT_CHARS = 2_000_000  # ~1000 páginas: más que eso no es un texto de negocio
MAX_ERROR_LENGTH = 500
MISSING_KEY = "Falta OPENROUTER_API_KEY en el .env: agrégala y vuelve a intentar"

_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


class KnowledgeError(Exception):
    """El texto no se puede cargar (vacío, demasiado grande...)."""


@dataclass(frozen=True)
class LoadResult:
    source_id: uuid.UUID
    status: ProcessingStatus
    chunk_count: int
    already_loaded: bool = False  # el mismo texto ya estaba cargado: no se hizo nada
    replaced: int = 0  # documentos viejos con el mismo título que se borraron
    error: str | None = None


def normalize(text: str) -> str:
    """Saltos de línea uniformes, sin espacios al final de cada línea ni líneas vacías de más."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def estimate_tokens(text: str) -> int:
    return max(1, round(len(text) / CHARS_PER_TOKEN))


def _pieces(text: str, max_chars: int) -> list[str]:
    """Trozos que caben en un fragmento: párrafos, si no frases, si no grupos de palabras."""
    pieces: list[str] = []
    for paragraph in text.split("\n\n"):
        if len(paragraph) <= max_chars:
            pieces.append(paragraph)
            continue
        for sentence in _SENTENCE_END.split(paragraph):
            if len(sentence) <= max_chars:
                pieces.append(sentence)
                continue
            words: list[str] = []
            for long_word in sentence.split(" "):
                # Una "palabra" más larga que un fragmento (un enlace enorme) se corta.
                for i in range(0, max(len(long_word), 1), max_chars):
                    word = long_word[i : i + max_chars]
                    if words and len(" ".join([*words, word])) > max_chars:
                        pieces.append(" ".join(words))
                        words = []
                    words.append(word)
            if words:
                pieces.append(" ".join(words))
    return [p.strip() for p in pieces if p.strip()]


def split_into_chunks(
    text: str, chunk_tokens: int = CHUNK_TOKENS, overlap_tokens: int = OVERLAP_TOKENS
) -> list[str]:
    """Parte el texto en fragmentos de ~chunk_tokens, respetando párrafos y frases."""
    max_chars = chunk_tokens * CHARS_PER_TOKEN
    overlap_chars = overlap_tokens * CHARS_PER_TOKEN
    chunks: list[str] = []
    current: list[str] = []

    def size(parts: list[str]) -> int:
        return len("\n\n".join(parts))

    for piece in _pieces(normalize(text), max_chars):
        if current and size([*current, piece]) > max_chars:
            chunks.append("\n\n".join(current))
            # El siguiente empieza con los últimos trozos del anterior que quepan en el solape.
            tail: list[str] = []
            for previous in reversed(current):
                if (
                    size([previous, *tail, piece]) > max_chars
                    or size([previous, *tail]) > overlap_chars
                ):
                    break
                tail.insert(0, previous)
            current = tail
        current.append(piece)
    if current:
        chunks.append("\n\n".join(current))
    return chunks


def checksum(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Prepared:
    source_id: uuid.UUID
    status: ProcessingStatus
    chunk_count: int
    already_loaded: bool = False


async def prepare_text(
    tenant_id: uuid.UUID,
    title: str,
    text: str,
    *,
    source_type: KnowledgeSourceType = KnowledgeSourceType.TEXT,
    file_url: str | None = None,
    created_by: uuid.UUID | None = None,
    agent_id: uuid.UUID | None = None,
    max_chars: int = MAX_TEXT_CHARS,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> Prepared:
    """Pasos 1 y 2 sin OpenRouter: guarda el documento y sus fragmentos todavía sin
    embedding, en 'processing'. Es rápido; el embedding lo pone después embed_source."""
    title = title.strip()
    text = normalize(text)
    if not title:
        raise KnowledgeError("El documento necesita un título")
    if not text:
        raise KnowledgeError("El texto está vacío")
    if len(text) > max_chars:
        raise KnowledgeError(
            f"El texto es demasiado grande ({len(text)} caracteres; máximo {max_chars})"
        )
    digest = checksum(text)
    chunks = split_into_chunks(text)

    async with tenant_session(tenant_id, factory=factory) as session:
        if agent_id is None:
            from app.services.agents import ensure_active_agent

            agent_id = (await ensure_active_agent(session, tenant_id)).id
        # Crear el documento, o reutilizar el que tiene exactamente el mismo texto.
        await session.execute(
            insert(KnowledgeSource)
            .values(
                tenant_id=tenant_id,
                agent_id=agent_id,
                title=title,
                source_type=source_type,
                file_url=file_url,
                checksum=digest,
                created_by=created_by,
            )
            .on_conflict_do_nothing(index_elements=["agent_id", "checksum"])
        )
        source = await session.scalar(
            select(KnowledgeSource)
            .where(KnowledgeSource.agent_id == agent_id, KnowledgeSource.checksum == digest)
            .with_for_update()
        )
        if source.status == ProcessingStatus.READY:
            return Prepared(source.id, source.status, source.chunk_count, already_loaded=True)
        source.title = title
        source.status = ProcessingStatus.PROCESSING
        source.error = None
        source.chunk_count = len(chunks)
        await session.execute(delete(KnowledgeChunk).where(KnowledgeChunk.source_id == source.id))
        session.add_all(
            KnowledgeChunk(
                tenant_id=tenant_id,
                source_id=source.id,
                chunk_index=index,
                content=content,
                token_count=estimate_tokens(content),
            )
            for index, content in enumerate(chunks)
        )
        return Prepared(source.id, ProcessingStatus.PROCESSING, len(chunks))


async def embed_source(
    tenant_id: uuid.UUID,
    source_id: uuid.UUID,
    *,
    embedder: Embedder | None,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> LoadResult | None:
    """Pasos 2 y 3: pide los embeddings de los fragmentos y deja el documento 'ready'
    (o 'failed' con el error). None si el documento ya no existe o no está pendiente."""
    async with tenant_session(tenant_id, factory=factory) as session:
        source = await session.get(KnowledgeSource, source_id)
        if source is None or source.status not in (
            ProcessingStatus.PROCESSING,
            ProcessingStatus.PENDING,
        ):
            return None
        rows = list(
            await session.execute(
                select(KnowledgeChunk.id, KnowledgeChunk.content)
                .where(KnowledgeChunk.source_id == source_id)
                .order_by(KnowledgeChunk.chunk_index)
            )
        )

    # Sin tener la base bloqueada mientras OpenRouter contesta.
    error: str | None = None
    result = None
    if embedder is None:
        error = MISSING_KEY
    elif not rows:
        error = "El documento no tiene fragmentos; vuelve a subir el texto"
    else:
        try:
            result = await embedder.embed([content for _, content in rows])
        except EmbeddingError as exc:
            error = str(exc)[:MAX_ERROR_LENGTH]

    async with tenant_session(tenant_id, factory=factory) as session:
        source = await session.get(KnowledgeSource, source_id, with_for_update=True)
        if source is None:  # lo borraron mientras tanto
            return None
        if result is None:
            source.status = ProcessingStatus.FAILED
            source.error = error
            return LoadResult(source_id, ProcessingStatus.FAILED, 0, error=error)
        if rows:
            await session.execute(
                update(KnowledgeChunk),
                [
                    {
                        "id": chunk_id,
                        "embedding": vector,
                        "embedding_model": result.model,
                    }
                    for (chunk_id, _), vector in zip(rows, result.vectors, strict=True)
                ],
            )
        source.status = ProcessingStatus.READY
        source.error = None
        source.chunk_count = len(rows)
        # Las versiones viejas con el mismo título se van (y sus fragmentos, por CASCADE).
        old = await session.execute(
            delete(KnowledgeSource)
            .where(
                KnowledgeSource.tenant_id == tenant_id,
                KnowledgeSource.agent_id == source.agent_id,
                KnowledgeSource.title == source.title,
                KnowledgeSource.id != source_id,
            )
            .returning(KnowledgeSource.id)
        )
        replaced = len(old.all())
    return LoadResult(source_id, ProcessingStatus.READY, len(rows), replaced=replaced)


async def load_text(
    tenant_id: uuid.UUID,
    title: str,
    text: str,
    *,
    embedder: Embedder,
    source_type: KnowledgeSourceType = KnowledgeSourceType.TEXT,
    file_url: str | None = None,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> LoadResult:
    """Todo de una vez (lo usa el script de la terminal): preparar y pedir embeddings."""
    prepared = await prepare_text(
        tenant_id, title, text, source_type=source_type, file_url=file_url, factory=factory
    )
    if prepared.already_loaded:
        return LoadResult(
            prepared.source_id, prepared.status, prepared.chunk_count, already_loaded=True
        )
    result = await embed_source(tenant_id, prepared.source_id, embedder=embedder, factory=factory)
    if result is None:  # otro proceso lo terminó o lo borró justo ahora
        return LoadResult(prepared.source_id, prepared.status, prepared.chunk_count)
    return result


# --- Buscar en el conocimiento (RAG, bloque 4.5) ---

# Fragmentos que se le pasan al modelo en cada respuesta.
SEARCH_LIMIT = 5
# Candidatos que se piden a cada método (vector y palabras) antes de fusionarlos.
SEARCH_CANDIDATES = 20
# Fusión de rangos recíprocos (RRF): a cada resultado se le suma 1/(K+posición) por lista
# en la que aparece. Con K=60 el primer puesto de cada lista pesa casi igual y los puestos
# bajos apenas influyen, así ninguna de las dos búsquedas domina por sí sola.
RRF_K = 60
# Con RLS, PostgreSQL filtra por negocio DESPUÉS del índice HNSW: además de pedir más
# vecinos (ef_search), activamos iterative_scan de pgvector 0.8+ para seguir recorriendo el
# grafo hasta llenar los candidatos del negocio activo.
HNSW_EF_SEARCH = 100
# Tiempo máximo para calcular el embedding de una pregunta del cliente en vivo.
QUERY_EMBED_TIMEOUT_SECONDS = 4.0
_WORD_RE = re.compile(r"[0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{2,}")


def _or_tsquery(query_text: str):
    """Construye una búsqueda léxica en español con OR entre términos limpios.

    Con `plainto_tsquery` (AND), preguntas naturales como "¿A qué hora abren los domingos?"
    fallan si el fragmento dice "Abrimos los domingos de 8 a 13" (falta "hora").
    """
    words = list(dict.fromkeys(_WORD_RE.findall(query_text.lower())))[:12]
    if not words:
        return None
    expr = " or ".join(words)
    return func.websearch_to_tsquery("spanish", expr)


async def has_chunks(session: AsyncSession, agent_id: uuid.UUID | None = None) -> bool:
    """¿El negocio tiene algún fragmento con embedding (listo para buscar)?"""
    query = select(KnowledgeChunk.id).where(KnowledgeChunk.embedding.is_not(None))
    if agent_id is not None:
        query = query.where(
            KnowledgeChunk.source_id.in_(
                select(KnowledgeSource.id).where(KnowledgeSource.agent_id == agent_id)
            )
        )
    found = await session.scalar(query.limit(1))
    return found is not None


async def search_chunks(
    session: AsyncSession,
    query_text: str,
    query_embedding: list[float] | None,
    *,
    agent_id: uuid.UUID | None = None,
    limit: int = SEARCH_LIMIT,
    candidates: int = SEARCH_CANDIDATES,
) -> list[KnowledgeChunk]:
    """Los fragmentos más parecidos a la pregunta, por significado y por palabras.

    Combina dos búsquedas con fusión de rangos recíprocos: una por embedding (parecido de
    significado) y otra por `tsv` (palabras con OR, en español). Devuelve a lo sumo `limit`,
    los más relevantes primero. Sin `query_embedding` sigue funcionando la búsqueda por palabras.
    """
    scores: dict[uuid.UUID, float] = {}
    found: dict[uuid.UUID, KnowledgeChunk] = {}
    query_filter = []
    if agent_id is not None:
        query_filter.append(
            KnowledgeChunk.source_id.in_(
                select(KnowledgeSource.id).where(KnowledgeSource.agent_id == agent_id)
            )
        )

    def add(rows: list[KnowledgeChunk]) -> None:
        for rank, chunk in enumerate(rows, start=1):
            found[chunk.id] = chunk
            scores[chunk.id] = scores.get(chunk.id, 0.0) + 1.0 / (RRF_K + rank)

    if query_embedding is not None:
        # Más vecinos + escaneo iterativo para que el filtro RLS no deje la lista corta.
        await session.execute(text(f"SET LOCAL hnsw.ef_search = {HNSW_EF_SEARCH}"))
        await session.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
        add(
            list(
                await session.scalars(
                    select(KnowledgeChunk)
                    .where(KnowledgeChunk.embedding.is_not(None), *query_filter)
                    .order_by(KnowledgeChunk.embedding.cosine_distance(query_embedding))
                    .limit(candidates)
                )
            )
        )

    query_text = query_text.strip()
    tsquery = _or_tsquery(query_text) if query_text else None
    if tsquery is not None:
        add(
            list(
                await session.scalars(
                    select(KnowledgeChunk)
                    .where(
                        KnowledgeChunk.embedding.is_not(None),
                        KnowledgeChunk.tsv.op("@@")(tsquery),
                        *query_filter,
                    )
                    .order_by(func.ts_rank(KnowledgeChunk.tsv, tsquery).desc())
                    .limit(candidates)
                )
            )
        )

    ranked = sorted(scores, key=lambda chunk_id: scores[chunk_id], reverse=True)
    return [found[chunk_id] for chunk_id in ranked[:limit]]


async def embed_query(
    query_text: str,
    embedder: Embedder,
    *,
    timeout: float = QUERY_EMBED_TIMEOUT_SECONDS,
) -> list[float] | None:
    """El embedding de la pregunta con tiempo límite corto. None si falla o tarda demasiado."""
    try:
        result = await asyncio.wait_for(embedder.embed([query_text]), timeout=timeout)
        [vector] = result.vectors
    except TimeoutError:
        logger.warning("Embedding de pregunta agotó el tiempo límite (%.1fs)", timeout)
        return None
    except Exception as exc:  # noqa: BLE001 — jamás bloquear la respuesta al cliente por RAG
        logger.warning("No se pudo calcular el embedding de la pregunta: %s", exc)
        return None
    return vector


async def retrieve(
    tenant_id: uuid.UUID,
    query_text: str,
    *,
    embedder: Embedder | None,
    agent_id: uuid.UUID | None = None,
    limit: int = SEARCH_LIMIT,
    factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> list[KnowledgeChunk]:
    """Los fragmentos del conocimiento que responden a la pregunta (bloque 4.5).

    Es "mejor esfuerzo": si el negocio no tiene conocimiento, o el embedding de la
    pregunta falla, devuelve una lista vacía y el bot contesta igual (sin inventar).
    """
    async with tenant_session(tenant_id, factory=factory) as session:
        if agent_id is None:
            from app.services.agents import ensure_active_agent

            agent_id = (await ensure_active_agent(session, tenant_id)).id
        if not await has_chunks(session, agent_id):
            return []

    # El embedding se pide sin la base abierta (es una llamada de red a OpenRouter).
    embedding = None
    if embedder is not None and query_text.strip():
        embedding = await embed_query(query_text, embedder)

    async with tenant_session(tenant_id, factory=factory) as session:
        return await search_chunks(session, query_text, embedding, agent_id=agent_id, limit=limit)


async def list_sources(session: AsyncSession) -> list[KnowledgeSource]:
    return list(await session.scalars(select(KnowledgeSource).order_by(KnowledgeSource.created_at)))


async def delete_source(session: AsyncSession, title: str) -> int:
    """Borra los documentos con ese título (y sus fragmentos). Devuelve cuántos borró."""
    deleted = await session.execute(
        delete(KnowledgeSource).where(KnowledgeSource.title == title).returning(KnowledgeSource.id)
    )
    return len(deleted.all())
