"""Convierte un archivo subido al agente en texto: PDF, texto plano o imagen.

El tipo se decide por el contenido (los primeros bytes), no por la extensión ni por lo que
diga el navegador. Todo termina como texto, que entra por el mismo camino que el texto
pegado (fragmentos y embeddings).
"""

import asyncio
import io
from dataclasses import dataclass

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.integrations.vision import Vision, VisionError

MAX_FILE_BYTES = 15 * 1024 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_PDF_PAGES = 200
PLAIN_EXTENSIONS = (".txt", ".md", ".csv", ".json")


class FileError(Exception):
    """El archivo no se pudo leer; el mensaje se le muestra a la persona."""


@dataclass(frozen=True)
class Extracted:
    text: str
    kind: str  # pdf | text | image


def detect(data: bytes, filename: str) -> tuple[str, str]:
    """Devuelve (tipo, mime) mirando el contenido."""
    if data.startswith(b"%PDF"):
        return "pdf", "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image", "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image", "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image", "image/webp"
    if filename.lower().endswith(PLAIN_EXTENSIONS) and b"\x00" not in data[:2048]:
        return "text", "text/plain"
    raise FileError(
        "Formato no admitido. Sube un PDF, un texto (.txt, .md, .csv) "
        "o una imagen (JPG, PNG, WebP)."
    )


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
    if kind == "pdf":
        try:
            text = await asyncio.wait_for(asyncio.to_thread(_pdf_text, data), timeout=10.0)
        except TimeoutError as exc:
            raise FileError(
                "El PDF tardó demasiado en procesarse. Prueba con un archivo más ligero."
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
