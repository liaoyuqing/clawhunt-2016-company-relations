"""成交结项事件：建 cooperated、按 deal_id 幂等、事件入口鉴权。"""

from __future__ import annotations

import pytest

from app.enums import RelationType
from app.events import handle_deal_closed
from app.models import AuditLog, CompanyRelation
from app.pairing import SameCompanyError
from app.schemas import DealClosedEvent
from helpers import (
    COMPANY_ALPHA,
    COMPANY_BETA,
    COMPANY_GAMMA,
    EVENT_PATH,
    ORG_ID,
    RELATIONS_PATH,
    SITE_ID,
    USER_EXEC,
    USER_MM_ONE,
    auth,
    exec_token,
)


def event_payload(deal_id="DEAL-2016-0001", company_a=COMPANY_ALPHA, company_b=COMPANY_BETA) -> dict:
    return {
        "deal_id": deal_id,
        "org_id": str(ORG_ID),
        "site_id": str(SITE_ID),
        "company_a": str(company_a),
        "company_b": str(company_b),
        "actor_id": str(USER_MM_ONE),
    }


def test_event_creates_cooperated_relation(client):
    response = client.post(EVENT_PATH, json=event_payload(), headers={"X-Internal-Token": "unit-test-internal-token-not-a-secret"})
    assert response.status_code == 201
    body = response.json()
    assert body["created"] is True
    assert body["relation_type"] == "cooperated"
    assert body["source"] == "deal_record"

    rows = client.get(
        RELATIONS_PATH,
        params={"company_id": str(COMPANY_ALPHA)},
        headers=auth(exec_token()),
    ).json()
    assert len(rows) == 1
    assert rows[0]["relation_type"] == "cooperated"
    assert rows[0]["source"] == "deal_record"
    assert rows[0]["id"] == body["relation_id"]


def test_event_is_idempotent_by_deal_id(client, db):
    first = client.post(EVENT_PATH, json=event_payload(), headers={"X-Internal-Token": "unit-test-internal-token-not-a-secret"})
    second = client.post(EVENT_PATH, json=event_payload(), headers={"X-Internal-Token": "unit-test-internal-token-not-a-secret"})
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["created"] is False
    assert second.json()["relation_id"] == first.json()["relation_id"]
    assert db.query(CompanyRelation).count() == 1


def test_event_normalizes_pair(db):
    result = handle_deal_closed(
        db,
        DealClosedEvent(
            deal_id="DEAL-2016-0002",
            org_id=ORG_ID,
            site_id=SITE_ID,
            company_a=COMPANY_BETA,
            company_b=COMPANY_ALPHA,
            actor_id=USER_MM_ONE,
        ),
    )
    db.commit()
    assert result.created is True
    row = db.query(CompanyRelation).one()
    assert str(row.company_a) < str(row.company_b)
    assert row.relation_type == RelationType.COOPERATED.value
    assert row.source_ref == "DEAL-2016-0002"


def test_event_reuses_existing_staff_marked_relation(db):
    db.add(
        CompanyRelation(
            org_id=ORG_ID,
            site_id=SITE_ID,
            created_by=USER_MM_ONE,
            company_a=COMPANY_ALPHA,
            company_b=COMPANY_BETA,
            relation_type="cooperated",
            source="staff_marked",
            confidence=1.0,
        )
    )
    db.commit()
    result = handle_deal_closed(
        db,
        DealClosedEvent(
            deal_id="DEAL-2016-0003",
            org_id=ORG_ID,
            site_id=SITE_ID,
            company_a=COMPANY_ALPHA,
            company_b=COMPANY_BETA,
        ),
    )
    db.commit()
    assert result.created is False
    assert db.query(CompanyRelation).count() == 1
    row = db.query(CompanyRelation).one()
    assert row.source == "staff_marked"
    assert row.source_ref == "DEAL-2016-0003"


def test_second_deal_same_pair_does_not_add_row(db):
    handle_deal_closed(
        db,
        DealClosedEvent(
            deal_id="DEAL-2016-0004",
            org_id=ORG_ID,
            site_id=SITE_ID,
            company_a=COMPANY_ALPHA,
            company_b=COMPANY_BETA,
        ),
    )
    second = handle_deal_closed(
        db,
        DealClosedEvent(
            deal_id="DEAL-2016-0005",
            org_id=ORG_ID,
            site_id=SITE_ID,
            company_a=COMPANY_BETA,
            company_b=COMPANY_ALPHA,
        ),
    )
    db.commit()
    assert second.created is False
    assert db.query(CompanyRelation).count() == 1


def test_event_rejects_same_company(db):
    with pytest.raises(SameCompanyError):
        handle_deal_closed(
            db,
            DealClosedEvent(
                deal_id="DEAL-2016-0006",
                org_id=ORG_ID,
                company_a=COMPANY_GAMMA,
                company_b=COMPANY_GAMMA,
            ),
        )


def test_event_writes_system_audit_row(db):
    handle_deal_closed(
        db,
        DealClosedEvent(
            deal_id="DEAL-2016-0007",
            org_id=ORG_ID,
            site_id=SITE_ID,
            company_a=COMPANY_ALPHA,
            company_b=COMPANY_GAMMA,
            actor_id=USER_MM_ONE,
        ),
    )
    db.commit()
    entry = db.query(AuditLog).one()
    assert entry.action == "create"
    assert entry.actor_kind == "system"
    assert entry.request_id == "DEAL-2016-0007"
    assert entry.before is None
    assert entry.after["source"] == "deal_record"


def test_event_endpoint_requires_internal_token(client):
    assert client.post(EVENT_PATH, json=event_payload()).status_code == 401
    assert client.post(EVENT_PATH, json=event_payload(), headers={"X-Internal-Token": "wrong"}).status_code == 401


def test_event_endpoint_rejects_user_bearer(client):
    response = client.post(EVENT_PATH, json=event_payload(), headers=auth(exec_token()))
    assert response.status_code == 401


def test_event_endpoint_rejects_unknown_field(client):
    payload = event_payload()
    payload["relation_type"] = "competitor"
    response = client.post(
        EVENT_PATH,
        json=payload,
        headers={"X-Internal-Token": "unit-test-internal-token-not-a-secret"},
    )
    assert response.status_code == 422
