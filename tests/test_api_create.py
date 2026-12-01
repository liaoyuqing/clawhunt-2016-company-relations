"""标注接口：默认来源、归一落库、查重 409、鉴权与权限边界。"""

from __future__ import annotations

import uuid

import pytest

from app.enums import Role, Surface
from app.models import CompanyRelation
from helpers import (
    COMPANY_ALPHA,
    COMPANY_BETA,
    COMPANY_GAMMA,
    ORG_ID,
    RELATIONS_PATH,
    SITE_ID,
    USER_MM_ONE,
    USER_OPP,
    auth,
    mm_token_own,
    opp_token,
    token,
)


def payload(company_a=COMPANY_ALPHA, company_b=COMPANY_BETA, **overrides) -> dict:
    body = {
        "company_a": str(company_a),
        "company_b": str(company_b),
        "relation_type": "competitor",
    }
    body.update(overrides)
    return body


def test_create_returns_201_with_all_fields(client):
    response = client.post(RELATIONS_PATH, json=payload(), headers=auth(opp_token()))
    assert response.status_code == 201
    body = response.json()
    assert body["org_id"] == str(ORG_ID)
    assert body["site_id"] == str(SITE_ID)
    assert body["created_by"] == str(USER_OPP)
    assert body["source"] == "staff_marked"
    assert body["relation_type"] == "competitor"
    assert body["confidence"] == 1.0
    assert body["deleted_at"] is None
    assert body["valid_until"] is None
    assert body["note"] is None


def test_create_stores_normalized_pair(client, db):
    client.post(RELATIONS_PATH, json=payload(COMPANY_BETA, COMPANY_ALPHA), headers=auth(opp_token()))
    row = db.query(CompanyRelation).one()
    assert str(row.company_a) < str(row.company_b)
    assert row.company_a == COMPANY_ALPHA
    assert row.company_b == COMPANY_BETA


def test_create_reversed_pair_conflicts_with_existing_id(client):
    first = client.post(RELATIONS_PATH, json=payload(), headers=auth(opp_token()))
    assert first.status_code == 201
    second = client.post(
        RELATIONS_PATH,
        json=payload(COMPANY_BETA, COMPANY_ALPHA),
        headers=auth(opp_token()),
    )
    assert second.status_code == 409
    detail = second.json()["detail"]
    assert detail["code"] == "relation_exists"
    assert detail["existing_id"] == first.json()["id"]


def test_create_same_company_returns_422(client):
    response = client.post(
        RELATIONS_PATH,
        json=payload(COMPANY_ALPHA, COMPANY_ALPHA),
        headers=auth(opp_token()),
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "same_company_pair"


@pytest.mark.parametrize("bad_confidence", [1.5, -0.1])
def test_create_confidence_out_of_range_returns_422(client, bad_confidence):
    response = client.post(
        RELATIONS_PATH,
        json=payload(confidence=bad_confidence),
        headers=auth(opp_token()),
    )
    assert response.status_code == 422


def test_create_unknown_field_returns_422(client):
    response = client.post(
        RELATIONS_PATH,
        json=payload(visibility="public"),
        headers=auth(opp_token()),
    )
    assert response.status_code == 422


def test_create_note_too_long_returns_422(client):
    response = client.post(
        RELATIONS_PATH,
        json=payload(note="x" * 501),
        headers=auth(opp_token()),
    )
    assert response.status_code == 422


def test_create_requires_bearer_token(client):
    assert client.post(RELATIONS_PATH, json=payload()).status_code == 401


def test_create_rejects_tampered_signature(client):
    token_value = opp_token()
    assert client.post(RELATIONS_PATH, json=payload(), headers=auth(token_value + "00")).status_code == 401


def test_create_rejects_expired_token(client):
    expired = token(Role.OPP_MANAGER, user_id=USER_OPP, ttl_seconds=-30)
    assert client.post(RELATIONS_PATH, json=payload(), headers=auth(expired)).status_code == 401


def test_create_rejects_deal_record_source(client):
    response = client.post(
        RELATIONS_PATH,
        json=payload(source="deal_record"),
        headers=auth(opp_token()),
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "source_reserved"


def test_create_accepts_import_source(client):
    response = client.post(
        RELATIONS_PATH,
        json=payload(source="import"),
        headers=auth(opp_token()),
    )
    assert response.status_code == 201
    assert response.json()["source"] == "import"


def test_create_accepts_optional_fields(client):
    response = client.post(
        RELATIONS_PATH,
        json=payload(
            company_b=COMPANY_GAMMA,
            relation_type="cooperated",
            confidence=0.85,
            valid_until="2027-03-31T00:00:00Z",
            note="虚构样例：展会合作过",
        ),
        headers=auth(opp_token()),
    )
    assert response.status_code == 201
    body = response.json()
    assert body["confidence"] == 0.85
    assert body["note"] == "虚构样例：展会合作过"
    assert body["valid_until"].startswith("2027-03-31")


def test_member_manager_can_mark_own_company(client):
    response = client.post(RELATIONS_PATH, json=payload(), headers=auth(mm_token_own()))
    assert response.status_code == 201
    assert response.json()["created_by"] == str(USER_MM_ONE)


def test_member_manager_cannot_mark_unassigned_company(client):
    response = client.post(
        RELATIONS_PATH,
        json=payload(COMPANY_BETA, COMPANY_GAMMA),
        headers=auth(mm_token_own()),
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "company_not_in_scope"


def test_member_portal_surface_cannot_mark(client):
    portal = token(Role.MEMBER_MANAGER, surface=Surface.MEMBER_PORTAL)
    assert client.post(RELATIONS_PATH, json=payload(), headers=auth(portal)).status_code == 403
