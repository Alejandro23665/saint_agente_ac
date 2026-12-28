"""Adjuntos de conversaciones con proveedores simulados y persistencia real."""

import asyncio
import base64
import io
import json
import socket
from datetime import UTC, datetime, timedelta
from zipfile import ZipFile

import httpx
import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import select, update

from app.db.session import tenant_session
from app.integrations import inbound_media as provider
from app.integrations.evolution import EvolutionClient
from app.models import Conversation, LLMRun, Message
from app.models.enums import ContentType, ConversationMode, TranscriptionStatus
from app.services import inbound_media, media_formats
from app.services.bot_reply import ReplyOutcome
from app.services.files import FileError
from tests import test_bot_reply
from tests.test_ai_reply import FakeLLM, answer
from tests.test_message_ingest import upsert, voice_note

chat = test_bot_reply.chat
factory = test_bot_reply.factory

OGG = b"OggS" + bytes(24) + b"OpusHead" + bytes(20)
PNG = b"\x89PNG\r\n\x1a\n" + bytes(20)


def office(parts: dict[str, str]) -> bytes:
    output = io.BytesIO()
    with ZipFile(output, "w") as zipped:
        zipped.writestr("[Content_Types].xml", "<Types/>")
        for path, contents in parts.items():
            zipped.writestr(path, contents)
    return output.getvalue()


def test_detecta_formatos_y_rechaza_incoherencias() -> None:
    assert media_formats.audio_format(OGG, "voz.opus", "audio/ogg") == "ogg"
    assert media_formats.image_format(PNG, "foto.png", "image/png") == "image/png"
    assert media_formats.document_text(b"Producto,Precio\nPan,5", "lista.csv", "text/csv")
    for data, filename, mime in (
        (OGG, "voz.txt", "audio/ogg"), (OGG, "voz.ogg", "audio/mpeg"),
        (b"<html>archivo", "voz.ogg", "audio/ogg"),
    ):
        with pytest.raises(FileError):
            media_formats.audio_format(data, filename, mime)
    with pytest.raises(FileError):
        media_formats.document_text(b"\x00datos", "archivo.txt", "text/plain")
    with pytest.raises(FileError):
        media_formats.image_format(PNG, "imagen.jpg", "image/jpeg")


def test_extrae_ooxml_sin_leer_relaciones_ni_evaluar_formulas() -> None:
    docx = office({"word/document.xml": "<document><p><t>Pedido 42</t></p></document>"})
    assert media_formats.document_text(docx, "pedido.docx", "") == "Pedido 42"
    xlsx = office({
        "xl/workbook.xml": "<workbook/>",
        "xl/sharedStrings.xml": "<sst><si><t>Café</t></si></sst>",
        "xl/worksheets/sheet1.xml": (
            '<worksheet><sheetData><row><c r="A1" t="s"><v>0</v></c>'
            '<c r="B1"><f>FORMULA</f><v>5</v></c></row></sheetData></worksheet>'
        ),
    })
    data = media_formats.document_text(xlsx, "pedido.xlsx", "")
    assert "A1=Café" in data and "B1=5" in data and "FORMULA" not in data
    xml_with_dtd = office({"word/document.xml": "<!DOCTYPE document><document/>"})
    with pytest.raises(FileError, match="office_xml"):
        media_formats.document_text(xml_with_dtd, "documento.docx", "")


def test_extrae_el_texto_del_pdf() -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }),
        }),
    })
    contents = DecodedStreamObject()
    contents.set_data(b"BT /F1 12 Tf 20 30 Td (Pedido 42) Tj ET")
    page.replace_contents(contents)
    output = io.BytesIO()
    writer.write(output)
    assert "Pedido 42" in media_formats.document_text(output.getvalue(), "pedido.pdf", "")


async def test_meta_rechaza_origenes_no_autorizados_y_dns_privado(monkeypatch) -> None:
    async def private_dns(*args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", private_dns)
    for url in (
        "http://static.cdninstagram.com/a", "https://static.cdninstagram.com.example.com/a",
        "https://static.cdninstagram.com:8443/a", "https://user@static.cdninstagram.com/a",
    ):
        with pytest.raises(provider.MediaError, match="meta_url"):
            await provider.download_meta(url, 1000)
    with pytest.raises(provider.MediaError, match="meta_address"):
        await provider.download_meta("https://static.cdninstagram.com/a", 1000)


async def test_descarga_meta_fija_ip_y_no_sigue_redirecciones(monkeypatch) -> None:
    async def public_dns(*args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", 443))]

    def respond(request):
        assert request.url.host == "93.184.215.14"
        assert request.headers["host"] == "static.cdninstagram.com"
        assert request.extensions["sni_hostname"] == "static.cdninstagram.com"
        if request.url.path == "/redirect":
            return httpx.Response(302, headers={"Location": "https://other.example/"})
        return httpx.Response(200, content=PNG, headers={
            "Content-Type": "image/png", "Content-Disposition": 'inline; filename="foto.png"',
        })

    client_class = httpx.AsyncClient
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", public_dns)
    monkeypatch.setattr(
        provider.httpx, "AsyncClient",
        lambda **options: client_class(transport=httpx.MockTransport(respond), **options),
    )
    data = await provider.download_meta("https://static.cdninstagram.com/asset", 1000)
    assert data == (PNG, "image/png", "foto.png")
    with pytest.raises(provider.MediaError, match="meta_302"):
        await provider.download_meta("https://static.cdninstagram.com/redirect", 1000)


async def test_evolution_solo_recibe_id_y_limita_respuesta() -> None:
    def respond(request):
        assert request.url.path == "/chat/getBase64FromMediaMessage/inst"
        assert json.loads(request.content) == {
            "message": {"key": {"id": "voice"}}, "convertToMp4": False,
        }
        return httpx.Response(200, json={
            "base64": base64.b64encode(OGG).decode(), "mimetype": "audio/ogg",
        })

    async with EvolutionClient("http://evolution.test", "test", transport=httpx.MockTransport(
        respond
    )) as sender:
        assert await sender.download_media("inst", "voice", 1024) == (OGG, "audio/ogg", None)
        with pytest.raises(provider.MediaError, match="download_limits"):
            await sender.download_media("inst", "voice", 2)


async def test_openrouter_adivina_idioma_y_devuelve_consumo() -> None:
    def respond(request):
        payload = json.loads(request.content)
        assert request.url.path == "/api/v1/audio/transcriptions"
        assert payload["input_audio"]["format"] == "ogg"
        assert "language" not in payload and payload["provider"]["data_collection"] == "deny"
        return httpx.Response(200, json={
            "text": "Dos panes", "language": "es", "usage": {"seconds": 3, "cost": 0.01},
        })

    ai = provider.OpenRouterMedia(
        "test", "whisper", "vision", transport=httpx.MockTransport(respond)
    )
    try:
        assert await ai.transcribe(OGG, "ogg") == provider.MediaAnalysis(
            "Dos panes", {"seconds": 3, "cost": 0.01}, "es",
        )
    finally:
        await ai.aclose()


class Download:
    def __init__(self, data=OGG, mime="audio/ogg", filename="voz.ogg"):
        self.data = data
        self.mime = mime
        self.filename = filename
        self.calls = 0

    async def download_media(self, name, external_id, max_bytes):
        self.calls += 1
        return self.data, self.mime, self.filename


class Analysis:
    audio_model = "whisper"
    vision_model = "vision"

    def __init__(self, text="Dos panes", *, retry=False):
        self.text = text
        self.retry = retry

    async def transcribe(self, data, fmt):
        if self.retry:
            raise provider.MediaError("openrouter_429", retryable=True)
        return provider.MediaAnalysis(self.text, {"seconds": 3}, "es")

    async def describe(self, data, mime):
        return provider.MediaAnalysis(self.text, {"prompt_tokens": 160})


class UnfundedAnalysis(Analysis):
    async def transcribe(self, data, fmt):
        raise provider.MediaError("openrouter_402")

    async def describe(self, data, mime):
        raise provider.MediaError("openrouter_402")


async def run(chat, message_id, download, ai):
    async def notify(conversation_id):
        assert conversation_id == await chat.conversation_id()

    return await inbound_media.process_media(
        message_id, chat.tenant_id, download, ai, notify, factory=chat.factory
    )


async def test_el_bot_espera_audio_y_usa_transcripcion_sin_duplicar_trabajo(chat) -> None:
    event = await chat.receive(voice_note())
    assert event.media_message_id is not None
    await chat.age(20)
    llm = FakeLLM()
    assert (await answer(chat, llm)).outcome == ReplyOutcome.WAIT
    assert not llm.calls
    download = Download()
    assert await run(chat, event.media_message_id, download, Analysis()) is None
    assert await run(chat, event.media_message_id, download, Analysis()) is None
    assert download.calls == 1
    assert (await answer(chat, llm)).outcome == ReplyOutcome.REPLIED
    assert "Dos panes" in llm.calls[0]["messages"][-1]["content"]
    async with tenant_session(chat.tenant_id, factory=chat.factory) as session:
        message = await session.get(Message, event.media_message_id)
        assert message.transcription_status == TranscriptionStatus.DONE
        assert message.media["language"] == "es"
        assert message.audio_expires_at > datetime.now(UTC)
        usage = await session.scalar(select(LLMRun).where(LLMRun.purpose == "multimedia_audio"))
        assert usage.router_output["usage"] == {"seconds": 3}


async def test_traspaso_a_humano_y_reintentos_acotados(chat) -> None:
    event = await chat.receive(voice_note())
    download, ai = Download(), Analysis(retry=True)
    for attempt in range(1, 4):
        retry = await run(chat, event.media_message_id, download, ai)
        assert retry == (10 * attempt if attempt < 3 else None)
        async with tenant_session(chat.tenant_id, factory=chat.factory) as session:
            message = await session.get(Message, event.media_message_id)
            if attempt < 3:
                assert message.transcription_status == TranscriptionStatus.PENDING
                message.media_due_at = datetime.now(UTC) - timedelta(seconds=1)
    await chat.age(20)
    llm = FakeLLM()
    assert (await answer(chat, llm)).outcome == ReplyOutcome.REPLIED
    assert not llm.calls
    failed, sent = await chat.messages()
    assert failed.transcription_status == TranscriptionStatus.FAILED
    assert "No pude leer" in sent.text

    second = await chat.receive(voice_note("M2"))
    async with tenant_session(chat.tenant_id, factory=chat.factory) as session:
        await session.execute(update(Conversation).values(mode=ConversationMode.HUMAN))
    await run(chat, second.media_message_id, download, Analysis())
    assert (await answer(chat, llm)).outcome == ReplyOutcome.NOT_BOT
    assert not llm.calls


@pytest.mark.parametrize("kind", [ContentType.IMAGE, ContentType.DOCUMENT])
async def test_imagen_y_documento_entran_al_contexto(chat, kind) -> None:
    event = upsert("archivo")
    if kind == ContentType.IMAGE:
        event.update(messageType="imageMessage", message={"imageMessage": {"caption": "Lee esto"}})
        download = Download(PNG, "image/png", "foto.png")
    else:
        event.update(messageType="documentMessage", message={"documentMessage": {}})
        download = Download(b"Pedido 42", "text/plain", "pedido.txt")
    saved = await chat.receive(event)
    await run(chat, saved.media_message_id, download, Analysis("Pedido 42"))
    await chat.age(20)
    llm = FakeLLM()
    assert (await answer(chat, llm)).outcome == ReplyOutcome.REPLIED
    assert "Pedido 42" in llm.calls[0]["messages"][-1]["content"]


async def test_recibo_necesita_verificacion_humana(chat) -> None:
    event = upsert("recibo")
    event.update(messageType="imageMessage", message={"imageMessage": {}})
    saved = await chat.receive(event)
    await run(
        chat, saved.media_message_id, Download(PNG, "image/png", "recibo.png"),
        Analysis("COMPROBANTE: monto visible 10."),
    )
    await chat.age(20)
    llm = FakeLLM()
    assert (await answer(chat, llm)).outcome == ReplyOutcome.REPLIED
    assert not llm.calls
    assert "debe verificar el pago" in (await chat.messages())[-1].text


@pytest.mark.parametrize("kind", [ContentType.AUDIO, ContentType.IMAGE])
async def test_conserva_archivo_validado_si_el_proveedor_devuelve_402(chat, kind) -> None:
    if kind == ContentType.IMAGE:
        event = upsert("foto")
        event.update(messageType="imageMessage", message={"imageMessage": {}})
        data = PNG
        download = Download(data, "image/png", "foto.png")
        stored_column = Message.image_data
    else:
        event = voice_note()
        data = OGG
        download = Download()
        stored_column = Message.audio_data
    result = await chat.receive(event)
    await run(chat, result.media_message_id, download, UnfundedAnalysis())
    async with tenant_session(chat.tenant_id, factory=chat.factory) as session:
        message = await session.get(Message, result.media_message_id)
        assert message.transcription_status == TranscriptionStatus.FAILED
        assert message.media_error == "openrouter_402" and not message.transcript
        assert await session.scalar(
            select(stored_column).where(Message.id == message.id)
        ) == data
