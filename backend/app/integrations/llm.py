"""Cliente del modelo de IA del bot: OpenRouter (por defecto Gemini 2.5 Flash) o Claude directo.

Saint solo necesita una cosa del modelo: "con estas instrucciones y esta conversación,
escribe la respuesta". Esta clase lo hace y devuelve también los tokens usados, que se
guardan en llm_runs para calcular costes.

Hay dos clientes con el mismo método `reply`: OpenRouterLLM (LLM_PROVIDER=openrouter, el
predeterminado, con la misma clave de los embeddings) y AnthropicLLM (LLM_PROVIDER=anthropic).
`build_llm` elige uno según la configuración. Las pruebas usan un cliente falso.
"""

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any, Protocol, Self

import anthropic
import httpx

from app.core.config import Settings, get_settings

# Una respuesta de WhatsApp es corta: 600 tokens son unas 400 palabras.
MAX_OUTPUT_TOKENS = 600
TIMEOUT_SECONDS = 30.0


class LLMError(Exception):
    """El modelo no respondió o respondió con error."""

    def __init__(self, message: str, *, permanent: bool = False) -> None:
        super().__init__(message)
        # permanent: no tiene sentido reintentar (clave mal puesta, petición inválida).
        self.permanent = permanent


@dataclass(frozen=True)
class LLMReply:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int
    latency_ms: int
    stop_reason: str | None
    # Si el modelo llamó a una herramienta (bloque 4.6: pasar a una persona), aquí
    # queda su nombre y sus datos; el texto puede venir vacío en ese caso.
    tool_name: str | None = None
    tool_input: dict[str, Any] | None = None


class LLMClient(Protocol):
    async def reply(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMReply: ...


class AnthropicLLM:
    def __init__(self, api_key: str, **kwargs: Any) -> None:
        if not api_key:
            raise ValueError("Falta ANTHROPIC_API_KEY en el .env")
        # max_retries=2: el SDK reintenta solo los fallos pasajeros (429, 5xx, conexión).
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key, timeout=TIMEOUT_SECONDS, max_retries=2, **kwargs
        )

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> Self | None:
        """None si no hay clave: entonces el bot contesta con el eco del bloque 4.2."""
        settings = settings or get_settings()
        key = settings.anthropic_api_key.get_secret_value()
        return cls(key) if key else None

    async def aclose(self) -> None:
        await self._client.close()

    async def reply(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMReply:
        started = time.monotonic()
        try:
            response = await self._client.messages.create(
                model=model,
                max_tokens=MAX_OUTPUT_TOKENS,
                system=system,
                messages=messages,
                # Respuestas de atención al cliente: rápidas y baratas, sin "pensar" antes.
                thinking={"type": "disabled"},
                output_config={"effort": "low"},
                tools=tools or anthropic.NOT_GIVEN,
            )
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
            raise LLMError(f"Anthropic rechazó la clave: {exc}", permanent=True) from exc
        except anthropic.APIStatusError as exc:
            # 4xx (salvo 408 tiempo, 409 conflicto y 429 límite): repetir la misma petición
            # dará el mismo error (modelo que no existe, petición demasiado grande...).
            permanent = 400 <= exc.status_code < 500 and exc.status_code not in (408, 409, 429)
            raise LLMError(
                f"Anthropic respondió {exc.status_code}: {exc}", permanent=permanent
            ) from exc
        except anthropic.APIError as exc:
            raise LLMError(f"Anthropic no respondió bien: {exc}") from exc

        text = "".join(block.text for block in response.content if block.type == "text")
        tool_name = tool_input = None
        for block in response.content:
            if block.type == "tool_use":
                tool_name, tool_input = block.name, block.input
                break
        usage = response.usage
        return LLMReply(
            text=text.strip(),
            model=response.model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cached_tokens=usage.cache_read_input_tokens or 0,
            latency_ms=int((time.monotonic() - started) * 1000),
            stop_reason=response.stop_reason,
            tool_name=tool_name,
            tool_input=tool_input,
        )


# --- OpenRouter (formato compatible con OpenAI) ---

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
# Un poco de margen sobre MAX_OUTPUT_TOKENS: algunos modelos cuentan aquí su "razonamiento".
OPENROUTER_MAX_TOKENS = 1000
RETRY_ATTEMPTS = 3
RETRY_BASE_SECONDS = 1.5


def _text_of(content: Any) -> str:
    """El texto de un mensaje en formato Anthropic: un texto o una lista de bloques."""
    if isinstance(content, str):
        return content
    return "".join(
        block.get("text", "")
        for block in content
        if isinstance(block, dict) and block.get("type") == "text"
    )


class OpenRouterLLM:
    """Habla con cualquier modelo de OpenRouter. Recibe los mismos mensajes y herramientas
    que AnthropicLLM (formato Anthropic) y los traduce."""

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        retry_base_seconds: float = RETRY_BASE_SECONDS,
    ) -> None:
        if not api_key:
            raise ValueError("Falta OPENROUTER_API_KEY en el .env")
        # El modelo configurado manda sobre el que traiga el agente (que guarda un nombre
        # de Claude de cuando el bot usaba Anthropic).
        self.model = model
        self._retry_base = retry_base_seconds
        self._http = httpx.AsyncClient(
            timeout=httpx.Timeout(TIMEOUT_SECONDS, connect=10.0),
            transport=transport,
            headers={"Authorization": f"Bearer {api_key}", "X-Title": "Saint"},
        )

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> Self | None:
        settings = settings or get_settings()
        key = settings.openrouter_api_key.get_secret_value()
        return cls(key, settings.llm_model) if key else None

    async def aclose(self) -> None:
        await self._http.aclose()

    async def reply(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMReply:
        payload: dict[str, Any] = {
            "model": self.model or model,
            "max_tokens": OPENROUTER_MAX_TOKENS,
            "messages": [
                {"role": "system", "content": system},
                *({"role": m["role"], "content": _text_of(m["content"])} for m in messages),
            ],
            # Respuestas de atención al cliente: rápidas y baratas, sin "pensar" antes.
            "reasoning": {"effort": "low", "exclude": True},
            # Evita que sub-proveedores retengan o entrenen con conversaciones de clientes.
            "provider": {"data_collection": "deny"},
        }
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool["name"],
                        "description": tool.get("description", ""),
                        "parameters": tool.get(
                            "input_schema", {"type": "object", "properties": {}}
                        ),
                    },
                }
                for tool in tools
            ]
        started = time.monotonic()
        body = await self._post(payload)
        try:
            choice = body["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("OpenRouter devolvió una respuesta sin mensaje") from exc

        text = message.get("content") or ""
        if isinstance(text, list):
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
        tool_name = tool_input = None
        calls = message.get("tool_calls") or []
        if calls:
            function = calls[0].get("function") or {}
            tool_name = function.get("name")
            try:
                arguments = json.loads(function.get("arguments") or "{}")
            except json.JSONDecodeError:
                arguments = {}
            tool_input = arguments if isinstance(arguments, dict) else {}
        usage = body.get("usage") or {}
        details = usage.get("prompt_tokens_details") or {}
        reason = choice.get("finish_reason")
        return LLMReply(
            text=str(text).strip(),
            model=body.get("model") or payload["model"],
            input_tokens=usage.get("prompt_tokens") or 0,
            output_tokens=usage.get("completion_tokens") or 0,
            cached_tokens=details.get("cached_tokens") or 0,
            latency_ms=int((time.monotonic() - started) * 1000),
            # Mismos nombres que Anthropic para lo que ya mira el resto del código.
            stop_reason="tool_use"
            if tool_name
            else ("max_tokens" if reason == "length" else reason),
            tool_name=tool_name,
            tool_input=tool_input,
        )

    async def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(1, RETRY_ATTEMPTS + 1):
            try:
                response = await self._http.post(OPENROUTER_URL, json=payload)
            except httpx.HTTPError as exc:
                error = LLMError(f"OpenRouter no respondió: {exc!r}")
            else:
                status = response.status_code
                if status == 200:
                    body = response.json()
                    # OpenRouter a veces responde 200 con un error dentro.
                    if "error" not in body:
                        return body
                    error = LLMError(f"OpenRouter respondió con error: {body['error']}")
                else:
                    error = LLMError(
                        f"OpenRouter respondió {status}: {response.text[:300]}",
                        # 4xx salvo 408 (tiempo) y 429 (límite de uso): repetir no sirve.
                        permanent=400 <= status < 500 and status not in (408, 429),
                    )
            if error.permanent or attempt == RETRY_ATTEMPTS:
                raise error
            await asyncio.sleep(self._retry_base * 2 ** (attempt - 1))
        raise AssertionError("inalcanzable")


def build_llm(settings: Settings | None = None) -> "OpenRouterLLM | AnthropicLLM | None":
    """El cliente que dice LLM_PROVIDER, o None si falta su clave (el bot contesta con eco)."""
    settings = settings or get_settings()
    if settings.llm_provider == "anthropic":
        return AnthropicLLM.from_settings(settings)
    return OpenRouterLLM.from_settings(settings)
