# HANDOFF — 工单 2016 企业关系表与标注接口

本仓交付 ClawHunt 工单 2016。接手者按顺序读完本文件即可独立复核：先看「一、30 秒验收」，再照「二、逐条 AC 对照」逐条跑，「三、证据清单」给出每个数字的出处，「四、已知边界与自决事项」说明本实现做了哪些取舍。环境细节见 README.md。

## 一、30 秒验收

前提：一个可写的 PostgreSQL 16 实例（未在仓内固定任何地址，全部走 DATABASE_URL），装好 requirements.txt。

    python -m venv .venv
    .venv/bin/pip install -r requirements.txt        # Windows: .venv\Scripts\pip
    # 设三个环境变量：DATABASE_URL / APP_AUTH_SIGNING_KEY / INTERNAL_SERVICE_TOKEN（键名见 .env.example）
    alembic upgrade head
    pytest -p no:asyncio -q

预期：alembic 末行 `Running upgrade  -> 0001_company_relation, company_relation + audit_log 初始迁移`；pytest 末行 `100 passed`（实测 113.80s，见 docs/checks/pytest.log）。

注意：测试库必须独立于开发库。tests/conftest.py 会在用例开始时对 public schema 做一次 drop/create（`DROP SCHEMA public CASCADE` + `CREATE SCHEMA public`），指向开发库会清空数据。

## 二、逐条 AC 对照

### AC1 表结构与唯一性：同一对企业在同一组织同一站点同一关系类型下只能有一行，反向写入视为重复

- 落点：`app/models.py` 的 `__table_args__`（第 68–99 行）。三处约束配合：`CheckConstraint("company_a < company_b", name="ck_company_relation_order")` 在库层强制归一，`Index("uq_company_relation_pair", ...)` 是部分唯一索引（`postgresql_where=text("deleted_at IS NULL")`）。
- 应用层：`app/pairing.py:27 normalize_pair` 先归一，`app/services.py:85 find_pair` 再按无序对查重（`_pair_clause` 把两种顺序都写进条件，兼容历史导入行）。
- 复现：`pytest tests/test_pairing.py tests/test_constraints.py -q` → 13 passed。含 `test_create_reversed_pair_conflicts_with_existing_id`（反向 POST 返回 409 且 `detail.existing_id` 指向原行）、`test_check_blocks_unnormalized_reversed_row`（绕过应用层直接 INSERT 反向行，被 CHECK 拦下）、`test_unique_index_blocks_duplicate_pair`（同向重复 INSERT 被唯一索引拦下）。
- 为什么库层也要拦：只靠应用归一时，任何直接 SQL 导入或旁路写入都能落进反向行，唯一约束就形同虚设。

### AC2 标注接口：POST 建档、GET 按企业查、DELETE 软删且必须填原因

- 落点：`app/routers/relations.py`（POST 第 29 行、GET 第 65 行、DELETE 第 85–109 行），业务在 `app/services.py`（`create_relation` 第 73 行、`list_relations` 第 125 行、`delete_relation` 第 149 行）。
- POST 语义：`source` 缺省 `staff_marked`；`source=deal_record` 由接口显式传入时拒绝（422 `source_reserved`），该来源只允许成交事件写入；`confidence` 用 `Numeric(4,3)`，越界 422；命中已有无序对返回 409 并带回 `existing_id`，不静默覆盖。
- GET 语义：必须给 `company_id`，无论企业落在 `company_a` 还是 `company_b` 都能查到（同一 `_pair_clause`）；软删行默认不返回；分页 `limit`/`offset`。
- DELETE 语义：`reason` 是必填 query 参数（`Query(..., min_length=1, max_length=500)`），缺失由框架给 422，纯空白经 `reason.strip()` 判定为空后同样 422 `reason_required`；软删写 `deleted_at` 并把原因落进审计 `before/after`；查不到或无权删一律 404，不用 403 暴露存在性。
- 复现：`pytest tests/test_api_create.py tests/test_query.py tests/test_delete.py -q` → 34 passed。

### AC3 可见性：竞对与利益冲突只对商机经理/运营主管/管理层可见，会员经理仅见自己标注的，会员端接口不返回关系数据

- 落点：`app/visibility.py:22 visible_filter`（可直接拼进 where 的条件构造器）与 `:36 can_mark`（写权限）。
- 规则：非 `workbench` 面一律 `false()`；组织相等 + `deleted_at IS NULL` 是基线；令牌带 `site_id` 时再叠加站点相等；`opp_manager / ops_supervisor / executive` 读到基线全量；`member_manager` 额外叠加 `created_by == principal.user_id`；其余角色 `false()`。
- 会员端第二道闸：`app/main.py` 的 `member_surface_guard` 中间件，`/api/member` 下路径含 `relation` 一律 404；`app/routers/member.py:24` 的 `member_company` 只回企业公开字段。
- 复现：`pytest tests/test_visibility.py tests/test_member_portal.py -q` → 38 passed；矩阵穷举 `python scripts/visibility_matrix.py` → `RESULT: OK cases=25 failures=0`（24 格 = 4 角色 × 3 类型 × 自有/他人，外加 1 条红色对照 R01：同一行数据去掉可见性条件有 1 行、加上条件 0 行，证明该用例真能变红而不是恒绿）。

### AC4 审计与事件：增删写审计，成交结项事件自动建 cooperated 且按 deal_id 幂等

- 落点：`app/audit.py:42 record_audit`（`action / entity_type / entity_id / before / after / actor / request_id`）；`app/events.py:43 handle_deal_closed`。
- 事件幂等两道闸：先 `_by_deal_ref`（第 33–40 行）按 `(org_id, source_ref=deal_id)` 回查，命中直接 `created=False`；并发下靠部分唯一索引 `uq_company_relation_deal_ref` 兜底，`IntegrityError` 后回查再返回（第 78–85 行）。同对已存在但 `source_ref` 为空时只回填 `source_ref`，不新建行（第 59–63 行）。
- 复现：`pytest tests/test_audit.py tests/test_events.py -q` → 15 passed。含重复投递两次只留 1 行、先人工标 cooperated 再收事件不新建行且回填 deal_id、无令牌调内部事件接口 401。

## 三、证据清单（docs/checks/）

| 文件 | 覆盖什么 | 关键数字 |
| --- | --- | --- |
| `pytest.log` | 全量用例 | 末行 `100 passed in 113.80s` |
| `pytest-junit.xml` | 逐条用例与耗时 | tests=100 failures=0 errors=0 skipped=0 |
| `alembic-upgrade.log` | 建表迁移 | `Running upgrade  -> 0001_company_relation` |
| `relations-seed.log` | 真实库灌数 + 反向查重复核 | `RESULT: OK rows=5`，5 条无序对全 SAME |
| `visibility.log` | 24 格权限矩阵 + 红色对照 | `RESULT: OK cases=25 failures=0` |
| `server-smoke.log` | 真实进程起服务 | `STATUS=200` + `Application startup complete` |

用例分布（junit 实测）：test_visibility 33、test_api_create 17、test_events 10、test_delete 9、test_constraints 8、test_query 8、test_audit 5、test_member_portal 5、test_pairing 5，合计 100。

`scripts/seed_relations.py` 与 `scripts/visibility_matrix.py` 是独立于 pytest 的旁证脚本：都连真实库、都自带断言、都在末尾打印 `RESULT: OK`，故意不复用测试夹具，避免「测试自己证明自己」。

## 四、已知边界与自决事项

1. 令牌是 HMAC-SHA256 签名的自描述串（`app/security.py`），不是完整 OIDC 校验。交底要求身份可信且不可由调用方自选角色，选择签名令牌而非明文角色头，正是为了堵住「客户端随便改 X-Role 提权」这条路。接入真实网关时只需替换 `verify_token` 的验签来源，`Principal` 结构不变。
2. 企业目录是桩：`app/company_directory.py` 按 UUID 派生虚构名称，未接 S2-CRM 真实接口。关系表不持企业名，只有 ID，所以接真实目录时不影响本表结构。
3. 站点为空与站点相同被当作两种不同作用域：`site_id IS NULL` 与 `site_id = <某站点>` 各自成键。如果业务上「组织级标注应对所有站点可见」，需要改成读时 `site_id IS NULL OR site_id = 当前站点`，当前实现选择了更严格的隔离。
4. 软删后可重标：唯一索引都带 `deleted_at IS NULL`，删除过的同一对可以重新标注而不冲突。审计保留旧行与删除原因。
5. 未做：批量导入接口（`source=import` 已在枚举里预留，但没有对应端点）、关系随时间失效的自动消费（`valid_until` 已入库，读取时未过滤过期）、跨组织合并。
6. 时间统一 `DateTime(timezone=True)`，库内与时区无关地存 UTC，序列化带偏移。`created_at` / `updated_at` 由库侧默认值生成，不信任客户端时间。

## 五、交接备注

- 迁移只有一版 `0001_company_relation`，含 `company_relation` 与 `audit_log` 两表及全部索引；单文件、可重放，`alembic downgrade base` 可干净回滚。
- 新增角色或关系类型时，除 `app/enums.py` 的枚举，还必须改三处库层 CHECK（`ck_company_relation_type` 或 `ck_company_relation_source`）与一版迁移，否则直接 SQL 写入会被拒。角色集合 `READ_ALL_ROLES` 在 `app/enums.py`，可见性测试矩阵会自动覆盖它（`scripts/visibility_matrix.py` 按枚举展开）。
- 所有对外错误体统一 `{"detail": {"code": ..., "message": ...}}`，前端按 `code` 分支，不要匹配 `message` 文案。