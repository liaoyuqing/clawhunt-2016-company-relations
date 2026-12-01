"""工作台关系接口：POST / GET / DELETE，前缀 /api/match/relations。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import workbench_principal
from ..enums import RelationSource
from ..pairing import SameCompanyError
from ..schemas import RelationCreate, RelationDeleted, RelationOut
from ..security import Principal
from ..services import (
    MarkNotAllowed,
    RelationExists,
    RelationNotFound,
    create_relation,
    delete_relation,
    list_relations,
)

router = APIRouter(prefix="/api/match/relations", tags=["company-relations"])


@router.post("", response_model=RelationOut, status_code=status.HTTP_201_CREATED)
def create(
    payload: RelationCreate,
    request: Request,
    principal: Principal = Depends(workbench_principal),
    db: Session = Depends(get_db),
):
    """标注一条关系。无序对在服务层归一，重复标注返回 409 并带已有 id。"""
    if payload.source is RelationSource.DEAL_RECORD:
        raise HTTPException(
            status_code=422,
            detail={"code": "source_reserved", "message": "deal_record 只能由成交事件写入"},
        )
    try:
        row = create_relation(
            db,
            principal=principal,
            payload=payload,
            request_id=request.headers.get("X-Request-Id"),
        )
    except SameCompanyError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail={"code": exc.code, "message": str(exc)}) from exc
    except MarkNotAllowed as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail={"code": exc.code, "message": "无权为该企业标注"}) from exc
    except RelationExists as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail={"code": "relation_exists", "existing_id": str(exc.existing_id)},
        ) from exc
    db.commit()
    return row


@router.get("", response_model=list[RelationOut])
def search(
    company_id: uuid.UUID = Query(..., description="要查的企业 id，返回它参与的全部关系"),
    peer_company_id: uuid.UUID | None = Query(default=None, description="收窄到这一对企业之间"),
    principal: Principal = Depends(workbench_principal),
    db: Session = Depends(get_db),
):
    """按无序对查询：company_id 与 peer_company_id 谁在左谁在右结果一致。"""
    try:
        rows = list_relations(
            db,
            principal=principal,
            company_id=company_id,
            peer_company_id=peer_company_id,
        )
    except SameCompanyError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.code, "message": str(exc)}) from exc
    return rows


@router.delete("/{relation_id}", response_model=RelationDeleted)
def remove(
    relation_id: uuid.UUID,
    request: Request,
    response: Response,
    reason: str = Query(..., min_length=1, max_length=500, description="删除原因，必填"),
    principal: Principal = Depends(workbench_principal),
    db: Session = Depends(get_db),
):
    """软删除，必须填原因；缺失、空串或纯空白都按 422 拒绝。"""
    cleaned = reason.strip()
    if not cleaned:
        raise HTTPException(status_code=422, detail={"code": "reason_required", "message": "删除原因不能为空"})
    try:
        row = delete_relation(
            db,
            principal=principal,
            relation_id=relation_id,
            reason=cleaned,
            request_id=request.headers.get("X-Request-Id"),
        )
    except RelationNotFound as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail={"code": "relation_not_found"}) from exc
    db.commit()
    return {"id": row.id, "deleted_at": row.deleted_at, "reason": cleaned}
