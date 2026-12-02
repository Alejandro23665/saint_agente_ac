"""Lee una imagen con un modelo de visión de OpenRouter y devuelve su texto.

Para el contenido del agente: una foto de un menú, una lista de precios o un afiche se
convierte en texto, y ese texto se parte en fragmentos y se le calcula el embedding igual
que cualquier otro documento.

Ojo: la imagen viaja a OpenRouter. Solo información pública del negocio, nunca datos de
clientes. Las pruebas usan un cliente falso con el mismo método `describe`.
"""

import base64
from typing import Any, Protocol, Self

import httpx

from app.core.config import Settings, get_settings

API_URL = "https://openrouter.ai/api/v1/chat/completions"
TIMEOUT = httpx.Timeout(90.0, connect=10.0)
PROMPT = (
    "Esta imagen es material de un negocio (menú, lista de precios, catálogo, afiche o "
    "información). Transcribe fielmente todo el texto que aparezca, conservando nombres, "
    "precios y cantidades. Si hay productos o imágenes sin texto, descríbelos en una línea. "
    "Responde solo con el contenido, en el idioma de la imagen, sin comentarios tuyos."
)


class VisionError(Exception):
    def __init__(self, message: str, *, permanent: bool = False) -> None:
        super().__init__(message)
        self.permanent = permanent


class Vision(Protocol):
    async def describe(self, image: bytes, mime: str) -> str: ...


class OpenRouterVision:
    def __init__(
        self, api_key: str, model: str, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        if not api_key:
            raise ValueError("Falta OPENROUTER_API_KEY en el .env")
        self.model = model
        self._http = httpx.AsyncClient(
            timeout=TIMEOUT,
            transport=transport,
            headers={"Authorization": f"Bearer {api_key}", "X-Title": "Saint"},
        )

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> Self | None:
        """None si no hay clave."""
        settings = settings or get_settings()
        key = settings.openrouter_api_key.get_secret_value()
        return cls(key, settings.vision_model) if key else None

    async def aclose(self) -> None:
        await self._http.aclose()

    async def describe(self, image: bytes, mime: str) -> str:
        data_url = f"data:{mime};base64,{base64.b64encode(image).decode()}"
        payload: dict[str, Any] = {
            "model": self.model,
            "provider": {"data_collection": "deny"},
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": PROMPT},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
        }
        try:
            response = await self._http.post(API_URL, json=payload)
        except httpx.HTTPError as exc:
            raise VisionError(f"OpenRouter no respondió: {exc!r}") from exc
        if response.status_code != 200:
            status = response.status_code
            raise VisionError(
                f"OpenRouter respondió {status}: {response.text[:300]}",
                permanent=400 <= status < 500 and status not in (408, 429),
            )
        body = response.json()
        if "error" in body:
            raise VisionError(f"OpenRouter respondió con error: {body['error']}")
        try:
            text = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise VisionError("OpenRouter devolvió una respuesta sin texto") from exc
        if isinstance(text, list):  # algunos modelos devuelven partes
            text = "".join(part.get("text", "") for part in text if isinstance(part, dict))
        return str(text or "").strip()
