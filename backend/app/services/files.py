"""Convierte un archivo o web subida al agente en texto: PDF, Word, Excel, texto, imagen o URL.

El tipo se decide por el contenido (los primeros bytes), no por la extensión ni por lo que
diga el navegador. Todo termina como texto, que entra por el mismo camino que el texto
pegado (fragmentos y embeddings).
"""

import asyncio
import io
import ipaddress
import re
import socket
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser

import httpx
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.integrations.vision import Vision, VisionError

MAX_FILE_BYTES = 15 * 1024 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_PDF_PAGES = 200
MAX_URL_BYTES = 2 * 1024 * 1024
MAX_EXTRACTED_CHARS = 200_000
PLAIN_EXTENSIONS = (".txt", ".md", ".csv", ".json")
DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)
XLSX_MIME = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)
_BLOCK_TAGS = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "br",
        "dd",
        "div",
        "dl",
        "dt",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "main",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "td",
        "th",
        "tr",
        "ul",
    }
)
_SKIP_TAGS = frozenset({"script", "style", "noscript", "svg"})


class FileError(Exception):
    """El archivo no se pudo leer; el mensaje se le muestra a la persona."""


@dataclass(frozen=True)
class Extracted:
    text: str
    kind: str  # pdf | docx | xlsx | text | image


def detect(data: bytes, filename: str) -> tuple[str, str]:
    """Devuelve (tipo, mime) mirando el contenido."""
    lower = filename.lower()
    if data.startswith(b"%PDF"):
        return "pdf", "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image", "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image", "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image", "image/webp"
    if data.startswith(b"PK\x03\x04"):
        if lower.endswith(".docx"):
            return "docx", DOCX_MIME
        if lower.endswith(".xlsx"):
            return "xlsx", XLSX_MIME
    if lower.endswith(PLAIN_EXTENSIONS) and b"\x00" not in data[:2048]:
        return "text", "text/plain"
    raise FileError(
        "Formato no admitido. Sube un PDF, Word (.docx), Excel (.xlsx), "
        "texto (.txt, .md, .csv, .json) o imagen (JPG, PNG, WebP)."
    )


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _pdf_text(data: bytes, *, max_pages: int = MAX_PDF_PAGES) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise FileError("El PDF está protegido con contraseña.")
        if len(reader.pages) > max_pages:
            raise FileError(
                f"El PDF tiene {len(reader.pages)} páginas; el máximo es {max_pages}."
            )
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
    except FileError:
        raise
    except (PyPdfError, ValueError, KeyError, OSError) as exc:
        raise FileError("No se pudo leer el PDF. Revisa que no esté dañado.") from exc
    text = "\n\n".join(p for p in pages if p)
    if not text.strip():
        raise FileError(
            "El PDF no tiene texto seleccionable (parece escaneado). "
            "Súbelo como imagen o pega el texto."
        )
    return text


def _docx_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
    except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError) as exc:
        raise FileError("No se pudo leer el documento Word (.docx).") from exc

    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    p_tag = f"{ns}p"
    t_tag = f"{ns}t"
    paragraphs: list[str] = []
    for p in root.iter(p_tag):
        line = "".join(t.text for t in p.iter(t_tag) if t.text).strip()
        if line:
            paragraphs.append(line)
    text = "\n".join(paragraphs)
    if not text.strip():
        raise FileError("El documento Word (.docx) no tiene texto legible.")
    return text[:MAX_EXTRACTED_CHARS]


def _xlsx_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = zf.namelist()
            shared: list[str] = []
            if "xl/sharedStrings.xml" in names:
                ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in ss_root:
                    if _local(si.tag) == "si":
                        shared.append(
                            "".join(
                                el.text for el in si.iter() if _local(el.tag) == "t" and el.text
                            )
                        )
            sheet_names = sorted(
                n
                for n in names
                if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
            )
            if not sheet_names:
                raise FileError("El archivo Excel (.xlsx) no contiene hojas.")
            lines: list[str] = []
            total_chars = 0
            for sheet_name in sheet_names:
                sheet_root = ET.fromstring(zf.read(sheet_name))
                for row in sheet_root.iter():
                    if _local(row.tag) != "row":
                        continue
                    cells: list[str] = []
                    for cell in row:
                        if _local(cell.tag) != "c":
                            continue
                        ctype = cell.attrib.get("t", "")
                        val = ""
                        if ctype == "inlineStr":
                            val = "".join(
                                el.text
                                for el in cell.iter()
                                if _local(el.tag) == "t" and el.text
                            )
                        else:
                            v_el = next((el for el in cell if _local(el.tag) == "v"), None)
                            if v_el is not None and v_el.text is not None:
                                raw_v = v_el.text
                                if ctype == "s" and raw_v.isdigit():
                                    idx = int(raw_v)
                                    val = shared[idx] if 0 <= idx < len(shared) else raw_v
                                else:
                                    val = raw_v
                        cleaned = val.strip()
                        if cleaned:
                            cells.append(cleaned)
                    if cells:
                        line = " | ".join(cells)
                        lines.append(line)
                        total_chars += len(line) + 1
                        if total_chars >= MAX_EXTRACTED_CHARS:
                            break
                if total_chars >= MAX_EXTRACTED_CHARS:
                    break
    except FileError:
        raise
    except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError) as exc:
        raise FileError("No se pudo leer el archivo Excel (.xlsx).") from exc

    text = "\n".join(lines)
    if not text.strip():
        raise FileError("El archivo Excel (.xlsx) no tiene datos legibles.")
    return text[:MAX_EXTRACTED_CHARS]


def _plain_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise FileError("No se pudo leer el texto del archivo.")


async def extract_text(data: bytes, filename: str, vision: Vision | None) -> Extracted:
    if not data:
        raise FileError("El archivo está vacío.")
    if len(data) > MAX_FILE_BYTES:
        raise FileError(f"El archivo pesa más de {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    kind, mime = detect(data, filename)
    if kind in ("pdf", "docx", "xlsx"):
        fn = _pdf_text if kind == "pdf" else (_docx_text if kind == "docx" else _xlsx_text)
        try:
            text = await asyncio.wait_for(asyncio.to_thread(fn, data), timeout=10.0)
        except TimeoutError as exc:
            raise FileError(
                "El archivo tardó demasiado en procesarse. Prueba con uno más ligero."
            ) from exc
        return Extracted(text, kind)
    if kind == "text":
        return Extracted(_plain_text(data), kind)
    if len(data) > MAX_IMAGE_BYTES:
        raise FileError(f"La imagen pesa más de {MAX_IMAGE_BYTES // (1024 * 1024)} MB.")
    if vision is None:
        raise FileError("Leer imágenes necesita la clave de OpenRouter (OPENROUTER_API_KEY).")
    try:
        text = await vision.describe(data, mime)
    except VisionError as exc:
        raise FileError(f"No se pudo leer la imagen: {exc}") from exc
    if not text.strip():
        raise FileError("No se encontró texto ni contenido en la imagen.")
    return Extracted(text, kind)


class _HtmlTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_title = False
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in _SKIP_TAGS:
            self._skip_depth += 1
        elif t == "title" and self._skip_depth == 0:
            self._in_title = True
        elif t in _BLOCK_TAGS and self._skip_depth == 0:
            self.text_parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in _SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif t == "title":
            self._in_title = False
        elif t in _BLOCK_TAGS and self._skip_depth == 0:
            self.text_parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.title_parts.append(data)
        self.text_parts.append(data)


async def _validate_public_host(host: str) -> None:
    try:
        infos = await asyncio.to_thread(socket.getaddrinfo, host, None)
    except OSError as exc:
        raise FileError("No se pudo resolver esa dirección web.") from exc
    if not infos:
        raise FileError("No se pudo resolver esa dirección web.")
    for info in infos:
        addr = info[4][0].split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError as exc:
            raise FileError("Esa dirección web no está permitida.") from exc
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise FileError("Esa dirección web no está permitida.")


async def fetch_url_text(url: str) -> tuple[str, str]:
    clean_url = url.strip()
    parsed = urllib.parse.urlparse(clean_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise FileError("Ingresa una dirección web válida (http:// o https://).")
    await _validate_public_host(parsed.hostname)

    headers = {"User-Agent": "SaintAgenteBot/1.0"}
    try:
        async with httpx.AsyncClient(
            timeout=15.0,
            follow_redirects=True,
            max_redirects=5,
            headers=headers,
        ) as client:
            resp = await client.get(clean_url)
    except httpx.HTTPError as exc:
        raise FileError("No se pudo acceder a esa dirección web.") from exc

    if resp.url.host and resp.url.host != parsed.hostname:
        await _validate_public_host(resp.url.host)
    if resp.status_code >= 400:
        raise FileError(f"La página respondió con error ({resp.status_code}).")

    ctype = resp.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if not (
        ctype.startswith("text/")
        or ctype in ("application/xhtml+xml", "application/json")
    ):
        raise FileError("La dirección web no contiene texto legible.")

    raw_bytes = resp.content[:MAX_URL_BYTES]
    encoding = resp.encoding or "utf-8"
    try:
        body = raw_bytes.decode(encoding, errors="replace")
    except LookupError:
        body = raw_bytes.decode("utf-8", errors="replace")

    if ctype in ("text/plain", "text/markdown", "text/csv", "application/json"):
        cleaned = body.strip()
        if not cleaned:
            raise FileError("No se encontró texto legible en esa página.")
        return "", cleaned[:MAX_EXTRACTED_CHARS]

    parser = _HtmlTextParser()
    parser.feed(body)
    parser.close()
    page_title = " ".join("".join(parser.title_parts).split())[:200]
    raw_text = "".join(parser.text_parts)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw_text.splitlines()]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(ln for ln in lines if ln)).strip()
    if not text:
        raise FileError("No se encontró texto legible en esa página.")
    return page_title, text[:MAX_EXTRACTED_CHARS]
