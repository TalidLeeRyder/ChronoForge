# ChronoForge · 时间序列科研助手

在工作台中上传论文、跨篇核对指标、查看 PDF 原页，把确认过的研究决定带入下一次会话。当前实现覆盖 Phase 1–3 的核心工作流。MacBook Air 本地可用，无需 GPU 或付费模型。目标服务器为 2 核 4 GB，容量尚待实机测试。

## 在 Mac 上启动

准备 Python 3.12、uv、Node.js 22 和 Docker Compose。先启动 OrbStack 或 Docker Desktop，在仓库根目录运行以下命令。前两步只在首次启动或依赖、前端变更后执行。

```bash
uv sync --locked --python 3.12
(cd frontend && npm ci && npm run build)
docker compose --env-file /dev/null -p chronoforge-dev up -d --wait
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m chronoforge.web
```

1. 打开 [本地工作台](http://127.0.0.1:8765)。选择「首次使用？凭邀请码注册」，从本机 `artifacts/invite.txt` 复制邀请码，设置至少 8 位的密码。设置了 `CF_INVITE` 时使用该值。
2. 新建本地项目，点击「核对一项指标」并发送。未选论文时此示例使用人工核对数据，可在运行详情查看节点和工具事件。
3. 在「论文库」上传带文字层的 PDF，检查文件后点「确认发布」。选中一篇或多篇论文提问，点击回答下方的引用查看带高亮的原页。暂存和已撤回版本不参加新查询。
4. 在「记忆」中填写希望保留的决定。回答结束后确认或拒绝。等待审批时可以重启服务再回来继续。导师材料从「研究记忆」单独上传，仅在本地作为背景显示。

服务只监听回环地址，使用一个应用进程和两个研究任务线程。按 Ctrl+C 停止应用。可用 `docker compose --env-file /dev/null -p chronoforge-dev stop` 停止数据库并保留卷。开发库使用 Compose 内的本机默认密码。部署到其他机器前应单独配置数据库凭据、TLS、备份和资源限制。

## 用真实论文复现

默认无需向量模型即可用 BM25 检索。可选下载器从 arXiv 和 Hugging Face 获取两篇指定论文、MiniLM 向量模型和重排模型，校验 SHA-256，已存在的文件不会覆盖。当前机器已准备好这些材料。要使用本地向量，先停止原 Web 进程，再按下列方式启动。

```bash
.venv/bin/python -m evals.fetch
CF_EMBED_DIR=artifacts/embedder .venv/bin/python -m chronoforge.web
```

将 `artifacts/lab/D.pdf` 和 `artifacts/lab/P.pdf` 分别上传并发布。选中两篇，提问「分别报告 D 表 2 和 P 表 3 中 DLinear 在 ETTh1 多变量预测 96 步的 MSE，每篇各保留一条来源。」两条结果均为 **0.375**，分别来自 D 第 5 页和 P 第 7 页。再问「仅依据 D 表 2，给出 DLinear 在 ETTh1 多变量预测 48 步的 MSE。」应提示缺证。

**核验范围** 目前按 PDF 哈希绑定 DLinear v3 和 PatchTST v2 的人工版面映射，从原页读取 ETTh1 表格数值。其他文献可检索、预览和引用原文，通用表格、扫描件 OCR 和任意结论的语义验证仍需人工处理。参考文献列表只提供未读线索。实验设计、交接和结果分析仅生成草案，不运行实验。

## 配置与数据边界

- 可选设置见 [.env.example](.env.example)。Web 和迁移命令只从本地配置加载 `CF_` 前缀，进程环境优先。模型适配器单独读取 `OPENAI_API_KEY`、`OPENAI_MODEL_ID` 和 `OPENAI_BASE_URL`。
- 只有授权云端的项目才可选择在线回答。在线生成可能发送问题及选中论文的片段，勾选历史才附加同会话之前标为在线的提问。私有文档与记忆在本地拼入最终显示。模型生成稿只检查引用编号，需复查内容。首次在线使用可能下载 tiktoken 词表。
- 若另行配置云端 Embedding，授权项目发布时会发送论文片段，检索时会发送查询，即使回答选择本地模式也会使用已配置的云端向量。外部搜索将关键词发给勾选的学术站点。限流和验证页按来源单独提示。
- 身份使用可注销的 HttpOnly Cookie，数据库只存随机票据的摘要。会话二次确认删除后移除消息、隐藏会话，保留已入库论文、独立记忆、分支快照、运行记录和检查点。备份需同时覆盖 PostgreSQL 卷和 `CF_STORAGE`。请勿将 `artifacts/` 或 `.env` 提交到版本库。
- 单机调度适用于本阶段。服务重启后可手动恢复中断任务，已写入的审批通过检查点继续。中断的在线调用无法保证只计费一次。Phase 4 保留 Redis Streams、Outbox 与 CPU 评分的学习计划。

## 开发与验收

```bash
.venv/bin/python -m pytest
(cd frontend && npm test && npm run build)
.venv/bin/python -m chronoforge replay
.venv/bin/python -m chronoforge graph
cmp artifacts/q01-replay.json artifacts/q01-graph.json
CF_EMBED_DIR=artifacts/embedder .venv/bin/python -m evals.retrieval_eval --reindex
```

- [工作台测试](tests/test_workbench.py) 默认使用临时 SQLite。下载样例后自动通过 API 验证 [12 道题](evals/cases.jsonl)，缺少 PDF 时跳过该项。可将 `CF_TEST_DB` 指向**独立空测试库**复测 PostgreSQL，测试会建立表、写入数据并执行启动恢复。
- 最后一条命令需要 Qdrant 和下载材料，产出 `artifacts/lab/report.json`、逐题命中记录和 `answers.jsonl`。Top-5 对比统计前 10 题，12 题完整评测按篇扩大召回，不能混用两个口径。
- [浏览器冒烟测试](evals/browser_check.py) 需要 Playwright 和 Chromium。用独立的 `CF_DATABASE_URL`、`CF_STORAGE`、`CF_PORT=8766` 和测试专用 `CF_INVITE` 启动迁移后的工作台，在同一邀请码环境运行 `python -m evals.browser_check`。该脚本新建测试用户并发布示例论文。
- [命令行入口](chronoforge/__main__.py) 保留 `inspect`、`replay`、`graph`、`check-env`、`live`。后者联网并可能计费。对照 [手写流程](chronoforge/agent.py)、[工具授权](chronoforge/runtime/__init__.py)、[事件追踪](chronoforge/tracing.py)、[固定图](chronoforge/graph/__init__.py) 和 [动态研究图](chronoforge/graph/research.py) 学习实现。
- 更多细节见 [实施和验收记录](docs/IMPLEMENTATION_PLAN.md)、[目标架构](docs/ARCHITECTURE.md)、[ResearchClaw 源码对照](docs/REFERENCES.md) 和启动后的 [API 文档](http://127.0.0.1:8765/docs)。
