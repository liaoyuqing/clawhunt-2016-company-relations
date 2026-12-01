"""数据库层硬约束：唯一索引与 CHECK 不依赖应用层自觉。"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import CompanyRelation
from helpers import COMPANY_ALPHA, COMPANY_BETA, COMPANY_DELTA, COMPANY_GAMMA, ORG_ID, SITE_ID


def _relation(**overrides) -> CompanyRelation:
    payload = dict(
        org_id=ORG_ID,
        site_id=SITE_ID,
        company_a=COMPANY_ALPHA,
        company_b=COMPANY_BETA,
        relation_type="cooperated",
        source="staff_marked",
        confidence=Decimal("1.000"),
    )
    payload.update(overrides)
    return CompanyRelation(**payload)


def test_unique_index_blocks_duplicate_pair(db):
    db.add(_relation())
    db.commit()
    db.add(_relation())
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_check_blocks_unnormalized_reversed_row(db):
    """库层强制 company_a < company_b，绕过应用层直接写反向行会失败。"""
    db.add(_relation(company_a=COMPANY_BETA, company_b=COMPANY_ALPHA))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_unique_index_allows_other_relation_type(db):
    db.add(_relation(relation_type="cooperated"))
    db.commit()
    db.add(_relation(relation_type="competitor"))
    db.commit()
    assert db.query(CompanyRelation).count() == 2


def test_check_rejects_same_company(db):
    db.add(_relation(company_a=COMPANY_GAMMA, company_b=COMPANY_GAMMA))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_check_rejects_unknown_relation_type(db):
    db.add(_relation(relation_type="supplier"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_check_rejects_confidence_above_one(db):
    db.add(_relation(confidence=Decimal("1.500")))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_soft_deleted_row_frees_the_pair(db):
    first = _relation()
    db.add(first)
    db.commit()
    first.deleted_at = first.created_at
    db.commit()
    db.add(_relation())
    db.commit()
    assert db.query(CompanyRelation).filter(CompanyRelation.deleted_at.is_(None)).count() == 1


def test_deal_reference_is_unique(db):
    db.add(_relation(company_a=COMPANY_ALPHA, company_b=COMPANY_BETA, source="deal_record", source_ref="DEAL-1"))
    db.commit()
    db.add(_relation(company_a=COMPANY_ALPHA, company_b=COMPANY_DELTA, source="deal_record", source_ref="DEAL-1"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
