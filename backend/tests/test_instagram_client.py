"""Cliente de Instagram (Meta). Se simula Meta con httpx.MockTransport."""

import json

import httpx
import pytest

from app.integrations.instagram import (
    GRAPH_URL,
    TOKEN_URL,
    InstagramClient,
    InstagramError,
    InstagramTimeout,
    authorize_url,
)

APP_ID = "123456"
APP_SECRET = "secreto"


def client(handler: httpx.MockTransport) -> InstagramClient:
    return InstagramClient(APP_ID, APP_SECRET, graph_version="v23.0", transport=handler)


def ok(body: dict) -> httpx.Response:
    return httpx.Response(200, json=body)


def test_authorize_url_lleva_los_permisos_y_el_state() -> None:
    url = authorize_url("123456", "https://api.saint.test/instagram/callback", "abc")
    assert url.startswith("https://www.instagram.com/oauth/authorize?")
    assert "client_id=123456" in url
    assert "state=abc" in url
    assert "response_type=code" in url
    assert "instagram_business_manage_messages" in url


async def test_cambiar_codigo_por_token() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = dict(httpx.QueryParams(request.content.decode()))
        return ok({"access_token": "corto", "user_id": 987654321})

    token = await client(httpx.MockTransport(handler)).exchange_code("el-codigo", "https://cb")
    assert token.access_token == "corto" and token.user_id == "987654321"
    assert seen["url"] == TOKEN_URL
    assert seen["body"] == {
        "client_id": APP_ID,
        "client_secret": APP_SECRET,
        "grant_type": "authorization_code",
        "redirect_uri": "https://cb",
        "code": "el-codigo",
    }


async def test_token_largo_y_renovacion() -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path.endswith("/access_token"):
            assert request.url.params["grant_type"] == "ig_exchange_token"
            assert request.url.params["client_secret"] == APP_SECRET
            return ok({"access_token": "largo", "expires_in": 5183944})
        assert request.url.path.endswith("/refresh_access_token")
        assert request.url.params["grant_type"] == "ig_refresh_token"
        return ok({"access_token": "renovado", "expires_in": 5000000})

    ig = client(httpx.MockTransport(handler))
    largo = await ig.long_lived_token("corto")
    assert (largo.access_token, largo.expires_in) == ("largo", 5183944)
    renovado = await ig.refresh_token("largo")
    assert renovado.access_token == "renovado"
    assert paths == ["/access_token", "/refresh_access_token"]


async def test_me_suscripcion_y_envio() -> None:
    seen: list[tuple[str, str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url), request.headers.get("authorization")))
        if request.url.path.endswith("/me") and request.url.params.get("fields"):
            return ok({"user_id": "1784", "username": "panaderia"})
        if request.url.path.endswith("/subscribed_apps"):
            assert request.url.params["subscribed_fields"] == "messages"
            return ok({"success": True})
        if request.url.path.endswith("/messages"):
            body = json.loads(request.content)
            assert body == {"recipient": {"id": "999"}, "message": {"text": "¡Hola!"}}
            return ok({"recipient_id": "999", "message_id": "mid.123"})
        return ok({"name": "Ana", "username": "ana"})

    ig = client(httpx.MockTransport(handler))
    cuenta = await ig.me("token")
    assert (cuenta.user_id, cuenta.username) == ("1784", "panaderia")
    await ig.subscribe("token")
    enviado = await ig.send_text("token", "999", "¡Hola!")
    assert enviado.message_id == "mid.123"
    perfil = await ig.profile("token", "999")
    assert (perfil.name, perfil.username) == ("Ana", "ana")
    assert all(auth == "Bearer token" for _, _, auth in seen)
    assert all(url.startswith(GRAPH_URL) for _, url, _ in seen)


async def test_error_de_meta_trae_el_mensaje_y_el_codigo() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={"error": {"message": "Token inválido", "type": "OAuthException", "code": 190}},
        )

    with pytest.raises(InstagramError) as exc:
        await client(httpx.MockTransport(handler)).me("token")
    assert exc.value.status_code == 400 and "Token inválido" in str(exc.value)


async def test_no_conectar_y_sin_respuesta_se_distinguen() -> None:
    def refused(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sin red")

    with pytest.raises(InstagramError) as exc:
        await client(httpx.MockTransport(refused)).me("token")
    assert not isinstance(exc.value, InstagramTimeout) and exc.value.status_code is None

    def dropped(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("se cortó")

    with pytest.raises(InstagramTimeout):
        await client(httpx.MockTransport(dropped)).send_text("token", "999", "hola")


def test_from_settings_y_errores_de_configuracion() -> None:
    from app.core.config import Settings

    with pytest.raises(ValueError):
        InstagramClient("", "")

    settings = Settings(
        _env_file=None,
        meta_app_id="1",
        meta_app_secret="s",
        meta_graph_version="v23.0",
    )
    ig = InstagramClient.from_settings(settings)
    assert ig._version == "v23.0"  # noqa: SLF001
