"""查询：无序对两端结果一致（AC1），可见性过滤与排序。"""

from __future__ import annotations

import time

from app.models import CompanyRelation
from helpers import (
    COMPANY_ALPHA,
    COMPANY_BETA,
    COMPANY_GAMMA,
    COMPANY_DELTA,
    RELATIONS_PATH,
    auth,
    exec_token,
    opp_token,
)


def _create(client, company_a=COMPANY_ALPHA, company_b=COMPANY_BETA, relation_type="competitor"):
    response = client.post(
        RELATIONS_PATH,
        json={
            "company_a": str(company_a),
            "company_b": str(company_b),
            "relation_type": relation_type,
        },
        headers=auth(opp_token()),
    )
    assert response.status_code == 201
    return response.json()


def test_query_by_either_endpoint_returns_same_relation(client):
    created = _create(client, COMPANY_BETA, COMPANY_ALPHA)
    left = client.get(RELATIONS_PATH, params={"company_id": str(COMPANY_ALPHA)}, headers=auth(opp_token()))
    right = client.get(RELATIONS_PATH, params={"company_id": str(COMPANY_BETA)}, headers=auth(opp_token()))
    assert [row["id"] for row in left.json()] == [created["id"]]
    assert [row["id"] for row in right.json()] == [created["id"]]


def test_pair_query_is_symmetric(client):
    created = _create(client, COMPANY_BETA, COMPANY_ALPHA)
    forward = client.get(
        RELATIONS_PATH,
        params={"company_id": str(COMPANY_ALPHA), "peer_company_id": str(COMPANY_BETA)},
        headers=auth(opp_token()),
    ).json()
    backward = client.get(
        RELATIONS_PATH,
        params={"company_id": str(COMPANY_BETA), "peer_company_id": str(COMPANY_ALPHA)},
        headers=auth(opp_token()),
    ).json()
    assert [row["id"] for row in forward] == [created["id"]]
    assert [row["id"] for row in backward] == [created["id"]]


def test_pair_query_with_same_company_returns_422(client):
    _create(client)
    response = client.get(
        RELATIONS_PATH,
        params={"company_id": str(COMPANY_ALPHA), "peer_company_id": str(COMPANY_ALPHA)},
        headers=auth(opp_token()),
    )
    assert response.status_code == 422


def test_query_without_company_id_returns_422(client):
    assert client.get(RELATIONS_PATH, headers=auth(opp_token())).status_code == 422


def test_query_unknown_company_returns_empty_list(client):
    response = client.get(RELATIONS_PATH, params={"company_id": str(COMPANY_DELTA)}, headers=auth(opp_token()))
    assert response.status_code == 200
    assert response.json() == []


def test_query_orders_newest_first(client):
    first = _create(client, COMPANY_ALPHA, COMPANY_BETA, "competitor")
    time.sleep(0.01)
    second = _create(client, COMPANY_ALPHA, COMPANY_GAMMA, "cooperated")
    rows = client.get(RELATIONS_PATH, params={"company_id": str(COMPANY_ALPHA)}, headers=auth(opp_token())).json()
    assert [row["id"] for row in rows] == [second["id"], first["id"]]


def test_reversed_duplicate_keeps_one_row_in_database(client, db):
    _create(client, COMPANY_ALPHA, COMPANY_BETA)
    conflict = client.post(
        RELATIONS_PATH,
        json={"company_a": str(COMPANY_BETA), "company_b": str(COMPANY_ALPHA), "relation_type": "competitor"},
        headers=auth(opp_token()),
    )
    assert conflict.status_code == 409
    assert db.query(CompanyRelation).count() == 1


def test_executive_sees_deal_record_relation(client):
    deal_row = client.post(
        RELATIONS_PATH,
        json={
            "company_a": str(COMPANY_ALPHA),
            "company_b": str(COMPANY_GAMMA),
            "relation_type": "cooperated",
            "source": "import",
        },
        headers=auth(opp_token()),
    ).json()
    rows = client.get(RELATIONS_PATH, params={"company_id": str(COMPANY_ALPHA)}, headers=auth(exec_token())).json()
    assert [row["id"] for row in rows] == [deal_row["id"]]
    assert rows[0]["source"] == "import"
