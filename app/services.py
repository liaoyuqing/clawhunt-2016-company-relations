"""标注、查询、软删除的业务实现。三个入口共用同一套可见性条件。"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import audit
from .models import CompanyRelation
from .pairing import SameCompanyError, normalize_pair
from .schemas import RelationCreate
from .security import Principal
from .visibility import can_mark, visible_filter


class RelationExists(Exception):
    """同一无序对 + 同一类型已存在有效关系。"""

    def __init__(self, existing_id: uuid.UUID) -> None:
        super().__init__("relation already exists")
        self.existing_id = existing_id


class MarkNotAllowed(Exception):
    """当前角色无权为该企业标注。"""

    def __init__(self, code: str = "company_not_in_scope") -> None:
        super().__init__(code)
        self.code = code


class RelationNotFound(Exception):
    """关系不存在，或对当前调用方不可见（不区分两者，避免探测）。"""


def _pair_clause(company_a: uuid.UUID, company_b: uuid.UUID):
    """无序对条件：两种顺序都算命中。"""
    return or_(
        and_(CompanyRelation.company_a == company_a, CompanyRelation.company_b == company_b),
        and_(CompanyRelation.company_a == company_b, CompanyRelation.company_b == company_a),
    )


def find_pair(
    db: Session,
    *,
    org_id: uuid.UUID,
    site_id: uuid.UUID | None,
    company_a: uuid.UUID,
    company_b: uuid.UUID,
    relation_type: str,
) -> CompanyRelation | None:
    """按无序对查有效关系；写库前查重、事件幂等回查都走这里。"""
    stmt: Select = select(CompanyRelation).where(
        CompanyRelation.org_id == org_id,
        CompanyRelation.deleted_at.is_(None),
        CompanyRelation.relation_type == relation_type,
        _pair_clause(company_a, company_b),
    )
    if site_id is None:
        stmt = stmt.where(CompanyRelation.site_id.is_(None))
    else:
        stmt = stmt.where(CompanyRelation.site_id == site_id)
    stmt = stmt.order_by(CompanyRelation.created_at.asc())
    return db.execute(stmt).scalars().first()


def create_relation(
    db: Session,
    *,
    principal: Principal,
    payload: RelationCreate,
    request_id: str | None = None,
) -> CompanyRelation:
    """标注一条关系：先归一无序对，再查重，最后落库 + 审计。"""
    company_a, company_b = normalize_pair(payload.company_a, payload.company_b)
    if not (can_mark(principal, company_a) or can_mark(principal, company_b)):
        raise MarkNotAllowed()
    site_id = payload.site_id if payload.site_id is not None else principal.site_id
    duplicate = find_pair(
        db,
        org_id=principal.org_id,
        site_id=site_id,
        company_a=company_a,
        company_b=company_b,
        relation_type=payload.relation_type.value,
    )
    if duplicate is not None:
        raise RelationExists(duplicate.id)
    row = CompanyRelation(
        org_id=principal.org_id,
        site_id=site_id,
        created_by=principal.user_id,
        company_a=company_a,
        company_b=company_b,
        relation_type=payload.relation_type.value,
        source=payload.source.value,
        confidence=Decimal(str(payload.confidence)).quantize(Decimal("0.001")),
        valid_until=payload.valid_until,
        note=payload.note,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise RelationExists(uuid.uuid4()) from exc
    audit.record_audit(
        db,
        action="create",
        entity=row,
        before=None,
        after=audit.relation_snapshot(row),
        actor=principal,
        request_id=request_id,
    )
    return row


def list_relations(
    db: Session,
    *,
    principal: Principal,
    company_id: uuid.UUID,
    peer_company_id: uuid.UUID | None = None,
) -> list[CompanyRelation]:
    """该企业参与的全部关系（已按可见性过滤）。

    传 peer_company_id 时收窄到这一对企业之间的全部类型，仍然两种顺序都试。
    """
    stmt = select(CompanyRelation).where(visible_filter(principal))
    if peer_company_id is None:
        stmt = stmt.where(
            or_(CompanyRelation.company_a == company_id, CompanyRelation.company_b == company_id)
        )
    else:
        if peer_company_id == company_id:
            raise SameCompanyError()
        stmt = stmt.where(_pair_clause(company_id, peer_company_id))
    stmt = stmt.order_by(CompanyRelation.created_at.desc(), CompanyRelation.id.desc())
    return list(db.execute(stmt).scalars())


def delete_relation(
    db: Session,
    *,
    principal: Principal,
    relation_id: uuid.UUID,
    reason: str,
    request_id: str | None = None,
) -> CompanyRelation:
    """软删除：置 deleted_at，保留行；写 before/after 审计并记录删除原因。"""
    stmt = select(CompanyRelation).where(
        CompanyRelation.id == relation_id,
        visible_filter(principal),
    )
    row = db.execute(stmt).scalars().first()
    if row is None:
        raise RelationNotFound()
    before = audit.relation_snapshot(row)
    row.deleted_at = datetime.now(timezone.utc)
    row.updated_at = row.deleted_at
    db.flush()
    audit.record_audit(
        db,
        action="delete",
        entity=row,
        before=before,
        after=audit.relation_snapshot(row),
        actor=principal,
        reason=reason,
        request_id=request_id,
    )
    return row
