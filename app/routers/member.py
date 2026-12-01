"""会员端接口：只回企业档案白名单字段，永不返回关系数据。

会员端与工作台物理分开前缀；关系路由不在这个前缀下注册，
任何 /api/member/* 的关系路径都只能是 404。
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException

from ..company_directory import get_company
from ..deps import current_principal
from ..enums import Surface
from ..security import Principal

router = APIRouter(prefix="/api/member", tags=["member-portal"])

MEMBER_VISIBLE_FIELDS = ("id", "display_name", "industry", "member_code")


@router.get("/companies/{company_id}")
def member_company(company_id: uuid.UUID, principal: Principal = Depends(current_principal)) -> dict:
    """会员端企业名片：四个白名单字段，字段名固定，不含任何关系信息。"""
    if principal.surface is not Surface.MEMBER_PORTAL:
        raise HTTPException(status_code=403, detail={"code": "surface_forbidden"})
    profile = get_company(principal.org_id, company_id)
    return {
        "id": profile["id"],
        "display_name": profile["display_name"],
        "industry": profile["industry"],
        "member_code": profile["member_code"],
    }
