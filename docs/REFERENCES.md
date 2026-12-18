# ChronoForge 开源参考映射与源码学习路线

本文是 ChronoForge 的**开源项目模块映射、源码阅读清单、本地领域代码核查与许可合规的单一事实源**。学习原则是**按阶段精读、问题驱动、不提前通读全部仓库**：进入 [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) 某一阶段时，只读本文件对应阶段的断点，先预测状态与副作用，再核对实现并写测试证伪。系统目标接口与 2核4G 架构约束见 [ARCHITECTURE.md](ARCHITECTURE.md)。

> **核验透明度声明**
> - **本地直读已验证**：主参考项目 `/Users/lz/vscodeFile/HelloAgent/ResearchClaw` 核心源码（已用 `git -C ../ResearchClaw rev-parse HEAD` 核对为 [fd2287a](https://github.com/eternal-yangtze/research_claw/tree/fd2287a7bbb0cbd72fdefdadb41ce7465a5fe46a)，下文行号用于定位）。
> - **历史快照与公开资料核对**：已通过 GitHub API 读取其余 11 个项目的目录及下表各一个固定版本源码文件。只核对选段，未运行上游服务、安装 SDK 或验证全仓行为。

---

## 1. 模块映射表（ResearchClaw + 11 个参考项目，适配 2核4G 定位）

严格区分三种使用方式：**阅读思路**（只学设计理念）、**独立自研**（按 ChronoForge 接口独立实现）、**候选 SDK**（满足实测前提才引入），按 2 核 4 GB 的 CPU 和内存预算取舍。

| ChronoForge 模块 | 主参考（ResearchClaw） | 旁读参考项目 | 使用方式 | 借鉴要点与明确取舍 |
|---|---|---|---|---|
| **轻量 Agent Runtime**（Registry / Policy / Executor / ModelAdapter） | `harness/runtime.py`、`harness/single_agent.py` | learn-claude-code、DeerFlow | 独立自研 | 借鉴 `ToolSpec`/`ToolPolicy` 分离与流式 `tool_calls` 拼装；增加逐论文授权与 Pydantic 严格校验；不串接 `ReasoningLoop` |
| **研究工作流、研究模式与恢复** | `harness/single_agent.py`（`RESEARCH_MODES` / `validate` / `resume` / `PostgresSaver`） | Deep Agents、DeerFlow | 独立自研（基于 LangGraph） | 借鉴 6 类研究模式契约与预算防重放；审批直接采用 LangGraph 原生 `interrupt()` + `Command(resume)` |
| **上下文工程、历史检索与 Skills** | `harness/{context,history_retrieval}.py`、`harness/skills/{loader,runtime}.py` | DeerFlow、learn-claude-code | 独立自研 | 借鉴 Token 预算、工具大输出外置句柄、会话历史 BM25 检索与 `SKILL.md` 目录先行 + SHA-256 绑定 |
| **多源检索、两步入库与 2c4g 混合 RAG** | `papers/{connectors,ingestion}.py`、`knowledge/{rag_retrieval,cpu_models,neural_models}.py` | PaperQA | 独立自研 | 借鉴多源并发、PDF 暂存两步入库、PG 存原文 + Qdrant 存版本向量、纯英文 `ms-marco-MiniLM-L6-v2` 512t 无损滑窗打分与英文 Query Rewrite；**2c4g 改造**：Embedding 改走云端 API，MiniLM 走轻量 `onnxruntime`（不装 `torch`/本地 Docling） |
| **证据核验、参考文献线索与表格防错** | `experiments/evidence_design.py`、`harness/single_agent.py` | PaperQA | 独立自研 | 借鉴逐字引用校验与 `bib_` 未读参考文献线索标注；强化时序论文表格“模型列 × 预测步长 × 指标”防同值错列检查 |
| **导师私有长文档库、项目记忆与会话增强** | `backend/{research_context,conversation,main}.py` | DeerFlow | 独立自研 | 借鉴 DOCX/MD/TXT/PDF 私有背景库（强制 `paper_evidence=False`）、`proposed→confirmed→superseded` 乐观锁版本链、会话分支/归档/自动标题与删会话保知识 |
| **新颖性分级、双级 Critic 与 Coding 交接** | `core/models.py`（`OverlapLabel`）、`experiments/study_workflow.py`（`refine_study`）、`backend/actions.py` | RD-Agent | 独立自研 | 借鉴语料相对新颖性分级、`study_planner → 机械门禁 → study_critic → study_final_reviewer` 双级审查，审批后调度本地 CPU 基线，可选导出 `coding_handoff` 文档 |
| **时序数据诊断、防泄漏协议与回传独立评分** | —（ChronoForge 独立核心差异） | TSFLab、TimeSeriesScientist、TimeSeriesGym | 独立自研 | 借鉴 TSFLab 防泄漏 `SplitProtocol`、TimeSeriesScientist 验证集选型规范、TimeSeriesGym 独立真值评分防作弊思路；2c4g 上轻量跑质量诊断与预测回传 `IndependentScorer`，**不建设**重型训练 Worker |
| **假设反馈迭代闭环** | `experiments/study_workflow.py` | RD-Agent | 独立自研 | 借鉴 `RDLoop` 将执行/质检失败与假设未获支持分开记录的负反馈设计，基于回传实测指标驱动单变量下一轮交接 |
| **Web 工作台、SSE 与轻量多用户鉴权** | `backend/{main,accounts,store}.py`、`frontend/src/main.js` | DeerFlow | 独立自研（Vue 3 + TS + ECharts） | 借鉴 `accounts.py` 邀请码注册/加盐哈希与简单日配额、`main.py` `origin_guard`；相比上游原生 JS 轮询，ChronoForge 直接上 Vue 3 + TS + 结构化 SSE（`Last-Event-ID` 续传）+ ECharts 曲线残差对比 |
| **工具与 MCP 接入** | `integrations/paper_mcp.py` | — | 按需自研（官方 MCP SDK） | 借鉴 `PaperScope` 启动快照绑定；本地函数直接注册 `ToolSpec`，仅跨进程隔离工具走 MCP |
| **Redis Streams 持久并发队列与部署** | `backend/{store,durable}.py`、`deploy/compose.production.yaml` | Langfuse（P7 候选） | 独立自研 | 完整借鉴 `DurableQueue` 的 PG Outbox + Redis Streams 消费者组 + 租约 Fencing + `repair` 补发，配合 2c4g `maxmemory 128mb` 限额与 I/O-CPU 并发分层；**已主动放弃** MLflow、多后端推理网关、LoRA 重排训练与 OpenHands/Docker 自动改码沙箱 |

### Redis Streams 阅读路线

1. **4A 从一条消息开始**。读 `B/durable.py` 的 ensure_group、_consume 和 _deliver。对照 [XGROUP CREATE](https://redis.io/docs/latest/commands/xgroup-create/)、[XREADGROUP](https://redis.io/docs/latest/commands/xreadgroup/) 和 [XACK](https://redis.io/docs/latest/commands/xack/)，在纸上分别记录 Stream ID、消费者名和 PG 任务 ID。解释为什么 Worker 需要在结果提交后确认消息。
2. **4B 观察接管**。结合 [XPENDING](https://redis.io/docs/latest/commands/xpending/) 和 [XAUTOCLAIM](https://redis.io/docs/latest/commands/xautoclaim/) 阅读 `B/durable.py:93–139`。上游 repair 先查 PG 补发 queued，再清理遗留投递。ChronoForge 的接管演练要求新消费者逐项核对 PG 状态，不能仅凭消息空闲就执行。
3. **4C 迁移到评分**。沿 `B/store.py:create_run → B/durable.py:admit → B/main.py:chat` 的提交后发布分支，画出原图运行与独立评分任务的两条时间线，标注在哪些崩溃点会重复投递。按[实施计划](IMPLEMENTATION_PLAN.md)保存故障证据。

---

## 2. 主线源码学习路线 · 本地 ResearchClaw（与 Phase 0–6 绑定）

本地路径基准：`/Users/lz/vscodeFile/HelloAgent/ResearchClaw`（MIT 许可，详见 §5）。缩写：`R/` = `src/researchclaw/`，`B/` = `backend/src/researchclaw_api/`。**禁止 `import researchclaw`**，全部独立实现。

| 适用阶段 | 核心问题 | 已核验源码入口与调用链 | 在 ChronoForge 中落地验证的设计 |
|---|---|---|---|
| **Phase 0 / P1-A** | 谁决定展示哪些工具？越权调用在哪一层被拦截？ | `R/harness/runtime.py`：`ToolSpec.model_schema` (L41)、`ToolRegistry.visible` (L127)、`ToolPolicy.authorize` (L140)、`ToolExecutor.execute` (L180–230)；对照 `R/harness/single_agent.py`：`catalog` (L180) → `reason` (L227) → `tools` (L264, `executor.execute` L310) | 区分 `LangGraphResearchAgent` 与 `ReasoningLoop.run` (L240)，不要串接。ChronoForge 补齐逐论文授权与 Pydantic `extra="forbid"`，保留异常语义与脱敏 Trace |
| **Phase 1-B** | 流式 `tool_calls` 如何拼装？如何做轻量多用户隔离、幂等与 SSE？ | `R/harness/runtime.py`：`OpenAICompatibleModel._request_stream` (L357–400)；`B/accounts.py`：`UserIdentity` 防 `.`/`..` (L19–27)、`derive` PBKDF2 加盐哈希 (L74–75)、`register` 邀请码校验 (L77–88)；`B/main.py`：`origin_guard` (L147–157)、`chat` (L378–415)、`events` (L776–793)；`B/store.py`：`one_active_run_per_session` (L17)、`create_run` (L109–133)；`frontend/src/main.js`：`watchRun` (L148–177) | Vue 3 统一用“先取 `GET /runs/{r}` 快照 + `SSE ?after=last_seq` + `Last-Event-ID` 续传”替代上游轮询；P1-B 即落 `users` 表、邀请注册与全链路 `owner_id` 隔离，预留 `TaskDispatcher` 接口 |
| **Phase 2** | 多源检索、PDF 暂存入库、英文 MiniLM 无损滑窗重排与引用核验怎样衔接？ | `R/core/models.py`：`PaperIdentity` (L77)、`Paper` (L98)、`Chunk` (L121)；`R/papers/connectors.py`：`LiteratureSearch.search` (L60–119)；`R/papers/ingestion.py`：`_ingest_pdf_pymupdf` (L237–317)；`R/knowledge/rag_retrieval.py`：`PublishedRAGRetriever.search` (L91–186，含 `balanced` 纯排名融合 L154–159)；`R/knowledge/cpu_models.py`：`CPUReranker.score` (L60–79，512t 无损滑窗) & `cpu_models` (L117–120，纯英文 `ms-marco-MiniLM-L6-v2`)；`R/knowledge/neural_models.py` (L33)；`R/experiments/evidence_design.py`：`build_evidence_packet` (L45–94)；`B/main.py`：`download_pdf` 暂存 (L555–572) & `upload` `stage=True` (L800–830) | Agent 遵循 `single_agent.py` L30 将中文查询改写为精准英文词；2c4g 改用云端 Embedding + `onnxruntime` 运行纯英文 MiniLM 无损滑窗；保留 `bib_` 未读参考文献标识与 Q02/Q08 同值错列校验 |
| **Phase 3** | 如何隔离导师长文档、做会话分支/自动标题、管上下文预算、Skills 与检查点恢复？ | `B/research_context.py`：`extract_document` (L31–63，含 DOCX 防解压炸弹校验)、`chunk_document` (L66–82)、`upload_context` (L86–100，显式 `paper_evidence: False`)；`B/conversation.py`：append-only `conversation_messages` (L55)、`research_profile_entries` (L86–94)、乐观锁 `update_state` (L122–140)；`B/main.py`：`branch_session` (L633)、`prepare-delete`/`confirm_delete` 保知识 (L645–656, L693)、`suggest-title` (L672–691)；`R/harness/context.py`：`ContextBuilder.build` (L53–134) & `ContextManagedModel` (L137–230)；`R/harness/history_retrieval.py` (L28–92)；`R/harness/skills/{loader.py:16-76, runtime.py:12-85}`；`R/harness/single_agent.py`：`RESEARCH_MODES` (L76–97)、`resume` (L162–178)、`PostgresSaver` 顾问锁建表 (L426–444)；`R/integrations/paper_mcp.py`：`PaperScope` (L26–73) | 导师长文档、项目记忆、历史对话 BM25 与论文证据四者严格分仓；压缩与大结果外置保留 `assistant/tool` 配对；审批改用 LangGraph `interrupt()` |
| **Phase 4 / 5** | 如何用 Redis Streams + Outbox 抗并发并防脏写？如何做新颖性分级与双级 Critic？ | `B/durable.py`：`DurableQueue.{admit,publish,repair,claim,guard,heartbeat,_deliver,requeue}` (L60–196) & `FencedJournal` (L203–212)；`R/core/models.py`：`NoveltyDecision` (L33)、`OverlapLabel` (L40)、`BOUNDARIES` (L49)；`R/experiments/study_workflow.py`：`refine_study` (L23–112)；`B/actions.py`：`ActionStore.{propose,prepare,consume,reject}` (L57–120) | P4 接入 Redis 7（128MB）+ PG Outbox + 租约 Fencing（分离 I/O 并发槽与 CPU 限流槽），并将“设计 + 交接”接上 ChronoForge 独有的“时序诊断 + 预测回传 `IndependentScorer` + ECharts + 实测假设反馈” |
| **Phase 6** | 多用户日配额与 2核4G 生产 Compose 如何配置？ | `B/accounts.py`：`account_daily_usage` (L60–63)；`deploy/compose.production.yaml` (L1–108：Caddy、PG 16.6、Qdrant、Redis 7.4.2 + AOF、healthcheck、`stop_grace_period`) | 保留 Redis 服务并将 `--maxmemory` 调优至 `128mb`（`noeviction`），为 PG/Qdrant/Redis/Backend/Worker 显式配置 2c4g `mem_limit`，补齐轻量日配额与多用户隔离压测 |

---

### 三处需对照实际代码的细节

- `R/harness/runtime.py:357–400` 的 _request_stream 按工具 index 累积参数，缺结束标记报错。用[流式函数调用示例](https://developers.openai.com/api/docs/guides/function-calling/)构造后续片缺 id 的测试。
- `B/main.py:398–415` 在 create_run 返回后发布，`B/durable.py:93–116` 的 repair 还会补发长时间留在 queued 的任务。对照 [LangGraph 节点重入](https://docs.langchain.com/oss/python/langgraph/interrupts)，分别测试提交后崩溃与审批后崩溃。
- `R/knowledge/cpu_models.py:55–79` 加载的是 Torch CrossEncoder，按窗口取最大值。ONNX 是 ChronoForge 拟做的适配，先比较同一 tokenizer 的窗口边界、排序、峰值内存和延迟。

## 3. 旁读参考项目清单（按需精读）

下表保留既有 GitHub Commit 快照链接并与本轮公开检索结果对齐。每个项目只在对应阶段为解决具体问题阅读，已明确放弃引入的仅标注“架构对比参考”。

| 推荐阶段 | 项目与参考位置 | 重点学习点（类 / 方法 / 机制） | 使用方式与核验备注 |
|---|---|---|---|
| **Phase 2** | [PaperQA · c692d0df](https://github.com/Future-House/paper-qa/blob/c692d0dfeac4a0296599f7fe21a253a58b7ac12a/src/paperqa/docs.py) (`src/paperqa/docs.py`) | `Docs.aquery → aget_evidence` 检索、带分上下文摘要与低分过滤后再合成引用回答 | **独立自研**。分开保存带分摘要与可定位原文块；历史快照 + 公开检索核对 |
| **Phase 3** | [DeerFlow · d204b661](https://github.com/bytedance/deer-flow/blob/d204b6612da8bf5f7638301bb043133bb5fd55f2/backend/packages/harness/deerflow/agents/middlewares/artifact_capture_middleware.py) (`artifact_capture_middleware.py`) | `ArtifactCaptureMiddleware.before_model → _capture → _track_consumption` 大工具产物外置句柄机制 | **阅读思路**。历史快照 + 公开检索核对 |
| **Phase 3** | [learn-claude-code · 448c75bb](https://github.com/shareAI-lab/learn-claude-code/blob/448c75bb596917ad196cc1fb7558f459c5c50fdd/agents/s05_skill_loading.py) (`agents/s05_skill_loading.py`) | `SkillLoader.get_descriptions / get_content` 渐进式技能披露与上下文压缩思路 | **阅读思路**。上游章节编号可能演进，阅读时按功能名定位 |
| **Phase 3** | [Deep Agents · 7582345f](https://github.com/langchain-ai/deepagents/blob/7582345f6c31a5c755baf8c19be905c28c1042c5/libs/deepagents/deepagents/middleware/_fs_interrupt.py) (`_fs_interrupt.py`) | `_build_interrupt_on_from_permissions` 与审批条件覆盖批量操作，避免子图中断重放 | **阅读思路**。不引入第二套 Harness |
| **Phase 4** | [TSFLab · 97ee8b6c](https://github.com/D2I-Group/TSFLab/blob/97ee8b6cdeefe344ca7d909734526a9bfebf759c/src/tsflab/data/protocol.py) (`src/tsflab/data/protocol.py`) | `split_borders` 边界预留历史窗口、`SplitProtocol.facts` 协议契约。ChronoForge 另设计提交前校验 | **独立自研**。用于 ChronoForge 防泄漏协议审查与 `coding_handoff` 合同模板 |
| **Phase 4** | [TimeSeriesScientist · 41b39631](https://github.com/Y-Research-SBU/TimeSeriesScientist/blob/41b396316fee25462c56cb53635b42660042d890/time_series_agent/agents/validation_agent.py) (`validation_agent.py`) | 验证集选型规范与显式回退标记（避免用测试集调参） | **阅读思路**。不照搬四独立 LLM Agent 串行结构 |
| **Phase 4 / 6** | [TimeSeriesGym · b2efc4eb](https://github.com/moment-timeseries-foundation-model/TimeSeriesGym/blob/b2efc4eb282297bedad2bb0fca2cd6dd6bb7f4cd/environment/grading_server.py) (`grading_server.py`) | `validate → run_validation → validate_submission`，按比赛选择私有目录。这个入口校验提交，未证明训练无泄漏 | **独立自研**。用于 ChronoForge 外部预测回传的 `IndependentScorer`；**未验证提醒**：进入 P4/P6 前需复核上游最新目录树 |
| **Phase 5** | [RD-Agent · 484776c2](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/components/workflow/rd_loop.py) (`rd_loop.py`) | `RDLoop` 将异常/失败与假设未获支持转化为负反馈迭代下一轮实验 | **独立自研**。ChronoForge 跳过自动改码，审批后复用 CPU 任务队列，可选导出新版方案 |
| **Phase 7（可选）** | [Langfuse · 1d74a3a3](https://github.com/langfuse/langfuse/blob/1d74a3a3577db43399c759bd443997c97a7f7d71/packages/shared/src/domain/observations.ts) (`observations.ts`) | `ObservationSchema` 的 `traceId / parentObservationId / usageDetails / costDetails` 数据模型 | **候选 SDK（P7 按需）**。P1–P6 用轻量 `TraceSink` 保持兼容字段 |
| **仅作概念参考（已弃引入）** | [MLflow · b28039fb](https://github.com/mlflow/mlflow/blob/b28039fb171e111818450cfd21a47e25f06f2fe2/mlflow/tracking/fluent.py)、[OpenHands SDK · 4193e042](https://github.com/OpenHands/software-agent-sdk/blob/4193e0421bc7cc2de24375888e46ff2985fbf751/openhands-sdk/openhands/sdk/workspace/base.py) | `start_run / log_params / log_metrics / log_artifact / end_run` 与 `BaseWorkspace.execute_command / file_upload / git_diff`。工作区抽象本身不保证隔离 | 2核4G 定位下已明确放弃重型实验执行与自动改码沙箱，不引入两者依赖 |

---

## 4. 框架官方文档参考

语义以项目锁定的 `langgraph==1.2.16` 离线与重启测试为准：
- LangGraph 中断与节点重入：[Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
- LangGraph 持久执行与幂等边界：[Durable Execution](https://docs.langchain.com/oss/python/langgraph/durable-execution)
- LangGraph 状态与自定义 Reducer：[Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api#custom-reducers)

---

## 5. 本地领域代码核查与许可合规

### 5.1 CPU 基线与数据

以十天练习 Day 7 的 Repeat 算例和 TSFLab 的时间边界为起点，独立实现 Repeat 与固定窗口移动平均。先用相同预测起点检查历史可见范围和评分，再选一份有使用授权的小型 OilTemp、Energy 或 Power 快照。无需安装模型训练框架或下载权重。已有预测可按架构 §5.1.1 导入复算。

### 5.2 许可证与归属记录规范

- **已核验**：本地 `ResearchClaw/LICENSE` 为 **MIT License**（`Copyright (c) 2026 ResearchOps contributors`）。
- **待核查项**：PyMuPDF（AGPL/商业双许可，接入前按实际部署和分发方式评审）、ONNX Runtime（MIT）、`cross-encoder/ms-marco-MiniLM-L6-v2`（Apache-2.0，下载前复核 HuggingFace model card）以及各旁读仓库子目录许可。
- **复用/改造记录要求**：如后续复用或改造任何上游源码片段，须记录上游 URL、Commit、许可证与版权声明、目标文件路径、改动说明及覆盖测试。
