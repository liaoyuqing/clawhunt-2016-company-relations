"""S2-CRM 企业档案接口桩。

本单依赖 S2-CRM（企业档案）与 S2-IAM，按需求允许先用桩：
get_company 用 UUID 派生稳定的虚构名称/行业，便于测试与本地演示。
真实对接点：把 get_company 换成 CRM 企业详情接口（同 org 内鉴权），
返回字段保持不变；会员端只取白名单字段，关系数据永远不经由会员端返回。
"""

from __future__ import annotations

import uuid

INDUSTRIES = ("虚构-精密制造", "虚构-供应链服务", "虚构-数字内容")


def get_company(org_id: uuid.UUID, company_id: uuid.UUID) -> dict:
    token = company_id.hex
    return {
        "id": str(company_id),
        "org_id": str(org_id),
        "display_name": f"虚构会员企业-{token[:6].upper()}",
        "industry": INDUSTRIES[int(token[:2], 16) % len(INDUSTRIES)],
        "member_code": f"M-{token[6:12].upper()}",
    }


def member_code(company_id: uuid.UUID) -> str:
    return get_company(uuid.UUID(int=0), company_id)["member_code"]
