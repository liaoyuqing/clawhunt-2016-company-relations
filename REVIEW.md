# REVIEW — 工单 2016 自查与复核要点

供复核者（或后续维护者）按图索骥。HANDOFF.md 讲「怎么跑起来」，本文件讲「凭什么认为它对、哪里可能不对」。

## 1. 结论速览

| 项 | 结论 | 依据 |
| --- | --- | --- |
| AC1 表结构与唯一性 | 通过 | 库层 CHECK + 部分唯一索引，13 条用例，含绕过应用层的直接 INSERT |
| AC2 标注接口三件套 | 通过 | 34 条用例覆盖 201/409/422/404 与分页、反向查询 |
| AC3 可见性 | 通过 | 38 条用例 + 24 格矩阵穷举 + 1 条可变红的对照 |
| AC4 审计与事件幂等 | 通过 | 15 条用例，重复投递只留 1 行 |
| 全量 | 100 passed | docs/checks/pytest.log、pytest-junit.xml |

## 2. 复核者应亲手重跑的三条命令

    alembic upgrade head
    pytest -p no:asyncio -q
    python scripts/visibility_matrix.py

三条都必须以成功收尾（`100 passed` / `RESULT: OK cases=25 failures=0`）。若只跑 pytest 就下结论，会漏掉「矩阵脚本连真实库、不复用夹具」这层旁证。

## 3. 本实现最容易被做假的三处，以及本仓如何防

1. **唯一性靠 Python 集合去重冒充数据库约束。** 这类实现只要走 SQL 直连就露馅。本仓把归一写成 `CheckConstraint("company_a < company_b")`，把去重写成带 `WHERE deleted_at IS NULL` 的唯一索引，并有两条用例专门绕过服务层：`test_check_blocks_unnormalized_reversed_row`、`test_unique_index_blocks_duplicate_pair`。复核时把 `app/models.py` 第 68–99 行与迁移文件里的 `op.create_index` 对照，两边必须一致。
2. **可见性用例恒绿。** 只测「有权的人能看到」的套件，把条件删掉照样过。本仓 `tests/test_visibility.py` 对每个角色都同时断言能看与不能看，`scripts/visibility_matrix.py` 另加红色对照 R01：同一行数据，不带可见性条件 1 行、带条件 0 行。复核时删掉 `app/visibility.py` 里 `created_by` 那一行再跑矩阵，C 系列格子必须变红。
3. **幂等靠「先查再写」的单线程假设。** 高并发下两次投递会双写。本仓在 `app/events.py` 里先是 `_by_deal_ref` 回查，再靠 `uq_company_relation_deal_ref` 兜底，`IntegrityError` 后回查并返回既有行（第 78–85 行）。复核时把 `_by_deal_ref` 的早退删掉，用例 `test_duplicate_event_creates_single_row` 仍应通过——因为索引还在；若把索引也删了，它才该变红。

## 4. 逐条 AC 的自评口径

**AC1** 的关键不是「有唯一约束」，而是「反向写入被当作重复」。因此断言看的是：POST (b,a) 返回 409 且 `detail.existing_id` 等于先写入的 (a,b) 行 id，而不是简单看行数。同一对企业的同一类型在 `deleted_at IS NULL` 范围内唯一；软删后允许重标，这是有意的语义而非漏洞。

**AC2** 中 `source=deal_record` 显式传入会被 422 拒绝（`source_reserved`）。理由：这个来源代表「系统按成交事实自动建立」，若允许人工声明，等于允许伪造成交关系，会污染以后的商机判断。删除的原因既进 `deleted_at` 行内的审计快照，也进 `audit_log` 的 `before/after`，两条路径都可追溯。

**AC3** 的边界选择：`site_id` 为空与具体站点被视为不同作用域，即组织级标注不会自动下沉到站点。这比「组织级对所有站点可见」更严；若业务要求相反，改 `visible_filter` 一处即可，但必须同步改可见性矩阵的期望值，否则矩阵会红。会员经理删他人记录返回 404 而非 403，是为了不泄露「这条存在但你无权」。

**AC4** 中，人工已标 `cooperated` 的关系再收到成交事件时，只回填 `source_ref=deal_id`，不新建行、不覆盖 `source`。这样「人工标注优先、事件只补事实来源」；代价是同一对企业的第二次成交不会产生第二行，若将来需要按 deal 追溯每一笔成交，应另建事件流水表而不是放宽唯一性。

## 5. 未覆盖 / 有意不做

- 没有批量导入端点（枚举 `import` 预留，未开接口）。
- `valid_until` 只落库，读取时不过滤过期关系，过期语义需业务确认后再加。
- 没有跨组织合并、没有企业目录真实对接（`app/company_directory.py` 是按 UUID 派生的桩）。
- 没有做压测与并发写压测；事件幂等的并发路径由唯一索引保证，但没有 1000 并发实测数据。
- 迁移只到 `0001`，不含数据回填脚本。

## 6. 证据与可复现性

仓内 `docs/checks/` 六个文件都是真实执行产物，不是手写样例：`pytest.log` 末行 `100 passed in 113.80s`；`pytest-junit.xml` 逐条耗时（最慢 `test_create_returns_201_with_all_fields` 6.368s）；`relations-seed.log` 对 5 条关系做了正反两向查询并断言同一行 id；`visibility.log` 打印了 25 个格子的 expected/actual；`server-smoke.log` 是真实 uvicorn 进程的启动日志与 `/healthz` 响应。

## 7. 交给下游时要注意

- 时间戳字段由库侧生成，序列化为带偏移的 ISO 串；客户端时间不参与写入。
- 错误码是稳定契约（`missing_token` / `surface_forbidden` / `internal_token_required` / `same_company_pair` / `company_not_in_scope` / `relation_exists` / `reason_required` / `source_reserved` / `relation_not_found`），文案可变，前端不要匹配 message。
- 改枚举必须同步改库层 CHECK 与可见性矩阵，否则矩阵或数据库先变红——这是设计好的护栏，不是噪音。