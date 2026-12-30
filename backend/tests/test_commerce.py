"""Pruebas de Fase 2 Módulo 06: cotizaciones versionadas, pedidos operativos y RLS."""

import uuid
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import tenant_session
from app.models import CatalogItem
from app.models.enums import CatalogItemType
from app.services import commerce
from tests.test_inbox import chat, headers_for, setup
from tests.test_inbox import client as client
from tests.test_inbox import jwt_secret as jwt_secret
from tests.test_inbox import queue as queue


async def test_quotes_versioning_approval_order_conversion_rls_and_agent_draft(
    client, owner_engine, app_engine
):
    tenant, owner = await setup(owner_engine)
    _, outsider = await setup(owner_engine)
    owner_headers = await headers_for(client, owner)
    other_headers = await headers_for(client, outsider)

    conversation = await chat(owner_engine, tenant, name="Elena Compradora")
    factory = async_sessionmaker(app_engine, expire_on_commit=False, class_=AsyncSession)

    # Crear ítem real en catálogo
    async with tenant_session(tenant.id, factory=factory) as session:
        cat = CatalogItem(
            tenant_id=tenant.id,
            sku="PACK-50",
            name="Pack 50 panes artesanales",
            item_type=CatalogItemType.PRODUCT,
            price=Decimal("100.00"),
            currency="USD",
        )
        session.add(cat)
        await session.flush()
        cat_id = cat.id

    # Crear cotización v1 con impuesto 16% y descuento 10
    created = await client.post(
        "/quotes",
        json={
            "contact_id": str(conversation.contact_id),
            "conversation_id": str(conversation.id),
            "title": "Propuesta evento corporativo",
            "currency": "USD",
            "discount_amount": "10.00",
            "tax_rate": "16.00",
            "requires_human_approval": True,
            "items": [{"catalog_item_id": str(cat_id), "quantity": "2"}],
        },
        headers=owner_headers,
    )
    assert created.status_code == 201, created.text
    quote = created.json()
    assert quote["version"] == 1
    assert quote["subtotal"] == "200.00"
    assert quote["discount_amount"] == "10.00"
    # (200 - 10) * 16% = 30.40 -> total = 220.40
    assert quote["tax_amount"] == "30.40"
    assert quote["total"] == "220.40"
    assert "NO constituye una factura fiscal" in quote["disclaimer"]
    assert len(quote["versions"]) == 1

    # Aislamiento RLS
    assert (await client.get("/quotes", headers=other_headers)).json() == []
    assert (await client.get("/orders", headers=other_headers)).json() == []

    # Editar cotización crea v2 preservando historial de versiones
    updated = await client.patch(
        f"/quotes/{quote['id']}",
        json={"items": [{"catalog_item_id": str(cat_id), "quantity": "3"}]},
        headers=owner_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == 2
    assert len(updated.json()["versions"]) == 2

    # No permite emitir sin aprobación humana previa
    assert (
        await client.post(
            f"/quotes/{quote['id']}/status", json={"status": "sent"}, headers=owner_headers
        )
    ).status_code == 409

    # Aprobar -> emitir -> aceptar
    assert (
        await client.post(f"/quotes/{quote['id']}/approve", headers=owner_headers)
    ).status_code == 200
    assert (
        await client.post(
            f"/quotes/{quote['id']}/status", json={"status": "sent"}, headers=owner_headers
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/quotes/{quote['id']}/status", json={"status": "accepted"}, headers=owner_headers
        )
    ).status_code == 200

    # Convertir a pedido operativo (sin confirmar pago ni duplicar)
    order_resp = await client.post(
        f"/quotes/{quote['id']}/order",
        json={"operational_notes": "Entregar el viernes a las 10 AM"},
        headers=owner_headers,
    )
    assert order_resp.status_code == 201, order_resp.text
    order = order_resp.json()
    assert order["quote_id"] == quote["id"]
    assert order["payment_confirmed"] is False
    assert order["status"] == "pending"

    # Segundo intento de conversión rechaza duplicado con 409
    assert (
        await client.post(f"/quotes/{quote['id']}/order", json={}, headers=owner_headers)
    ).status_code == 409

    # Avanzar estado operativo del pedido
    patched_order = await client.patch(
        f"/orders/{order['id']}",
        json={"status": "in_progress", "operational_notes": "En horno"},
        headers=owner_headers,
    )
    assert patched_order.status_code == 200
    assert patched_order.json()["status"] == "in_progress"
    assert patched_order.json()["payment_confirmed"] is False

    # Borrador preparado por agente: solo catálogo real, idempotente y exige aprobación humana
    async with tenant_session(tenant.id, factory=factory) as session:
        q_a = await commerce.create_automated_draft_quote(
            session,
            tenant_id=tenant.id,
            contact_id=conversation.contact_id,
            title="Borrador IA",
            catalog_items=[(cat_id, Decimal("1"))],
            idempotency_key=f"agent-quote:{uuid.uuid4()}",
        )
        q_b = await commerce.create_automated_draft_quote(
            session,
            tenant_id=tenant.id,
            contact_id=conversation.contact_id,
            title="Borrador IA",
            catalog_items=[(cat_id, Decimal("1"))],
            idempotency_key=q_a.idempotency_key,
        )
        assert q_a.id == q_b.id
        assert q_a.source == "agent"
        assert q_a.requires_human_approval is True
        assert q_a.total == Decimal("100.00")
