# 会员空间平台 · 企业关系表与标注接口（工单 2016）

企业之间「竞争 / 利益冲突 / 合作过」三类关系的建表、标注接口、可见性分档、
成交事件自动建关系与增删审计。后端栈：Python 3.11 / FastAPI / SQLAlchemy 2 /
Alembic / PostgreSQL 16（实测 16.16）。

## 1. 目录

```
app/
  pairing.py        无序对归一（(a,b) 与 (b,a) 同一条）
  models.py         company_relation / audit_log 两张表与全部库层约束
  visibility.py     可见性分档 + 数据范围（一个可拼进 where 的条件）
  services.py       标注 / 查询 / 软删除
  events.py         成交结项事件消费函数（按 deal_id 幂等）
  audit.py          审计快照与落库
  security.py       HMAC 签名令牌与 Principal
  deps.py           FastAPI 依赖：主体、访问面、内部服务令牌
  routers/relations.py   /api/match/relations
  routers/internal.py    /api/internal/events/deal-closed
  routers/member.py      /api/member（会员端，永不返回关系数据）
alembic/versions/0001_company_relation.py   建表迁移
tests/              100 条用例
scripts/            seed / 可见性矩阵取证 / 签发联调令牌
docs/checks/        机器可读证据
```

## 2. 依赖与安装

需要 Python 3.11+ 与一个可用的 PostgreSQL 16 实例。

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt   # Windows: .venv\Scripts\python.exe
```

预期输出（节选，版本号与 requirements.txt 一致）：

```
Successfully installed FastAPI-0.115.6 SQLAlchemy-2.0.36 alembic-1.13.3
  httpx-0.27.2 psycopg-3.2.3 psycopg-binary-3.2.3 pydantic-2.9.2 pytest-8.3.4 uvicorn-0.32.1
```

## 3. 配置（只从环境变量读取）

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `DATABASE_URL` | 是 | 业务库连接串（PostgreSQL 16） |
| `APP_AUTH_SIGNING_KEY` | 是 | 主体令牌签名密钥 |
| `INTERNAL_SERVICE_TOKEN` | 是 | 内部事件入口服务令牌 |
| `APP_TOKEN_TTL_SECONDS` | 否 | 令牌有效期，默认 3600 |
| `TEST_DATABASE_URL` | 仅测试 | 测试库连接串，与业务库分开 |

仓库里没有任何口令与连接串；`.env.example` 只有键名与说明。
缺任一必填变量时 `app/config.py` 的 `Settings.from_env()` 直接抛 `ConfigError`，不会带默认口令启动。

## 4. 建表

```bash
python -m alembic upgrade head
```

预期输出（`docs/checks/alembic-upgrade.log` 是原始记录）：

```
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001_company_relation, company_relation + audit_log
```

迁移建两张表：`company_relation`、`audit_log`，含 4 个 CHECK 与 2 个部分唯一索引。

## 5. 启动

```bash
python -m uvicorn app.main:app --host <监听地址> --port 8080
```

`--host` 由部署侧决定：容器内一般监听全网卡，裸机按安全组与反向代理要求收窄到内网地址。
启动后健康检查走 `GET /healthz`，返回：

```json
{"status": "ok", "version": "1.0.0"}
```

## 6. 跑测试

```bash
TEST_DATABASE_URL=<测试库> python -m pytest
```

预期末行：

```
100 passed
```

- 用例只跑真实 PostgreSQL 16：conftest 先 `DROP SCHEMA public CASCADE` 再跑
  `alembic upgrade head`，所以每条用例都建立在真实迁移上，没有 SQLite 回退。
- 缺 `TEST_DATABASE_URL` 时 conftest 直接报错退出，不会静默改用内存库。
- 取证命令（与 `docs/checks/pytest.log` 头部一致）：
  `python -m pytest -o addopts= -q -p no:asyncio --junitxml=docs/checks/pytest-junit.xml`；
  `-p no:asyncio` 只是关掉开发环境里与工单无关的 pytest-asyncio 弃用告警，不装该插件也能带这个参数。
- 证据：`docs/checks/pytest.log`、`docs/checks/pytest-junit.xml`。

## 7. 角色注入（如何用一个身份调接口）

**不接受明文角色头**（`X-Role` 之类的自述字段一律不认）。主体来自签名令牌：

1. `scripts/mint_token.py` 用 `APP_AUTH_SIGNING_KEY` 签一枚令牌：
   `python scripts/mint_token.py --role opp_manager --user <uuid> --org <uuid> --site <uuid>`
2. 调用时带 `Authorization: Bearer <令牌>`；签名错、结构错、过期都是 401。
3. 令牌 claims：`sub`（用户）、`role`、`org`、`site`、`surface`、`scope`（会员经理负责的企业）、`exp`。

生产对接点：把 `app/security.py` 的 `verify_token()` 换成 S2-IAM 的 JWT 验签
（公钥或对称密钥由环境变量注入），`Principal` 的字段保持不变，`deps.current_principal()`
以下的所有代码不用改。`surface` 区分两个访问面：`workbench`（内部工作台）与
`member_portal`（会员端）；会员端令牌访问关系接口一律 403。

## 8. 接口

| 方法与路径 | 说明 | 关键约束 |
| --- | --- | --- |
| `POST /api/match/relations` | 标注一条关系 | `source` 默认 `staff_marked`；`confidence` 0–1；反向重复 409 并回已有 id；`deal_record` 来源保留给事件 |
| `GET /api/match/relations?company_id=` | 该企业参与的全部关系 | 按可见性过滤；可加 `peer_company_id` 收窄到一对企业（两种顺序结果一致） |
| `DELETE /api/match/relations/{id}?reason=` | 软删除 | `reason` 必填，缺失/空串/纯空白都 422；置 `deleted_at`，行保留 |
| `POST /api/internal/events/deal-closed` | 成交结项事件 | 需 `X-Internal-Token`；建 `cooperated`（`source=deal_record`）；同 `deal_id` 重复投递 200 且 `created=false` |
| `GET /api/member/companies/{id}` | 会员端企业名片 | 只回 `id/display_name/industry/member_code` 四个字段，不含任何关系数据 |

错误统一是 `{"detail": {"code": ..., "message": ...}}`；`existing_id` 只在 409 出现。
每个响应都带 `created_at / created_by / updated_at / deleted_at` 与 `org_id / site_id`
（业务表统一七列）。

## 9. 可见性规则

| 角色 | competitor | conflict_of_interest | cooperated |
| --- | --- | --- | --- |
| 商机经理 `opp_manager` | 全部 | 全部 | 全部 |
| 运营主管 `ops_supervisor` | 全部 | 全部 | 全部 |
| 管理层 `executive` | 全部 | 全部 | 全部 |
| 会员经理 `member_manager` | 仅自己标注 | 仅自己标注 | 仅自己标注 |
| 会员端 `member_portal` | 无 | 无 | 无 |

叠加数据范围：同 `org_id`；调用方带 `site_id` 时同站点，带空站点（总部口径）时看全部站点。
`docs/checks/visibility.log` 是 24 格穷举（4 角色 × 3 类型 × 是否本人标注）的实查结果，
外加一条红色对照：同一条他人标注的 conflict，加上可见性条件后 0 行、去掉后 1 行。

## 10. 事件与对接点

- 不连 MQ：`app/events.py` 导出 `handle_deal_closed(db, event)`，消费进程直接调用；
  `POST /api/internal/events/deal-closed` 只是同一函数的外壳，便于测试与补投。
- 幂等两道闸：先按 `(org_id, source_ref=deal_id)` 查已有成交关系；并发时由部分唯一索引
  `uq_company_relation_deal_ref` 兜底，捕获 `IntegrityError` 后回查返回同一条。
- 该对已有人工标注的 cooperated 时不新增行，只回填 `source_ref`，保留原 `source`。
- 依赖桩：`app/company_directory.py` 代替 S2-CRM 的企业档案（按 UUID 派生稳定的虚构名称）；
  审计写 `audit_log` 表，替换 S2-AUDIT 时把 `app/audit.py` 的 `record_audit()` 换成一个
  转发实现即可，调用点不变。

## 11. 数据与边界

- 全部样例企业、备注、成交号均为虚构（`docs/checks/relations-seed.log`）。
- 软删除依赖部分唯一索引 `WHERE deleted_at IS NULL`：删掉后同一对可重新标注。
- `valid_until` 只存不判：过期关系仍可读，是否过期由调用方按业务决定（需求未要求自动隐藏）。
