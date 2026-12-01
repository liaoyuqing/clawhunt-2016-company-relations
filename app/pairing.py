"""无序对归一：(a, b) 与 (b, a) 视为同一条关系。

归一规则写死为「按 UUID 的规范文本做升序」。写库前必须过一次 normalize_pair，
唯一约束才可能真正挡住反向重复；读库时仍然把两种顺序都写进条件，
以兼容历史数据或外部导入未归一的行。
"""

from __future__ import annotations

import uuid


class SameCompanyError(ValueError):
    """关系两端是同一家企业，无法构成关系。"""

    code = "same_company_pair"

    def __init__(self) -> None:
        super().__init__("company_a and company_b must differ")


def canonical(value: uuid.UUID) -> str:
    """UUID 的规范文本（小写带连字符），也是库内排序口径。"""
    return str(value)


def normalize_pair(a: uuid.UUID, b: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    """返回 (较小者, 较大者)；两端相同则抛 SameCompanyError。"""
    if a == b:
        raise SameCompanyError()
    if canonical(a) < canonical(b):
        return a, b
    return b, a
