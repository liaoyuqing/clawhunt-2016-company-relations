"""内部事件入口：只认服务令牌，不认普通用户令牌。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import internal_service_guard
from ..events import handle_deal_closed
from ..schemas import DealClosedEvent, DealClosedResult

router = APIRouter(prefix="/api/internal", tags=["internal"], dependencies=[Depends(internal_service_guard)])


@router.post("/events/deal-closed", response_model=DealClosedResult, status_code=201)
def deal_closed(event: DealClosedEvent, response: Response, db: Session = Depends(get_db)):
    """成交结项事件：首次投递建一条 cooperated，重复投递返回 200 且 created=false。"""
    result = handle_deal_closed(db, event)
    db.commit()
    response.status_code = 201 if result.created else 200
    return DealClosedResult(
        deal_id=result.deal_id,
        relation_id=result.relation_id,
        created=result.created,
    )
