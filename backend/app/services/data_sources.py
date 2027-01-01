"""Fuentes de datos externas (Google Sheets y REST API) con sincronización al catálogo."""

import asyncio
import csv
import io
import ipaddress
import json
import re
import socket
import urllib.parse
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import security
from app.db.session import SessionFactory, tenant_session
from app.models import CatalogItem, ExternalDataSource
from app.models.enums import CatalogItemType, ConnectionStatus, DataSourceEngine
from app.services.agents import resolve_profile
from app.services.members import (
    InvalidInputError,
    Member,
    NotFoundError,
    PermissionDeniedError,
    can_edit_tenant,
)

Factory = async_sessionmaker[AsyncSession]
SUPPORTED_ENGINES = (DataSourceEngine.GOOGLE_SHEETS, DataSourceEngine.REST_API)
MAX_SYNC_BYTES = 5 * 1024 * 1024
MAX_SYNC_ITEMS = 500

_NAME_KEYS = ("nombre", "producto", "titulo", "título", "title", "name", "item")
_PRICE_KEYS = ("precio", "price", "valor", "costo")
_CURRENCY_KEYS = ("moneda", "currency")
_CATEGORY_KEYS = ("categoria", "categoría", "category", "rubro")
_DESC_KEYS = ("descripcion", "descripción", "description", "detalle")
_STOCK_KEYS = ("stock", "cantidad", "inventario", "qty")
_SKU_KEYS = ("sku", "codigo", "código", "code", "id")
_ACTIVE_KEYS = ("disponible", "activo", "active", "is_active")
_INACTIVE_VALUES = frozenset({"no", "false", "0", "agotado", "inactivo", "inactive"})
_SHEET_RE = re.compile(r"docs\.google\.com/spreadsheets/d/([a-zA-Z0-9_-]+)")
_GID_RE = re.compile(r"gid=(\d+)")


class SyncFetchError(Exception):
    """Error controlado al descargar o interpretar una fuente externa."""


@dataclass(frozen=True)
class SyncResult:
    status: ConnectionStatus
    synced_count: int
    created_count: int
    updated_count: int
    last_error: str | None
    last_checked_at: datetime | None


def _require_manage(member: Member) -> None:
    if not can_edit_tenant(member.role):
        raise PermissionDeniedError("Tu rol no te permite gestionar fuentes de datos")


def _decrypt_config(source: ExternalDataSource) -> dict[str, Any] | None:
    try:
        raw = security.decrypt(source.connection_encrypted)
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except (security.DecryptionError, ValueError, TypeError):
        return None


def masked_url(source: ExternalDataSource) -> str:
    data = _decrypt_config(source)
    if not data:
        return ""
    raw_url = str(data.get("url") or "").strip()
    if not raw_url:
        return ""
    parts = urllib.parse.urlsplit(raw_url)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def has_auth(source: ExternalDataSource) -> bool:
    data = _decrypt_config(source)
    return bool(data and str(data.get("auth_value") or "").strip())


def _google_sheet_csv_url(url: str) -> str:
    clean = url.strip()
    if "export?format=csv" in clean or "pub?output=csv" in clean:
        return clean
    match = _SHEET_RE.search(clean)
    if not match:
        return clean
    sheet_id = match.group(1)
    parsed = urllib.parse.urlparse(clean)
    qs_gid = urllib.parse.parse_qs(parsed.query).get("gid", [])
    gid = qs_gid[0] if qs_gid else None
    if not gid and parsed.fragment:
        frag_match = _GID_RE.search(parsed.fragment)
        if frag_match:
            gid = frag_match.group(1)
    base = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv"
    return f"{base}&gid={gid}" if gid else base


async def _validate_public_host(host: str) -> None:
    try:
        infos = await asyncio.to_thread(socket.getaddrinfo, host, None)
    except OSError as exc:
        raise InvalidInputError("No se pudo resolver esa dirección web") from exc
    if not infos:
        raise InvalidInputError("No se pudo resolver esa dirección web")
    for info in infos:
        addr = info[4][0].split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError as exc:
            raise InvalidInputError("Esa dirección web no está permitida") from exc
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise InvalidInputError("Esa dirección web no está permitida")


async def _validate_url(url: str) -> urllib.parse.ParseResult:
    clean = url.strip()
    parsed = urllib.parse.urlparse(clean)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise InvalidInputError("Ingresa una URL válida (http:// o https://)")
    await _validate_public_host(parsed.hostname)
    return parsed


def _pick(norm: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in norm:
            val = norm[key]
            if val is not None and str(val).strip() != "":
                return val
    return None


def _parse_price(raw: Any) -> Decimal | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, Decimal):
        return raw if raw >= 0 else None
    if isinstance(raw, int | float):
        dec = Decimal(str(raw))
        return dec if dec >= 0 else None
    cleaned = re.sub(r"[^\d.,-]", "", str(raw).strip())
    if not cleaned:
        return None
    if "," in cleaned and "." not in cleaned:
        cleaned = cleaned.replace(",", ".")
    elif "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    try:
        dec = Decimal(cleaned)
    except InvalidOperation:
        return None
    return dec if dec >= 0 else None


def _parse_stock(raw: Any) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        val = int(float(str(raw).strip()))
    except (TypeError, ValueError):
        return None
    return val if val >= 0 else None


def _parse_active(raw: Any) -> bool:
    if raw is None:
        return True
    if isinstance(raw, bool):
        return raw
    return str(raw).strip().lower() not in _INACTIVE_VALUES


def _row_to_item_dict(row: dict[str, Any]) -> dict[str, Any] | None:
    norm = {str(k).strip().lower(): v for k, v in row.items() if k is not None}
    raw_name = _pick(norm, _NAME_KEYS)
    name = str(raw_name).strip() if raw_name is not None else ""
    if not name:
        return None

    raw_currency = _pick(norm, _CURRENCY_KEYS)
    currency = (str(raw_currency).strip().upper()[:3] if raw_currency else "") or "USD"
    raw_cat = _pick(norm, _CATEGORY_KEYS)
    category = str(raw_cat).strip()[:100] if raw_cat is not None else None
    raw_desc = _pick(norm, _DESC_KEYS)
    description = str(raw_desc).strip()[:2000] if raw_desc is not None else None
    raw_sku = _pick(norm, _SKU_KEYS)
    sku = str(raw_sku).strip()[:100] if raw_sku is not None else None

    return {
        "name": name[:200],
        "price": _parse_price(_pick(norm, _PRICE_KEYS)),
        "currency": currency,
        "category": category or None,
        "description": description or None,
        "stock": _parse_stock(_pick(norm, _STOCK_KEYS)),
        "sku": sku or None,
        "is_active": _parse_active(_pick(norm, _ACTIVE_KEYS)),
    }


def _parse_csv_items(text: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(text))
    items: list[dict[str, Any]] = []
    for row in reader:
        parsed = _row_to_item_dict(row)
        if parsed is not None:
            items.append(parsed)
            if len(items) >= MAX_SYNC_ITEMS:
                break
    return items


def _parse_json_items(raw_json: Any) -> list[dict[str, Any]]:
    rows: list[Any] | None = None
    if isinstance(raw_json, list):
        rows = raw_json
    elif isinstance(raw_json, dict):
        for key in ("items", "products", "productos", "data", "results"):
            if isinstance(raw_json.get(key), list):
                rows = raw_json[key]
                break
    if rows is None:
        raise SyncFetchError(
            "La API no devolvió una lista de productos ni un campo items/products/data."
        )
    items: list[dict[str, Any]] = []
    for entry in rows:
        if not isinstance(entry, dict):
            continue
        parsed = _row_to_item_dict(entry)
        if parsed is not None:
            items.append(parsed)
            if len(items) >= MAX_SYNC_ITEMS:
                break
    return items


async def _fetch_items(engine: DataSourceEngine, config: dict[str, Any]) -> list[dict[str, Any]]:
    raw_url = str(config.get("url") or "").strip()
    if not raw_url:
        raise SyncFetchError("La configuración de la fuente no tiene URL.")
    if engine == DataSourceEngine.GOOGLE_SHEETS:
        target_url = _google_sheet_csv_url(raw_url)
    else:
        target_url = raw_url
    try:
        parsed = await _validate_url(target_url)
    except InvalidInputError as exc:
        raise SyncFetchError(str(exc)) from exc

    headers: dict[str, str] = {"User-Agent": "SaintAgenteSync/1.0"}
    auth_header = str(config.get("auth_header") or "").strip()
    auth_value = str(config.get("auth_value") or "").strip()
    if auth_value:
        headers[auth_header or "Authorization"] = auth_value

    try:
        async with httpx.AsyncClient(
            timeout=15.0,
            follow_redirects=True,
            max_redirects=5,
            headers=headers,
        ) as client:
            resp = await client.get(target_url)
    except httpx.HTTPError as exc:
        raise SyncFetchError("No se pudo conectar con la fuente externa.") from exc

    if resp.url.host and resp.url.host != parsed.hostname:
        try:
            await _validate_public_host(resp.url.host)
        except InvalidInputError as exc:
            raise SyncFetchError(str(exc)) from exc

    if resp.status_code >= 400:
        raise SyncFetchError(f"La fuente respondió con error HTTP {resp.status_code}.")
    if len(resp.content) > MAX_SYNC_BYTES:
        raise SyncFetchError("La respuesta supera el límite de 5 MB.")

    if engine == DataSourceEngine.GOOGLE_SHEETS:
        text = resp.content.decode(resp.encoding or "utf-8-sig", errors="replace")
        items = _parse_csv_items(text)
    else:
        try:
            payload = resp.json()
        except ValueError as exc:
            raise SyncFetchError("La respuesta de la API no es un JSON válido.") from exc
        items = _parse_json_items(payload)

    if not items:
        raise SyncFetchError("No se encontraron productos válidos con columna de nombre.")
    return items


async def list_sources(
    member: Member,
    *,
    factory: Factory = SessionFactory,
) -> list[ExternalDataSource]:
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        agent = await resolve_profile(session, member.tenant_id, member.agent_id)
        rows = await session.scalars(
            select(ExternalDataSource)
            .where(ExternalDataSource.agent_id == agent.id)
            .order_by(ExternalDataSource.created_at.desc())
        )
        return list(rows)


async def create_source(
    member: Member,
    *,
    name: str,
    engine: DataSourceEngine,
    url: str,
    auth_header: str | None = None,
    auth_value: str | None = None,
    factory: Factory = SessionFactory,
) -> ExternalDataSource:
    _require_manage(member)
    if engine not in SUPPORTED_ENGINES:
        raise InvalidInputError(
            "Por ahora solo puedes conectar Google Sheets o una REST API desde el panel."
        )
    clean_name = name.strip()
    if not clean_name:
        raise InvalidInputError("El nombre de la fuente es obligatorio")
    clean_url = url.strip()
    await _validate_url(clean_url)

    clean_header = auth_header.strip() if auth_header and auth_header.strip() else None
    clean_value = auth_value.strip() if auth_value and auth_value.strip() else None
    payload = {
        "url": clean_url,
        "auth_header": clean_header,
        "auth_value": clean_value,
    }
    encrypted = security.encrypt(json.dumps(payload))

    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        agent = await resolve_profile(session, member.tenant_id, member.agent_id)
        source = ExternalDataSource(
            tenant_id=member.tenant_id,
            agent_id=agent.id,
            name=clean_name[:120],
            engine=engine,
            connection_encrypted=encrypted,
            status=ConnectionStatus.PENDING,
        )
        session.add(source)
        await session.flush()
        await session.refresh(source)
        return source


async def sync_source(
    member: Member,
    source_id: uuid.UUID,
    *,
    factory: Factory = SessionFactory,
) -> SyncResult:
    _require_manage(member)
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        agent = await resolve_profile(session, member.tenant_id, member.agent_id)
        source = await session.scalar(
            select(ExternalDataSource).where(
                ExternalDataSource.id == source_id, ExternalDataSource.agent_id == agent.id
            )
        )
        if source is None:
            raise NotFoundError("Esa fuente de datos no existe")
        engine = source.engine
        config = _decrypt_config(source)

    now = datetime.now(UTC)
    if config is None:
        err = "No se pudieron descifrar las credenciales de la fuente."
        async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
            source = await session.scalar(
                select(ExternalDataSource).where(
                    ExternalDataSource.id == source_id, ExternalDataSource.agent_id == agent.id
                )
            )
            if source is not None:
                source.status = ConnectionStatus.ERROR
                source.last_error = err
                source.last_checked_at = now
        return SyncResult(ConnectionStatus.ERROR, 0, 0, 0, err, now)

    try:
        items = await _fetch_items(engine, config)
    except SyncFetchError as exc:
        err = str(exc)[:500]
        async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
            source = await session.scalar(
                select(ExternalDataSource).where(
                    ExternalDataSource.id == source_id, ExternalDataSource.agent_id == agent.id
                )
            )
            if source is not None:
                source.status = ConnectionStatus.ERROR
                source.last_error = err
                source.last_checked_at = now
        return SyncResult(ConnectionStatus.ERROR, 0, 0, 0, err, now)

    created_count = 0
    updated_count = 0
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        source = await session.scalar(
            select(ExternalDataSource).where(
                ExternalDataSource.id == source_id, ExternalDataSource.agent_id == agent.id
            )
        )
        if source is None:
            raise NotFoundError("Esa fuente de datos no existe")

        existing = list(
            await session.scalars(
                select(CatalogItem).where(CatalogItem.agent_id == source.agent_id)
            )
        )
        by_sku: dict[str, CatalogItem] = {}
        by_name: dict[str, CatalogItem] = {}
        for item in existing:
            if item.sku:
                by_sku[item.sku.strip().lower()] = item
            by_name[item.name.strip().lower()] = item

        for entry in items:
            sku = entry["sku"]
            sku_key = sku.lower() if sku else None
            name_key = entry["name"].lower()
            match = by_sku.get(sku_key) if sku_key else None
            if match is None:
                match = by_name.get(name_key)

            attrs = dict(match.attributes or {}) if match else {}
            if entry["category"]:
                attrs["category"] = entry["category"]
            else:
                attrs.pop("category", None)

            if match is not None:
                match.name = entry["name"]
                match.description = entry["description"]
                match.price = entry["price"]
                match.currency = entry["currency"]
                match.stock = entry["stock"]
                match.is_active = entry["is_active"]
                match.attributes = attrs
                if sku and sku_key and not match.sku:
                    match.sku = sku
                    by_sku[sku_key] = match
                by_name[name_key] = match
                updated_count += 1
            else:
                created = CatalogItem(
                    tenant_id=member.tenant_id,
                    agent_id=source.agent_id,
                    sku=sku,
                    name=entry["name"],
                    description=entry["description"],
                    item_type=CatalogItemType.PRODUCT,
                    price=entry["price"],
                    currency=entry["currency"],
                    stock=entry["stock"],
                    attributes=attrs,
                    is_active=entry["is_active"],
                )
                session.add(created)
                if sku_key:
                    by_sku[sku_key] = created
                by_name[name_key] = created
                created_count += 1

        source.status = ConnectionStatus.OK
        source.last_error = None
        source.last_checked_at = now
        await session.flush()

    return SyncResult(
        status=ConnectionStatus.OK,
        synced_count=created_count + updated_count,
        created_count=created_count,
        updated_count=updated_count,
        last_error=None,
        last_checked_at=now,
    )


async def delete_source(
    member: Member,
    source_id: uuid.UUID,
    *,
    factory: Factory = SessionFactory,
) -> None:
    _require_manage(member)
    async with tenant_session(member.tenant_id, member.user_id, factory=factory) as session:
        agent = await resolve_profile(session, member.tenant_id, member.agent_id)
        source = await session.scalar(
            select(ExternalDataSource).where(
                ExternalDataSource.id == source_id, ExternalDataSource.agent_id == agent.id
            )
        )
        if source is None:
            raise NotFoundError("Esa fuente de datos no existe")
        await session.delete(source)
