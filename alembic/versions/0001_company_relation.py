"""company_relation + audit_log 初始迁移

Revision ID: 0001_company_relation
Revises:
Create Date: 2026-12-01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_company_relation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "company_relation",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("org_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("site_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("company_a", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_b", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("relation_type", sa.String(length=32), nullable=False),
        sa.Column("source", sa.String(length=32), server_default=sa.text("'staff_marked'"), nullable=False),
        sa.Column("confidence", sa.Numeric(precision=4, scale=3), server_default=sa.text("1.000"), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("source_ref", sa.String(length=128), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_company_relation"),
        sa.CheckConstraint("company_a < company_b", name="ck_company_relation_order"),
        sa.CheckConstraint(
            "relation_type IN ('competitor','conflict_of_interest','cooperated')",
            name="ck_company_relation_type",
        ),
        sa.CheckConstraint(
            "source IN ('staff_marked','deal_record','import')",
            name="ck_company_relation_source",
        ),
        sa.CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_company_relation_confidence"),
    )
    op.create_index("ix_company_relation_org_id", "company_relation", ["org_id"])
    op.create_index("ix_company_relation_site_id", "company_relation", ["site_id"])
    op.create_index("ix_company_relation_org_a", "company_relation", ["org_id", "company_a"])
    op.create_index("ix_company_relation_org_b", "company_relation", ["org_id", "company_b"])
    op.create_index(
        "uq_company_relation_pair",
        "company_relation",
        ["org_id", "site_id", "company_a", "company_b", "relation_type"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "uq_company_relation_deal_ref",
        "company_relation",
        ["org_id", "source_ref"],
        unique=True,
        postgresql_where=sa.text("source = 'deal_record' AND source_ref IS NOT NULL AND deleted_at IS NULL"),
    )

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("org_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("site_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("actor_kind", sa.String(length=16), server_default=sa.text("'user'"), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("before", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("after", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_audit_log"),
        sa.CheckConstraint("action IN ('create','update','delete')", name="ck_audit_log_action"),
        sa.CheckConstraint("actor_kind IN ('user','system')", name="ck_audit_log_actor_kind"),
    )
    op.create_index("ix_audit_log_org_id", "audit_log", ["org_id"])
    op.create_index("ix_audit_log_site_id", "audit_log", ["site_id"])
    op.create_index("ix_audit_log_entity", "audit_log", ["org_id", "entity_type", "entity_id"])


def downgrade() -> None:
    op.drop_index("ix_audit_log_entity", table_name="audit_log")
    op.drop_index("ix_audit_log_site_id", table_name="audit_log")
    op.drop_index("ix_audit_log_org_id", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_index("uq_company_relation_deal_ref", table_name="company_relation")
    op.drop_index("uq_company_relation_pair", table_name="company_relation")
    op.drop_index("ix_company_relation_org_b", table_name="company_relation")
    op.drop_index("ix_company_relation_org_a", table_name="company_relation")
    op.drop_index("ix_company_relation_site_id", table_name="company_relation")
    op.drop_index("ix_company_relation_org_id", table_name="company_relation")
    op.drop_table("company_relation")
