# ChronoForge 分阶段实现规划与验收

本文是 ChronoForge 的**当前基线、目录演进、分阶段开发工作单、测试评测体系与风险登记的单一事实源**。目标系统架构、2核4G 内存预算、核心数据结构与 API 契约见 [ARCHITECTURE.md](ARCHITECTURE.md)；开源项目模块映射与源码阅读断点见 [REFERENCES.md](REFERENCES.md)。

## Phase 3.5–6 实施记录

| 阶段 | 可复查实现 | 实测与边界 |
|---|---|---|
| 3.5 | [章节抽取](../chronoforge/literature/reading.py)、[上下文](../chronoforge/runtime/context.py)、[研究图](../chronoforge/graph/research.py) | 重新使用已发布的 27 页、775 个原文块，识别 40 个章节分组。概述选中 18 个片段、12 页，精读选中 32 个片段、16 页。统计为进入提示预算裁剪前的来源。 |
| 4A/B | [Stream](../chronoforge/storage/redis_streams.py)、[租约与 Outbox](../chronoforge/experiments/durable.py)、[Worker](../chronoforge/experiments/worker.py) | 验证真实 Redis 待确认数 0 → 1 → 0、消费者接管、提交后未确认退出、租约过期、重复投递、取消及补发。可重放 CPU 任务独立于交互式 TaskDispatcher，在线生成中断需人工恢复。 |
| 4C | [协议与评分](../chronoforge/timeseries/protocol.py)、[实验接口](../chronoforge/api/lab.py)、[时序实验](../frontend/src/Lab.vue) | CSV 单目标长表，原生 SVG 采样预览。数据校验、同项目相似协议检查及人工审批。手算与导入反例见 [评分测试](../tests/test_ts_protocol.py)。 |
| 5 | [反馈](../chronoforge/graph/feedback.py)、[评分与血缘](../chronoforge/experiments/lab.py) | 按验证集配对区间判定，保存实验和指标 ID、误差切片、待确认记忆与单变量待审计划。网页用父实验 ID 表达血缘。 |
| 6 | [账号](../chronoforge/api/accounts.py)、[评测](../evals/run_suite.py)、[部署与恢复](../deploy/README.md) | 本地 105 项通过，0 跳过，另通过前端构建、Vitest、桌面和手机宽度浏览器验收。服务器真实 PostgreSQL 和 Redis 隔离演练，4 账号、8 任务、8 次重复投递，仅生成 4 份对照结果，8 项指标引用相符。 |

本次采用本地规则检查数据可行性、协议一致性和同项目重复方案，未启用付费模型交叉审稿或跨文献新颖性评审。九维报告是回归覆盖和小样本检索基线，仍需扩大长文档、持续并发、外部模型费用及人工引用语义核查。未进行 ResearchClaw 横向跑分。

## Phase 1–3 历史实施记录

[启动与使用](../README.md) · [端到端 API 测试](../tests/test_workbench.py) · [浏览器验收](../evals/browser_check.py) · [检索消融](../evals/retrieval_eval.py)

| 阶段 | 本次落地 | 可复查的实现 |
|---|---|---|
| P1 | 原 55 项练习测试通过。新增邀请注册、项目隔离、会话单活、幂等提交、流式模型适配、快照及 SSE 续传。登录采用服务端可注销的随机票据和 HttpOnly Cookie | [固定图](../chronoforge/graph/__init__.py)、[运行时](../chronoforge/runtime/__init__.py)、[API](../chronoforge/api/app.py)、[前端](../frontend/src/App.vue) |
| P2 | 六源并发查找，arXiv 下载或本机上传，暂存、发布、撤回与版本切换，原页高亮，参考文献线索，BM25、Qdrant、RRF 及 CPU ONNX 重排。公开词 DLinear 实测四源返回结果，Semantic Scholar 限流，DBLP 返回验证页 | [论文接口](../chronoforge/api/papers.py)、[证据校验](../chronoforge/literature/evidence.py)、[检索](../chronoforge/literature/retrieve.py) |
| P3 | 六模式及自动路由、按篇 Send 并行、最多两轮补检、上下文预算、技能摘要校验、私有背景检索、版本记忆、分支与归档、删除确认、审批及重启恢复 | [研究图](../chronoforge/graph/research.py)、[项目和记忆](../chronoforge/api/projects.py)、[调度与检查点](../chronoforge/runs.py)、[上下文](../chronoforge/runtime/context.py) |

本机全量 pytest 70 项通过，其中 15 项工作台测试另在独立 PostgreSQL 库复跑通过。前端生产构建及 Markdown 安全测试通过。Chromium 验收覆盖注册、新项目、示例、发布两篇 PDF、双来源问答、刷新后审批、引用定位和记忆回读。

### 检索实测与边界

固定 D/P 两篇 PDF，使用本地 all-MiniLM-L6-v2 向量模型和 CPU 重排。Q01–Q10 取前 5 条，覆盖率为每题命中来源页的比例再取均值。行列命中要求该题全部期望事实都能在候选中定位。以下耗时单位为毫秒，每种策略仅测 10 题，P95 为该组最大值。

| 策略 | 来源覆盖率 | 全部事实命中 | P50 | P95 |
|---|---:|---:|---:|---:|
| BM25 | 100% | 9/10 | 1.4 | 3.5 |
| Dense | 95% | 7/10 | 8.1 | 12.8 |
| RRF | 95% | 8/10 | 7.9 | 12.0 |
| RRF + ONNX | 95% | 8/10 | 276.4 | 429.3 |

扩大候选后，独立评分与工作台 API 均通过 Q01–Q12，含 Q11 和 Q12 缺证。练习表格采用人工核验的行列映射，数值来自 PDF。通用论文保留原文供人工复查。样本很小，暂不能认定重排有收益。

下文保存开发前的基线、原始拆分建议和后续工作单。已实现的文件位置和运行入口以上表与 README 为准。

---

## 1. 开发前基线与 MVP 范围

### 1.1 Phase 0 历史快照

本次检查时 `main` 分支尚无提交，根目录不存在 `AGENTS.md`。已审阅 `README.md`、`.gitignore`、`.env.example`、`pyproject.toml`、`uv.lock`、`chronoforge/` 下 9 个文件、`tests/` 下 6 个文件、`artifacts/q01-replay.json` 及本地 `docs/10-day-lab/`（`README.md`、`day01.md`、`cases.jsonl`、`score.py`）；未读取私有 `.env`，未调用付费模型。

| 维度 | 已验证现状 | 当前差距 |
|---|---|---|
| 核心链路 | `__main__.py → agent.run_agent → execute_tool → papers.search_papers`，配合 `models.replay_q01` 产出 4 条消息并写入 `artifacts/q01-replay.json`；`live_chat` 为同步非流式适配 | 仅支持 D/P 五行手工样例与单次硬编码工具调用；无会话/项目持久化 |
| 离线 pytest 基线 | Python 3.12.14 + LangGraph 1.2.16，离线全量 **55 项**：**30 项通过**（`test_config` 5、`test_scaffold` 6、`test_day1` 19） | **25 项失败**，均为 `NotImplementedError`：`test_runtime.py` 15、`test_tracing.py` 4、`test_graph.py` 6 |
| 练习评测器 | `docs/10-day-lab/cases.jsonl` 含 12 题，`score.py --demo` 5 项自测全通过 | 仅比对结构化状态与事实集合；`docs/10-day-lab/` 被 `.gitignore` 忽略，正式评测集需在 `evals/` 独立建设 |
| 目标部署环境（沿用本版规划，容量待测） | 使用 **MacBook Air 开发、2 核 4 GB 无 GPU 云服务器部署**；Embedding 走云端 API，Cross-Encoder 本地部署纯英文 MiniLM（ONNX），启用**轻量多用户隔离 + Redis Streams（128MB 限额）**，放弃本机重型实验训练 | 需严控依赖体积与常驻内存（不装重型 `torch`/Docling），P1-B 即落多用户 `owner_id` 表结构防后期返工，P4 接入 Redis Streams + Outbox |

### 1.2 MVP 范围与明确裁剪清单

**MVP 交付点定在 Phase 1 末（P1-A + P1-B）**；后续核心里程碑：P2（真实多源 PDF 检索与本地 ONNX MiniLM 重排）、P3（导师私有文档库 + 动态工作流 + 记忆与 Checkpointer 恢复）、P4（Redis Streams + Outbox 持久并发队列 + 时序数据诊断 + 协议与 `coding_handoff` 交接 + CPU 基线独立评分与可选文件导入与 ECharts 看板）、P5（基于核验指标的假设反馈闭环）。

| 分类 | MVP 包含范围（Phase 1 末） | 延后至后续阶段 / 明确放弃 |
|---|---|---|
| 运行形态 | 轻量多用户底座（`users` 表、管理员预置/邀请码登录、全链路 `owner_id` 隔离、单会话单活跃 Run 锁）；CLI 离线对照 + FastAPI + PostgreSQL + Vue 3 单页应用；预留 `TaskDispatcher` 接口 | 每人日配额与跨用户压测（P6）；复杂企业级组织 RBAC、SSO 与计费系统（**明确不做**） |
| Agent 与工具 | `ToolRegistry` / `ToolPolicy` / `ToolExecutor` / `TraceSink`；三节点固定 `StateGraph`；SSE 流式输出与工具状态展示；离线 `replay` 与显式 `live` 双模式 | 动态模式路由、并行 `Send`、方案双级 Critic（P4）、Checkpointer 与 `interrupt()`（P3）；多 Agent（P7 按需） |
| 知识与记忆 | 5 行人工样例与页/表定位；PG 持久化会话、消息、Run 与事件流，支持刷新恢复与 SSE 断点续传 | 多源文献检索、PDF 两步暂存入库、云端 Embedding + Qdrant + 本地 ONNX 纯英文 MiniLM 重排、参考文献线索（P2）；导师长文档库（DOCX/MD/PDF）、项目结构化记忆、会话分支/归档/自动标题（P3） |
| 并发与时序实验 | P1-B 先用进程内异步 `TaskDispatcher` 跑通最小闭环 | **P4 引入 Redis Streams（128MB）+ PG Outbox + 租约 Fencing**；数据质量诊断、防泄漏协议与 `coding_handoff` 交接、预测结果回传独立评分与 ECharts 对比（P4）；实测假设反馈闭环（P5）；**明确放弃**：2c4g 本机重型模型训练/GPU 调度器、本地 Docling/PyTorch、MLflow、自动改码 Docker Sandbox |

---

## 2. 目录结构演进

遵循“按真实需要渐进建目录，不铺空壳占位代码”的原则：

### 2.1 当前已存在结构（Phase 0 / P1-A）

```text
ChronoForge/
├── chronoforge/          # __init__.py, __main__.py, config.py, models.py, papers.py,
│                         # agent.py (已完成), runtime.py, tracing.py, graph.py (P1-A 待实现)
├── tests/                # test_config.py, test_scaffold.py, test_day1.py (已通过),
│                         # test_runtime.py, test_tracing.py, test_graph.py (P1-A 待变绿)
├── docs/                 # ARCHITECTURE.md, IMPLEMENTATION_PLAN.md, REFERENCES.md + 10-day-lab/
├── artifacts/            # 运行产物（.gitignore 忽略）
├── pyproject.toml, uv.lock, .env.example, README.md
```

### 2.2 Phase 1-B 最小增量目录（达成 MVP）

```text
ChronoForge/
├── chronoforge/
│   ├── api/              # app.py, auth.py (多用户登录/邀请开通), sessions.py, runs.py, events.py, errors.py
│   ├── storage/          # db.py, tables.py (含 users/owner_id), sessions.py, runs.py
│   └── runs.py           # Run 用例编排、TaskDispatcher 接口与事件同事务落库
├── alembic/              # env.py + versions/0001_init_users_sessions_runs_events.py
├── frontend/             # package.json, tsconfig.json, vite.config.ts,
│                         # src/{main.ts, router.ts, api.ts, sse.ts, markdown.ts, pages/{Login,Chat}.vue}
├── tests/                # 新增 test_api_runs.py, test_user_isolation.py, test_sse_reconnect.py
└── compose.yaml          # P1-B 先仅启动 PostgreSQL 16（含 2c4g 内存调优参数）
```

### 2.3 推荐最终目录结构（Phase 6 完成态）

若 `runtime.py` 或 `graph.py` 拆包，必须在同次变更删除旧同名 `.py` 并在 `__init__.py` 保留兼容导入。

```text
ChronoForge/
├── chronoforge/
│   ├── __main__.py  agent.py  config.py  models.py  papers.py  tracing.py
│   ├── runs.py           # Run 生命周期、恢复、审批协调与事件投影
│   ├── api/              # HTTP、SSE、多用户鉴权、幂等与受控 Artifact 下载
│   ├── runtime/          # registry, policy, executor, context, skills, mcp_client (按需)
│   ├── graph/            # state, router, literature, critic, handoff, feedback
│   ├── literature/       # sources (多源), staging, ingest (PyMuPDF), retrieve (BM25+Qdrant+ONNX MiniLM), evidence, references
│   ├── context_docs/     # 导师长文档解析 (DOCX/MD/TXT/PDF)、切片与隔离检索
│   ├── memory/           # 项目记忆、用户偏好、版本与乐观锁
│   ├── timeseries/       # datasets (质量诊断), protocol (防泄漏切分), baselines (Repeat), metrics (IndependentScorer), slices
│   ├── experiments/      # plans, novelty, handoff (Coding Agent 合同), records (回传登记), durable (Redis Streams + Outbox + Worker)
│   └── storage/          # PG ORM/仓储、Qdrant 适配、不可变 Artifact 存储、Redis Streams 客户端
├── frontend/src/         # pages/, components/ (含 ECharts), services/, router/, stores/ (P3 按需 Pinia)
├── skills/               # 版本化科研 Skills（SKILL.md + manifest.json）
├── alembic/              # 数据库迁移
├── tests/                # 单元、集成、工作流与故障测试
├── evals/                # 独立评测集、检索/引用/评分/恢复回归脚本与对比报告
├── deploy/               # Dockerfile(s), compose.yaml (PG + Qdrant + Redis 128MB + API + Worker + Caddy), Caddyfile
└── docs/ & artifacts/
```

---

## 3. 阶段顺序合理性分析与依赖关系

保留 **Phase 0 → 1（1-A / 1-B）→ 2 → 3 → 4 → 5 → 6** 主线，**Phase 7 仅作极少按需扩展**（已主动剔除重型 GPU 训练调度与 Docker 自动改码沙箱）：

1. **P1 拆分为 P1-A（55 项离线测试全绿）与 P1-B（Web/PG/SSE/轻量多用户 MVP）**：先消化现有 25 项 `NotImplementedError`，再引入 FastAPI + PostgreSQL + Vue 3，并从 P1-B 就落 `users` 表与 `owner_id` 全链路隔离，避免后期全库重构；同时预留 `TaskDispatcher` 抽象，P1-B 暂不拉起 Redis 容器，保持 MVP 轻快。
2. **科研交互层自然融入 P2 与 P3，不另开支线**：
   - 多源学术检索、PDF 暂存两步入库、参考文献追踪与本地 ONNX 纯英文 MiniLM 重排归入 **P2**（与文献 RAG 同属一条知识入库与检索链路）；
   - 导师长文档私有库（DOCX/MD/PDF）、会话分支/归档/自动标题、项目结构化记忆与 Checkpointer/`interrupt()` 归入 **P3**（同属长期研究语境与会话治理）。
3. **P4 必修 Redis Streams**。即使单用户也保留消费组、确认、故障接管和 PG Outbox。先接已有 PDF 入库，再接数据诊断、CPU 基线和结果评分，最后复用到长对话 Run。P1-A 后可提前单测时序算法。

```mermaid
flowchart TD
    P0["Phase 0: 基线固定与 2c4g 架构定稿"] --> P1A["Phase 1-A: Runtime/Tracing/固定图 (55项全绿)"]
    P1A --> P1B["Phase 1-B: FastAPI+PG+SSE+轻量多用户+Vue MVP"]
    P1B --> P2["Phase 2: 多源文献+两步入库+云Embedding+本地ONNX MiniLM+证据核验"]
    P2 --> P3["Phase 3: 动态路由+导师长文档库+记忆+会话分支+Checkpointer恢复"]
    P3 --> P4A["4A Redis Streams 与 PDF 入库"]
    P4A --> P4B["4B Outbox、租约与崩溃恢复"]
    P1A -.->|"提前单测时序算法"| P4
    P4B --> P4["4C CPU 对照实验、评分与可视化"]
    P2 --> P5["Phase 5: 根据核验指标判断假设与迭代"]
    P3 --> P5
    P4 --> P5
    P5 --> P6["Phase 6: 用户日配额/隔离压测/Redis故障恢复、9维评测与2c4g部署"]
    P6 -.->|"仅按真实瓶颈评估"| P7["Phase 7: 可选多Agent上下文隔离 / 云端高精度PDF解析 / Langfuse"]
```

---

## 4. 分阶段开发计划（Phase 0 – Phase 7）

> 每阶段均包含 7 项学习与工程要素，将源码阅读严格绑定到当期开发任务。

### Phase 0 · 基线固定与规划定型

- **1. 知识点**：Function Calling 消息契约、Pydantic Schema 防伪造、LangGraph `StateGraph` 基础、2核4G 内存约束下的架构取舍。
- **2. 优先阅读源码**：`REFERENCES.md` §2「Phase 0 / 1」（本地 `agent.py`、`test_day1.py`，对照 ResearchClaw `single_agent.py` 与 `runtime.py`）。
- **3. 关键模块**：现有 `agent.py`、`models.py`、`papers.py`、`config.py`。
- **4. 数据流**：`__main__.py(replay) → agent.run_agent → models.replay_q01 → execute_tool → search_papers → artifacts/q01-replay.json`。
- **5. 新增/修改文件**：更新 `docs/{ARCHITECTURE,IMPLEMENTATION_PLAN,REFERENCES}.md`（已完成）。
- **6. 任务与顺序**：① 核对 30/55 离线基线与 `score.py --demo`；② 沿 Q01 追踪四条消息；③ 确认三份文档并建立首次干净 Git 提交。
- **7. 测试与验收**：可复现 30 通过 / 25 `NotImplementedError`；三份文档口径一致，无断链无重复维护。

---

### Phase 1 · 最小可用 Agent 应用（MVP：P1-A + P1-B）

- **1. 知识点**：Python `Protocol` 与依赖注入、工具注册/授权/执行分离、脱敏 Trace、LangGraph `StateGraph` 与 `add` Reducer、流式 `tool_calls` 增量拼装、FastAPI 异步 + SSE 断点续传、SQLAlchemy + Alembic、轻量多用户 Cookie/JWT 鉴权与 `owner_id` 隔离、Vue 3 + TS + 安全 Markdown（防 XSS）。
- **2. 优先阅读源码**：`REFERENCES.md` §2「Phase 1」（ResearchClaw `runtime.py` 授权/执行/流式拼装、`backend/main.py` `chat`/`events`/`origin_guard`、`store.py` `one_active_run_per_session`/`create_run`/`finish`、`frontend/src/main.js` `watchRun`）。
- **3. 关键模块**：
  - P1-A：`runtime.py`（`ToolRegistry` / `ToolPolicy` / `ToolExecutor`）、`tracing.py`（`execute_traced`）、`graph.py`（三节点固定图）。
  - P1-B：`models.py`（异步流式 `ModelAdapter.astream`）、`storage/` + `runs.py`（PG `users`/会话/Run/事件同事务落库 + 单会话单活跃 Run 索引 + `TaskDispatcher` 接口）、`api/`（REST + SSE + 多用户登录/邀请开通）、`frontend/`（`Login.vue` + `Chat.vue` 流式展示与安全 Markdown）。
- **4. 数据流**：
  - P1-A：`__main__.py(graph) → reason → tools(execute_traced → ToolExecutor → papers) → answer → q01-graph.json & q01-trace.jsonl`。
  - P1-B：`Chat.vue → POST /sessions/{s}/runs (Cookie JWT + Idempotency-Key) → PG 校验 owner_id & 事务建 Run 写 user 消息 → TaskDispatcher 派发后台图 → 写 run_events → SSE(id=seq) → Chat.vue；刷新先 GET /runs/{r} 再 SSE ?after=last_seq`。
- **5. 新增/修改文件**：
  - P1-A 修改：`chronoforge/{runtime,tracing,graph}.py`。
  - P1-B 修改：`chronoforge/models.py`、`pyproject.toml`、`uv.lock`、`.env.example`；新增：`compose.yaml`（PG 16）、`alembic/`、`chronoforge/runs.py`、`chronoforge/storage/{db,tables,sessions,runs}.py`、`chronoforge/api/{app,auth,sessions,runs,events,errors}.py`、`frontend/`、`tests/test_api_runs.py`、`tests/test_user_isolation.py`、`tests/test_sse_reconnect.py`。
- **6. 开发顺序**：① P1-A 跑绿 `test_runtime.py` → `test_tracing.py` → `test_graph.py` 并核对 `q01-replay.json` 与 `q01-graph.json`；② `models.py` 增异步流式与分片拼装；③ 起 PG + Alembic 首次迁移（含 `users` 与 `owner_id`）+ `runs.py`；④ 实现 FastAPI 路由、多用户登录/邀请开通与 SSE；⑤ 搭 Vue 3 前端先通 `replay` 再验 `live`。
- **7. 测试与验收**：
  - P1-A：原 **55 项离线测试全绿**；Q01 两路径 4 条消息与数值（D 第 5 页表 2 MSE=0.375）对齐；越权 `handler` 零调用；空检索 `succeeded`；超时透传原异常。
  - P1-B：新增流式分片拼装、同键幂等复用、同键异参 `409`、未登录 `401`、**跨用户读取他人 session/run 返回 `404/403`**、同会话并发提交拦截 `409`、工具调用后续片缺 id、交错片、截流零分派、进程重启无僵死 Run、SSE 重复投递后重建文本与快照一致、页面刷新不重发 Run、危险 `<script>` Markdown 过滤测试全部通过。

---

### Phase 2 · 多源文献检索、两步入库与 2核4G 混合 RAG

- **1. 知识点**：PyMuPDF 版面/页码/坐标/表格解析、PDF 两步暂存入库与 SHA-256 去重、参考文献区提取（`bib_` 未读线索）、多源学术 API 并发与错误隔离、Query Rewrite（中文提问转精准英文检索词）、云端 Embedding + Qdrant Dense + BM25 + RRF 排名融合、**ONNX Runtime 本地纯英文 MiniLM 无损 512t 滑窗重排**、循环补查（≤2 轮）与同值错列校验。
- **2. 优先阅读源码**：`REFERENCES.md` §2「Phase 2」（ResearchClaw `papers/{ingestion,connectors}.py`、`knowledge/{rag_retrieval,cpu_models,neural_models}.py`、`experiments/evidence_design.py`；旁读 PaperQA `docs.py`）。
- **3. 关键模块**：
  - `literature/sources.py` & `staging.py`：并发查询 arXiv / OpenAlex / OpenReview / DBLP / Semantic Scholar / Crossref（按可用性开启），下载 PDF 先进 `staged` 暂存区，经确认再发布入库并支持版本回滚。
  - `literature/ingest.py`：轻量 PyMuPDF 解析页码、`bbox`、表格与参考文献条目（`node_type="bibliography"`），提供 `get_paper_references` 工具。
  - `literature/retrieve.py`：Agent 先将查询改写为英文学术词 → 强制服务端项目与 `allowed_papers` 过滤 → BM25 + 云端 Embedding（Qdrant）双路召回 → RRF → 回 PG 取父子原文与表头 → **本地 ONNX `ms-marco-MiniLM-L6-v2` 无损滑窗打分（`balanced` 纯排名融合）**；Qdrant 故障时显式降级 BM25。
  - `literature/evidence.py`：核对引用 ID、原文匹配、表格模型列×步长×指标归属，识别 Q02/Q08 同值错列与 `partial` 状态；图升级加入 `validate` 与最多 2 轮定向补查。
  - `frontend/src/pages/Papers.vue`：多源搜索、暂存区审核入库、版本/回滚管理、参考文献线索与点击引用定位原页。
- **4. 数据流**：
  - 入库：`多源检索/本地上传 → staged 暂存 → 人工确认 → PyMuPDF → PG(PaperVersion/Chunk) → 云端 Embedding → Qdrant + BM25`。
  - 问答：`中文提问 → Query Rewrite(英文) → 授权过滤双路召回 → RRF → 回 PG → 本地 ONNX MiniLM 滑窗重排 → validate 行列核验 → [缺证且 round<2 ? 定向补查 : answer]`。
- **5. 新增/修改文件**：
  - 新增：`chronoforge/literature/{sources,staging,ingest,retrieve,reranker_onnx,evidence,references}.py`、`chronoforge/api/papers.py`、`chronoforge/storage/qdrant.py`、`alembic/versions/0002_papers_staging_chunks.py`、`frontend/src/pages/Papers.vue`、`tests/test_ingest.py`、`tests/test_reranker_onnx.py`、`tests/test_evidence.py`、`evals/retrieval_eval.py`。
  - 修改：`compose.yaml`（加 Qdrant + 内存上限）、`chronoforge/graph.py`、`chronoforge/runtime.py`、`frontend/src/pages/Chat.vue`。
- **6. 开发顺序**：① 落地暂存区、PyMuPDF 入库与参考文献提取，导入 D（2205.13504v3）与 P（2211.14730v2）；② 跑通 BM25 基线 → 云端 Embedding + Qdrant Dense → RRF → 本地 ONNX MiniLM 无损滑窗重排；③ 实现 `evidence.py` 行列核验与图补查循环；④ 接多源搜索 API、`Papers.vue` 与原文定位；⑤ 运行 `evals/retrieval_eval.py`。
- **拆成三个可独立验收的增量**。P2a 仅上传两篇 PDF，BM25 与人工表格定位跑通。P2b 加 Dense、RRF、重排和中英文改写消融，评估收益及代价。P2c 先接一个外部源，其余逐项验证限流和全文可用性。P4 前将重排和解析放到有界执行池，CPU 并发先设 1，验证长 PDF 不阻断 SSE。
- **7. 测试与验收**：
  - 重复入库不增 Chunk；暂存未发布论文不得进入默认检索；`get_paper_references` 返回的 `bib_` 条目必须标为未读线索不可冒充正文结论；ONNX MiniLM 对超 512 token 文本无损滑窗测试通过且进程峰值内存满足 2c4g 预算。
  - 固定两篇 PDF 版本，输出 BM25 / Dense / RRF / RRF+ONNX MiniLM 四种策略在 Q01–Q10 的 Top-5 来源覆盖率、正确行列命中与 P50/P95 耗时；全 12 题验收中 Q02 同值错列必拦截、Q08 保留 4 条独立事实、Q11/Q12 准确标 `partial`。

---

### Phase 3 · 科研交互层、动态工作流、研究记忆与检查点恢复

- **1. 知识点**：研究模式与动态意图路由、LangGraph `Send` 多论文并行归并、`PostgresSaver` Checkpointer 与 `interrupt()`/`Command(resume)`、Token 预算与工具大输出外置、会话历史 BM25 检索、Skills 目录先行 + SHA-256 绑定、DOCX/MD/PDF 私有文档解析隔离、项目记忆乐观锁、会话分支与自动标题、按需只读 MCP。
- **2. 优先阅读源码**：`REFERENCES.md` §2「Phase 3」（ResearchClaw `single_agent.py` `RESEARCH_MODES`/`validate`/`resume`/`PostgresSaver`、`context.py`、`history_retrieval.py`、`skills/{loader,runtime}.py`、`backend/{conversation,research_context,main}.py` 会话分支/归档/自动标题/私有文档库、`integrations/paper_mcp.py`；旁读 DeerFlow、learn-claude-code、Deep Agents）。
- **3. 关键模块**：
  - `graph/{router,literature}.py`：支持 6 种显式研究模式 + 自动意图路由 + 多论文 `Send` 并行取证与确定性归并。
  - `runtime/{context,skills,mcp_client}.py`：精确 Token 预算、大输出外置 Artifact 句柄、长对话 BM25 历史检索、`skills/` 按需加载与哈希绑定；按需接入 1 个只读 MCP。
  - `context_docs/`：上传导师长文档（DOCX/MD/TXT/文本 PDF，限 20 MiB / 1000 页 / DOCX 解压 ≤80 MiB），自动切片与独立搜索，强制 `paper_evidence = False`。
  - `memory/service.py`：7 类项目级结构化记忆（`proposed → confirmed → superseded / revoked`，`expected_revision` 冲突返回 `409`）与跨会话用户偏好。
  - 会话交互增强：会话分支（`POST /sessions/{s}/branch` 继承消息快照与来源关系）、归档（`archived`）、模型自动标题建议（`suggest-title` 不覆盖手工命名）、二次确认删除会话且保留已入库知识。
  - 持久化恢复：`PostgresSaver` 检查点 + `Approval` 表 + `POST /runs/{r}/recover`，先用提案确认（如 PDF 发布入库/重要记忆确认）演练重启恢复。
  - `frontend/`：新增 `Project.vue`、`Memory.vue`（含导师私有文档上传区与会话分支/归档侧边栏），按需引入 Pinia。
- **4. 数据流**：`新会话/分支会话提问 → ContextManager 装配 confirmed 项目记忆 + 导师私有文档(标非论文) + BM25 历史 + 近期轮次 → router 按模式路由 → [多论文 Send 并行取证] → validate → writer 分区输出(论文事实 / 导师背景 / 研究提案) → interrupt() 审批确认记忆或入库 → 重启后 Command(resume) 完成`。
- **5. 新增/修改文件**：
  - 新增：`chronoforge/graph/{__init__,state,router,literature}.py`、`chronoforge/runtime/{__init__,registry,policy,executor,context,skills,mcp_client}.py`、`chronoforge/context_docs/{extract,service}.py`、`chronoforge/memory/{models,service}.py`、`chronoforge/api/{projects,context_docs,memories,approvals}.py`、`skills/literature-compare/{SKILL.md,manifest.json}`、`alembic/versions/0003_context_docs_memories_sessions_ext.py`、`frontend/src/pages/{Project,Memory}.vue`、`tests/test_workflow.py`、`tests/test_context_docs.py`、`tests/test_memory.py`。
  - 修改：`chronoforge/runs.py`、`chronoforge/api/sessions.py`、删除已拆包的旧 `runtime.py`/`graph.py`。
- **6. 开发顺序**：① 拆出 `graph/router.py` 与并行 `Send`；② 实现 `runtime/context.py`（Token 预算 + 外置 + 历史 BM25）与 `runtime/skills.py`；③ 落地导师长文档库 `context_docs/` 与项目记忆 `memory/`；④ 补齐会话分支、归档、自动标题与安全删会话；⑤ 接入 `PostgresSaver` + `interrupt()` 审批与恢复接口；⑥ 按需补 1 个只读 MCP。
- **7. 测试与验收**：
  - `tests/test_workflow.py`：固定模型回放时交换并行分支完成顺序，事实集合与来源排序一致。实际模型按证据与约束判分；大工具输出外置后仍保留成对 `assistant/tool` ID。
  - `tests/test_context_docs.py`：DOCX/MD/PDF 导师文档上传去重、超限拒绝（413/422），且其片段**永不**被 `Validator` 接受为论文科学引用。
  - `tests/test_memory.py`：跨会话正确召回已确认决策与来源，`revoked`/`superseded`/其他项目记忆零泄露；并发修订返回 `409`；删除会话后已入库论文完好保留；服务重启后按原 `thread_id` + `Command(resume)` 恢复审批，拒绝零副作用。

---

### Phase 4 · Redis Streams 与轻量时序研究

**阶段目标**。在 MacBook Air 用 Compose 启动 PG、Redis 7 与单 Worker，完成下面三次演练。部署到 2 核 4 GB 时复用相同协议。每一步记录输入、命令输出、数据库状态、事件和故障复盘。使用真实 Redis 做集成验收，模型可用离线替身。

#### 4A · 把一篇 PDF 送到 Worker

- **学习与源码**。先看 [Redis Streams 阅读路线](REFERENCES.md) 和 ResearchClaw `DurableQueue.ensure_group / _consume / _deliver`，掌握消息 ID、消费组、阻塞读取、待确认列表（PEL）与确认。
- **实现顺序**。① 先在 `0004_tasks.py` 建最小任务表和业务唯一键，在 `compose.yaml` 增加 Redis 7 与单 Worker，更新 `pyproject.toml` 和 `uv.lock` 的 Redis 客户端。② 实现 `chronoforge/storage/redis_streams.py`，用 `XGROUP CREATE cf:tasks cf-workers 0 MKSTREAM` 初始化，已有组正常复用。③ 在 `chronoforge/experiments/worker.py` 复用 P2 已确认入库的 PDF 解析服务，先用离线小文件，CPU 并发设为 1。
- **链路**。PG 建 task → `XADD` 发送 task_id → `XREADGROUP GROUP cf-workers w1 COUNT 1 BLOCK 1000 STREAMS cf:tasks >` → 查库授权与领取 → 解析并提交结果 → `XACK`。此步先观察投递，4B 补齐提交后发布失败的恢复。
- **验收**。`tests/test_streams.py` 在读取后、确认前暂停，检查 `XPENDING cf:tasks cf-workers` 从 0 到 1 再回 0。确认后观察 `XLEN`，解释确认与删除的区别。刷新前端不新增任务，SSE 能读回入库结果。

#### 4B · 模拟丢消息与 Worker 崩溃

- **学习与源码**。读 `B/store.py:create_run`、`B/main.py:chat` 和 `B/durable.py:admit / publish / repair / claim / heartbeat / guard`。理解至少一次投递、幂等写入，以及 Redis 消息所有权和 PG 执行租约的区别。
- **实现顺序**。① 在 `alembic/versions/0005_outbox.py` 增加 attempt、租约与 Outbox。② `chronoforge/experiments/durable.py` 实现事务提交、发布、限次退避和补发，接入 `runs.py` 的 TaskDispatcher。③ `api/tasks.py` 提供查询、取消、显式恢复和日志，按架构 §5.3 处理待确认消息。
- **链路**。PG 同事务登记任务与 Outbox → 202 → 发布器 XADD → 消费者条件领取 → 续约 → 校验 token 并提交结果事件 → XACK。用第二个消费者 w2 和 `XAUTOCLAIM` 接管空闲消息，沿返回游标继续扫描，回查 PG 后决定能否执行。
- **验收**。在 `tests/test_durable_streams.py` 使用独立测试实例和短租约，分别验证下表。保留 XPENDING、XINFO GROUPS、task_id、attempt、结果摘要和最终事件数。

| 注入故障 | 必须观察到的结果 |
|---|---|
| Redis 不可用，或发布后消息丢失 | PG 任务仍可查，恢复后补发 queued，重复消息只产生一份有效结果 |
| w1 读取后、领取前退出 | w2 接管待确认消息并领取 queued，完成后 PEL 清空 |
| w1 仍在续约，消息已空闲 | w2 不执行第二次。旧租约失效后阻止迟到写入，未知副作用转人工核对 |
| 已提交结果但尚未确认即退出 | w2 查到终态，只确认消息，产物、计费调用和终态事件不增加 |
| 取消与完成竞争、审批后重启 | 只保留一个合法终态，恢复使用原任务，不重复执行付费调用 |

#### 4C · 让相同队列处理真实的 CPU 任务

- **学习与源码**。读 TSFLab `split_borders`、TimeSeriesGym 的提交校验和 ResearchClaw `refine_study`，掌握时间切分、预测对齐和独立评分。
- **实现顺序**。① `timeseries/{datasets,protocol,baselines,metrics,slices}.py` 做缺失、异常和污染段分析，以及 Repeat、固定窗口移动平均。② `experiments/{plans,records,handoff}.py`、`api/{datasets,experiments}.py` 和 `0006_experiments.py` 登记方案、产物与评分。③ 复用 4B 队列，按需导出 Markdown/JSON 协议或导入已有 CSV。④ 接 `Datasets.vue`、`Plans.vue`、`Results.vue` 和 `TimeSeriesChart.vue`。新颖性和双级 Critic 在基础对照跑通后接入，先用离线固定提案验收。
- **链路**。固定数据与起点 → 审批 → 两个白名单 CPU 方法分别预测 → 独立评分 → 对比误差和残差 → P5 反馈。方案导出和文件导入均为旁路。
- **验收**。`tests/test_ts_protocol.py` 用训练序列 [2,4,3,5,8,6] 和测试序列 [9,7] 检查 Repeat 预测 [6,6]、MAE 2、MSE 5。窗口 3 的移动平均首个预测为 19/3。再用一份小型授权序列运行两组对照，保证同一批可评分键、结果可复算。`tests/test_scoring.py` 覆盖错位、重复、缺键、非有限值、无真值及 MASE 分母为零。篡改上传的 y_true 不得影响结果。全程无需外部训练、专用权重或付费模型。

---

### Phase 5 · 基于 CPU 对照结果的科研假设反馈闭环

- **1. 知识点**：可证伪研究假设建模、同协议对照定量判定、失败案例驱动的单变量迭代设计、实验结果与项目长期记忆的双向溯源、预算与轮次终止控制。
- **2. 优先阅读源码**：`REFERENCES.md` §2「Phase 5」（ResearchClaw `experiments/study_workflow.py`；旁读 RD-Agent `rd_loop.py` 的失败负反馈设计）。
- **3. 关键模块**：
  - `graph/feedback.py` & `experiments/hypothesis.py`：读取 `Hypothesis` + 同协议下通过 `IndependentScorer` 核验的对照组/实验组指标 + 残差切片（高误差步长、污染段失败样本）→ 严格判定 `supported | refuted | inconclusive` → 区分“格式/数据质检失败”与“假设未被结果支持”。
  - 迭代交接与记忆沉淀：自动生成待确认的 `proposed` 项目记忆（结论、失败方向与原因），若未触发终止条件则产出**仅改变单一因素**的下一轮 `ExperimentPlan`（绑定 `parent_exp_id`）经审查与人工审批后重新入队，可选导出 `coding_handoff`。
- **4. 数据流**：`Hypothesis 登记 → 本地 CPU 对照实验通过 IndependentScorer → feedback 节点分析指标与失败切片 → 更新 Hypothesis 状态 + 生成 proposed Memory → [未达上限且需下轮 ? 单变量改动方案 + Critic + 审批 + 新 CPU 任务 : 生成带引用综合报告]`。
- **5. 新增/修改文件**：
  - 新增：`chronoforge/experiments/hypothesis.py`、`chronoforge/graph/feedback.py`、`alembic/versions/0007_hypotheses_lineage.py`、`tests/test_feedback_loop.py`。
  - 修改：`chronoforge/memory/service.py`、`chronoforge/api/experiments.py`、`frontend/src/pages/Results.vue`（假设追踪与实验血缘树）。
- **判定规则**。预先冻结主要指标、改进方向、阈值、最少重复数、配对单位及不确定性算法。以误差降低为例，按同序列同起点计算对照减实验，按序列或时间块做配对区间估计，禁止把重叠窗口视作独立重复。下界超过改进阈值才支持，达到预登记反证条件才反驳，其他情况或缺协议审查记录均为 inconclusive。只看验证集迭代，预算耗尽、无新方案或用户拒绝均停止。
- **6. 开发顺序**：① 建 `Hypothesis` 与实验血缘表；② 实现确定性残差切片摘要工具；③ 实现 `graph/feedback.py` 判定与下一轮单变量交接生成；④ 打通实测结论 → `proposed` 记忆 → 综合报告数值溯源核验。
- **7. 测试与验收**：
  - `tests/test_feedback_loop.py`：协议不一致拒绝下结论；指标未达阈值正确判 `refuted`/`inconclusive` 并记录失败方向；人工拒绝或达迭代上限立刻停止；综合报告中的每一个实验数字均可机械反查到 `exp_id` 与 `metric_id`。

---

### Phase 6 · 多用户配额、故障恢复、系统评测与 2核4G 生产部署

- **1. 知识点**：多用户隔离压测与日配额防刷、Redis/Qdrant/API/Worker 故障注入与恢复测试、9 维可复现评测套件、2核4G 容器内存限额与 PostgreSQL/Qdrant/Redis 调优、Caddy/Nginx HTTPS 反向代理与数据备份。
- **2. 优先阅读源码**：`REFERENCES.md` §2「Phase 6」（ResearchClaw `deploy/compose.production.yaml` 镜像固定与健康检查、`backend/accounts.py` 轻量配额与角色策略；旁读 TimeSeriesGym 独立评分防作弊思路、Langfuse `observations.ts`）。
- **3. 关键模块**：简单用户日配额与管理员账号管理接口、`evals/` 完整回归评测套件、`tests/fault/` 故障注入与跨用户隔离压测套件、`deploy/` 2核4G Compose（PG + Qdrant + Redis 128MB + API + Worker + Frontend + Caddy HTTPS，全配 `mem_limit`）。
- **4. 数据流**：`evals/run_suite.py → 固定模型/语料/预测样本快照 → 运行全套 9 维评测与并发隔离校验 → 生成 scorecard.json 与对比报告`。
- **5. 新增/修改文件**：
  - 新增：`evals/{run_suite,rag_bench,citation_bench,tool_bench,memory_bench,scoring_bench,recovery_bench}.py`、`tests/fault/{test_crash_recovery,test_multiuser_concurrency}.py`、`deploy/{Dockerfile.backend,Dockerfile.frontend,compose.yaml,Caddyfile}`。
  - 修改：`chronoforge/api/auth.py`（补齐日配额检查）、`chronoforge/tracing.py`、`README.md`（补充 2核4G 部署手册、实测内存占用、评测基线与已知限制）。
- **6. 开发顺序**：① 补齐用户每日请求/Token 简单配额与管理员开通接口；② 补全故障注入测试（Qdrant 停服降级 BM25、Redis 断连 Outbox 补发、Worker 租约过期、API 重启恢复、多用户并发跨权访问 0 泄露）；③ 搭建独立于 `10-day-lab` 的 `evals/` 题集并跑出基线；④ 在 2核4G 环境实测压载与内存峰值并完善部署备份脚本。
- **7. 测试与验收**：
  - 2核4G 实机 `docker compose up` 一键拉起（PG + Qdrant + Redis 128MB + API + Worker + Caddy），空闲/常规使用整机常驻内存 ≤ 2.2 GB、多用户并发提交能通过 Redis Streams 平滑排队且无 OOM、跨用户越权隔离 100% 拦截。
  - 全部 `pytest` 全绿；`evals/run_suite.py` 输出带模型版本、语料哈希、延迟与 Token 成本的完整评测报告；如需与 ResearchClaw 横向对比，须在同一模型、同一论文库与同一预算下实测并公开记录结果。

---

### Phase 7 · 精简按需扩展（仅在 P6 后出现明确需求时评估）

已明确**不再计划**在 2核4G 上建设重型训练集群、MLflow 或 Docker 自动改码沙箱；仅保留三项低入侵可选扩展：
1. **云端高精度 PDF/公式解析 API 适配器**：当 PyMuPDF 难以处理极复杂双栏/密集公式论文时，按单篇触发云端解析服务（先核对文档外发授权）。
2. **多 Subagent 上下文隔离**：仅当单主图 + `Send` 无法容纳超大规模跨十余篇论文综述时按需引入只读子 Agent。
3. **Langfuse 单向观测导出器**：仅当需要在线 Prompt/Trace 可视化看板时作为 `TraceSink` 可选插件接入。

每次只试一个扩展。先读上游 ingestion.py、ContextBuilder 或 Langfuse ObservationSchema 中对应的一处，学习版面定位、子图状态隔离或 span 映射。在 `literature/cloud_parser.py`、`graph/readers.py` 或 `tracing.py` 中按需增加一个适配器。按“固定失败用例 → 开关分流 → 回归评测 → 回退演练”验证。仅在定位准确率、证据覆盖或故障定位耗时有实测改善，且授权、成本和资源限制通过时保留。


---

## 5. 测试方案、评测体系与可观测性选型

### 5.1 分层 `pytest` 测试策略

| 测试层级 | 覆盖范围 | 依赖要求 | 运行频率 |
|---|---|---|---|
| 单元测试 | `test_config`, `test_runtime`, `test_tracing`, `test_reranker_onnx`, `test_ts_protocol` | 100% 离线，零网络/零付费 | 每次改动必跑 |
| 集成测试 | `test_api_runs`, `test_user_isolation`, `test_ingest`, `test_context_docs`, `test_memory`, `test_streams`, `test_durable_streams` | 本地测试 PostgreSQL / Qdrant / Redis | 每次提交前必跑 |
| 工作流回归 | `test_graph`, `test_workflow`, `test_critic_handoff`, `test_feedback_loop` | 确定性替身模型 + 固定快照 | 每阶段合并前必跑 |
| 故障与安全 | `test_sse_reconnect`, `tests/fault/{test_crash_recovery,test_multiuser_concurrency}.py` | 模拟断线、重启、Redis/Qdrant 降级、租约过期、跨用户越权、XSS、超限上传 | P1-B 起每阶段递增 |

### 5.2 可重复量化评测矩阵（`evals/`）

`docs/10-day-lab/cases.jsonl` 仅作开发练习烟雾检查；正式评测在 `evals/` 使用独立未调优论文与时序样本，覆盖全部 9 项核心能力：

| 评测维度 | 核心量化指标 | 验证要点 | 引入阶段 |
|---|---|---|---|
| 1. RAG 检索准确性 | Top-5 `(paper, page)` 覆盖率、Recall@5、MRR、表格行列命中率、ONNX MiniLM 重排 P95 耗时 | 固定语料横向对比 BM25 / Dense / RRF / RRF+ONNX MiniLM | P2 |
| 2. 论文引用正确性 | 引用 ID 有效率（100%）、原文匹配率、同值错列拦截率、缺证 `partial` 准确率、导师私有文档与 `bib_` 零混充率 | 自动化核对 + Q02/Q08 类反例 + 人工抽查 | P2 / P3 |
| 3. 工具选择与参数准确性 | 工具命中率、Schema 一次通过率、越权拦截率（100%） | 覆盖合法查询、缺参、伪造 scope、越界论文 | P1 / P3 |
| 4. Agent 任务完成率 | 6 种研究模式端到端通过率、预算内完成率 | 单篇深读、跨篇对比、方案审查、交接生成、结果分析 | P3 / P4 |
| 5. 长期记忆与背景召回 | 跨会话决策召回率、导师私有文档召回率、过期/撤销/跨项目污染率（0%） | 多会话连续脚本 + 乐观锁冲突验证 | P3 |
| 6. 质检与独立评分可靠性 | CPU 基线核验成功数 / 已接收的合法基线任务数、合法预测文件评分一次成功率、已知协议违规、NaN、缺键、错误格式在固定反例集的拦截率（目标 100%） | 覆盖合成小序列、正常回传 CSV/Parquet 与恶意构造反例 | P4 |
| 7. 指标与报告一致性 | 报告实验数值与 PG `MetricRecord` 逐项一致率（100%） | 机械回查每个数值对应的 `exp_id` 与 `metric_id` | P4 / P5 |
| 8. 并发、隔离与任务恢复 | 审批重启恢复成功率、崩溃重入零重复提交率、Redis 断连 Outbox 补发率、过期租约写拦截率、跨用户隔离零泄露率、SSE 断线零丢事件率 | 进程强杀、Redis 停服与多用户并发越权故障注入 | P1 / P3 / P4 / P6 |
| 9. Token、延迟、内存与成本 | 任务平均 Token、端到端 P50/P95 延迟、估算成本、**2核4G 常驻与峰值内存** | 由 `TraceSink` 采集并附带服务器内存观测 | P1 / P6 |

评测口径按题等权。来源覆盖率为每题前五条命中的不同目标论文页数除以该题目标页数，再求平均。无目标页的反例单报拒答与部分回答准确率。引用正确率按受支持主张数 / 带引用主张数计算，另报应引主张的覆盖率，分母为零标 N/A。100% 和 0% 是指定用例上的验收目标。保存题集哈希、运行命令、代码版本、随机种子、模型及费率、提示版本、调用预算、逐题结果和失败样本。对照 ResearchClaw 只比较共同支持任务，独有能力单列，不填推测成绩。

### 5.3 可观测性选型（防重复建设）
- **P1–P6 默认**：统一使用轻量 `TraceSink`（脱敏元数据落 PG/JSONL）+ PG 实验质检表，零额外重型监控容器开销。
- **P7 按需**：若确需集中可视化看板，仅通过 `TraceSink` 薄适配器接入 **Langfuse**，不自建或同时维护 MLflow 与两套追踪系统。

---

## 6. 当前问题、架构风险、待确认事项与解决建议

### 6.1 当前仓库已发现的问题

| 编号 | 现象与定位 | 影响 | 解决建议 |
|---|---|---|---|
| I-1 | `runtime.py`、`tracing.py`、`graph.py` 有 25 项 `NotImplementedError` 失败测试 | 核心工具治理与图基线未闭环 | P1-A 第一优先全部跑绿（55/55） |
| I-2 | 仓库尚无 Git 初始提交 | 缺乏基线快照 | 规划确认后打首个干净 commit（核查忽略 `.env` 与 `artifacts/`） |
| I-3 | `models.py` 的 `live_chat` 为同步非流式实现，且强制 `tool_choice="required"`、`parallel_tool_calls=false` | 无法直接服务 FastAPI 异步 SSE 流式对话 | P1-B 保留 `live_chat` 供 CLI 对照，新增基于 `httpx.AsyncClient` 的流式 `AsyncModelAdapter` |

### 6.2 核心架构与 2核4G 部署风险

| 风险类别 | 具体风险描述 | 缓解措施 |
|---|---|---|
| 2核4G 内存溢出与 CPU 拥堵 | 误装重型 `torch`/Docling、未设容器内存上限，或多人并发重排/入库抢爆 2 核 CPU 导致 OOM/卡死 | 严禁装 `torch` 与本地 Docling；Cross-Encoder 走 `onnxruntime` 纯英文 MiniLM；Compose 为 PG/Qdrant/Redis(`128mb`)/Backend/Worker 设 `mem_limit`；Worker 初始设置 2 个 I/O 并发槽、1 个 CPU 槽，其余在 Redis Streams 排队 |
| PDF 表格错位 | PyMuPDF 直接解析双栏大表可能发生行列错位 | 保留 `bbox`、表头路径与 `manual_verified` 核校位；必要时在 P7 对少数极复杂 PDF 按需接入云端版面解析 API |
| 导师背景/参考文献污染科学结论 | 模型把导师主观观点或未读参考文献当成已证实论文结果引用 | 导师文档强制标 `paper_evidence=False`，参考文献强制加 `bib_` 前缀；`Validator` 机械拒绝任何非正文 chunk 作为科学事实引用 |
| 公网多用户越权与刷额度 | 开放注册或某接口漏查 `owner_id` 导致数据泄露或云端 LLM 额度被刷爆 | 仅支持管理员开通或邀请码注册；P1-B 起全链路（PG/Qdrant/Artifact/Checkpointer）强校验 `owner_id`；加单会话单活跃 Run 锁、每日配额、写请求同源 Origin 校验与 Caddy HTTPS |
| 评分口径漂移 | 导入预测时可能存在错位或重复缩放 | 按冻结协议校验时间键和原始量纲，无可信真值不参与排名 |

### 6.3 进入对应阶段前需核准的事项

1. **云端 LLM 与 Embedding API 服务商（P1-B / P2 前置）**：确认实际使用的兼容网关是否同时提供 Chat Completions 流式 `tool_calls` 与 `/embeddings` 接口（决定 `AsyncModelAdapter` 与云端 Embedding 客户端配置）。
2. **可选文件导入**。采用架构 §5.1.1 的预测列约定，先支持 CSV，按需求补充 Parquet。
3. **数据许可与外发**。在首次接云模型前核对项目资料可发范围，测试导师文档与派生摘要不进入未授权请求。
4. **资源容量**。固定语料规模和请求集，分别测冷启动、空闲、双用户对话叠加 PDF 入库、重排和评分排队的整机内存、CPU、首事件 P95、队列等待与 OOM 次数。P2 起每引入一个服务即复测，超限先降低并发或退回 RRF。P6 从空环境恢复 PG 与文件备份，重建索引并抽查引用、任务和指标。
5. **小型验证集**。确认一份 CPU 可处理的序列快照、独立真值与使用范围，开发期可先用固定合成数据。
