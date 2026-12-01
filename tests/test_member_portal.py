"""会员端隔离：任何会员端接口都不返回关系数据。"""

from __future__ import annotations

from app.enums import Role, Surface
from helpers import (
    COMPANY_ALPHA,
    COMPANY_BETA,
    MEMBER_PATH,
    RELATIONS_PATH,
    USER_MEMBER_PORTAL,
    USER_MM_ONE,
    auth,
    exec_token,
    token,
)

FORBIDDEN_FRAGMENTS = ("relation", "competitor", "conflict", "cooperated", "company_a", "company_b")


def portal_token() -> str:
    return token(
        Role.MEMBER_MANAGER,
        user_id=USER_MEMBER_PORTAL,
        surface=Surface.MEMBER_PORTAL,
    )


def test_member_company_returns_whitelisted_fields_only(client):
    response = client.get(f"{MEMBER_PATH}/{COMPANY_ALPHA}", headers=auth(portal_token()))
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"id", "display_name", "industry", "member_code"}
    assert body["id"] == str(COMPANY_ALPHA)
    assert body["display_name"].startswith("虚构会员企业-")


def test_member_company_payload_has_no_relation_data(client):
    client.post(
        RELATIONS_PATH,
        json={
            "company_a": str(COMPANY_ALPHA),
            "company_b": str(COMPANY_BETA),
            "relation_type": "competitor",
        },
        headers=auth(token(Role.OPP_MANAGER)),
    )
    raw = client.get(f"{MEMBER_PATH}/{COMPANY_ALPHA}", headers=auth(portal_token())).text
    lowered = raw.lower()
    for fragment in FORBIDDEN_FRAGMENTS:
        assert fragment not in lowered


def test_member_relations_path_is_not_registered(client):
    response = client.get(f"{MEMBER_PATH}/{COMPANY_ALPHA}/relations", headers=auth(portal_token()))
    assert response.status_code == 404


def test_workbench_surface_cannot_use_member_endpoint(client):
    assert client.get(f"{MEMBER_PATH}/{COMPANY_ALPHA}", headers=auth(exec_token())).status_code == 403


def test_member_portal_company_requires_token(client):
    assert client.get(f"{MEMBER_PATH}/{COMPANY_ALPHA}").status_code == 401
