"""商机成交结项事件：自动建 cooperated 关系，按 deal_id 幂等。

不连 MQ：这里导出可被消费函数直接调用的 handle_deal_closed()，
HTTP 侧 /api/internal/events/deal-closed 只是同一函数的外壳。
幂等靠两道闸：先按 (org_id, source_ref) 查已有成交关系，
再由唯一索引 uq_company_relation_deal_ref 兜住并发重复写入。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import audit
from .enums import RelationSource, RelationType
from .models import CompanyRelation
from .pairing import normalize_pair
from .schemas import DealClosedEvent
from .services import find_pair


@dataclass(frozen=True)
class EventResult:
    deal_id: str
    relation_id: uuid.UUID
    created: bool


def _by_deal_ref(db: Session, org_id: uuid.UUID, deal_id: str) -> CompanyRelation | None:
    stmt = select(CompanyRelation).where(
        CompanyRelation.org_id == org_id,
        CompanyRelation.source == RelationSource.DEAL_RECORD.value,
        CompanyRelation.source_ref == deal_id,
        CompanyRelation.deleted_at.is_(None),
    )
    return db.execute(stmt).scalars().first()


def handle_deal_closed(db: Session, event: DealClosedEvent) -> EventResult:
    """消费一条成交事件；重复投递返回 created=False 且不新增行。"""
    company_a, company_b = normalize_pair(event.company_a, event.company_b)

    already = _by_deal_ref(db, event.org_id, event.deal_id)
    if already is not None:
        return EventResult(deal_id=event.deal_id, relation_id=already.id, created=False)

    same_pair = find_pair(
        db,
        org_id=event.org_id,
        site_id=event.site_id,
        company_a=company_a,
        company_b=company_b,
        relation_type=RelationType.COOPERATED.value,
    )
    if same_pair is not None:
        if same_pair.source_ref is None:
            same_pair.source_ref = event.deal_id
            db.flush()
        return EventResult(deal_id=event.deal_id, relation_id=same_pair.id, created=False)

    row = CompanyRelation(
        org_id=event.org_id,
        site_id=event.site_id,
        created_by=event.actor_id,
        company_a=company_a,
        company_b=company_b,
        relation_type=RelationType.COOPERATED.value,
        source=RelationSource.DEAL_RECORD.value,
        confidence=1.0,
        source_ref=event.deal_id,
        note="auto-created by deal_closed event",
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = _by_deal_ref(db, event.org_id, event.deal_id)
        if existing is None:
            raise
        return EventResult(deal_id=event.deal_id, relation_id=existing.id, created=False)
    audit.record_audit(
        db,
        action="create",
        entity=row,
        before=None,
        after=audit.relation_snapshot(row),
        actor=None,
        request_id=event.deal_id,
    )
    return EventResult(deal_id=event.deal_id, relation_id=row.id, created=True)
