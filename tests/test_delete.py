"""软删除：原因必填 422、行保留、二次删除 404。"""

from __future__ import annotations

from app.models import AuditLog, CompanyRelation
from helpers import COMPANY_ALPHA, COMPANY_BETA, RELATIONS_PATH, auth, opp_token


def _create(client, company_b=COMPANY_BETA) -> dict:
    response = client.post(
        RELATIONS_PATH,
        json={
            "company_a": str(COMPANY_ALPHA),
            "company_b": str(company_b),
            "relation_type": "competitor",
        },
        headers=auth(opp_token()),
    )
    assert response.status_code == 201
    return response.json()


def test_delete_without_reason_returns_422(client):
    created = _create(client)
    response = client.delete(f"{RELATIONS_PATH}/{created['id']}", headers=auth(opp_token()))
    assert response.status_code == 422


def test_delete_with_empty_reason_returns_422(client):
    created = _create(client)
    response = client.delete(
        f"{RELATIONS_PATH}/{created['id']}",
        params={"reason": ""},
        headers=auth(opp_token()),
    )
    assert response.status_code == 422


def test_delete_with_blank_reason_returns_422(client):
    created = _create(client)
    response = client.delete(
        f"{RELATIONS_PATH}/{created['id']}",
        params={"reason": "    "},
        headers=auth(opp_token()),
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "reason_required"


def test_delete_soft_deletes_and_keeps_row(client, db):
    created = _create(client)
    response = client.delete(
        f"{RELATIONS_PATH}/{created['id']}",
        params={"reason": "误标，撤销"},
        headers=auth(opp_token()),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == created["id"]
    assert body["reason"] == "误标，撤销"
    row = db.query(CompanyRelation).one()
    assert row.deleted_at is not None


def test_deleted_relation_disappears_from_query(client, db):
    created = _create(client)
    client.delete(
        f"{RELATIONS_PATH}/{created['id']}",
        params={"reason": "撤销"},
        headers=auth(opp_token()),
    )
    rows = client.get(
        RELATIONS_PATH,
        params={"company_id": str(COMPANY_ALPHA)},
        headers=auth(opp_token()),
    ).json()
    assert rows == []
    assert db.query(CompanyRelation).count() == 1


def test_delete_twice_returns_404(client):
    created = _create(client)
    first = client.delete(
        f"{RELATIONS_PATH}/{created['id']}",
        params={"reason": "撤销"},
        headers=auth(opp_token()),
    )
    assert first.status_code == 200
    second = client.delete(
        f"{RELATIONS_PATH}/{created['id']}",
        params={"reason": "再删一次"},
        headers=auth(opp_token()),
    )
    assert second.status_code == 404


def test_delete_unknown_id_returns_404(client):
    response = client.delete(
        f"{RELATIONS_PATH}/00000000-0000-4000-8000-0000000000ff",
        params={"reason": "不存在"},
        headers=auth(opp_token()),
    )
    assert response.status_code == 404


def test_delete_reason_too_long_returns_422(client):
    created = _create(client)
    response = client.delete(
        f"{RELATIONS_PATH}/{created['id']}",
        params={"reason": "超" * 501},
        headers=auth(opp_token()),
    )
    assert response.status_code == 422


def test_delete_writes_exactly_one_audit_row(client, db):
    created = _create(client)
    client.delete(
        f"{RELATIONS_PATH}/{created['id']}",
        params={"reason": "撤销"},
        headers=auth(opp_token()),
    )
    rows = db.query(AuditLog).filter(AuditLog.action == "delete").all()
    assert len(rows) == 1
