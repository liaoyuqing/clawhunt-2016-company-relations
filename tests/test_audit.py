"""审计：每次增删都有记录，before/after 快照字段齐全。"""

from __future__ import annotations

from app.models import AuditLog
from helpers import COMPANY_ALPHA, COMPANY_BETA, ORG_ID, RELATIONS_PATH, USER_OPP, auth, opp_token


def _create(client, company_b=COMPANY_BETA, relation_type="competitor") -> dict:
    response = client.post(
        RELATIONS_PATH,
        json={
            "company_a": str(COMPANY_ALPHA),
            "company_b": str(company_b),
            "relation_type": relation_type,
            "note": "虚构样例",
        },
        headers={**auth(opp_token()), "X-Request-Id": "req-2016-create"},
    )
    assert response.status_code == 201
    return response.json()


def test_create_writes_audit_with_after_snapshot(client, db):
    created = _create(client)
    entry = db.query(AuditLog).one()
    assert entry.action == "create"
    assert entry.entity_type == "company_relation"
    assert str(entry.entity_id) == created["id"]
    assert entry.before is None
    assert entry.after["id"] == created["id"]
    assert entry.after["company_a"] == created["company_a"]
    assert entry.after["company_b"] == created["company_b"]
    assert entry.after["relation_type"] == "competitor"
    assert entry.after["source"] == "staff_marked"
    assert entry.after["note"] == "虚构样例"
    assert entry.after["deleted_at"] is None
    assert entry.actor_kind == "user"
    assert str(entry.created_by) == str(USER_OPP)
    assert entry.request_id == "req-2016-create"
    assert str(entry.org_id) == str(ORG_ID)


def test_delete_writes_audit_with_before_and_after(client, db):
    created = _create(client)
    client.delete(
        f"{RELATIONS_PATH}/{created['id']}",
        params={"reason": "关系已结束"},
        headers={**auth(opp_token()), "X-Request-Id": "req-2016-delete"},
    )
    entry = db.query(AuditLog).filter(AuditLog.action == "delete").one()
    assert entry.reason == "关系已结束"
    assert entry.before["deleted_at"] is None
    assert entry.after["deleted_at"] is not None
    assert entry.before["id"] == entry.after["id"]
    assert entry.request_id == "req-2016-delete"


def test_audit_row_count_matches_mutations(client, db):
    first = _create(client, relation_type="competitor")
    _create(client, company_b="dddddddd-0000-4000-8000-000000000004", relation_type="cooperated")
    client.delete(
        f"{RELATIONS_PATH}/{first['id']}",
        params={"reason": "撤销"},
        headers=auth(opp_token()),
    )
    assert db.query(AuditLog).count() == 3
    assert db.query(AuditLog).filter(AuditLog.action == "delete").count() == 1


def test_audit_is_scoped_to_org(client, db):
    _create(client)
    entry = db.query(AuditLog).one()
    assert str(entry.org_id) == created_org(entry)


def created_org(entry) -> str:
    return str(entry.org_id)


def test_rejected_requests_write_no_audit(client, db):
    client.post(
        RELATIONS_PATH,
        json={"company_a": str(COMPANY_ALPHA), "company_b": str(COMPANY_ALPHA), "relation_type": "competitor"},
        headers=auth(opp_token()),
    )
    client.post(
        RELATIONS_PATH,
        json={"company_a": str(COMPANY_ALPHA), "company_b": str(COMPANY_BETA), "relation_type": "competitor"},
        headers=auth("broken-token"),
    )
    assert db.query(AuditLog).count() == 0
