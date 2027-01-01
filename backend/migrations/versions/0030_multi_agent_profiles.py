"""Perfiles de agente con recursos e intenciones independientes por negocio."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("active_agent_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_tenants_active_agent_id_agents",
        "tenants",
        "agents",
        ["active_agent_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column("agents", sa.Column("intent_categories", postgresql.JSONB(), nullable=True))
    # Mantiene la configuración de intenciones que ya existía en cada negocio dentro
    # del perfil estándar. Los demás perfiles arrancan con las intenciones de fábrica.
    op.execute("""
        UPDATE agents AS a SET intent_categories = t.intent_categories
        FROM tenants AS t
        WHERE a.tenant_id = t.id AND a.key = 'atencion'
          AND t.intent_categories IS NOT NULL
    """)
    op.add_column("knowledge_sources", sa.Column("agent_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_knowledge_sources_agent_id_agents",
        "knowledge_sources",
        "agents",
        ["agent_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_knowledge_sources_agent_id", "knowledge_sources", ["agent_id"])
    op.drop_constraint(
        "uq_knowledge_sources_tenant_id_checksum", "knowledge_sources", type_="unique"
    )
    op.create_unique_constraint(
        "uq_knowledge_sources_agent_id_checksum", "knowledge_sources", ["agent_id", "checksum"]
    )

    op.add_column("catalog_items", sa.Column("agent_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_catalog_items_agent_id_agents",
        "catalog_items",
        "agents",
        ["agent_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_catalog_items_agent_id", "catalog_items", ["agent_id"])
    op.drop_constraint("uq_catalog_items_tenant_id_sku", "catalog_items", type_="unique")
    op.create_unique_constraint(
        "uq_catalog_items_agent_id_sku", "catalog_items", ["agent_id", "sku"]
    )

    op.add_column("external_data_sources", sa.Column("agent_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_external_data_sources_agent_id_agents",
        "external_data_sources",
        "agents",
        ["agent_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_external_data_sources_agent_id", "external_data_sources", ["agent_id"])


def downgrade() -> None:
    op.drop_index("ix_external_data_sources_agent_id", table_name="external_data_sources")
    op.drop_constraint(
        "fk_external_data_sources_agent_id_agents", "external_data_sources", type_="foreignkey"
    )
    op.drop_column("external_data_sources", "agent_id")
    op.drop_constraint("uq_catalog_items_agent_id_sku", "catalog_items", type_="unique")
    op.create_unique_constraint(
        "uq_catalog_items_tenant_id_sku", "catalog_items", ["tenant_id", "sku"]
    )
    op.drop_index("ix_catalog_items_agent_id", table_name="catalog_items")
    op.drop_constraint("fk_catalog_items_agent_id_agents", "catalog_items", type_="foreignkey")
    op.drop_column("catalog_items", "agent_id")

    op.drop_constraint(
        "uq_knowledge_sources_agent_id_checksum", "knowledge_sources", type_="unique"
    )
    op.create_unique_constraint(
        "uq_knowledge_sources_tenant_id_checksum", "knowledge_sources", ["tenant_id", "checksum"]
    )
    op.drop_index("ix_knowledge_sources_agent_id", table_name="knowledge_sources")
    op.drop_constraint(
        "fk_knowledge_sources_agent_id_agents", "knowledge_sources", type_="foreignkey"
    )
    op.drop_column("knowledge_sources", "agent_id")
    op.drop_column("agents", "intent_categories")
    op.drop_constraint("fk_tenants_active_agent_id_agents", "tenants", type_="foreignkey")
    op.drop_column("tenants", "active_agent_id")
