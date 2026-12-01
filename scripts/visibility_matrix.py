"""可见性矩阵穷举 + 反向对照，输出机器可读日志。

用法：
    python scripts/visibility_matrix.py --log docs/checks/visibility.log

4 个角色 × 3 种关系类型 × 是否本人标注 = 24 格，逐格比对「规格期望」与
「用 visible_filter 实查的行数」。末尾附红色对照：去掉可见性条件后，
同一查询会返回本不该被会员经理看到的那一行，证明过滤条件确实在起作用。
全部写入在最后回滚，不污染开发库数据。
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from decimal import Decimal
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import and_, func, or_, select, text

from app.db import get_session_factory
from app.enums import Role, Surface
from app.models import CompanyRelation
from app.security import Principal
from app.visibility import visible_filter

ORG_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
SITE_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
COMPANY_ALPHA = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001")
COMPANY_BETA = uuid.UUID("bbbbbbbb-0000-4000-8000-000000000002")

ROLE_USERS = {
    Role.OPP_MANAGER: uuid.UUID("01010101-0000-4000-8000-000000000101"),
    Role.OPS_SUPERVISOR: uuid.UUID("02020202-0000-4000-8000-000000000102"),
    Role.EXECUTIVE: uuid.UUID("03030303-0000-4000-8000-000000000103"),
    Role.MEMBER_MANAGER: uuid.UUID("04040404-0000-4000-8000-000000000104"),
}
OTHER_USER = uuid.UUID("05050505-0000-4000-8000-000000000105")

RELATION_TYPES = ("competitor", "conflict_of_interest", "cooperated")


def spec_expected(role: Role, owned: bool) -> int:
    """规格表：三条敏感/合作类型对前三类角色全开放；会员经理只看自己标注的。"""
    if role is Role.MEMBER_MANAGER:
        return 1 if owned else 0
    return 1


def principal_for(role: Role) -> Principal:
    return Principal(
        user_id=ROLE_USERS[role],
        role=role,
        org_id=ORG_ID,
        site_id=SITE_ID,
        surface=Surface.WORKBENCH,
        company_scope=(COMPANY_ALPHA,),
        display_name="虚构测试账号",
    )


def count_visible(session, principal: Principal) -> int:
    stmt = select(func.count()).select_from(CompanyRelation).where(
        visible_filter(principal),
        or_(CompanyRelation.company_a == COMPANY_ALPHA, CompanyRelation.company_b == COMPANY_ALPHA),
    )
    return int(session.execute(stmt).scalar_one())


def count_unguarded(session) -> int:
    """反向对照：只保留 org / 软删条件，不加角色与归属过滤。"""
    stmt = select(func.count()).select_from(CompanyRelation).where(
        and_(
            CompanyRelation.org_id == ORG_ID,
            CompanyRelation.deleted_at.is_(None),
            or_(CompanyRelation.company_a == COMPANY_ALPHA, CompanyRelation.company_b == COMPANY_ALPHA),
        )
    )
    return int(session.execute(stmt).scalar_one())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--log", default=None)
    args = parser.parse_args()
    if not os.environ.get("DATABASE_URL"):
        print("missing DATABASE_URL", file=sys.stderr)
        return 2

    lines: list[str] = []
    lines.append("# visibility matrix — 角色 × 关系类型 × 是否本人标注（24 格穷举）")
    lines.append("# 固定字段：case_id\trole\trelation_type\towned_by_caller\texpected_rows\tactual_rows\tverdict")
    lines.append("")

    session = get_session_factory()()
    failures = 0
    try:
        case_id = 0
        for role in ROLE_USERS:
            for relation_type in RELATION_TYPES:
                for owned in (True, False):
                    case_id += 1
                    session.execute(text("DELETE FROM company_relation"))
                    row = CompanyRelation(
                        org_id=ORG_ID,
                        site_id=SITE_ID,
                        created_by=ROLE_USERS[role] if owned else OTHER_USER,
                        company_a=COMPANY_ALPHA,
                        company_b=COMPANY_BETA,
                        relation_type=relation_type,
                        source="staff_marked",
                        confidence=Decimal("1.000"),
                    )
                    session.add(row)
                    session.flush()
                    actual = count_visible(session, principal_for(role))
                    expected = spec_expected(role, owned)
                    verdict = "PASS" if actual == expected else "FAIL"
                    if verdict == "FAIL":
                        failures += 1
                    lines.append(
                        "\t".join(
                            [
                                f"C{case_id:02d}",
                                role.value,
                                relation_type,
                                "yes" if owned else "no",
                                str(expected),
                                str(actual),
                                verdict,
                            ]
                        )
                    )
                    session.rollback()
                    # rollback 会连同 DELETE 一起回滚，重开一次干净的会话状态
                    session = get_session_factory()()

        session.execute(text("DELETE FROM company_relation"))
        session.add(
            CompanyRelation(
                org_id=ORG_ID,
                site_id=SITE_ID,
                created_by=OTHER_USER,
                company_a=COMPANY_ALPHA,
                company_b=COMPANY_BETA,
                relation_type="conflict_of_interest",
                source="staff_marked",
                confidence=Decimal("1.000"),
            )
        )
        session.flush()
        member_manager = principal_for(Role.MEMBER_MANAGER)
        guarded = count_visible(session, member_manager)
        unguarded = count_unguarded(session)
        red_verdict = "RED-AS-EXPECTED" if (guarded == 0 and unguarded == 1) else "RED-MISSED"
        if red_verdict != "RED-AS-EXPECTED":
            failures += 1
        lines.append("")
        lines.append("# 反向对照：会员经理查「他人标注的 conflict_of_interest」")
        lines.append("# case_id\trole\trelation_type\towned_by_caller\texpected_rows\tactual_rows\tverdict")
        lines.append(
            "\t".join(["R01", "member_manager", "conflict_of_interest", "no", "0", str(guarded), red_verdict])
        )
        lines.append(f"# 同一条数据去掉可见性条件后的行数（应为 1，证明过滤生效）：{unguarded}")
        session.rollback()

        lines.append("")
        total = case_id + 1
        lines.append(f"RESULT: {'OK' if failures == 0 else 'FAIL'} cases={total} failures={failures}")
        _emit(lines, args.log)
        return 0 if failures == 0 else 1
    finally:
        try:
            session.rollback()
            session.close()
        except Exception:
            pass


def _emit(lines: list[str], log_path: str | None) -> None:
    payload = "\n".join(lines) + "\n"
    if log_path:
        target = Path(log_path)
        if not target.is_absolute():
            target = PROJECT_ROOT / target
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(payload, encoding="utf-8")
    sys.stdout.write(payload)


if __name__ == "__main__":
    raise SystemExit(main())
