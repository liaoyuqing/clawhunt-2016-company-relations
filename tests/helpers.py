"""测试公共常量与令牌工具。虚构数据，不含任何真实企业或个人信息。"""

from __future__ import annotations

import os
import uuid

from app.enums import Role, Surface
from app.security import Principal, mint_token

ORG_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
SITE_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
OTHER_SITE_ID = uuid.UUID("33333333-3333-4333-8333-333333333333")
OTHER_ORG_ID = uuid.UUID("44444444-4444-4444-8444-444444444444")

COMPANY_ALPHA = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001")
COMPANY_BETA = uuid.UUID("bbbbbbbb-0000-4000-8000-000000000002")
COMPANY_GAMMA = uuid.UUID("cccccccc-0000-4000-8000-000000000003")
COMPANY_DELTA = uuid.UUID("dddddddd-0000-4000-8000-000000000004")
COMPANY_OUTSIDER = uuid.UUID("eeeeeeee-0000-4000-8000-000000000005")

USER_OPP = uuid.UUID("01010101-0000-4000-8000-000000000101")
USER_OPS = uuid.UUID("02020202-0000-4000-8000-000000000102")
USER_EXEC = uuid.UUID("03030303-0000-4000-8000-000000000103")
USER_MM_ONE = uuid.UUID("04040404-0000-4000-8000-000000000104")
USER_MM_TWO = uuid.UUID("05050505-0000-4000-8000-000000000105")
USER_MM_THREE = uuid.UUID("06060606-0000-4000-8000-000000000106")
USER_MEMBER_PORTAL = uuid.UUID("07070707-0000-4000-8000-000000000107")

SIGNING_KEY = os.environ.get("APP_AUTH_SIGNING_KEY", "unit-test-signing-key-not-a-secret")
# 内部服务令牌同样跟随环境变量：部署方注入真实令牌时用例不应因为写死字面量而失败。
INTERNAL_TOKEN = os.environ.get("INTERNAL_SERVICE_TOKEN", "unit-test-internal-token-not-a-secret")
INTERNAL_HEADERS = {"X-Internal-Token": INTERNAL_TOKEN}

RELATIONS_PATH = "/api/match/relations"
EVENT_PATH = "/api/internal/events/deal-closed"
MEMBER_PATH = "/api/member/companies"


def make_principal(
    role: Role = Role.OPP_MANAGER,
    *,
    user_id: uuid.UUID | None = None,
    org_id: uuid.UUID = ORG_ID,
    site_id: uuid.UUID | None = SITE_ID,
    surface: Surface = Surface.WORKBENCH,
    scope: tuple[uuid.UUID, ...] = (),
    display_name: str = "测试账号",
) -> Principal:
    return Principal(
        user_id=user_id or uuid.uuid5(uuid.NAMESPACE_DNS, f"{role.value}-{org_id}"),
        role=role,
        org_id=org_id,
        site_id=site_id,
        surface=surface,
        company_scope=scope,
        display_name=display_name,
    )


def token(
    role: Role = Role.OPP_MANAGER,
    *,
    ttl_seconds: int = 3600,
    **kwargs,
) -> str:
    return mint_token(make_principal(role, **kwargs), SIGNING_KEY, ttl_seconds=ttl_seconds)


def auth(bearer: str) -> dict:
    return {"Authorization": f"Bearer {bearer}"}


def opp_token() -> str:
    return token(Role.OPP_MANAGER, user_id=USER_OPP)


def ops_token() -> str:
    return token(Role.OPS_SUPERVISOR, user_id=USER_OPS)


def exec_token() -> str:
    return token(Role.EXECUTIVE, user_id=USER_EXEC)


def mm_token_own() -> str:
    return token(Role.MEMBER_MANAGER, user_id=USER_MM_ONE, scope=(COMPANY_ALPHA,))
