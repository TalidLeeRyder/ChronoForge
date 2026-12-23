# ChronoForge · 时间序列科研助手

在工作台中上传论文、跨篇核对指标、查看 PDF 原页，把确认过的研究决定带入下一次会话。可在「时序实验」上传 CSV、审批 CPU 对照实验、导入预测并核验结果。核心流程已在 2 核 4 GB 服务器运行，支持 MacBook Air 开发。详见[生产部署与恢复](deploy/README.md)。

## 自主研究（Phase 7–10）

1. 在「论文库」发布 PDF，或在「时序实验」上传 CSV 并完成诊断。
2. 在「科研对话」先选本地或在线，再打开「＋ → 研究模式 → 自主研究」。从同一菜单选择论文与数据。记忆可以手选最多四条，也可以勾选「本轮自动检索项目记忆并建议更新」。切换在线状态后重新确认数据与记忆。
3. 试问“逐篇提取异常检测方法，给出原文和局限”，或“设计 Hampel 清洗实验，检查周期 7”。打开「研究记录」查看取证与审查。实验方案需人工审批才会交给 CPU Worker。
4. 本地模式按规则取证。在线模式会将选中的论文片段、记忆、数据摘要及指标交给模型，可能多次计费。中断后先看研究记录，缺少审查的本地结果需人工核对。

自动检索默认关闭，每轮单独授权。系统仅在当前项目最近 64 条已确认记忆中检索，最多取 4 条，云端模型只能看到匹配内容。输入“我的研究方向是传感器漂移监测。”可以生成建议，在「研究记忆」确认后，在新会话启用自动检索并询问“下一阶段如何监测漂移？”。需要撤销时在记忆页操作，已发给在线模型的内容无法收回。

「研究记录」可查看本轮工具顺序、记忆召回数、MCP 快照摘要和审查结果。研究过程最多 4 轮、18 次工具尝试，规划、假设、写作、审查的单次模型等待上限分别为 45、40、100、55 秒，共享 300 秒研究预算。取消会停止应用端等待，服务商仍可能计费。

阶段模型与费率见 [.env.example](.env.example)。在线自主研究按每次 60,000 token 预留配额，实际用量取决于模型返回。普通对话保留快速路径。

## 在 Mac 上启动

准备 Python 3.12、uv、Node.js 22.13+ 和 Docker Compose。先启动 OrbStack 或 Docker Desktop，在仓库根目录运行以下命令。前两步只在首次启动或依赖、前端变更后执行。

```bash
uv sync --locked --python 3.12
(cd frontend && npm ci && npm run build)
docker compose --env-file /dev/null -p chronoforge-dev up -d --wait
.venv/bin/python -m alembic upgrade head
export CF_REDIS_URL=redis://127.0.0.1:56379/0
export CF_RESEARCH_STREAM=cf:research
.venv/bin/python -m chronoforge.web
```

另开终端，在项目根目录启动单个 CPU Worker。使用自定义数据库、存储路径或向量模型时，两个进程应共享相同的 CF_DATABASE_URL、CF_STORAGE、CF_EMBED_DIR 和 CF_QDRANT。也可以放到本地 .env。

```bash
CF_REDIS_URL=redis://127.0.0.1:56379/0 .venv/bin/python -m chronoforge.experiments.worker
```

1. 打开 [本地工作台](http://127.0.0.1:8765)。选择「首次使用？凭邀请码注册」，从本机 `artifacts/invite.txt` 复制邀请码，设置至少 8 位的密码。设置了 `CF_INVITE` 时使用该值。
2. 新建本地项目，点击「核对一项指标」并发送。未选论文时此示例使用人工核对数据，可在运行详情查看节点和工具事件。
3. 在「论文库」上传带文字层的 PDF，检查文件后点「确认发布」。选中一篇或多篇论文提问，点击回答下方的引用查看带高亮的原页。暂存和已撤回版本不参加新查询。
4. 在输入框左侧「＋ → 记录研究决定」中填写希望保留的决定。回答结束后确认或拒绝。等待审批时可以重启服务再回来继续。导师材料从「研究记忆」单独上传，仅在本地作为背景显示。

服务只监听回环地址，使用一个应用进程和两个研究任务线程。按 Ctrl+C 停止应用。可用 `docker compose --env-file /dev/null -p chronoforge-dev stop` 停止数据库并保留卷。开发库使用 Compose 内的本机默认密码。部署到其他机器前应单独配置数据库凭据、TLS、备份和资源限制。

## 对话与论文

点击论文库中的文件名、输入框或历史问题中的论文附件，或回答中的 `[1]` 等引用，可在对话旁阅读 PDF。桌面端默认左右等宽，拖动中线可调宽，双击恢复平分。小屏点「返回对话」继续输入。阅读器支持连续滚动、输入页码、缩放和查看原文摘录。有坐标的引用会高亮原文，同一文件的多个引用可在回答末尾展开。

从论文库打开已发布论文会同时选中它。点历史附件和引用只查看原文，需要继续追问时点「加入提问」。实际发送的选文以输入框中的文件名为准，关闭阅读器不移除选文。

输入框左侧「＋」里可以选择论文、研究模式和待确认记忆。右侧显示当前使用本地还是在线。普通问候和一般概念问答无需引用。显式选择「科研对话」可暂时忽略已选论文。自动模式下，指定原文但未选论文时会提示选文。已选论文时可直接提问，点击回答下方的来源查看原页。开启历史后，同一选文范围可接着问「那 720 步的 MAE 呢？」。用户选择的在线和历史选项在发送后按会话保存在当前浏览器标签页中。

### 论文概述与精读

单篇选文后可试「这是一篇什么样的论文？」和「逐章精读全文，分别说明贡献、实验和局限」。系统扫描已发布文本块，按章抽取摘要、方法和结论等代表段落。概述选至多 18 段，精读选至多 32 段，共用 16000 token 预算，单段可能截断。研究记录展示检索阶段的页数，最终引用还会经过筛选。具体术语走关键词和向量检索，查表优先 BM25。扫描件或标题识别异常仍可能漏段。

## 复现实验

1. 进入「时序实验」，点「使用趋势示例」。也可上传 UTF-8 CSV，必需列为 time、value，可选 series_id，每条序列使用等间隔整数时间或 ISO 日期时间。最多 5 MiB、5 万行、100 条序列。空值、NA、null 和 NaN 视为缺测，时间重复或间隔不一时不能建计划。
2. 查看诊断图，生成待审计划。下载 JSON 核对时间切分、阈值、样本量和哈希。批准后运行末值重复与尾部有效观测均值，验证起点按预测步长前移，逐步允许使用当时已观测到的数据。末尾 20% 不参与评分和调参。
3. 报告提供原尺度 MAE、MSE、RMSE、MASE、分步与异常切片、残差和指标 ID。MASE 仅对训练季节差分分母非零的序列计入，并标注 mase_n。可以下载预测模板，补全 y_pred 回传，服务端按五列键对齐并从原数据恢复真值。无法从预测文件证明外部模型没有偷看未来。
4. 反馈按同序列的相邻非重叠起点合块，固定随机种子 42 重采样 500 次。MAE 降幅的 95% 区间下界超过阈值才支持，上界不大于零判为反驳，其余或块数不足时结论不确定。后续只提议将窗口加一，需再次批准。可拒绝或等待预算耗尽，结论需在研究记忆里确认。

## 用真实论文复现

默认无需向量模型即可用 BM25 检索。可选下载器从 arXiv 和 Hugging Face 获取两篇指定论文、MiniLM 向量模型和重排模型，校验 SHA-256，已存在的文件不会覆盖。当前机器已准备好这些材料。要使用本地向量，先停止原 Web 进程，再按下列方式启动。

```bash
.venv/bin/python -m evals.fetch
CF_EMBED_DIR=artifacts/embedder .venv/bin/python -m chronoforge.web
```

将 `artifacts/lab/D.pdf` 和 `artifacts/lab/P.pdf` 分别上传并发布。选中两篇，提问「分别报告 D 表 2 和 P 表 3 中 DLinear 在 ETTh1 多变量预测 96 步的 MSE，每篇各保留一条来源。」两条结果均为 **0.375**，分别来自 D 第 5 页和 P 第 7 页。再问「仅依据 D 表 2，给出 DLinear 在 ETTh1 多变量预测 48 步的 MSE。」应提示缺证。

**核验范围** 目前按 PDF 哈希绑定 DLinear v3 和 PatchTST v2 的人工版面映射，从原页读取 ETTh1 表格数值。其他文献可检索、预览和引用原文，通用表格、扫描件 OCR 和任意结论的语义验证仍需人工处理。参考文献列表只提供未读线索。聊天中的实验方案是草案，真实执行需进入「时序实验」审批。

## 配置与数据边界

- 可选设置见 [.env.example](.env.example)。Web 和迁移命令只从本地配置加载 `CF_` 前缀，进程环境优先。模型适配器单独读取 `OPENAI_API_KEY`、`OPENAI_MODEL_ID` 和 `OPENAI_BASE_URL`。
- 只有授权云端的项目才可选择在线回答。在线生成可能发送问题及选中论文的片段，点击输入框右侧「本地」选择「在线对话」。开启「附上历史在线问答」后，从本会话最近 40 次成功运行中选取相同证据范围的在线问答，保留近期轮次和相关历史；更新前没有安全截断标记的旧回复不会发送。私有文档与记忆在本地拼入最终显示。模型生成稿只检查引用编号，需复查内容。首次在线使用可能下载 tiktoken 词表。
- 若另行配置云端 Embedding，授权项目同步发布时会发送论文片段，检索时会发送查询，即使回答选择本地模式也会使用已配置的云端向量。外部搜索将关键词发给勾选的学术站点。限流和验证页按来源单独提示。
- 身份使用可注销的 HttpOnly Cookie，数据库只存随机票据的摘要。会话二次确认删除后移除消息、隐藏会话，保留已入库论文、独立记忆、分支快照、运行记录和检查点。备份需同时覆盖 PostgreSQL 卷和 `CF_STORAGE`。请勿将 `artifacts/` 或 `.env` 提交到版本库。
- 单机调度适用于本阶段。服务重启后可手动恢复中断任务，已写入的审批通过检查点继续。中断的在线调用无法保证只计费一次。Redis Streams 负责 PDF 发布、索引、诊断和 CPU 评分。未配 Redis 时 PDF 在请求内发布，实验任务保留在 PostgreSQL，需运行 Worker 才会消费。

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


### 队列与九维评测

启动本机 Compose 并准备好两篇基准论文和本地模型后运行。只连接测试实例。

```bash
CF_TEST_REDIS=redis://127.0.0.1:56379/12 CF_EMBED_DIR=artifacts/embedder .venv/bin/python evals/run_suite.py --rag
docker compose -p chronoforge-dev exec redis redis-cli XINFO GROUPS cf:tasks
docker compose -p chronoforge-dev exec redis redis-cli XPENDING cf:tasks cf-workers
```

评测输出 artifacts/checks/scorecard.json 与 scorecard.md，按测试覆盖维度统计并保存逐项结果和上次通过数。跳过测试时以非零状态退出。检索成绩来自另跑的固定语料，离线成本为零。跨账号用例、故障注入和真实消息接管见 [test_workbench](tests/test_workbench.py) 和 [test_streams](tests/test_streams.py)。XACK 清除待确认记录，消息仍可在 XLEN 中计数，直到流被裁剪。
