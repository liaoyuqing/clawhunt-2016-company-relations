"""可见性分档与数据范围。

规则（security 类工单的核心）：
1. 只有内部工作台访问面能读关系数据，会员端访问面一律读不到；
2. 同 org 且（调用方有站点时）同站点；
3. 商机经理 / 运营主管 / 管理层可读全部类型；
4. 会员经理只能读自己标注的记录（created_by = 自己），别人的一律不可见；
5. 其余角色一律 false，不给默认放行。
"""

from __future__ import annotations

import uuid

from sqlalchemy import ColumnElement, and_, false

from .enums import READ_ALL_ROLES, Role, Surface
from .models import CompanyRelation
from .security import Principal


def visible_filter(principal: Principal) -> ColumnElement[bool]:
    """可直接拼进 where 的可见性条件。"""
    if principal.surface is not Surface.WORKBENCH:
        return false()
    clause = and_(CompanyRelation.org_id == principal.org_id, CompanyRelation.deleted_at.is_(None))
    if principal.site_id is not None:
        clause = and_(clause, CompanyRelation.site_id == principal.site_id)
    if principal.role in READ_ALL_ROLES:
        return clause
    if principal.role is Role.MEMBER_MANAGER:
        return and_(clause, CompanyRelation.created_by == principal.user_id)
    return false()


def can_mark(principal: Principal, company_id: uuid.UUID) -> bool:
    """能否为该企业标注关系。"""
    if principal.surface is not Surface.WORKBENCH:
        return False
    if principal.role in READ_ALL_ROLES:
        return True
    if principal.role is Role.MEMBER_MANAGER:
        return company_id in principal.company_scope
    return False


def type_visible_for(principal: Principal, relation_type: str) -> bool:
    """关系类型维度的可读性（会员经理仍受 created_by 收窄）。"""
    if principal.surface is not Surface.WORKBENCH:
        return False
    if principal.role in READ_ALL_ROLES:
        return True
    if principal.role is Role.MEMBER_MANAGER:
        return True
    return False
