"""业务模型：company_relation 与 audit_log。

两张表都带统一的七列：id / org_id / site_id / created_at / created_by /
updated_at / deleted_at（软删除）。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    Numeric,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()


class TimestampMixin:
    """业务表统一七列。"""

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    site_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now(), onupdate=utcnow
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CompanyRelation(TimestampMixin, Base):
    """企业之间的关系。company_a 恒为两端中 UUID 文本较小的一端。"""

    __tablename__ = "company_relation"

    company_a: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    company_b: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    relation_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False, server_default=text("'staff_marked'"))
    confidence: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False, server_default=text("1.000"))
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)

    __table_args__ = (
        # 库层强制归一：company_a 恒小于 company_b，连直接 SQL 导入也无法落进反向行
        CheckConstraint("company_a < company_b", name="ck_company_relation_order"),
        CheckConstraint(
            "relation_type IN ('competitor','conflict_of_interest','cooperated')",
            name="ck_company_relation_type",
        ),
        CheckConstraint(
            "source IN ('staff_marked','deal_record','import')",
            name="ck_company_relation_source",
        ),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_company_relation_confidence"),
        Index("ix_company_relation_org_a", "org_id", "company_a"),
        Index("ix_company_relation_org_b", "org_id", "company_b"),
        Index(
            "uq_company_relation_pair",
            "org_id",
            "site_id",
            "company_a",
            "company_b",
            "relation_type",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "uq_company_relation_deal_ref",
            "org_id",
            "source_ref",
            unique=True,
            postgresql_where=text("source = 'deal_record' AND source_ref IS NOT NULL AND deleted_at IS NULL"),
        ),
    )


class AuditLog(TimestampMixin, Base):
    """增删改审计：一行一次变更，带 before/after 快照。"""

    __tablename__ = "audit_log"

    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_kind: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'user'"))
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    before: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    after: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        CheckConstraint("action IN ('create','update','delete')", name="ck_audit_log_action"),
        CheckConstraint("actor_kind IN ('user','system')", name="ck_audit_log_actor_kind"),
        Index("ix_audit_log_entity", "org_id", "entity_type", "entity_id"),
    )
