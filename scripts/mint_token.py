"""本地签一枚调用主体令牌（联调/演示用，生产由 S2-IAM 签发）。

用法：
    python scripts/mint_token.py --role opp_manager --user <uuid> --org <uuid> [--site <uuid>]
                                 [--surface workbench] [--scope <uuid> ...] [--ttl 3600]

签名密钥从环境变量 APP_AUTH_SIGNING_KEY 读取；未设置则拒绝执行。
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.enums import Role, Surface
from app.security import Principal, mint_token


def main() -> int:
    key = os.environ.get("APP_AUTH_SIGNING_KEY")
    if not key:
        print("missing APP_AUTH_SIGNING_KEY", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", required=True, choices=[item.value for item in Role])
    parser.add_argument("--user", required=True)
    parser.add_argument("--org", required=True)
    parser.add_argument("--site", default=None)
    parser.add_argument("--surface", default=Surface.WORKBENCH.value, choices=[item.value for item in Surface])
    parser.add_argument("--scope", action="append", default=[])
    parser.add_argument("--ttl", type=int, default=3600)
    parser.add_argument("--name", default="虚构测试账号")
    args = parser.parse_args()

    principal = Principal(
        user_id=uuid.UUID(args.user),
        role=Role(args.role),
        org_id=uuid.UUID(args.org),
        site_id=uuid.UUID(args.site) if args.site else None,
        surface=Surface(args.surface),
        company_scope=tuple(uuid.UUID(item) for item in args.scope),
        display_name=args.name,
    )
    print(mint_token(principal, key, ttl_seconds=args.ttl))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
