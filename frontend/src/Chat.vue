<script setup lang="ts">
import { watch, ref, onMounted, onUnmounted, nextTick, computed } from "vue";
import {
  ArrowUp,
  LoaderCircle,
  CircleAlert,
  Plus,
  Cloud,
  HardDrive,
  X,
  History,
  SlidersHorizontal,
  FileText,
  BookOpen,
  Layers3,
  FlaskConical,
  Square,
  Check,
  ChevronDown,
  NotebookPen,
  PanelRight,
  Library,
} from "lucide-vue-next";
import {
  api,
  root,
  markdown,
  report,
  modes,
  statuses,
  sample,
  type Project,
  type Paper,
  type Room,
  type Run,
  type EventRow,
} from "./api";
import Answer from "./Answer.vue";
import { reference, paperStart, type Reading } from "./reader";
import MenuButton from "./MenuButton.vue";
import Landscape from "./Landscape.vue";
const show = defineModel<boolean>("show", { required: true });
const modeItems = Object.entries(modes).map(([value, label]) => ({
  value,
  label,
}));
const datasetItems = computed(() => [
  { value: "", label: "不使用" },
  ...datasets.value.map((d) => ({ value: d.id, label: d.name })),
]);
const props = defineProps<{
  project: Project;
  session: string;
  archived: boolean;
  papers: Paper[];
  attachments: Paper[];
  reading?: Reading;
}>();
const selected = defineModel<string[]>("selected", { required: true });
const published = computed(() =>
  props.papers.filter((p) => p.status === "published"),
);
const byId = computed(() => new Map(props.papers.map((p) => [p.id, p])));
function attachedPapers(ids: string[]) {
  return ids.map((id) => byId.value.get(id)).filter((p): p is Paper => !!p);
}
const emit = defineEmits<{
  read: [target: Reading];
  opened: [id: string];
  refresh: [];
  restore: [];
}>();
const prefKey = (id: string) => "cf_chat:" + props.project.id + ":" + id;
const stored =
  props.session && props.project.cloud
    ? sessionStorage.getItem(prefKey(props.session))
    : null;
const datasets = ref<any[]>([]),
  memories = ref<any[]>([]),
  datasetId = ref(""),
  autoMemory = ref(false),
  memoryIds = ref<string[]>([]),
  planId = ref("");
async function loadResearch() {
  try {
    const url = "/projects/" + props.project.id;
    const [lab, rows] = await Promise.all([
      api(url + "/lab"),
      api(url + "/memories"),
    ]);
    datasets.value = lab.datasets.filter((d: any) => d.profile);
    memories.value = rows.filter((m: any) => m.state === "confirmed");
  } catch (e) {
    report(e);
  }
}
async function proposeStudy() {
  const details = run.value?.details;
  if (!details?.dataset || !details.draft) return;
  try {
    const res = await api(
      "/datasets/" + details.dataset + "/plans",
      details.draft,
    );
    planId.value = res.id;
  } catch (e) {
    report(e);
  }
}
const includeHistory = ref(stored === "history");
const composer = ref<HTMLFormElement>();
const editor = ref<HTMLTextAreaElement>();
const panel = ref<"tools" | "papers" | "model" | null>(null);
function outside(event: Event) {
  if ((event.target as Element)?.closest(".flyout")) return;
  if (!composer.value?.contains(event.target as Node)) panel.value = null;
}
const panelHeight = ref(360);
function placePanel() {
  const form = composer.value;
  if (!form || !panel.value) return;
  const top = form.closest(".conversation")?.getBoundingClientRect().top ?? 0;
  panelHeight.value = Math.min(
    380,
    form.getBoundingClientRect().top - top - 14,
  );
}
watch(panel, async (value, _, onCleanup) => {
  if (!value || !composer.value) return;
  const observer = new ResizeObserver(placePanel);
  observer.observe(composer.value);
  onCleanup(() => observer.disconnect());
  await nextTick();
  placePanel();
  composer.value
    ?.querySelector<HTMLElement>(".popup button, .popup input")
    ?.focus({ preventScroll: true });
});
function resize() {
  const el = editor.value;
  if (!el) return;
  el.style.height = "auto";
  el.style.height = Math.min(el.scrollHeight, 165) + "px";
}
function closePanel() {
  panel.value = null;
  nextTick(() => editor.value?.focus());
}

const q = ref(""),
  mode = ref("auto"),
  live = ref(!!stored),
  busy = ref(false),
  open = ref(false),
  remember = ref("");
watch(q, () => nextTick(resize));
watch(mode, (v) => {
  datasetId.value = "";
  autoMemory.value = false;
  memoryIds.value = [];
  if (v === "autonomous") loadResearch();
});
watch(live, () => {
  datasetId.value = "";
  autoMemory.value = false;
  memoryIds.value = [];
});
const room = ref<Room>(),
  run = ref<Run>(),
  feed = ref<HTMLElement>();
let source: EventSource | undefined,
  disposed = false,
  retries = 0,
  timer: number | undefined;
const atBottom = ref(true);
function trackPosition() {
  const el = feed.value;
  if (el)
    atBottom.value = el.scrollHeight - el.scrollTop - el.clientHeight < 64;
}
const last = () =>
  nextTick(() => {
    if (feed.value) feed.value.scrollTop = feed.value.scrollHeight;
  });
const active = computed(() =>
  ["running", "queued", "waiting_approval"].includes(run.value?.status ?? ""),
);
const streamFailure = computed(() => {
  const code = run.value?.events.find((e) => e.type === "run.failed")?.payload
    .error;
  if (code === "OutputLimitError") return "已达到模型输出上限，请分段提问。";
  if (code === "TimeoutError" || code === "ReadTimeout")
    return "模型生成超时，请稍后重试。";
  if (code === "ConnectionError" || code === "RemoteProtocolError")
    return "模型连接中断，请稍后重试。";
  return "";
});
const failure = computed(() => {
  if (streamFailure.value) return streamFailure.value;
  const detail = run.value?.events.find(
    (e) => e.type === "run.failed",
  )?.payload;
  if (detail?.hint) return detail.hint + "（HTTP " + detail.status + "）";
  if (detail?.error === "HTTPStatusError")
    return "在线服务返回错误。请检查 API 密钥与模型配置，或取消「在线」使用本地检索。";
  return "运行失败，请打开研究记录查看失败步骤。";
});
const pending = computed(() => active.value || busy.value);
const nodes: Record<string, string> = {
  plan: "路由与计划",
  supervise: "研究主管",
  hypothesis: "提出假设",
  observe: "工具执行",
  critic: "独立审查",
  report: "整理报告",
  constraints: "约束检查",
  suggest_memory: "提出记忆建议",
  search_memory: "检索记忆",
  inspect_dataset: "诊断数据",
  read_results: "读取实测结果",
  method_guide: "查阅方法",
  draft_plan: "拟定假设",
  read_paper: "阅读论文",
  read: "原文检索",
  validate: "证据核验",
  write: "整理回答",
  approve: "确认研究记忆",
  search_papers: "检索论文",
  literature_compare: "跨篇比较",
};
const labels: Record<string, string> = {
  "mcp.read": "MCP 取证",
  "memory.proposed": "已生成记忆建议，请在研究记忆中确认",
  "memory.recalled": "项目记忆检索",
  "agent.schedule": "本轮工具顺序",
  "agent.request": "请求模型",
  "agent.usage": "推理完成",
  "agent.plan": "研究步骤",
  "agent.observed": "工具结果",
  "agent.context": "上下文",
  "agent.replan": "补充取证",
  "agent.review": "证据审查",
  "agent.degraded": "回退到本地",
  "run.queued": "已排队",
  "run.running": "开始运行",
  "node.started": "执行中",
  "node.completed": "完成",
  "node.failed": "失败",
  "tool.denied": "拒绝",
  "tool.succeeded": "成功",
  "tool.failed": "失败",
  "paper.coverage": "阅读范围",
  "tool.started": "开始调用",
  "run.succeeded": "运行完成",
  "model.completed": "模型返回",
  "model.usage": "Token 用量",
  "run.failed": "失败",
  "approval.requested": "待审批",
  "approval.resolved": "已审批",
  "artifact.created": "查看检索产物",
  "skill.loaded": "已加载技能",
  "run.cancelled": "已取消",
  "run.interrupted": "中断",
};
const suggestions = [
  {
    icon: BookOpen,
    title: "核对一项指标",
    hint: "使用 DLinear 样例演示",
    text: sample,
  },
  {
    icon: Layers3,
    title: "比较多篇论文",
    hint: "对照预测窗口与实验设置",
    text: "比较所选论文的实验设置、方法和局限。",
  },
  {
    icon: FlaskConical,
    title: "设计对照实验",
    hint: "从可验证的假设开始",
    text: "实验设计：比较固定窗口移动平均和 Repeat 的预测误差。",
  },
];
async function restore() {
  if (!props.session) return;
  const result = await api<Room>("/sessions/" + props.session);
  if (disposed) return;
  room.value = result;
  if (result.last_run) await watchRun(result.last_run.id);
  last();
}
onMounted(() => {
  document.addEventListener("pointerdown", outside);
  window.addEventListener("resize", placePanel);
  restore().catch(report);
});
onUnmounted(() => {
  document.removeEventListener("pointerdown", outside);
  window.removeEventListener("resize", placePanel);
  disposed = true;
  source?.close();
  window.clearTimeout(timer);
});
async function watchRun(id: string, follow = true) {
  source?.close();
  const r = await api<Run>("/runs/" + id);
  if (disposed) return;
  run.value = r;
  if (!["running", "queued"].includes(r.status)) {
    room.value = await api("/sessions/" + props.session);
    emit("refresh");
    if (follow || atBottom.value) last();
    return;
  }
  const es = new EventSource(
    root + "/runs/" + id + "/events?after=" + r.last_seq,
  );
  source = es;
  function resync() {
    if (disposed || es !== source) return;
    es.close();
    if (++retries > 8) {
      report("连接中断，请刷新页面取回已保存的状态");
      return;
    }
    timer = window.setTimeout(() => watchRun(id).catch(report), 350);
  }
  es.onerror = resync;
  es.addEventListener("stream.reset", resync);
  for (const kind of [...Object.keys(labels), "model.delta", "answer.final"]) {
    es.addEventListener(kind, (event) => {
      if (es !== source || disposed || !run.value) return;
      const e = JSON.parse((event as MessageEvent).data) as EventRow;
      const view = run.value;
      if (e.seq <= view.last_seq) return;
      if (e.seq !== view.last_seq + 1) {
        resync();
        return;
      }
      retries = 0;
      view.last_seq = e.seq;
      if (kind === "model.delta") view.answer += e.payload.text;
      else if (kind === "answer.final") {
        view.answer = e.payload.text;
        view.sources = e.payload.sources;
        view.details = e.payload.details;
      } else view.events.push(e);
      if (
        [
          "run.succeeded",
          "run.failed",
          "run.cancelled",
          "run.interrupted",
          "approval.requested",
        ].includes(kind)
      ) {
        es.close();
        source = undefined;
        watchRun(id, false).catch(report);
      }
      if (atBottom.value) last();
    });
  }
}
let retryKey = "",
  retryBody = "",
  draftSession = "";
async function send() {
  const text = q.value.trim();
  if (!text || pending.value || props.archived) return;
  busy.value = true;
  panel.value = null;
  try {
    if (!props.session && !draftSession) {
      const created = await api<Room>(
        "/projects/" + props.project.id + "/sessions",
        {
          title: "新会话",
        },
      );
      draftSession = created.id;
    }
    const id = props.session || draftSession;
    if (disposed) return;
    const body = {
      question: text,
      mode: mode.value,
      paper_ids: selected.value,
      ...(mode.value === "autonomous"
        ? {
            dataset_id: datasetId.value || null,
            memory_ids: memoryIds.value,
            auto_memory: autoMemory.value,
          }
        : {}),
      live: live.value,
      remember: remember.value,
      include_history: live.value && includeHistory.value,
    };
    if (retryBody !== JSON.stringify(body)) {
      retryKey = crypto.randomUUID();
      retryBody = JSON.stringify(body);
    }
    const receipt = await api(
      "/sessions/" + id + "/runs",
      body,
      "POST",
      retryKey,
    );
    if (disposed) return;
    if (live.value)
      sessionStorage.setItem(
        prefKey(id),
        includeHistory.value ? "history" : "online",
      );
    else sessionStorage.removeItem(prefKey(id));
    q.value = "";
    planId.value = "";
    autoMemory.value = false;
    memoryIds.value = [];
    datasetId.value = "";
    remember.value = "";
    open.value = false;
    retryBody = "";
    if (!props.session) {
      emit("opened", id);
      return;
    }
    room.value = await api("/sessions/" + id);
    await watchRun(receipt.run_id);
    last();
  } catch (e) {
    if (draftSession) emit("refresh");
    report(e);
  } finally {
    busy.value = false;
  }
}
async function action(decision: string) {
  if (!run.value) return;
  const id = run.value.run_id;
  try {
    await api(
      ["recover", "cancel"].includes(decision)
        ? "/runs/" + id + "/" + decision
        : "/approvals/" + id + "/decision",
      decision === "cancel" || decision === "recover" ? {} : { decision },
    );
    await watchRun(id);
  } catch (e) {
    report(e);
  }
}
let lastAnchor: HTMLElement | undefined;
function read(target: Reading, anchor?: HTMLElement) {
  lastAnchor = anchor;
  const top = anchor?.getBoundingClientRect().top;
  show.value = false;
  panel.value = null;
  emit("read", target);
  // Keep the clicked citation in view when the answer reflows into a column.
  nextTick(() => {
    if (feed.value && anchor && top !== undefined)
      feed.value.scrollTop += anchor.getBoundingClientRect().top - top;
    else if (atBottom.value) last();
    resize();
  });
}
watch(
  () => props.reading,
  (value) => {
    if (value) return;
    const anchor = lastAnchor;
    const bounds = feed.value?.getBoundingClientRect();
    const top = anchor?.getBoundingClientRect().top;
    if (atBottom.value) last();
    else if (
      bounds &&
      anchor?.isConnected &&
      top !== undefined &&
      top >= bounds.top &&
      top <= bounds.bottom
    ) {
      nextTick(() => {
        if (feed.value)
          feed.value.scrollTop += anchor.getBoundingClientRect().top - top;
      });
    }
    lastAnchor = undefined;
    nextTick(resize);
  },
);
function suggest(i: number) {
  if (i === 0) selected.value = [];
  if (i === 1 && selected.value.length < 2) {
    mode.value = "cross_paper_synthesis";
    q.value = suggestions[i].text;
    panel.value = "papers";
    return;
  }
  mode.value = ["auto", "cross_paper_synthesis", "experiment_design"][i];
  q.value = suggestions[i].text;
  nextTick(() => editor.value?.focus());
}
const welcome = computed(
  () =>
    !props.archived &&
    !room.value?.messages.length &&
    (!props.session || !!room.value),
);
const selectedContext = computed(() =>
  [
    datasets.value.find((d) => d.id === datasetId.value)?.name,
    autoMemory.value
      ? "自动检索记忆"
      : memoryIds.value.length
        ? memoryIds.value.length + " 条记忆"
        : "",
  ]
    .filter(Boolean)
    .join(" · "),
);
</script>
<template>
  <div class="chat">
    <section class="conversation" :class="{ welcome }">
      <div v-if="welcome" class="intro">
        <Landscape />
        <h1>今天想研究什么？</h1>
      </div>
      <div v-else class="feed" ref="feed" @scroll="trackPosition">
        <div class="thread" v-if="room?.messages.length">
          <article v-for="m in room.messages" :key="m.id" :class="m.role">
            <small v-if="m.role === 'assistant'"
              ><img src="./mark.svg" alt="" width="19" height="19" />
              ChronoForge</small
            >
            <Answer
              v-if="m.role === 'assistant'"
              :message="m"
              :reading="reading"
              @read="read"
            />
            <div v-else>
              <div class="sent-papers" v-if="m.paper_ids?.length">
                <button
                  v-for="file in attachedPapers(m.paper_ids)"
                  :key="file.id"
                  :title="'阅读 ' + file.title"
                  @click="
                    read(paperStart(file), $event.currentTarget as HTMLElement)
                  "
                >
                  <FileText /><span class="truncate">{{ file.title }}</span>
                </button>
              </div>
              {{ m.content }}
            </div>
          </article>
          <article v-if="run && active" class="prose">
            <small
              ><LoaderCircle class="working" />{{ statuses[run.status] }} ·
              {{ labels[run.events.at(-1)?.type || ""] || "准备中" }}</small
            >
            <div v-html="markdown(run.answer)"></div>
          </article>
          <article
            v-if="run?.status === 'failed' && streamFailure && run.answer"
            class="prose"
          >
            <small><CircleAlert /> 未完成的回答 · 引用未经核验</small>
            <div v-html="markdown(run.answer)"></div>
          </article>
          <div
            v-if="run?.status === 'succeeded' && run.details.draft"
            class="actions"
          >
            <button v-if="!planId" class="primary" @click="proposeStudy">
              保存为待审清洗计划
            </button>
            <RouterLink v-else to="/lab"
              >查看并审批计划 {{ planId.slice(0, 8) }} →</RouterLink
            >
          </div>
          <div v-if="run?.approval" class="card">
            <strong>将这项决定写入研究记忆？</strong>
            <p>{{ run.approval }}</p>
            <div class="actions">
              <button @click="action('rejected')">拒绝</button
              ><button class="primary" @click="action('approved')">
                确认保存
              </button>
            </div>
          </div>
          <p class="danger" v-if="run?.status === 'failed'">
            {{ failure }}
          </p>
          <button
            v-if="run?.status === 'interrupted'"
            @click="action('recover')"
          >
            从检查点恢复
          </button>
        </div>
      </div>
      <div v-if="archived" class="archived-info">
        此会话已归档<button class="secondary" @click="emit('restore')">
          取消归档
        </button>
      </div>
      <div class="compose-wrap" v-else>
        <form
          class="compose"
          ref="composer"
          @submit.prevent="send"
          @keydown.esc.prevent="closePanel"
        >
          <div
            v-if="panel"
            class="popup"
            :style="{ '--panel-height': panelHeight + 'px' }"
            :class="{ right: panel === 'model', floating: panelHeight < 152 }"
          >
            <template v-if="panel === 'tools'">
              <button type="button" @click="panel = 'papers'">
                <FileText />选择论文<span>{{ selected.length || "" }}</span>
              </button>
              <div class="mode-choice">
                <SlidersHorizontal />研究模式
                <MenuButton
                  label="研究模式"
                  align="end"
                  :items="modeItems"
                  v-model="mode"
                  @choose="
                    (v) => {
                      if (v !== 'autonomous') closePanel();
                    }
                  "
                />
              </div>
              <template v-if="mode === 'autonomous'">
                <p>
                  {{
                    live
                      ? "在线研究会多次调用模型。本轮所选记忆、数据摘要和指标将发送给模型。"
                      : "本地研究使用规则取证，数据留在服务端。"
                  }}
                </p>
                <div class="mode-choice">
                  数据<MenuButton
                    label="研究数据"
                    align="end"
                    :items="datasetItems"
                    v-model="datasetId"
                  />
                </div>
                <label class="check"
                  ><input
                    type="checkbox"
                    v-model="autoMemory"
                    @change="memoryIds = []"
                  />本轮自动检索项目记忆并建议更新</label
                >
                <p v-if="autoMemory">
                  从最近 64 条已确认记忆中选取最多 4 条。{{
                    live ? "匹配内容将发送给在线模型。" : ""
                  }}新建议需在研究记忆中确认。
                </p>
                <template v-else>
                  <strong v-if="memories.length">本轮记忆 · 最多 4 条</strong>
                  <label class="check" v-for="m in memories" :key="m.id"
                    ><input
                      type="checkbox"
                      v-model="memoryIds"
                      :value="m.id"
                      :disabled="
                        memoryIds.length >= 4 && !memoryIds.includes(m.id)
                      "
                    />{{ m.content.slice(0, 65) }}</label
                  >
                </template>
                <div class="between">
                  <RouterLink to="/lab">管理数据</RouterLink
                  ><button type="button" @click="closePanel">完成</button>
                </div>
              </template>
              <button
                type="button"
                @click="
                  open = true;
                  panel = null;
                  nextTick(() => composer?.querySelector('input')?.focus());
                "
              >
                <NotebookPen />记录研究决定
              </button>
            </template>
            <template v-else-if="panel === 'papers'">
              <strong>本轮可用的论文 · 最多 8 篇</strong>
              <p v-if="!published.length">请先在论文库上传并发布 PDF。</p>
              <div class="paper-option" v-for="b in published" :key="b.id">
                <label class="check">
                  <input
                    type="checkbox"
                    v-model="selected"
                    :value="b.id"
                    :disabled="selected.length >= 8 && !selected.includes(b.id)"
                  />
                  {{ b.title }}
                </label>
                <button
                  type="button"
                  :aria-label="'阅读 ' + b.title"
                  title="打开原文"
                  @click="read(paperStart(b))"
                >
                  <BookOpen />
                </button>
              </div>
              <div class="between">
                <RouterLink to="/papers"><Library />论文库</RouterLink>
                <button
                  v-if="selected.length > 1"
                  type="button"
                  @click="selected = []"
                >
                  清空选择
                </button>
                <button type="button" @click="closePanel">完成</button>
              </div>
            </template>
            <template v-else>
              <button
                type="button"
                @click="
                  live = false;
                  includeHistory = false;
                  closePanel();
                "
              >
                <HardDrive />本地检索<Check v-if="!live" />
              </button>
              <button
                type="button"
                @click="live = true"
                :class="{ chosen: live }"
              >
                <Cloud />在线对话<Check v-if="live" />
              </button>
              <label v-if="live" class="check"
                ><History />附上历史在线问答<input
                  type="checkbox"
                  v-model="includeHistory"
              /></label>
              <small
                >在线会发送问题和使用的论文片段，可能产生费用。历史仅限本会话相同论文范围的在线问答。</small
              >
            </template>
          </div>
          <div
            v-if="mode !== 'auto' || selected.length || open"
            class="context-chips"
          >
            <button
              v-if="mode !== 'auto'"
              type="button"
              @click="mode = 'auto'"
              title="恢复自动路由"
            >
              {{ modes[mode] }}<X />
            </button>
            <button
              v-if="datasetId || memoryIds.length || autoMemory"
              type="button"
              @click="panel = 'tools'"
            >
              <span class="truncate">{{ selectedContext }}</span>
            </button>
            <span v-for="p in attachments" :key="p.id" class="paper-chip">
              <button
                type="button"
                :title="'阅读 ' + p.title"
                @click="read(paperStart(p))"
              >
                <FileText /><span class="truncate">{{ p.title }}</span>
              </button>
              <button
                type="button"
                :aria-label="'移除 ' + p.title"
                @click="selected = selected.filter((id) => id !== p.id)"
              >
                <X />
              </button>
            </span>
            <button
              v-if="open"
              type="button"
              @click="
                open = false;
                remember = '';
              "
            >
              待确认记忆<X />
            </button>
          </div>
          <input
            v-if="open"
            v-model="remember"
            maxlength="2000"
            placeholder="本轮结束后待审批的研究决定"
          />
          <div class="toolbar">
            <button
              type="button"
              class="more"
              aria-label="添加论文、切换研究模式或记录决定"
              :aria-expanded="panel === 'tools' || panel === 'papers'"
              @click="
                panel = panel === 'tools' || panel === 'papers' ? null : 'tools'
              "
            >
              <Plus />
            </button>
            <textarea
              ref="editor"
              aria-label="消息"
              @focus="panel = null"
              v-model="q"
              :disabled="pending || (!!session && !room)"
              rows="1"
              maxlength="3000"
              :placeholder="
                welcome ? '输入问题，或点击 ＋ 选择论文…' : '输入消息…'
              "
              @keydown.enter.exact="
                (e) => {
                  if (!e.isComposing) {
                    e.preventDefault();
                    send();
                  }
                }
              "
            ></textarea>
            <button
              v-if="project.cloud"
              type="button"
              class="channel"
              :class="{ online: live }"
              :aria-expanded="panel === 'model'"
              @click="panel = panel === 'model' ? null : 'model'"
              :title="live ? '在线对话可能产生费用' : '当前使用本地检索'"
            >
              {{ live ? "在线" : "本地"
              }}<History v-if="live && includeHistory" /><ChevronDown />
            </button>
            <button
              v-if="active"
              type="button"
              class="send"
              title="取消运行"
              @click="action('cancel')"
            >
              <Square />
            </button>
            <button
              v-else
              class="send"
              title="发送"
              :disabled="!q.trim() || busy || (!!session && !room)"
            >
              <ArrowUp />
            </button>
          </div>
        </form>
      </div>
      <div v-if="welcome" class="ideas">
        <button
          v-for="(item, i) in suggestions"
          :key="item.title"
          :title="item.hint"
          @click="suggest(i)"
        >
          <component :is="item.icon" /><span>{{ item.title }}</span>
        </button>
      </div>
    </section>
    <div v-if="show" class="inspector-veil" @click="show = false"></div>
    <section class="inspector" :class="{ visible: show }">
      <div class="chat-head">
        <strong>研究记录</strong
        ><button
          class="icon-button"
          aria-label="收起研究记录"
          @click="show = false"
        >
          <X />
        </button>
      </div>
      <div class="inspect-content">
        <template v-if="run"
          ><p class="badge">
            {{ statuses[run.status] }} · {{ modes[run.details.mode ?? "auto"] }}
          </p>
          <p v-if="run.details.answer_status === 'partial'" class="danger">
            证据不完整
          </p>
          <p class="muted" v-for="w in run.details.warnings" :key="w">
            {{ w }}
          </p>
          <h3>证据 · {{ run.sources.length }}</h3>
          <button
            class="evidence"
            v-for="(b, i) in run.sources"
            :key="b.id"
            @click="read(reference(run.sources, i))"
          >
            <strong>{{ b.title }} · p.{{ b.page }}</strong
            ><span>{{ b.text.slice(0, 140) }}</span>
          </button>
          <h3>执行轨迹</h3>
          <div class="step" v-for="e in run.events" :key="e.seq">
            <span>{{ e.seq }}</span>
            <a
              v-if="e.payload.artifact_id"
              :href="root + '/artifacts/' + e.payload.artifact_id"
              target="_blank"
              >查看检索产物</a
            >
            <div v-else>
              {{ nodes[e.payload.name] || "" }} {{ labels[e.type] || e.type }}
              <span v-if="e.type === 'paper.coverage'"
                >{{ e.payload.strategy }} · 扫描
                {{ e.payload.pages }} 页，候选覆盖 {{ e.payload.selected }} 页
                {{
                  e.payload.sections ? " / " + e.payload.sections + " 节" : ""
                }}</span
              >
              <span v-if="e.type === 'agent.usage'"
                >{{ e.payload.model }} · {{ e.payload.duration_ms }} ms ·
                首次输出 {{ e.payload.first_ms ?? "未知" }} ms ·
                {{ e.payload.total_tokens ?? "未知" }} tokens
                {{
                  e.payload.cost_usd != null
                    ? "· $" + e.payload.cost_usd.toFixed(5)
                    : ""
                }}</span
              >
              <span v-else-if="e.type === 'mcp.read'"
                >{{ e.payload.tool }} · {{ e.payload.count }} 条 ·
                {{ e.payload.snapshot.slice(0, 10) }}</span
              >
              <span v-else-if="e.type === 'memory.recalled'"
                >{{ e.payload.strategy }} · {{ e.payload.count }} 条</span
              >
              <span
                v-else-if="
                  e.type === 'agent.plan' || e.type === 'agent.schedule'
                "
                >{{
                  e.payload.steps.map((x: string) => nodes[x] || x).join(" → ")
                }}</span
              >
              <span v-else-if="e.type === 'agent.observed'"
                >{{ e.payload.role }} · {{ e.payload.ms }} ms ·
                {{ e.payload.hits }} 段</span
              >
              <span v-else-if="e.type === 'agent.context'"
                >{{ e.payload.stage }} · {{ e.payload.tokens }} tokens</span
              >
              <span v-else-if="e.type === 'agent.review'"
                >第 {{ e.payload.attempt }} 次 ·
                {{ e.payload.issues }} 个问题</span
              >
              <span v-else>{{
                e.payload.total_tokens ?? e.payload.error ?? ""
              }}</span>
            </div>
          </div></template
        >
        <p v-else class="muted">
          提交问题后，可在这里查看引用、工具调用和运行状态。
        </p>
      </div>
    </section>
  </div>
</template>
