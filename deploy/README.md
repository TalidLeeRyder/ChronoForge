# ChronoForge 单机 Docker 部署

当前服务器为 SSH 别名 `jincheng-server`，部署目录为 `/opt/chronoforge`。应用和 PostgreSQL 通过独立的 Compose 网络通信。仅在服务器回环地址发布应用的 8765 端口。使用一个应用进程、两个任务线程。容器自动重启，应用启动前执行 Alembic 迁移。

## 公网访问

使用 https://station.jcfresh.xyz/ 。服务器上的 Nginx 代理首页、/assets/ 和 /api/v1/，保留 /app-api/station/mini/ 和 ACME 验证路径。站点配置位于 /etc/nginx/sites-enabled/station.jcfresh.xyz，原始备份在 /opt/chronoforge/station.before-chronoforge。chronoforge-limits.conf 位于 /etc/nginx/conf.d/，chronoforge-site.conf 位于 /etc/nginx/snippets/。修改后执行 nginx -t、systemctl reload nginx 并实际验证注册、登录和 SSE。更换限流键时须使用新的共享区名。

生产目录保留 compose.override.yaml、cl100k_base、model.env 和 .env。前两项分别用于 HTTPS 代理设置和离线分词缓存。CF_PROXY_GATEWAY 必须对应 chronoforge_default 的网关，重建网络后检查并重新创建 app。生产登录 Cookie 强制 HTTPS。不要把服务器配置中的密钥复制到仓库。

## Mac 诊断隧道

已有隧道时打开 http://127.0.0.1:18765/ 。连接断开后运行下列命令并保留该终端。

```bash
ssh -NT -o ExitOnForwardFailure=yes -o ServerAliveInterval=45 -L 127.0.0.1:18765:127.0.0.1:8765 jincheng-server
```

服务器账号和数据独立于 Mac。邀请码保存在本机已忽略的 `artifacts/jincheng-server-invite.txt`，服务端来自部署目录的 `.env` 中的 CF_INVITE。不要将凭据文件纳入 Git。登录请用公网 HTTPS 域名，隧道仅用于诊断。

## 检查和管理

```bash
ssh jincheng-server
cd /opt/chronoforge
docker compose ps
docker compose logs --tail=60 app
docker compose restart app
```

应用文件卷为 `chronoforge_files`，数据库卷为 `chronoforge_pg`。备份时一起保留文件卷、数据库逻辑备份、.env 和 model.env。不要执行带 -v 的 down。当前启用本地向量、Qdrant 和 CPU 重排，向量服务不可用时保留 BM25。启用在线回答前先确认服务器能访问模型接口和 tiktoken 词表源，在服务器权限 600 的 model.env 内配置 OPENAI_BASE_URL、OPENAI_MODEL_ID、OPENAI_API_KEY，然后执行 `docker compose up -d --no-build --force-recreate --no-deps app`。

## 更新现有部署

在本机项目根目录运行。脚本使用已提交的 HEAD 作为应用源码，使用工作区 deploy 中的部署定义；需要 uv、npm、Docker 和 Linux amd64 容器支持。每次创建独立目录，避免混入旧源码。构建产物不包含本地账号、密钥和上传文件。已下载的两个本地模型随部署包单独传输。

```bash
out=$(mktemp -d)
bash deploy/bundle.sh "$out"
rsync -az --exclude=node_modules "$out/" jincheng-server:/opt/chronoforge/next/
```

在服务器备份数据并核对新版本后，进入部署目录执行以下命令。保留原 .env 与 model.env，备份旧构建上下文。若数据库结构有不兼容变更，回滚镜像还需要配套的数据库恢复方案。

```bash
cd /opt/chronoforge
set -e
backup="previous-$(date +%Y%m%d-%H%M%S)"
mkdir "$backup"
mv build VERSION compose.yaml "$backup/"
mv next/build next/VERSION next/compose.yaml .
cp next/backup.sh next/check_lab.py next/check_research.py next/rebuild_vectors.py .
sed -i "s/^CF_VERSION=.*/CF_VERSION=$(cat VERSION)/" .env
docker compose config -q
docker compose build app
docker compose up -d --no-build --pull never --wait
docker compose ps
```

新服务器首次部署需准备 Docker Compose、postgres:16-bookworm 与 python:3.12-slim-bookworm，将打包目录直接同步到全新部署目录，在该目录初始化配置后执行上面最后四行。

```bash
umask 077
test ! -e .env && printf 'CF_VERSION=%s\nCF_PG_PASSWORD=%s\nCF_INVITE=%s\n' "$(cat VERSION)" "$(openssl rand -hex 32)" "$(openssl rand -hex 14)" > .env
touch model.env
```

## Phase 6 运行配置

生产使用宿主机现有 Nginx 终止 HTTPS，前端由 app 提供。PostgreSQL、Redis 7.4、Qdrant 和单 CPU Worker 只使用内部网络。新机器在离线启动前还需准备 compose.yaml 所列 Redis 和固定摘要的 Qdrant 镜像。打包前运行 `.venv/bin/python -m evals.fetch` 并核实本机 artifacts/embedder、artifacts/reranker 已就绪。部署目录需包含同名两个目录，权限允许容器内 UID 10001 读取。更新时保留这两个目录和 tiktoken 缓存。构建脚本从已提交的 HEAD 读取源代码，未提交代码不会随 git archive 发布。不要公开 model.env、.env 和备份文件。

进入 /opt/chronoforge 后可运行以下检查。首次切换本地向量模型时，reindex 会为已发布且索引键不匹配的版本创建任务，按所属用户计一次请求。只有在确定 Redis 与 Worker 都可用后再执行。

```bash
docker compose ps
docker compose exec -T worker python -m chronoforge.experiments.reindex
docker compose exec -T redis redis-cli XINFO GROUPS cf:tasks
docker compose exec -T redis redis-cli XPENDING cf:tasks cf-workers
docker compose exec -T postgres psql -U forge -d forge -c 'select kind,status,count(*) from tasks group by kind,status'
docker compose exec -T app python - < check_lab.py
```

check_lab.py 创建独立临时数据库与 Stream，使用合成数据和独立测试客户端并发提交，以 Worker 的 deliver 函数消费，并在退出时清理。正式 Worker 另经生产论文索引任务验证。Redis 暂不可用时 PostgreSQL 继续保存任务和 Outbox。恢复后检查 Worker 日志和消费组，错误任务可在「时序实验 → 后台任务」恢复。租约 60 秒，20 秒续约，最多自动尝试 3 次。取消阻止旧结果提交，已开始的 CPU 操作可能继续到返回。

### 账号与配额

注册沿用服务端 CF_INVITE，注册后的账号默认无管理权限。管理员需在服务器 .env 将 CF_ADMIN_ID 设为核对过的现有用户 UUID，然后重建 app。可用 `docker compose exec postgres psql -U forge -d forge -c 'select id,name from users'` 在受信终端核对。生产未自动授予管理员权限。

登录后 GET /api/v1/account 查看用量。管理员通过 GET 和 POST /api/v1/admin/users 列举或创建账号，创建时提交 name 和 password。PATCH /api/v1/admin/users/{id} 接收 requests、tokens、disabled，停用会撤销会话。写接口需同源、登录 Cookie 和 X-Forge 请求头值 1。每日 UTC 零点起默认 100 次、200000 token 预算。计数覆盖研究提交、在线标题、资料上传和后台任务等操作，读请求另由 Nginx 限速。在线对话固定预留 18000，在线标题预留 1000，未按供应商实际账单结算。

### 备份与恢复

在部署目录执行 `bash backup.sh`，默认创建仅属主可读的时间戳目录，保存 PostgreSQL 自定义格式转储、内容寻址文件、镜像清单与 SHA256SUMS。配置、密钥和 CPU 权重需单独妥善保存。此脚本不自动安排定时或异地复制。备份前暂停清理作业，避免删除转储所引用的文件。

先在新部署目录使用独立 Compose 项目和空卷恢复，确认不会复用生产卷。复制配置后使用独立的本机绑定端口，避免与原服务冲突。下列命令假定已备好匹配的应用镜像，且目标数据库和文件卷为空。

```bash
set -e
dst=/path/to/backup
(cd "$dst" && sha256sum -c SHA256SUMS)
docker compose up -d --wait postgres redis qdrant
docker compose exec -T postgres pg_restore -U forge -d forge --exit-on-error < "$dst/forge.dump"
docker compose run --rm -T --no-deps app tar -C /app/artifacts -xzf - < "$dst/data.tgz"
docker compose run --rm -T --no-deps worker python - < rebuild_vectors.py
docker compose up -d --no-build --pull never --wait
```

Redis 和 Qdrant 可从持久任务和论文块重建。恢复后检查待处理任务、发布页数及原文高亮，再切流量。此次已校验压缩包和摘要，在独立数据库成功恢复至 0008_accounts 并复核 775 个片段。尚未演练整机重装。

### 资源观测

2 核服务器在索引、模型冒烟及短时并发演练期间的整机已用内存采样约 1.24–1.59 GiB，已有 swap 占用，不能据此推算长期上限。容器 cgroup 记录 app 峰值约 605 MiB，Worker 峰值约 484 MiB。Worker 上限由 512 调到 640 MiB，app 768 MiB、PG 384 MiB、Qdrant 320 MiB、Redis 128 MiB。未观察到 OOM，未做持续满负载压测。高并发时优先限制单次文件和并发，不宜直接增加 Worker 数量。

## Phase 10 研究验收

保持单个 app、单个 worker。app 通过 CF_RESEARCH_STREAM 消费研究任务。保持旧版镜像、Compose 和数据备份，待排队、执行任务及实验租约均已清空再切换。模型与费率覆盖项见项目根目录 .env.example，通过容器的模型环境文件注入。

在部署目录执行 `docker compose exec -T app python - < check_lab.py`，使用临时 PostgreSQL 库与独立 Redis 流验证研究及实验。4 个客户端共提交 8 个研究任务及重复请求，检查跨账号隔离、自动记忆、MCP 实验读取与幂等性。临时库在脚本退出时销毁。另可显式运行 `docker compose run --rm -T --no-deps app python -u - < check_research.py`，使用临时 SQLite 和合成 PDF 调用真实模型，会消耗在线额度。后者仅验证一个小样本，无法代表多篇论文质量。
