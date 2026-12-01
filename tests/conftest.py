"""测试固件：真实 PostgreSQL 16 + Alembic 迁移，不提供 SQLite 回退。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
if not DATABASE_URL:
    raise RuntimeError(
        "缺少 TEST_DATABASE_URL：本套用例必须在真实 PostgreSQL 16 上运行（Alembic 迁移 + 唯一索引 + JSONB），"
        "不提供 SQLite 回退。"
    )
os.environ["DATABASE_URL"] = DATABASE_URL
os.environ.setdefault("APP_AUTH_SIGNING_KEY", "unit-test-signing-key-not-a-secret")
os.environ.setdefault("INTERNAL_SERVICE_TOKEN", "unit-test-internal-token-not-a-secret")

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import get_engine, get_session_factory
from app.main import create_app

INTERNAL_TOKEN = os.environ["INTERNAL_SERVICE_TOKEN"]
INTERNAL_HEADERS = {"X-Internal-Token": INTERNAL_TOKEN}


@pytest.fixture(scope="session")
def migrated() -> bool:
    """重建 schema 并跑 alembic upgrade head，确认迁移本身可用。"""
    with get_engine().begin() as connection:
        connection.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    # 走仓库里的 alembic.ini（与命令行同一条路径）；连接串由 alembic/env.py 从
    # 环境变量读取，所以不需要（也不能）写进 ConfigParser 的 sqlalchemy.url，
    # 否则口令里的百分号会被当成插值语法。
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "alembic"))
    command.upgrade(config, "head")
    return True


@pytest.fixture(autouse=True)
def clean_tables(migrated: bool):
    with get_engine().begin() as connection:
        connection.execute(text("TRUNCATE TABLE company_relation, audit_log"))
    yield


@pytest.fixture(scope="session")
def client(migrated: bool) -> TestClient:
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture()
def db():
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def internal_headers() -> dict:
    return dict(INTERNAL_HEADERS)
