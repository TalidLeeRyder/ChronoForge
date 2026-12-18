# ChronoForge 项目架构设计

本文是 ChronoForge 的**目标架构与接口单一事实源**，负责定义系统定位、2核4G 部署约束、技术栈选型、模块边界、数据所有权、核心数据结构、API 与状态机。当前仓库基线、目录演进、分阶段排期、测试评测与风险登记见 [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md)；开源参考映射与源码学习路线见 [REFERENCES.md](REFERENCES.md)。

> 当前已实现 Phase 1–3 的主要工作流，见[实施记录](IMPLEMENTATION_PLAN.md)和[启动说明](../README.md)。运行版本使用可注销的 Cookie 会话、单进程任务调度、PostgreSQL 检查点及可选本地 CPU 向量模型。以下 Redis Streams、独立评分等内容属于后续目标。

---

## 1. 项目定位、部署约束与功能边界

**项目定位**：ChronoForge 是面向时间序列数据研究、可长期自托管于 **2核4G 云服务器**的工程级科研智能助手与工作台（Time-Series Research Agent）。研究者应能从报告中的任意一个数值或结论，回溯到论文原页（含表格行列定位）或一次可复算的真实预测结果，再据此判断该证据是否支持当前研究假设。

**运行边界**。在 MacBook Air 开发，在 2 核 4 GB 云服务器部署。模型生成与向量化使用经授权的远程 API，文献解析、ONNX 重排、数据诊断与评分均使用 CPU。移除依赖 GPU 的训练、推理、远程调度和模型专用适配器。可导出研究方案或导入已有预测文件，这两项均不影响本地完成验收。

**首批验证主线**。选择一份已授权的小型时序数据，比较 Repeat 与固定窗口移动平均在相同预测起点上的误差。用 Redis Streams 调度任务，独立复算指标，查看残差并写入研究记忆。Agent 提出和解释方案，Worker 仅调用已注册的 CPU 函数。

### 功能边界与非目标

| 维度 | ChronoForge 要做的 | 明确不做的（反模式 / 非目标） |
|---|---|---|
| 核心定位 | 证据型科研大脑 + 时序协议设计/交接 + 实测结果独立质检与可视化工作台 | 仅做 PDF 切片问答的普通 RAG；或在 2核4G 上硬塞重型 GPU 训练调度器 |
| 事实与生成 | 论文原文报告、本地/回传实测指标、导师私有背景、研究者判断、待验证假设在数据结构与前端严格分列 | 将模型摘要或导师观点混充论文原始事实，或允许模型编造未运行实验的指标数值 |
| 编排方式 | 单一 LangGraph 主图按意图动态路由，确定性逻辑交由普通节点、工具或后端服务 | 为体现“多 Agent”强行拆出 6 个独立 LLM Agent，或每次问答都强制跑完固定流水线 |
| 部署约束 | 严控 2核4G 内存预算（空闲设计目标 ≤ 1.9 GB，待测）：云端 Embedding + 本地 ONNX 纯英文 MiniLM 重排 + 轻量 PyMuPDF + PostgreSQL 主库 + 轻量 Redis Streams（128MB 限额） | 2核4G 本机加载重型 PyTorch/Docling/大模型训练、自建多后端推理网关或重型企业 RBAC/计费体系 |
| 对标态度 | 吸收 ResearchClaw 及各参考项目设计优点，以可复现评测验证各项可量化指标 | 预设 ChronoForge 已经优于 ResearchClaw 或其他现有开源项目 |

---

## 2. 总体架构、模块依赖与技术栈

### 2.1 总体架构图（面向 2核4G 自托管）

系统以单一 Python 代码包构建，Web API 进程与独立持久化 Worker 进程共享领域与用例层，通过 **PostgreSQL Outbox + Redis Streams** 解耦 HTTP 请求与后台长任务（对话 Run、PDF 入库、数据质量诊断、预测结果独立评分与极轻量 CPU 基线验算）。Redis Streams 是 P4 必做的工程学习内容，首个任务复用 P2 的 PDF 入库。

```mermaid
flowchart LR
    UI["Vue 3 + ECharts 科研工作台"] <-->|"REST / SSE (多用户鉴权)"| API["FastAPI 服务层"]
    API --> APP["应用服务与 Run / 任务管理"]
    APP --> PG[("PostgreSQL 业务事实库")]
    APP -->|"Outbox + 唤醒 ID"| REDIS[("Redis Streams (128MB)")]
    REDIS -->|"消费者组唤醒"| WORKER["持久化 Worker (I/O并发 + CPU限流)"]
    WORKER <-->|"条件领取 / 租约 Fencing"| PG
    WORKER --> GRAPH["LangGraph 研究工作流"]
    GRAPH -->|"Checkpoint"| PG
    GRAPH --> RT["轻量 Agent Runtime"]
    RT --> MODEL["Model Adapter (云端 LLM)"]
    RT --> LIT["文献检索 / 暂存入库 / 证据服务"]
    RT --> CTX["导师私有背景库 (DOCX/MD/PDF)"]
    RT --> MEM["项目结构化记忆服务"]
    RT --> TS["时序质检 / 协议交接 / 独立评分服务"]
    RT -.->|"按需外部工具"| MCP["MCP Client / Server"]
    LIT --> PG
    LIT --> EMB["云端 Embedding API"]
    LIT --> QDR[("Qdrant 向量索引")]
    LIT --> RERANK["本地 ONNX MiniLM 重排器"]
    LIT --> ART[("Artifact 文件存储")]
    CTX --> PG
    MEM --> PG
    TS --> PG
    TS --> ART
    WORKER -->|"CPU 任务"| TS
```

### 2.2 模块分层与依赖方向

依赖方向严格自上而下，禁止反向导入：

1. **展示与接入层**（`frontend/`、`chronoforge/api/`）：负责轻量多用户鉴权（Cookie/JWT + Origin 校验 + 管理员/邀请码开通 + 简单日配额）、全链路 `owner_id + project_id` 归属校验、幂等键检查、SSE 投影与受控 Artifact 下载；不承载科研决策或长耗时计算。
2. **应用用例层**（`chronoforge/runs.py`、`chronoforge/experiments/` 用例服务）：协调会话（含分支、归档、标题建议）、Run 生命周期、审批决策消费、`TaskDispatcher`（P1–P3 进程内异步，P4 切至 Redis Streams + Outbox 持久化 Worker）与事务边界。
3. **编排与运行时层**（`chronoforge/graph/`、`chronoforge/runtime/`、`chronoforge/tracing.py`）：`graph/` 负责研究模式与意图路由、循环补查、多论文并行、双级方案审查、审批中断与恢复；`runtime/` 负责模型适配、工具注册、策略授权、超时执行、上下文预算、Skills 加载与轻量追踪。
4. **领域服务层**（`chronoforge/literature/`、`chronoforge/context_docs/`、`chronoforge/memory/`、`chronoforge/timeseries/`）：封装文献检索与证据核验、导师私有长文档切片检索、项目记忆版本控制、时序质量诊断/防泄漏协议/独立评分。**领域代码严禁导入 FastAPI、LangGraph 或 LLM 客户端**。
5. **基础设施适配层**（`chronoforge/storage/`）：封装 PostgreSQL ORM/仓储、Qdrant 索引读写、本地不可变 Artifact 存储与 Redis Streams Outbox 适配。

### 2.3 技术栈选型、职责与引入阶段（含 2核4G 内存预算）

> **2核4G 整机内存预算参考**：OS + Docker（~400 MB）+ PostgreSQL 调优配置（`shared_buffers=256MB`，~300 MB）+ Qdrant 小规模论文库（~400 MB）+ Redis 7 Alpine（`maxmemory 128mb`，实占 ~30–50 MB）+ FastAPI/Worker + Vue 静态资源 + ONNX Runtime MiniLM（~450–500 MB）按列项相加约 **1580–1650 MB**。估算未计模型多进程副本、索引构建、数据库连接、文件缓存及并发峰值。空闲目标 1.9 GB，常规负载验收上限 2.2 GB，峰值另测。Redis maxmemory 与容器内存上限分开配置，为 AOF 和进程开销留余量。

| 技术组件 | 职责 | 选型理由 | 引入阶段 |
|---|---|---|---|
| Python >=3.12、`uv`、Pydantic 2、`dataclass`、`httpx`、`python-dotenv`、`pytest` | 核心语言、依赖锁、边界强校验、异步 HTTP、离线测试 | 保留仓库已有锁文件与测试基线；Pydantic 2 同时生成工具 Schema 与严格校验 | 已有（P0） |
| LangGraph (`1.2.16`) | `StateGraph`、条件边、循环、Reducer、`Send` 并行、`Subgraph`、Checkpointer、`interrupt` | 复用成熟图状态合并、持久化检查点与人工中断语义，不重复造控制面 | 已有（P1 固定图；P2 循环；P3 Checkpointer/interrupt/并行） |
| FastAPI、Uvicorn、`asyncio`、REST、SSE、轻量多用户 JWT/Cookie 鉴权 | 异步 Web API、单向 SSE 事件推送、多用户隔离与公网基础防刷 | 与 Pydantic 2 原生契合；从 P1-B 落 `users` 表与全链路 `owner_id` 隔离，避免后期全库返工；采用管理员开通/邀请码 + 简单日配额，避免重型企业 RBAC | P1-B（配额与压测 P6） |
| PostgreSQL 16、SQLAlchemy、Alembic | 唯一业务事实库、事务一致、唯一键去重、Outbox 与租约表、模式迁移、LangGraph Checkpointer 表 | 关系事务保证用户隔离、单会话单活跃 Run 锁、审批消费、任务租约与事件序号强一致 | P1-B |
| Redis 7 Alpine（Redis Streams + AOF，`maxmemory 128mb`） | 持久任务唤醒队列、消费组削峰填谷、Web 与长任务彻底解耦 | 仅传递 `run_id` / `task_id` 唤醒 ID（内存仅 ~30–50 MB），配合 PG Outbox 与租约 Fencing 实现可靠投递与并发排队；不作为状态真相 | P4（P1–P3 预留 `TaskDispatcher` 接口） |
| Vue 3、TypeScript、Vite、Vue Router、安全 Markdown（禁原始 HTML + DOMPurify） | 科研工作台单页应用、类型化 SSE 消费、URL 状态恢复、防 XSS 渲染 | 保留既定前端栈；P1 用组件状态，P3 跨页共享活动 Run/项目时按需引入 Pinia | P1-B（Pinia P3 按需） |
| PyMuPDF、BM25、**云端 Embedding API**、Qdrant、RRF、**本地 ONNX 纯英文 MiniLM Cross-Encoder** | 版面/页码/坐标解析、稀疏+稠密召回、RRF 融合、本地 CPU 重排 | 云端 Embedding 免去本地加载向量模型内存；本地用 `onnxruntime` 跑 `cross-encoder/ms-marco-MiniLM-L6-v2`（~90 MB，无损滑窗打分），避免装重型 `torch`/Docling 导致 2c4g OOM | P2 |
| `python-docx` / 标准库 `zipfile` + XML 解析 | 解析导师上传的 DOCX / MD / TXT / 文本 PDF 长观点文档 | 按解压后大小、页数和解析时间限制开销，严格隔离为私有背景而非论文事实 | P3 |
| 本地 Artifact Storage（文件目录 + SHA-256 登记） | 保存 PDF、暂存下载文件、数据集诊断样本、冻结配置合同、回传预测文件、日志与报告 | 大文件不塞进 PG；先写临时文件并算哈希再事务登记为不可变资产，按 `owner_id + project_id` 隔离下载 | P1-B（最小产物）；P2/P4 扩展 |
| ECharts | 原始序列、清洗前后、污染段高亮、多模型预测曲线与残差交互对比 | 前端按需采样展示大数据量曲线，原始全量预测文件支持直接下载 | P4 |
| Docker Compose + Caddy/Nginx | 本地开发与 2核4G 单机部署（HTTPS 反向代理） | 固定 PG/Qdrant/Redis 镜像版本、内存上限（`mem_limit`）与健康检查顺序 | P1-B（PG）；P2 加 Qdrant；P4 加 Redis；P6 全栈 |
| MCP（Model Context Protocol） | 按需接入跨进程外部工具（如隔离只读论文服务） | 仅作外部工具接入方式之一，本地函数直接注册 `ToolSpec` | P3 按需 |
| 轻量 `TraceSink`（P7 按需评估 Langfuse） | 模型/工具调用元数据、耗时、Token 与成本统计 | 初期零重服务依赖；P7 仅在需要专用追踪看板时按单向适配器评估 Langfuse，不部署 MLflow | P1 轻量自研；P7 按需 |

### 2.4 数据所有权与单一事实源

- **PostgreSQL（唯一业务事实源）**：存储用户与角色（`users`：admin / member、日配额）、项目、会话与分支、消息、Run（含 `one_active_run_per_session` 部分唯一索引）、事件流、Outbox/租约任务表、审批记录、论文与暂存记录、原文 Chunk、导师私有文档与切片、项目记忆与版本、数据集画像、冻结实验协议、回传实验记录与独立评分指标。所有读写均强校验 `owner_id + project_id` 归属，客户端传入任意 ID 不自动授权。
- **Artifact Storage（不可变大对象存储）**：`Artifact(id, owner_id, project_id, task_id?, kind, uri, sha256, bytes, producer_version)`。写入遵循“临时文件 → 校验哈希 → 原子移动 → 事务登记”，下载强制校验 `owner_id + project_id` 并拒绝路径穿越与符号链接逃逸。
- **Qdrant（可重建向量索引）**：仅存可重建向量、Chunk 定位键与过滤元数据（`owner_id`、`project_id`、`corpus_version`、`paper_id`、`embedding_key`）。新版本的稀疏、向量索引均校验后，在 PG 原子切换活动 corpus_version。请求固定版本，原文回读再次检查权限，旧引用按原版本定位；删除论文先在 PG 撤销可见性；Qdrant 不可用时显式降级到 BM25 稀疏检索并标注降级状态。
- **Redis（传输唤醒层，非事实源）**：启用 Redis Streams（AOF 持久化 + `maxmemory 128mb` + `noeviction`）后，仅传递 `run_id` / `task_id` 唤醒标识。写入采用“同 PG 事务写 Outbox 行 → 提交后 `XADD` → 后台定时 `repair` 补发未发布及已发布但仍超时 queued 的记录”；消费端收到消息后必须回查 PG 以 `FOR UPDATE` 条件领取并签发租约 token，落库结算后再 `XACK`。首版单消费组才允许清理已确认的条目，禁止裁掉未确认任务。Redis 故障、重复投递或消息丢失均不改变最终状态。

---

## 3. 研究工作流与轻量 Agent Runtime

### 3.1 LangGraph 与自研 Runtime 的职责边界

| 能力域 | 由 LangGraph 提供 | 由 ChronoForge 自己实现 |
|---|---|---|
| 流程控制 | `StateGraph`、条件边、循环、`Send` 并行分支、`Subgraph` 复用 | 研究模式/意图路由、证据缺口判定、查询中译英改写、预算上限控制 |
| 状态与恢复 | State Reducer、`PostgresSaver` Checkpointer、`interrupt()` 与 `Command(resume=...)` | 请求幂等（`Idempotency-Key`）、任务提交幂等键、审批记录持久化与一次性消费 |
| 模型与工具 | 节点内调用载体、图级 Streaming 钩子 | `ModelAdapter`（流式分片与工具调用拼装、离线 Replay）、`ToolRegistry`、`ToolPolicy`（逐论文授权）、`ToolExecutor` |
| 上下文与规范 | — | `ContextManager`（Token 预算、工具大输出外置为 Artifact 句柄、历史 BM25 检索）、`Skills`（目录先行 + SHA-256 绑定） |
| 观测与安全 | — | 脱敏 `TraceSink`、不可信数据隔离与安全错误码映射 |

### 3.2 六大科研职责与研究模式

默认维持**一张研究主图**，前端显式研究模式（`conversation` / `single_paper_review` / `cross_paper_synthesis` / `experiment_design` / `coding_handoff` / `result_analysis`）优先，否则由轻量路由节点按意图动态选择最短路径，不强制走完六步：

| 科研职责 | 实现形态 | 交给 LLM 的判断 | 确定性节点 / 工具 / 服务强制执行 |
|---|---|---|---|
| **Planner** | 可选 LLM 节点 + 规则门禁 | 复杂跨论文综述或实验设计拆分目标、子任务、想法新颖性初步归类 | 简单单篇或状态查询直接跳过；规则校验子任务数量、无环依赖与预算上限 |
| **Retriever** | 轻量改写节点 + 确定性检索服务 | 将中文研究问题改写为精准英文学术查询词（适配英文论文库与英文 MiniLM） | 强制项目与论文授权过滤、BM25 + 云端 Embedding Dense + RRF + 本地 ONNX MiniLM 无损滑窗重排 |
| **Reader** | 工具驱动阅读节点（多论文可并行 `Send`） | 提取方法、实验设置、局限与参考文献线索 | 原文工具从 PG 回读确切页码、Chunk、表格行列、参考文献条目（`bib_` 标为未读线索） |
| **Validator & Critic** | 确定性核验节点为主 + 方案双级 Critic | 方案设计场景下由 `study_critic` 与独立 `study_final_reviewer` 审查因果对照、公平性与泄漏风险 | 机械核对引用 ID 存在性、原文匹配、表格模型列×步长×指标归属、必填槽位；决定补查（≤2 轮）或终止 |
| **Experiment & Handoff** | LLM 设计/分析节点 + 确定性协议与评分服务 | 提议假设、对照组、生成 `coding_handoff` 合同，并基于已核验结果解释误差与下轮改动 | 校验并冻结 `ExperimentConfig`、触发审批 `interrupt`、执行轻量 CPU 诊断/评分或登记外部预测回传并独立复算指标 |
| **Writer** | LLM 综合节点 + 引用校验器 | 基于已核验论文证据、导师私有背景（单独分区）与实测指标起草报告 | 绑定来源 ID 与指标 ID；交付前复核引用，严禁把导师观点、未读参考文献或未运行方案写成已证实事实 |

### 3.3 图状态与 Runtime 核心接口

#### 图状态 `ResearchState`

```python
class ResearchState(TypedDict):
    run_id: str
    messages: Annotated[list[dict], add]          # P1 已有，严格增量语义
    project_id: str                                # P1-B
    mode: Literal[
        "conversation", "single_paper_review", "cross_paper_synthesis",
        "experiment_design", "coding_handoff", "result_analysis"
    ]                                              # P3
    plan: list[dict]                               # P3 可选子任务
    evidence_ids: Annotated[list[str], dedup_add]  # P2/P3 按 EvidenceLink ID 去重，同块不同表格单元须保留
    context_doc_ids: Annotated[list[str], dedup_add]  # P3 导师私有文档片段（与论文证据隔离）
    gaps: list[str]                                # P2 缺失槽位
    round: int                                     # P2 补查轮次（上限 2）
    budget: dict[str, int | float]                 # P3 model_calls / tool_calls / deadline
    approval_id: str | None                        # P3/P4 挂起审批 ID
    task_ids: Annotated[list[str], dedup_add]      # P4 关联轻量任务/评分单 ID
    answer_status: Literal["complete", "partial", "blocked"]  # P2
```

#### 轻量 Runtime 契约

P1-A 保持现有 `authorize(name, request)` 和 `execute(call)` 签名，权限由构造器注入。下表含后续扩展，新增 context 采用绑定实例或兼容适配器。P2 起 D/P 只作样例别名，真实工具接收版本 ID，服务端逐项鉴权，保留旧样例测试。

| 接口 | 核心方法与数据契约 | 关键不变量 |
|---|---|---|
| `ModelAdapter` | `complete(...)`（保留同步 CLI）；`astream(messages, schemas, output_schema?) -> AsyncIterator[ModelEvent]` | 区分 `text_delta`、`tool_call_delta`、`tool_call_ready`、`usage`、`done`；Chat Completions 按 (choice.index, tool_call.index) 聚合，首片保存 id 与名称，后续片可只有 arguments。确认正常结束、ID 完整且 JSON 合法后才分派，截流禁止执行或静默重发；保留离线 `replay` |
| `ToolSpec[In, Out]` | `name`, `description`, `input_model`, `output_model`, `handler`, `risk`, `timeout_s`, `read_only`, `idempotent`, `requires_approval` | `model_schema()` 仅公开给模型的 JSON Schema，`handler` 留在服务端 |
| `ToolRegistry` | `register(spec)`, `get(name)`, `visible(allowed_tools)` | 同名拒绝覆盖（`ValueError`）；未知工具抛 `ValueError`；`visible` 按名称排序 |
| `ToolPolicy` | `authorize(name, request, context) -> None` | 权限上下文由服务端注入；模型伪造字段被 `extra="forbid"` 拒绝；混入任意越权论文整次抛 `PermissionError` |
| `ToolExecutor` | `execute(call, context) -> ToolMessage` | `解析名称 → 入参校验 → Policy 授权 → 限时执行 → 出参校验/体积裁剪 → 按 tool_call_id 回填`。CLI 练习保留原异常；API 映射安全错误码 |
| `ContextManager` | `build(session_messages, query, state, memories, private_docs, tools, budget)` | 扣除系统提示、工具定义、输出与安全余量；保留完整 `assistant/tool` 配对；大工具输出外置 Artifact 句柄；长会话按查询做 BM25 历史检索 |
| `SkillRuntime` | `catalog(query)`, `load(name) -> SkillDoc`, `invoke(name, sha256, args)` | 仅读受信 `skills/` 目录（防符号链接逃逸）；目录先行 + SHA-256 绑定；**无权扩大工具权限** |
| `TraceSink` | `emit(event: TraceEvent)` | 必有 `started` 与唯一终态 `succeeded \| denied \| failed`；记录 `run_id/span_id/parent_id/call_id/duration_ms/usage/error_type`；**严禁写入密钥、查询正文或完整检索原文** |

---

## 4. 文献证据系统、导师私有背景库与分层研究记忆

### 4.1 多源文献检索、两步入库与混合 RAG（2核4G 优化版）

```mermaid
flowchart LR
    EXT["外部多源检索: arXiv / OpenAlex / OpenReview / DBLP / Crossref"] --> STAGE["PDF 下载暂存区 (staged)"]
    UP["本地 PDF 上传"] --> STAGE
    STAGE -->|"人工确认入库 + SHA-256 去重"| PARSE["PyMuPDF 解析: 页码/坐标/表格/参考文献"]
    PARSE --> PG1[("PG: PaperVersion & Chunk")]
    PG1 --> IDX["按 corpus_version 发布索引"]
    IDX --> EMB["云端 Embedding API"]
    EMB --> Q1[("Qdrant Dense 向量")]
    IDX --> BM["BM25 稀疏索引"]
    Q["中文/英文科研问题"] --> RW["Query Rewrite (精准英文检索词)"]
    RW --> FILT["服务端项目与论文授权过滤"]
    FILT --> Q1
    FILT --> BM
    Q1 --> RRF["RRF 排名融合 (Top-40)"]
    BM --> RRF
    RRF --> HYD["回 PG 取原文块与表头"]
    HYD --> MINI["本地 ONNX 纯英文 MiniLM (512t 无损滑窗打分)"]
    MINI --> VAL["证据核验: ID / 原文 / 行列 / 数值"]
    VAL --> ANS["带出处回答 + complete/partial/blocked"]
```

核心设计与数据实体：

- **多源检索与两步入库**：统一 `PaperSourceAdapter`，按可用性渐进接入 **arXiv、OpenAlex、OpenReview、DBLP、Semantic Scholar、Crossref**，并发查询并记录各源成功/失败状态；外部下载的 PDF 先进入 `staged` 暂存区并做大小/魔数校验，经研究者人工确认后才增量解析入库，支持按 `PaperVersion` 版本化与回滚。
- **参考文献线索追踪（Bibliography Leads）**：解析入库时识别参考文献区，提供 `get_paper_references(paper_id)` 工具返回 `bib_` 前缀的引用线索，明确标注**“仅证明被引条目存在，不代表已阅读该论文方法或实验结论”**，防止模型把二手引用当作一手证据。
- **实体模型**：
  - `Paper(id, project_id, title, doi?, arxiv_id?, openalex_id?, openreview_id?, dblp_key?, authors, year)`
  - `PaperVersion(id, paper_id, source_channel, source_url?, version_label, sha256, artifact_id, parser_version, stage_status: staged|published|rolled_back)`
  - `Chunk(id, paper_version_id, parent_chunk_id?, node_type: paragraph|table|heading|bibliography, section, page_no, bbox?, text, table_id?, row_label?, col_label?, header_path?, manual_verified)`
  - `Claim` & `EvidenceLink`：结构化实验事实槽位（`task, dataset, target, method, baseline, lookback, horizon, split, metric, value, unit, conditions`），在同值不同列场景（如 Q02/Q08）强制核对模型列与指标列归属。
- **本地 ONNX MiniLM 无损滑窗重排**：参考 ResearchClaw `CPUReranker`，在 2核4G 上使用 `onnxruntime` 运行纯英文 `cross-encoder/ms-marco-MiniLM-L6-v2`；对超过 512 token 的候选块按 `budget = 512 - len(query_ids) - 4` 切无损滑窗分别打分取 `max`，budget 小于 32 时先缩短查询或明确降级。限制每批窗口数和总时长，超限回退 RRF 并显示原因。保留原始查询中的型号、步长和单位，分别测试原文、翻译与双路查询。滑窗覆盖全文不保证语义完整，并采用纯排名融合（`balanced` 模式）避免将原始 logit 与 RRF 分数直接相加。

### 4.2 导师私有长文档背景库（与论文库硬隔离）

参考 ResearchClaw `research_context.py`，支持用户上传 **DOCX、MD、TXT、文本型 PDF**（如导师长批注、开题报告、实验笔记）：
- 数据实体：`ContextDocument(id, project_id, session_id?, filename, media_type, content_hash, extracted_text, created_at)` 与 `ContextChunk(id, document_id, ordinal, heading, text)`。
- **硬性隔离不变量**：所有片段在检索返回与 Prompt 注入中强制标记 `paper_evidence = False`；它们可作为研究方向约束与背景参考，**绝不能充当科学论文引用支持事实性结论**。

### 4.3 六层状态与研究记忆体系

| 状态/记忆层 | 存储位置 | 生命周期与更新策略 | 上下文隔离约束 |
|---|---|---|---|
| 1. 当前会话上下文 | PG `messages`（支持会话分支 `parent_session_id`、归档 `archived`） | Append-only 追加；删除会话需二次确认且**绝不删除已入库论文** | 保留完整工具调用对；长会话通过 BM25 历史检索引入 |
| 2. LangGraph 运行状态 | PG Checkpointer 表 | 按 `thread_id (= run_id)` 恢复图节点 | 仅用于 Run 恢复，不代表外部实验已完成 |
| 3. 跨会话用户偏好 | PG `user_memories` | 用户显式确认，可撤销 | 严禁覆盖科学事实 |
| 4. 项目级结构化记忆 | PG `project_memories` | `proposed → confirmed → superseded / revoked`；带 `expected_revision` 乐观锁，冲突 `409` | 仅召回当前项目 `confirmed` 条目，记录 7 类核心科研记忆（目标、假设、结论、决策、导师反馈、实验引用、失败方向/开放问题） |
| 5. 导师私有长文档库 | PG `context_documents` / `context_chunks` | 按项目内容哈希去重 | 强制标注 `paper_evidence=False` |
| 6. 文献库与实验质检历史 | PG + Qdrant + Artifact | 版本化不可变追加 | 论文受 `allowed_papers` 过滤；实验仅引用独立核验通过的 `MetricRecord` |

---

## 5. CPU 时序实验、独立评分与假设反馈

### 5.1 时间序列领域统一抽象（轻量可运行于 2核4G）

放弃在 2核4G 上强行跑重型深度学习训练，聚焦**协议严谨性、数据诊断、交接清晰度与独立复核准确性**：

| 抽象契约 | 关键字段 / 接口定义 | 领域约束与防泄漏要求 |
|---|---|---|
| `DatasetProfile` | `id, project_id, name, sha256, artifact_id?, time_col, timezone, freq, series_id_col?, targets, known_future_cols, unit, quality_report` | 2核4G 直接执行轻量扫描：时间戳单调性、重复时间、缺失率、采样断层、离群峰与污染段标注（大数据集支持注册样本或元信息校验清单） |
| `SplitProtocol` | `train_range, val_range, test_range`（左闭右开）, `origins`, `lookback`, `horizon`, `stride`, `rolling_update_rule` | 严格按时间顺序切分；每起点仅见历史、目标全落评分区；拒绝随机打散、全量标准化、未来插值及用测试集调参 |
| `ExperimentPlan` & `CodingHandoff` | `plan_id, revision, config_hash, hypothesis_id?, dataset_profile_id, split_protocol, cleaner_spec, forecaster_spec, scaling_policy, metrics, seasonality_m, seeds, acceptance_checklist` | 经**机械门禁 + 双级 Critic（`study_critic` + 独立 `study_final_reviewer`）**审查后冻结；支持一键导出给 Codex / Claude Code 执行的 `coding_handoff` 合同（含模块契约、输入输出文件格式、防泄漏断言与验收标准） |
| `NoveltyAssessment` | `idea_id, overlap_label (EXACT_DUPLICATE \| METHOD_OVERLAP \| SETTING_OVERLAP \| EVALUATION_OVERLAP \| INCREMENTAL_EXTENSION \| UNRESOLVED_GAP), supporting_chunk_ids, gaps` | 基于当前论文库做相对新颖性/重叠度归类，明确区分“语料内未见”与“全局首创” |
| `ExperimentRecord`（执行/回传统一） | `exp_id, project_id, run_id?, plan_id, plan_revision, submission_key, execution_mode: local_light\|external_upload, code_rev?, method_version?, predictions_artifact_id, truth_artifact_id, state` | 本地执行 Repeat、移动平均和诊断，也可导入已有预测文件进行独立评分 |
| `IndependentScorer` | `score(predictions_uri, truth_uri, protocol) -> list[MetricRecord]` | 在 2核4G 本地独立读取不可变真值，强制核查键完整、形状、NaN/Inf、重复键与时间对齐；计算 `MAE`、`MSE`、`RMSE`、`MASE`（记录季节周期 `m`，无效时标 `unavailable`）及按步长、污染段、异常峰值的残差切片；协议不兼容标 `incomparable_protocol` 禁止排名 |

#### 5.1.1 可复算的 CPU 实验与可选文件导入

1. **冻结输入**。审批前登记完整数据版本及独立真值摘要、时区、目标列、可评分键集合、切分、评价掩码和对照组。仅有样本或元信息时只能诊断或拟定方案。真值从服务器已登记快照提取，禁止用预测文件自带的 y_true 充当评分依据。无可信真值时记录 `unverified`，不进入实测排名或 P5。
2. **执行契约**。`Forecaster.predict(history, horizon) → predictions` 只见截至预测起点的历史。Repeat 使用最后观测值，移动平均重复最近 k 个可用观测的均值，k 在验证集确定。两组共享切分、起点、评价掩码、原始真值和预算，历史不足按预先冻结的共同规则处理。记录配置、方法与代码版本、环境、种子、输入区间、预处理、预测摘要和日志。导入文件另记来源及缺失记录，无清洗轨迹时不绘制清洗曲线。
3. **评分契约**。预测唯一键为 `(series_id, target_col, origin_ts, target_ts, horizon_step)`，值为原尺度 y_pred 和可选分位数。按冻结键集合做双向差集检查，校验频率、时间偏移、分位数顺序和有限值。按序列、目标及步长算 MAE、MSE 和 RMSE，再按预登记权重汇总。MASE 分母取同一原始训练序列周期 m 的平均绝对差，m 非正、长度不足或分母为零标为 unavailable 并报告有效数量。`MetricRecord(metric_id, exp_id, slice, metric, value, unit, n, scorer_version, truth_hash, predictions_hash)` 供报告逐项回查。
4. **证据强度**。只验文件及数值的结果标 `score_verified`。预测表无法证明训练无泄漏。核对代码、训练日志和拟合区间，抽样在隔离数据上重放或修改起点后不可见的观测并检查预测不变，再记录 `protocol_reviewed` 及审查范围。缺执行证据可展示复算值，结论保持 inconclusive。模型选型与多轮反馈使用验证集，封存测试集仅在方案锁定后用于最终报告。

### 5.2 状态机与 Redis Streams + Outbox 持久化并发解耦

保留 `Run`（Agent 对话与工作流）、`Approval`（人工审批门禁）与 `Task`（独立持久化后台任务：PDF 入库 / 数据诊断 / 预测独立评分 / `Repeat` 基线验算）三者分离，由 **PostgreSQL Outbox + Redis Streams + 租约 Fencing** 统一承载并发削峰与故障隔离：

```mermaid
stateDiagram-v2
    state "Agent Run (LangGraph thread_id)" as RUN {
        [*] --> queued
        queued --> running
        running --> waiting_approval: interrupt()
        waiting_approval --> running: Command(resume)
        running --> waiting_task: submit_task()
        waiting_task --> running: Task 终态唤醒
        running --> interrupted: 租约过期/进程失联
        interrupted --> running: 显式恢复
        running --> succeeded
        running --> failed
        running --> cancelled
    }
    state "Background Task (PG + Redis Streams Worker)" as TASK {
        [*] --> task_queued
        task_queued --> task_running: 租约领取
        task_running --> verifying: 产物/结果校验
        verifying --> task_succeeded: 独立核验通过
        task_queued --> task_cancelled
        task_running --> task_failed
        verifying --> task_failed
        task_running --> task_interrupted: 租约过期
        verifying --> task_interrupted: 租约过期
        task_running --> cancel_requested
        verifying --> cancel_requested
        cancel_requested --> task_cancelled
        task_interrupted --> task_queued: 对账后显式重试
    }
```

- P1–3 进程重启将遗留 queued/running 标 interrupted，释放会话占用，禁止自动重发。P3 起恢复前核对检查点。等待时释放 Worker，Run 可取消。任务结束与唤醒意图同事务写入，等待前先查终态，后台扫描遗漏唤醒。可选方案导出后结束本轮 Run，导入已有结果时另开分析轮次。
- 每次领取单独写 attempt 临时目录，发布时同一事务检查状态、token 和未过期租约，再登记最终 manifest 和终态。迟到写入不能覆盖新产物。取消与完成以首个合法条件更新为准。取消等待的 Run 不隐式停止关联 Task。
- **幂等、租约 Fencing 与 2核4G 并发分层**：
  - 审批节点之前先幂等登记 pending。节点调用 `interrupt()`，API 按身份、项目、动作、计划版本、摘要及有效期将 pending 原子改为 approved / rejected / expired，持久化恢复意图后才用原 thread_id 继续。节点重入读回决定，拒绝或过期不提交，修改参数须新 revision 重审。
  - PDF 入库按项目、论文版本、解析器版本和操作去重。图内实验提交使用非空 `(owner_id, project_id, run_id, step_id, plan_id, plan_revision, arm_id, replicate)`。手工回传可能没有 run_id，单独建非空唯一键 `(owner_id, project_id, plan_id, plan_revision, arm_id, replicate, operation)`。复用时核对配置和文件摘要，相同返回原 exp_id 与 task_id，冲突返回 409。修正文件需显式新建版本并关联旧记录。
  - **Redis Streams + Outbox + 租约 Fencing（P4 接入）**：任务与 Outbox 同一 PG 事务提交，提交成功即可返回 202，由发布器另行 `XADD` 唤醒消费者组；Worker 领取时在 PG 签发 `lease_token` 与 `lease_until` 并后台心跳续约，所有状态推进与产物落盘前均校验 `lease_token`；租约过期转 `interrupted`，**严禁自动重放付费 LLM 调用**，须经显式恢复。
  - **2核4G 并发分层保护**：I/O 密集型队列（等待云端 LLM / Embedding 的对话 Run）初始配置 2 个并发槽与每人队列上限；CPU 密集型操作（ONNX MiniLM 重排、PyMuPDF 入库、独立评分）通过信号量/独立队列限流为 `concurrency = 1`，超出请求在 Redis Streams 内有序排队而非抢爆 2 核 CPU。
- **假设反馈闭环约束（P5）**：每轮实验前登记 `Hypothesis(id, statement, control_exp_id, primary_metric, min_improvement, falsification_rule)`；仅依据通过 `IndependentScorer` 核验的同协议实测结果判定 `supported | refuted | inconclusive`；下一轮方案仅改变单一因素并记录 `parent_exp_id`，触发人工拒绝或研究轮次上限即终止。

### 5.3 Redis Streams 与任务恢复

首版使用一条 `cf:tasks`、一个消费组 `cf-workers`、一个常驻 Worker，故障演练时临时增加第二个消费者。每个 Worker 使用独立 consumer 名。Stream ID 标识一次投递，task_id 标识业务任务，SSE seq 标识前端事件。三者互不替代。

| 收到新消息或接管 pending 后的 PG 状态 | 处理规则 |
|---|---|
| queued | 条件领取并执行，提交产物引用和终态后确认消息 |
| running / verifying 且租约有效 | 不重复执行。接管待确认条目不改变 PG 执行权，保留待核对状态 |
| 租约已过期 | 条件更新为 interrupted，核对已写产物后确认旧投递。显式恢复生成新 attempt 和 Outbox 记录 |
| 已终结或等待人工处理 | 复用已有记录，确认投递，不重算、不重复通知 |
| 数据库暂不可读 | 不确认，退避后重新核对 |

限制重试次数，持续失败写入 PG 失败记录供人工检查。监测消费组积压、最老待确认时长、补发次数及队列等待 P95。Redis 写满或离线时 Outbox 保留任务，超出待处理容量前限制新提交。SSE 始终读取 PG 事件，浏览器不接触消费组。

---

## 6. 前端科研工作台、API 与 SSE 协议

### 6.1 页面规划与 REST API (`/api/v1`)

所有端点（除登录与邀请注册外）统一执行轻量多用户鉴权与 `owner_id + project_id` 归属校验；写操作支持 `Idempotency-Key`（按 `(owner_id, project_id, operation, key)` 去重，同键异参返回 `409`）；统一错误体 `{"code", "safe_message", "retryable", "request_id"}`。

| 工作台页面 | 对应 REST 接口 | 核心展示与交互 | 引入阶段 |
|---|---|---|---|
| 登录、账号与项目工作区 | `POST /auth/login`、`POST /auth/logout`、`POST /auth/register`（凭邀请码）、`GET /auth/me`、`POST /admin/users`（管理员开通与日配额）；`POST/GET /projects`、`GET /projects/{p}`；`POST/GET /projects/{p}/sessions`、`POST /sessions/{s}/branch`、`PATCH /sessions/{s}`（归档/改名）、`POST /sessions/{s}/suggest-title`、`POST /sessions/{s}/prepare-delete`、`DELETE /sessions/{s}` | 多用户隔离登录（管理员/邀请码开通，防公网匿名刷额度）；研究目标、会话列表、分支探索、归档与自动建议标题 | P1-B（基础多用户）；P3（分支/归档/标题）；P6（日配额） |
| 科研对话与执行时间线 | `POST /sessions/{s}/runs`（返回 `202` + `run_id`, `events_url`）；`GET /runs/{r}`（含 `last_seq`）；`POST /runs/{r}/cancel`；`POST /runs/{r}/recover`；`GET /runs/{r}/sources` | 模式切换（对话/单篇/跨篇/实验设计/交接/结果分析）、授权论文选择、流式输出、工具调用时间线、原文证据抽屉与安全 Markdown | P1-B（模式与恢复 P3） |
| 论文库、暂存区与阅读器 | `POST /projects/{p}/papers/search-external`；`POST /projects/{p}/papers/stage`；`POST /papers/{id}/publish`（或回滚）；`GET /papers/{id}/versions`；`GET /papers/{id}/references`；`POST /projects/{p}/search`；`GET /chunks/{id}` | 多源检索、下载暂存区二次确认入库、版本与回滚、参考文献引文线索、点击引用高亮 PDF 原页与表格行列 | P2 |
| 导师私有背景与研究记忆 | `POST/GET /projects/{p}/context-docs`、`GET /projects/{p}/context-docs/search`；`GET/POST /projects/{p}/memories`、`PATCH /memories/{id}`（带 `revision`）、`GET /memories/{id}/versions` | 上传 DOCX/MD/PDF 导师长文档并检索（标 `非论文证据`）；审批 `proposed` 记忆、追溯来源与版本历史 | P3 |
| 协议、交接与审批 | `POST/GET /projects/{p}/datasets`（触发轻量诊断）；`POST /projects/{p}/plans`（含双级 Critic 审查结果）；`GET /plans/{id}/handoff`（导出给 Codex/Claude 的交接合同）；`POST /approvals/{id}/decision` | 数据质量画像、新颖性分级、Critic 审查意见、冻结协议预览、一键导出 `coding_handoff` 与审批确认卡 | P3（审批框架）；P4（时序与交接） |
| 实验回传、质检与可视化 | `POST /plans/{id}/runs-local`（轻量 CPU 基线）；`POST /plans/{id}/upload-predictions`（上传已有预测文件并触发独立评分）；`GET /projects/{p}/experiments`、`GET /experiments/{e}/results`、`POST /projects/{p}/comparisons`、`GET /artifacts/{id}` | ECharts 叠加原始序列/清洗曲线/预测值/残差、按步长与污染段误差切片、多方法对照表（含协议不兼容告警）与假设演进树 | P4（假设树 P5） |

任务提交返回 `202 {task_id, exp_id?, status, events_url}`，补充 `GET /tasks/{t}`（含 last_seq、attempt、进度、错误和产物）、`GET /tasks/{t}/logs?after=...`、`POST /tasks/{t}/cancel` 和 `POST /tasks/{t}/recover`。任务查询独立于原对话。`exp_id` 标识实验，`task_id` 标识执行或核验工作。登录、建项目和管理员操作按各自主体权限校验，不要求尚未创建的项目 ID。

### 6.2 统一结构化 SSE 事件协议与断线恢复

订阅端点：`GET /api/v1/runs/{run_id}/events?after={seq}` 与 `GET /api/v1/tasks/{task_id}/events?after={seq}`（兼容 `Last-Event-ID` 头），每流独立单调递增 `seq`，前端按 `(stream_id, seq)` 去重。

```text
id: 42
event: task.progress
data: {"v":1,"stream_id":"run:r1","seq":42,"ts":"2026-12-18T12:00:00Z","run_id":"r1","task_id":"t7","payload":{"stage":"independent_scoring","done":3,"total":4}}
```

- **标准事件族**：`model.delta` / `model.completed`、`node.started/completed/failed`、`tool.started/succeeded/denied/failed`、`approval.requested/resolved`、`task.progress/log`、`artifact.created`、`run.*` 与 `task.*` 终态。
- **快照对账与断线安全**：关键状态变更与事件同事务落库；刷新页面先 `GET /runs/{r}` 取一致快照与 `last_seq`，再连 SSE `after=last_seq`；服务端发 `: heartbeat` 保活，游标过期发 `stream.reset` 提示重拉快照；SSE 订阅严格只读，关闭浏览器不终止后台 Run 或任务。重连优先用 Last-Event-ID，首次用 after。快照包含截至 last_seq 的已输出文本，增量带 message_id 和 offset。允许网络重复投递，按序号合并，缺口重拉快照，终态主动关闭。

---

## 7. 安全与信任边界

- **云端边界**。项目分别授权论文向量化、对话模型和外部交接。导师文档、原始序列、未公开稿件默认本地，引用片段和派生摘要继承限制。发送前检查每项来源，未授权时走本地检索或提示受限，同时约束标题、历史、追踪和导出。测试用模拟出站端检查私有标记零外传。
- **[外部下载防护](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html)与写请求**。外部来源先取元数据，仅允许受信 HTTPS 全文地址，限制端口、响应大小、时间和实际连接目标，阻止内网与元数据地址，默认禁自动重定向。所有改变状态的方法均需同源与 CSRF 防护。首次开放公网前启用 HTTPS、登录限速、上传限制、调用硬预算及撤销会话能力。
- **公网自托管多用户防护**：面向 2核4G 公网部署，启用轻量多用户体系（`users` 表密码哈希 + HttpOnly/SameSite Cookie JWT + 管理员开通或邀请码注册 + 写请求同源 Origin 校验 + 每人简单日配额与单会话单活跃 Run 锁 + 上传体积/页数/DOCX 解压膨胀上限：20 MiB / 1000 页 / 80 MiB）；PG、Qdrant、Artifact 与 Checkpointer 全链路按 `owner_id + project_id` 强隔离，未授权对象绝不泄露存在性。
- **不可信输入隔离**：PDF 原文、外部检索结果、导师长文档、工具输出与历史对话摘录均作为不可信数据（Data），而非系统指令（Instruction），防止 Prompt Injection 越权调用工具。
- **文件系统边界**：所有读写限制在项目已登记 `Artifact` 目录内，`Path.resolve()` 严防 `..` 路径穿越与符号链接逃逸；LLM API Key 绝不落库、不进 Trace。
- **零任意代码执行**：系统全程不向 LLM 开放任意 Shell 或自动改码权限；导入仅限纯数据预测文件（CSV/Parquet/JSON），绝不反序列化不受信任的 `pickle` 文件。
