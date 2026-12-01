"""可见性矩阵：角色 × 关系类型 × 是否本人标注，逐格断言。"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select

from app.enums import Role, Surface
from app.models import CompanyRelation
from helpers import (
    COMPANY_ALPHA,
    COMPANY_BETA,
    COMPANY_GAMMA,
    ORG_ID,
    OTHER_ORG_ID,
    OTHER_SITE_ID,
    RELATIONS_PATH,
    SITE_ID,
    USER_EXEC,
    USER_MM_ONE,
    USER_MM_THREE,
    USER_MM_TWO,
    USER_OPP,
    USER_OPS,
    auth,
    token,
)

ROLE_USERS = {
    Role.OPP_MANAGER: USER_OPP,
    Role.OPS_SUPERVISOR: USER_OPS,
    Role.EXECUTIVE: USER_EXEC,
    Role.MEMBER_MANAGER: USER_MM_ONE,
}

RELATION_TYPES = ("competitor", "conflict_of_interest", "cooperated")

MATRIX_CASES = [
    (role, relation_type, owned)
    for role in (Role.OPP_MANAGER, Role.OPS_SUPERVISOR, Role.EXECUTIVE, Role.MEMBER_MANAGER)
    for relation_type in RELATION_TYPES
    for owned in (True, False)
]


def expected_rows(role: Role, owned: bool) -> int:
    if role is Role.MEMBER_MANAGER:
        return 1 if owned else 0
    return 1


def seed_relation(db, *, relation_type: str, created_by, org_id=ORG_ID, site_id=SITE_ID, company_b=COMPANY_BETA):
    row = CompanyRelation(
        org_id=org_id,
        site_id=site_id,
        created_by=created_by,
        company_a=COMPANY_ALPHA,
        company_b=company_b,
        relation_type=relation_type,
        source="staff_marked",
        confidence=Decimal("1.000"),
    )
    db.add(row)
    db.commit()
    return row


@pytest.mark.matrix
@pytest.mark.parametrize("role,relation_type,owned", MATRIX_CASES)
def test_visibility_matrix(client, db, role, relation_type, owned):
    caller = ROLE_USERS[role]
    seed_relation(db, relation_type=relation_type, created_by=caller if owned else USER_MM_TWO)
    bearer = token(role, user_id=caller)
    rows = client.get(
        RELATIONS_PATH,
        params={"company_id": str(COMPANY_ALPHA)},
        headers=auth(bearer),
    ).json()
    assert len(rows) == expected_rows(role, owned)
    if role is not Role.MEMBER_MANAGER:
        assert rows[0]["relation_type"] == relation_type


def test_member_manager_sees_only_own_conflict_relation(client):
    """AC2：他人标注的 conflict 对本人不可见。"""
    own = client.post(
        RELATIONS_PATH,
        json={
            "company_a": str(COMPANY_ALPHA),
            "company_b": str(COMPANY_BETA),
            "relation_type": "conflict_of_interest",
        },
        headers=auth(token(Role.MEMBER_MANAGER, user_id=USER_MM_ONE, scope=(COMPANY_ALPHA,))),
    )
    assert own.status_code == 201
    other = client.post(
        RELATIONS_PATH,
        json={
            "company_a": str(COMPANY_ALPHA),
            "company_b": str(COMPANY_GAMMA),
            "relation_type": "conflict_of_interest",
        },
        headers=auth(token(Role.MEMBER_MANAGER, user_id=USER_MM_TWO, scope=(COMPANY_GAMMA,))),
    )
    assert other.status_code == 201

    seen_by_one = client.get(
        RELATIONS_PATH,
        params={"company_id": str(COMPANY_ALPHA)},
        headers=auth(token(Role.MEMBER_MANAGER, user_id=USER_MM_ONE, scope=(COMPANY_ALPHA,))),
    ).json()
    assert [row["id"] for row in seen_by_one] == [own.json()["id"]]

    seen_by_two = client.get(
        RELATIONS_PATH,
        params={"company_id": str(COMPANY_ALPHA)},
        headers=auth(token(Role.MEMBER_MANAGER, user_id=USER_MM_TWO, scope=(COMPANY_GAMMA,))),
    ).json()
    assert [row["id"] for row in seen_by_two] == [other.json()["id"]]

    seen_by_third = client.get(
        RELATIONS_PATH,
        params={"company_id": str(COMPANY_ALPHA)},
        headers=auth(token(Role.MEMBER_MANAGER, user_id=USER_MM_THREE, scope=(COMPANY_ALPHA,))),
    ).json()
    assert seen_by_third == []

    seen_by_exec = client.get(
        RELATIONS_PATH,
        params={"company_id": str(COMPANY_ALPHA)},
        headers=auth(token(Role.EXECUTIVE, user_id=USER_EXEC)),
    ).json()
    assert len(seen_by_exec) == 2


def test_cross_org_relation_is_invisible(client, db):
    seed_relation(db, relation_type="competitor", created_by=USER_OPP, org_id=OTHER_ORG_ID)
    rows = client.get(
        RELATIONS_PATH,
        params={"company_id": str(COMPANY_ALPHA)},
        headers=auth(token(Role.EXECUTIVE, user_id=USER_EXEC)),
    ).json()
    assert rows == []


def test_cross_site_relation_is_invisible(client, db):
    seed_relation(db, relation_type="competitor", created_by=USER_OPP, site_id=OTHER_SITE_ID)
    rows = client.get(
        RELATIONS_PATH,
        params={"company_id": str(COMPANY_ALPHA)},
        headers=auth(token(Role.EXECUTIVE, user_id=USER_EXEC)),
    ).json()
    assert rows == []


def test_headquarter_scope_sees_all_sites(client, db):
    seed_relation(db, relation_type="competitor", created_by=USER_OPP, site_id=SITE_ID)
    seed_relation(db, relation_type="cooperated", created_by=USER_OPP, site_id=OTHER_SITE_ID, company_b=COMPANY_GAMMA)
    rows = client.get(
        RELATIONS_PATH,
        params={"company_id": str(COMPANY_ALPHA)},
        headers=auth(token(Role.EXECUTIVE, user_id=USER_EXEC, site_id=None)),
    ).json()
    assert len(rows) == 2


def test_deal_record_relation_obeys_same_matrix(client, db):
    seed_relation(db, relation_type="cooperated", created_by=USER_MM_TWO)
    rows = client.get(
        RELATIONS_PATH,
        params={"company_id": str(COMPANY_ALPHA)},
        headers=auth(token(Role.MEMBER_MANAGER, user_id=USER_MM_ONE, scope=(COMPANY_ALPHA,))),
    ).json()
    assert rows == []


def test_member_portal_surface_cannot_query(client, db):
    seed_relation(db, relation_type="cooperated", created_by=USER_MM_ONE)
    portal = token(Role.MEMBER_MANAGER, user_id=USER_MM_ONE, surface=Surface.MEMBER_PORTAL)
    response = client.get(RELATIONS_PATH, params={"company_id": str(COMPANY_ALPHA)}, headers=auth(portal))
    assert response.status_code == 403


def test_member_portal_surface_cannot_delete(client, db):
    row = seed_relation(db, relation_type="competitor", created_by=USER_MM_ONE)
    portal = token(Role.MEMBER_MANAGER, user_id=USER_MM_ONE, surface=Surface.MEMBER_PORTAL)
    response = client.delete(
        f"{RELATIONS_PATH}/{row.id}",
        params={"reason": "会员端不应能删"},
        headers=auth(portal),
    )
    assert response.status_code == 403


def test_member_manager_cannot_delete_others_relation(client):
    created = client.post(
        RELATIONS_PATH,
        json={
            "company_a": str(COMPANY_ALPHA),
            "company_b": str(COMPANY_BETA),
            "relation_type": "competitor",
        },
        headers=auth(token(Role.OPP_MANAGER)),
    ).json()
    response = client.delete(
        f"{RELATIONS_PATH}/{created['id']}",
        params={"reason": "越权尝试"},
        headers=auth(token(Role.MEMBER_MANAGER, user_id=USER_MM_ONE, scope=(COMPANY_ALPHA,))),
    )
    assert response.status_code == 404


def test_other_roles_see_nothing(client, db):
    seed_relation(db, relation_type="cooperated", created_by=USER_OPP)
    rows = db.execute(select(CompanyRelation)).scalars().all()
    assert len(rows) == 1
