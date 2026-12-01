"""审计快照与落库。before/after 必须是可 JSON 化的稳定快照。"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from .models import AuditLog, CompanyRelation
from .security import Principal


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def relation_snapshot(row: CompanyRelation) -> dict:
    """一条关系的完整快照；字段与 RelationOut 对齐，便于人工比对。"""
    return {
        "id": str(row.id),
        "org_id": str(row.org_id),
        "site_id": str(row.site_id) if row.site_id else None,
        "company_a": str(row.company_a),
        "company_b": str(row.company_b),
        "relation_type": row.relation_type,
        "source": row.source,
        "confidence": float(row.confidence),
        "valid_until": iso(row.valid_until),
        "note": row.note,
        "source_ref": row.source_ref,
        "created_at": iso(row.created_at),
        "created_by": str(row.created_by) if row.created_by else None,
        "updated_at": iso(row.updated_at),
        "deleted_at": iso(row.deleted_at),
    }


def record_audit(
    db: Session,
    *,
    action: str,
    entity: CompanyRelation,
    before: dict | None,
    after: dict | None,
    actor: Principal | None = None,
    reason: str | None = None,
    request_id: str | None = None,
) -> AuditLog:
    """写一条审计；actor 为 None 表示系统（事件）触发。"""
    entry = AuditLog(
        org_id=entity.org_id,
        site_id=entity.site_id,
        created_by=actor.user_id if actor else None,
        entity_type="company_relation",
        entity_id=entity.id,
        action=action,
        actor_kind="user" if actor else "system",
        reason=reason,
        before=before,
        after=after,
        request_id=request_id,
    )
    db.add(entry)
    db.flush()
    return entry
