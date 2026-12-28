from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import tenant_session
from app.models import AuditLog, Contact, Conversation
from app.services import crm
from app.services.conversation_signals import record_preference
from app.services.message_ingest import parse_message, upsert_contact
from tests.factories import create_conversation, create_instance
from tests.test_auth import create_user
from tests.test_inbox import AGENT, chat, headers_for, setup
from tests.test_inbox import client as client
from tests.test_inbox import jwt_secret as jwt_secret
from tests.test_inbox import queue as queue


async def test_customer_filters_validation_and_tenant_permissions(client, owner_engine):
    tenant, owner = await setup(owner_engine)
    _, outsider = await setup(owner_engine)
    agent = await create_user(owner_engine, (tenant, AGENT))
    owner_headers = await headers_for(client, owner)
    agent_headers = await headers_for(client, agent)
    other_headers = await headers_for(client, outsider)

    response = await client.post(
        "/customers/tags", json={"name": "Mayorista"}, headers=owner_headers
    )
    assert response.status_code == 201, response.text
    tag_id = response.json()["id"]
    field_input = {"name": "Consumo mensual", "kind": "number"}
    response = await client.post("/customers/fields", json=field_input, headers=owner_headers)
    assert response.status_code == 201, response.text
    field_id = response.json()["id"]
    assert (
        await client.post("/customers/fields", json=field_input, headers=agent_headers)
    ).status_code == 403

    data = {
        "name": "Luisa Pérez",
        "phone": "+58 (412) 123-4567",
        "email": "LUISA@example.test",
        "company": "Tienda Central",
        "location": "Caracas",
        "owner_user_id": str(agent.id),
        "status": "customer",
        "tag_ids": [tag_id],
        "values": {field_id: 24},
    }
    created = await client.post("/customers", json=data, headers=owner_headers)
    assert created.status_code == 201, created.text
    customer_id = created.json()["id"]
    path = f"/customers/{customer_id}"
    assert created.json()["phone"] == "+584121234567"
    assert created.json()["values"] == {field_id: 24}
    assert created.json()["email"] == "luisa@example.test"
    assert created.json()["ai_context_allowed"] is False
    response = await client.get(
        "/customers",
        params={
            "q": "tienda",
            "origin": "manual",
            "owner": str(agent.id),
            "tag": tag_id,
            "status": "customer",
        },
        headers=agent_headers,
    )
    assert [item["id"] for item in response.json()["items"]] == [customer_id]
    assert (await client.get(path, headers=other_headers)).status_code == 404
    assert (await client.get("/customers", headers=other_headers)).json()["items"] == []
    forbidden = await client.patch(path, json={"ai_context_allowed": True}, headers=agent_headers)
    assert forbidden.status_code == 403
    invalid_owner = await client.patch(
        path, json={"owner_user_id": str(outsider.id)}, headers=owner_headers
    )
    assert invalid_owner.status_code == 422

    invalid_edit = await client.patch(
        path, json={"name": "Otro", "values": {field_id: True}}, headers=agent_headers
    )
    assert invalid_edit.status_code == 422
    assert (await client.get(path, headers=owner_headers)).json()["name"] == "Luisa Pérez"
    foreign_tag = await client.post(
        "/customers/tags", json={"name": "Otro negocio"}, headers=other_headers
    )
    invalid_tag = await client.patch(
        path, json={"tag_ids": [foreign_tag.json()["id"]]}, headers=owner_headers
    )
    assert invalid_tag.status_code == 422
    assert (await client.get(path, headers=owner_headers)).json()["tags"][0]["id"] == tag_id
    archived = await client.patch(
        f"/customers/fields/{field_id}",
        json={
            "name": "Consumo",
            "is_active": False,
        },
        headers=owner_headers,
    )
    assert archived.status_code == 200
    assert (await client.get(path, headers=owner_headers)).json()["values"] == {field_id: 24}

    async with AsyncSession(owner_engine) as db:
        audits = list(
            await db.scalars(select(AuditLog.action).where(AuditLog.tenant_id == tenant.id))
        )
    assert {"crm.create", "crm.tag.create", "crm.field.create", "crm.field.update"} <= set(audits)


async def test_existing_history_and_internal_customer_activities(client, owner_engine):
    tenant, owner = await setup(owner_engine)
    headers = await headers_for(client, owner)
    conversation = await chat(owner_engine, tenant)
    path = f"/customers/{conversation.contact_id}"
    async with AsyncSession(owner_engine, expire_on_commit=False) as db, db.begin():
        existing = await db.get(Conversation, conversation.id)
        existing.status = "closed"
        await db.flush()
        instance_id = existing.channel_instance_id
        second = Conversation(
            tenant_id=tenant.id,
            channel_instance_id=instance_id,
            contact_id=existing.contact_id,
            created_at=datetime.now(UTC) + timedelta(seconds=1),
        )
        db.add(second)
    first_page = await client.get(f"{path}/conversations", params={"limit": 1}, headers=headers)
    assert first_page.json()["items"][0]["id"] == str(second.id)
    previous = await client.get(
        f"{path}/conversations", params={"after": first_page.json()["after"]}, headers=headers
    )
    assert previous.json()["items"][0]["id"] == str(conversation.id)
    edited = await client.patch(path, json={"name": "María del CRM"}, headers=headers)
    assert edited.status_code == 200
    inbox = await client.get(f"/conversations/{conversation.id}", headers=headers)
    assert inbox.json()["contact"]["name"] == "María del CRM"

    activities = f"{path}/activities"
    note = await client.post(
        activities, json={"kind": "note", "body": "Solo para el equipo"}, headers=headers
    )
    assert note.status_code == 201
    task_input = {"kind": "task", "body": "Confirmar el pedido"}
    absent_due = await client.post(activities, json=task_input, headers=headers)
    assert absent_due.status_code == 422
    task = await client.post(
        activities, json={**task_input, "due_on": "2030-02-28"}, headers=headers
    )
    assert task.status_code == 201
    activity_path = f"{activities}/{task.json()['id']}"
    assert (await client.get(activities, params={"pending": True}, headers=headers)).json()[
        "items"
    ] == [task.json()]
    assert (await client.patch(activity_path, json={"completed": True}, headers=headers)).json()[
        "completed_at"
    ]
    assert (await client.get(activities, params={"pending": True}, headers=headers)).json()[
        "items"
    ] == []
    assert (await client.patch(activity_path, json={"completed": False}, headers=headers)).json()[
        "completed_at"
    ] is None
    page = await client.get(activities, params={"limit": 1}, headers=headers)
    previous = await client.get(activities, params={"after": page.json()["after"]}, headers=headers)
    assert previous.json()["items"] == [note.json()]


async def test_whatsapp_identity_duplicates_and_agent_consent(client, owner_engine, app_engine):
    tenant, owner = await setup(owner_engine)
    headers = await headers_for(client, owner)
    manual = {"name": "Eva Manual", "phone": "+584123456789", "email": "eva@example.test"}
    await client.post("/customers", json=manual, headers=headers)
    profile = {**manual, "origin": "whatsapp", "name": "Eva Reservada", "company": "Tienda Eva"}
    created = await client.post("/customers", json=profile, headers=headers)
    assert created.status_code == 201, created.text
    assert created.json()["duplicates"][0]["matches"] == ["phone", "email"]
    assert created.json()["duplicates"][0]["customer"]["origin"] == "manual"
    repeated = await client.post("/customers", json=profile, headers=headers)
    assert repeated.status_code == 409
    path = f"/customers/{created.json()['id']}"
    parsed = parse_message(
        {
            "key": {"id": "nuevo", "remoteJid": "584123456789@s.whatsapp.net"},
            "pushName": "Nombre del canal",
            "messageType": "conversation",
            "message": {"conversation": "Hola"},
        }
    )
    assert parsed is not None
    async with AsyncSession(owner_engine, expire_on_commit=False) as db, db.begin():
        contact_id = await upsert_contact(db, tenant.id, parsed)
        assert str(contact_id) == created.json()["id"]
        instance = await create_instance(db, tenant)
        conversation = await create_conversation(
            db, tenant, instance, await db.get(Contact, contact_id)
        )
        await record_preference(
            db, tenant.id, contact_id, conversation.id, "baja", datetime.now(UTC)
        )
    assert (await client.get(path, headers=headers)).json()["consent"] == "withdrawn"
    name = {"name": "Eva Reservada", "location": "Ubicación privada"}
    assert (await client.patch(path, json=name, headers=headers)).json()["consent"] == "withdrawn"
    no_proof = await client.patch(path, json={"consent": "granted"}, headers=headers)
    assert no_proof.status_code == 422
    factory = async_sessionmaker(app_engine, expire_on_commit=False)
    async with tenant_session(tenant.id, owner.id, factory=factory) as db:
        assert await crm.agent_context(db, conversation) is None
    granted = await client.patch(
        path,
        json={
            "consent": "granted",
            "consent_evidence": "Confirmación por escrito",
            "ai_context_allowed": True,
        },
        headers=headers,
    )
    assert granted.json()["consent"] == "granted"
    async with tenant_session(tenant.id, owner.id, factory=factory) as db:
        assert await crm.agent_context(db, conversation) == (
            '<datos_cliente>{"nombre": "Eva", "empresa": "Tienda Eva"}</datos_cliente>'
        )


async def test_tag_rename_delete_and_automated_crm_updates(client, owner_engine, app_engine):
    import pytest
    from pydantic import ValidationError

    tenant, owner = await setup(owner_engine)
    agent = await create_user(owner_engine, (tenant, AGENT))
    owner_headers = await headers_for(client, owner)
    agent_headers = await headers_for(client, agent)

    t1 = (await client.post("/customers/tags", json={"name": "VIP"}, headers=owner_headers)).json()
    t2 = (
        await client.post("/customers/tags", json={"name": "Interesado"}, headers=owner_headers)
    ).json()

    # Agente no puede renombrar ni borrar etiquetas
    assert (
        await client.patch(
            f"/customers/tags/{t1['id']}", json={"name": "Oro"}, headers=agent_headers
        )
    ).status_code == 403
    assert (
        await client.delete(f"/customers/tags/{t1['id']}", headers=agent_headers)
    ).status_code == 403

    # Renombrar con conflicto y renombrar válido
    conflict = await client.patch(
        f"/customers/tags/{t1['id']}", json={"name": "interesado"}, headers=owner_headers
    )
    assert conflict.status_code == 409
    renamed = await client.patch(
        f"/customers/tags/{t1['id']}", json={"name": "VIP Oro"}, headers=owner_headers
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "VIP Oro"

    # Crear ficha con empresa confirmada y sin ubicación
    created = (
        await client.post(
            "/customers",
            json={"name": "Carlos", "company": "Ferretería Sol", "tag_ids": [t1["id"]]},
            headers=owner_headers,
        )
    ).json()
    contact_id = created["id"]

    # Eliminar etiqueta la quita de la ficha por cascada
    deleted = await client.delete(f"/customers/tags/{t1['id']}", headers=owner_headers)
    assert deleted.status_code == 204
    assert (
        await client.get(f"/customers/{contact_id}", headers=owner_headers)
    ).json()["tags"] == []

    # AutomatedCustomerPatch prohíbe campos de consentimiento/privacidad
    with pytest.raises(ValidationError):
        crm.AutomatedCustomerPatch.model_validate({"consent": "granted"})
    with pytest.raises(ValidationError):
        crm.AutomatedCustomerPatch.model_validate({"ai_context_allowed": True})

    # Actualización automática preserva empresa confirmada, completa ubicación y agrega etiqueta
    factory = async_sessionmaker(app_engine, expire_on_commit=False)
    async with tenant_session(tenant.id, None, factory=factory) as db:
        updated = await crm.apply_automated_update(
            db,
            tenant.id,
            created["id"],
            crm.AutomatedCustomerPatch(
                company="Empresa Inferida",
                location="Valencia",
                add_tag_ids=[t2["id"]],
            ),
            source="rule",
            reason="Regla de consulta de precios",
        )
        assert updated.company == "Ferretería Sol"
        assert updated.location == "Valencia"
        assert [tag.id for tag in updated.tags] == [crm.uuid.UUID(t2["id"])]

        task = await crm.add_automated_activity(
            db,
            tenant.id,
            created["id"],
            crm.ActivityInput(kind="task", body="Enviar cotización", due_on="2030-05-01"),
            source="rule",
            reason="Regla de consulta de precios",
        )
        assert task.created_by is None

    async with AsyncSession(owner_engine) as db:
        audits = set(
            await db.scalars(select(AuditLog.action).where(AuditLog.tenant_id == tenant.id))
        )
    assert {"crm.tag.update", "crm.tag.delete", "crm.auto.update", "crm.auto.task.create"} <= audits
