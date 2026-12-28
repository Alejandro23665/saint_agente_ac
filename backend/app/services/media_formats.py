"""Validación y extracción de archivos entrantes dentro de límites acotados."""

import io
import re
from pathlib import PurePath
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from pypdf import apply_configuration

from app.services import files

MAX_TEXT = 12_000
MAX_ZIP_BYTES = 16 * 1024 * 1024
MAX_ZIP_FILES = 500

AUDIO_MIMES = {
    "ogg": "audio/ogg", "wav": "audio/wav", "mp3": "audio/mpeg",
    "m4a": "audio/mp4", "aac": "audio/aac", "amr": "audio/amr",
    "flac": "audio/flac", "webm": "audio/webm",
}
AUDIO_EXTENSIONS = {"mp4": "m4a", "opus": "ogg", "oga": "ogg", "mpeg": "mp3"}
AUDIO_MIME_FORMATS = {mime: fmt for fmt, mime in AUDIO_MIMES.items()} | {
    "audio/x-wav": "wav", "audio/x-m4a": "m4a", "application/ogg": "ogg",
}


def extension(filename: str | None) -> str:
    return PurePath(filename or "").suffix.lower().lstrip(".")


def audio_format(data: bytes, filename: str | None, mime: str) -> str:
    if data.startswith(b"OggS") and (b"OpusHead" in data[:512] or b"vorbis" in data[:512]):
        fmt = "ogg"
    elif data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        fmt = "wav"
    elif data[4:8] == b"ftyp":
        fmt = "m4a"
    elif data.startswith((b"#!AMR\n", b"#!AMR-WB\n")):
        fmt = "amr"
    elif data.startswith(b"fLaC"):
        fmt = "flac"
    elif data.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in data[:128]:
        fmt = "webm"
    elif len(data) >= 7 and data[0] == 255 and data[1] & 0xF6 == 0xF0:
        fmt = "aac"
    elif data.startswith(b"ID3") or (
        len(data) >= 4 and data[0] == 255 and data[1] & 0xE6 in (0xE2, 0xE4, 0xE6)
    ):
        fmt = "mp3"
    else:
        raise files.FileError("audio_format")
    ext = extension(filename)
    if ext and AUDIO_EXTENSIONS.get(ext, ext) != fmt:
        raise files.FileError("audio_extension")
    if mime not in ("", "application/octet-stream") and AUDIO_MIME_FORMATS.get(mime) != fmt:
        raise files.FileError("audio_mime")
    return fmt


def image_format(data: bytes, filename: str | None, mime: str) -> str:
    kind, detected = files.detect(data, "")
    exts = {"image/jpeg": ("jpg", "jpeg"), "image/png": ("png",), "image/webp": ("webp",)}
    ext = extension(filename)
    if (
        kind != "image" or len(data) > files.MAX_IMAGE_BYTES
        or (ext and ext not in exts[detected])
        or mime not in ("", "application/octet-stream", detected)
    ):
        raise files.FileError("image_format")
    return detected


def document_text(data: bytes, filename: str | None, mime: str) -> str:
    ext = extension(filename)
    if data.startswith(b"%PDF") and ext in ("", "pdf"):
        if mime not in ("", "application/octet-stream", "application/pdf"):
            raise files.FileError("pdf_mime")
        with apply_configuration(
            maximum_declared_stream_length=4_000_000,
            zlib_maximum_output_length=4_000_000,
            lzw_maximum_output_length=4_000_000,
            run_length_maximum_output_length=4_000_000,
            stream_decoding_work_maximum_length=8_000_000,
            stream_parsing_work_maximum_count=100_000,
            page_tree_maximum_entries=200,
            xform_maximum_invocations_per_extraction=100,
        ):
            return files._pdf_text(data, max_pages=50)
    if data.startswith(b"PK\x03\x04"):
        return _office_text(data, ext, mime)
    if ext not in ("txt", "md", "csv", "tsv", "") or not (
        mime.startswith("text/") or mime == "application/csv"
        or (ext and mime in ("", "application/octet-stream"))
    ):
        raise files.FileError("document_format")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise files.FileError("text_encoding") from exc
    if any(ord(char) < 32 and char not in "\n\r\t" for char in text):
        raise files.FileError("text_binary")
    return text


def _office_text(data: bytes, ext: str, mime: str) -> str:
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            names = set(archive.namelist())
            if (
                len(entries) > MAX_ZIP_FILES or len(names) != len(entries)
                or sum(entry.file_size for entry in entries) > MAX_ZIP_BYTES
                or any(entry.flag_bits & 1 for entry in entries)
                or "[Content_Types].xml" not in names
            ):
                raise files.FileError("office_limits")
            if "word/document.xml" in names and ext in ("", "docx") and mime in (
                "", "application/octet-stream",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ):
                return _word_text(_xml(archive, "word/document.xml"))
            if "xl/workbook.xml" in names and ext in ("", "xlsx") and mime in (
                "", "application/octet-stream",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ):
                return _sheet_text(archive, names)
    except (BadZipFile, ET.ParseError, RuntimeError, ValueError, OSError) as exc:
        raise files.FileError("office_invalid") from exc
    raise files.FileError("office_format")


def _xml(archive: ZipFile, name: str) -> ET.Element:
    # Leer un subconjunto fijo, sin extraer archivos ni resolver relaciones externas.
    raw = archive.read(name).decode("utf-8-sig")
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", raw, re.IGNORECASE):
        raise files.FileError("office_xml")
    return ET.fromstring(raw)


def _word_text(root: ET.Element) -> str:
    paragraphs = (
        "".join(node.text or "" for node in paragraph.iterfind(".//{*}t"))
        for paragraph in root.iterfind(".//{*}p")
    )
    return "\n".join(paragraphs)


def _sheet_text(archive: ZipFile, names: set[str]) -> str:
    shared = []
    if "xl/sharedStrings.xml" in names:
        shared = [
            "".join(node.text or "" for node in item.iterfind(".//{*}t"))
            for item in _xml(archive, "xl/sharedStrings.xml").iterfind("{*}si")
        ]
    output = io.StringIO()
    sheets = sorted(name for name in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name))
    for sheet in sheets[:10]:
        output.write(f"[{PurePath(sheet).stem}]\n")
        for row in _xml(archive, sheet).iterfind(".//{*}row"):
            for cell in row.iterfind("{*}c"):
                value = cell.findtext("{*}v") or cell.findtext("{*}is/{*}t") or ""
                if cell.get("t") == "s" and value.isdecimal():
                    index = int(value)
                    value = shared[index] if index < len(shared) else ""
                if value:
                    output.write(f"{cell.get('r', '')}={value}\t")
                if output.tell() >= MAX_TEXT:
                    return output.getvalue()
            output.write("\n")
    return output.getvalue()
