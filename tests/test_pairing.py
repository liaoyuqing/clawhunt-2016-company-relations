"""无序对归一：写库前的排序规则。"""

from __future__ import annotations

import pytest

from app.pairing import SameCompanyError, canonical, normalize_pair
from helpers import COMPANY_ALPHA, COMPANY_BETA


def test_sorts_by_uuid_text_ascending():
    assert normalize_pair(COMPANY_BETA, COMPANY_ALPHA) == (COMPANY_ALPHA, COMPANY_BETA)


def test_keeps_order_when_already_sorted():
    assert normalize_pair(COMPANY_ALPHA, COMPANY_BETA) == (COMPANY_ALPHA, COMPANY_BETA)


def test_is_symmetric():
    assert normalize_pair(COMPANY_ALPHA, COMPANY_BETA) == normalize_pair(COMPANY_BETA, COMPANY_ALPHA)


def test_rejects_identical_companies():
    with pytest.raises(SameCompanyError) as excinfo:
        normalize_pair(COMPANY_ALPHA, COMPANY_ALPHA)
    assert excinfo.value.code == "same_company_pair"


def test_canonical_is_lowercase_text():
    assert canonical(COMPANY_ALPHA) == str(COMPANY_ALPHA)
    assert canonical(COMPANY_ALPHA).islower()
