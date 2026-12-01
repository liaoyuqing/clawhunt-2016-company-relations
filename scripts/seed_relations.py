"""灌入虚构样例数据到开发库（本地演示与证据用）。

用法：
    python scripts/seed_relations.py --log docs/checks/relations-seed.log

需要环境变量 DATABASE_URL。脚本会清空 company_relation / audit_log 后重灌，
因此只对专用开发库使用。全部企业名称、备注、成交号均为虚构数据。
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import select, text

from app.db import get_session_factory
from app.models import CompanyRelation
from app.pairing import normalize_pair
from app.services import find_pair

ORG_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
SITE_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
OPERATOR = uuid.UUID("01010101-0000-4000-8000-000000000101")

COMPANIES = {
    "alpha": (uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001"), "虚构会员企业-星桥智造"),
    "beta": (uuid.UUID("bbbbbbbb-0000-4000-8000-000000000002"), "虚构会员企业-蓝湾供应链"),
    "gamma": (uuid.UUID("cccccccc-0000-4000-8000-000000000003"), "虚构会员企业-北岸数据"),
    "delta": (uuid.UUID("dddddddd-0000-4000-8000-000000000004"), "虚构会员企业-禾野材料"),
}

RELATIONS = (
    ("alpha", "beta", "competitor", "staff_marked", Decimal("0.800"), None, "虚构样例：同园区同类产线"),
    ("alpha", "gamma", "cooperated", "deal_record", Decimal("1.000"), "DEAL-SEED-0001", "虚构样例：联合投标成交"),
    ("beta", "gamma", "conflict_of_interest", "staff_marked", Decimal("0.650"), None, "虚构样例：双方股东重叠"),
    ("alpha", "delta", "cooperated", "import", Decimal("0.900"), None, "虚构样例：历史合作导入"),
    ("gamma", "delta", "competitor", "staff_marked", Decimal("0.700"), None, "虚构样例：同一客户群"),
)

VALID_UNTIL = datetime.now(timezone.utc) + timedelta(days=210)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--log", default=None)
    args = parser.parse_args()

    if not os.environ.get("DATABASE_URL"):
        print("missing DATABASE_URL", file=sys.stderr)
        return 2

    lines: list[str] = []
    lines.append("# relations seed — 虚构样例数据（无任何真实企业或个人信息）")
    lines.append("# org: 11111111-1111-4111-8111-111111111111")
    lines.append("")

    session = get_session_factory()()
    try:
        session.execute(text("DELETE FROM audit_log"))
        session.execute(text("DELETE FROM company_relation"))
        session.commit()

        lines.append("## 企业（虚构）")
        for key, (company_id, name) in COMPANIES.items():
            lines.append(f"{key}\t{company_id}\t{name}")
        lines.append("")

        lines.append("## 关系")
        lines.append("seq\trelation_id\tcompany_a\tcompany_b\ttype\tsource\tconfidence\tvalid_until\tnote")
        created = []
        for index, (left, right, kind, source, confidence, source_ref, note) in enumerate(RELATIONS, start=1):
            company_a, company_b = normalize_pair(COMPANIES[left][0], COMPANIES[right][0])
            row = CompanyRelation(
                org_id=ORG_ID,
                site_id=SITE_ID,
                created_by=OPERATOR,
                company_a=company_a,
                company_b=company_b,
                relation_type=kind,
                source=source,
                confidence=confidence,
                source_ref=source_ref,
                note=note,
                valid_until=VALID_UNTIL if kind == "conflict_of_interest" else None,
            )
            session.add(row)
            session.flush()
            created.append(row)
            lines.append(
                "\t".join(
                    [
                        str(index),
                        str(row.id),
                        COMPANIES[left][1] if company_a == COMPANIES[left][0] else COMPANIES[right][1],
                        COMPANIES[right][1] if company_b == COMPANIES[right][0] else COMPANIES[left][1],
                        kind,
                        source,
                        f"{float(confidence):.3f}",
                        row.valid_until.strftime("%Y-%m-%dT%H:%M:%SZ") if row.valid_until else "-",
                        note,
                    ]
                )
            )
        session.commit()

        lines.append("")
        lines.append("## 无序对复核：反向查询命中同一行")
        lines.append("pair\tforward_id\tbackward_id\tunique_rows\tverdict")
        for row in created:
            forward = find_pair(
                session,
                org_id=ORG_ID,
                site_id=SITE_ID,
                company_a=row.company_a,
                company_b=row.company_b,
                relation_type=row.relation_type,
            )
            backward = find_pair(
                session,
                org_id=ORG_ID,
                site_id=SITE_ID,
                company_a=row.company_b,
                company_b=row.company_a,
                relation_type=row.relation_type,
            )
            total = session.execute(
                text(
                    "SELECT count(*) FROM company_relation"
                    " WHERE org_id = :org AND deleted_at IS NULL"
                    " AND ((company_a = :a AND company_b = :b) OR (company_a = :b AND company_b = :a))"
                    " AND relation_type = :t"
                ),
                {"org": ORG_ID, "a": row.company_a, "b": row.company_b, "t": row.relation_type},
            ).scalar_one()
            verdict = "SAME" if forward is not None and backward is not None and forward.id == backward.id and total == 1 else "DIFF"
            lines.append(
                "\t".join(
                    [
                        f"{str(row.company_a)[:8]}~{str(row.company_b)[:8]}/{row.relation_type}",
                        str(forward.id)[:8] if forward else "-",
                        str(backward.id)[:8] if backward else "-",
                        str(total),
                        verdict,
                    ]
                )
            )
            if verdict != "SAME":
                session.rollback()
                _emit(lines, args.log)
                return 1

        lines.append("")
        lines.append(f"RESULT: OK rows={len(created)}")
        _emit(lines, args.log)
        return 0
    finally:
        session.close()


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
