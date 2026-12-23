<script setup lang="ts">
import { paperStart, reference, type Reading } from "./reader";
import Modal from "./Modal.vue";
import MenuButton from "./MenuButton.vue";
import { ref, onMounted, onUnmounted } from "vue";
import {
  FileText,
  Upload,
  Search,
  BookOpen,
  ArrowRight,
} from "lucide-vue-next";
import {
  api,
  report,
  root,
  statuses,
  upload,
  type Project,
  type Paper,
  type Chunk,
} from "./api";
const props = defineProps<{ project: Project; papers: Paper[] }>();
const emit = defineEmits<{
  refresh: [];
  ask: [ids: string[], target?: Reading];
}>();
const retract = ref<Paper>();
const base = "/projects/" + props.project.id;
const query = ref(""),
  external = ref(false),
  busy = ref(""),
  message = ref(""),
  results = ref<any[]>([]),
  hits = ref<Chunk[]>([]),
  selected = ref<string[]>([]);
const sources = ref(["arxiv", "crossref"]),
  strategy = ref("balanced"),
  file = ref<HTMLInputElement>(),
  family = ref(""),
  refs = ref<any[]>([]);
async function doWork(label: string, fn: () => Promise<any>) {
  if (busy.value) return;
  busy.value = label;
  message.value = "";
  try {
    await fn();
    emit("refresh");
  } catch (e) {
    report(e);
  } finally {
    busy.value = "";
  }
}
function stage(event: Event) {
  const el = event.target as HTMLInputElement;
  const data = el.files?.[0];
  if (data)
    doWork("上传中", async () => {
      const v = await upload(
        base +
          "/papers/stage" +
          (family.value ? "?family=" + family.value : ""),
        data,
      );
      message.value = v.duplicate ? "该文件已存在" : "已暂存，请确认后发布";
      family.value = "";
    });
  el.value = "";
}
let timer: number | undefined;
const pending = new Set<string>();
async function poll() {
  try {
    const tasks = await api<any[]>(base + "/tasks");
    for (const t of tasks.filter((t) =>
      ["publish", "reindex"].includes(t.kind),
    )) {
      if (["queued", "running"].includes(t.status)) pending.add(t.id);
      else if (pending.delete(t.id)) {
        message.value = t.error || t.result?.warning || statuses[t.status];
        emit("refresh");
      }
    }
    if (pending.size) {
      message.value = "后台发布中，可在时序实验查看任务";
      timer = window.setTimeout(poll, 3000);
    }
  } catch (e) {
    report(e);
  }
}
onMounted(poll);
onUnmounted(() => clearTimeout(timer));
function publish(b: Paper, action: string) {
  doWork("正在更新论文库", async () => {
    const result = await api("/papers/" + b.id + "/" + action, {});
    if (result.task_id) {
      pending.add(result.task_id);
      clearTimeout(timer);
      await poll();
      return;
    }
    message.value = result.warning || "论文状态已更新";
    selected.value = [];
    hits.value = [];
  });
}
function search() {
  doWork("正在检索", async () => {
    if (external.value) {
      results.value = await api(base + "/papers/search-external", {
        question: query.value,
        sources: sources.value,
      });
    } else {
      const ids = selected.value.length
        ? selected.value
        : props.papers.filter((x) => x.status === "published").map((x) => x.id);
      if (!ids.length) throw Error("请先发布一篇论文");
      if (ids.length > 12) throw Error("请勾选至多 12 篇论文");
      const r = await api(base + "/search", {
        paper_ids: ids,
        question: query.value,
        strategy: strategy.value,
      });
      hits.value = r.items;
      message.value =
        "找到 " + hits.value.length + " 条 · " + r.warnings.join(" / ");
    }
  });
}
</script>
<template>
  <section class="page">
    <div class="between">
      <h1>论文库</h1>
      <button
        class="primary"
        @click="
          family = '';
          file?.click();
        "
        :disabled="!!busy"
      >
        <Upload />上传 PDF
      </button>
    </div>
    <input hidden type="file" ref="file" @change="stage" accept=".pdf" />
    <p class="muted">文件先进入暂存区。确认发布后才能在科研对话中检索。</p>
    <div class="tabs">
      <button :class="{ chosen: !external }" @click="external = false">
        项目内检索</button
      ><button :class="{ chosen: external }" @click="external = true">
        外部文献搜索
      </button>
    </div>
    <form class="bar" @submit.prevent="search">
      <input
        required
        maxlength="512"
        v-model="query"
        :placeholder="
          external
            ? '将检索词发送至下方所选外部来源'
            : '检索已发布论文的原文片段'
        "
      /><MenuButton
        v-if="!external"
        v-model="strategy"
        label="检索策略"
        :items="[
          { value: 'balanced', label: '融合 + 重排' },
          { value: 'rrf', label: 'RRF' },
          { value: 'dense', label: '向量' },
          { value: 'bm25', label: 'BM25' },
        ]"
      />
      <button class="primary" :disabled="!!busy"><Search />搜索</button>
    </form>
    <div v-if="external" class="actions">
      <label
        v-for="src in [
          'arxiv',
          'openalex',
          'crossref',
          'dblp',
          'semantic',
          'openreview',
        ]"
        :key="src"
        class="check"
        ><input type="checkbox" :value="src" v-model="sources" />{{
          src
        }}</label
      >
    </div>
    <p class="notice" v-if="busy || message">{{ busy || message }}</p>
    <template v-if="external">
      <div class="card" v-for="src in results" :key="src.source">
        <strong>{{ src.source }}</strong> ·
        {{
          src.status === "ok"
            ? src.items.length + " 篇"
            : src.status === "rate_limited"
              ? "接口限流，请稍后再试"
              : src.status === "web_challenge"
                ? "接口返回网页，可能需要手动验证"
                : "暂不可用"
        }}
        <div class="row" v-for="b in src.items" :key="b.url">
          <a
            class="grow"
            rel="noopener"
            target="_blank"
            :href="b.url?.startsWith('https://') ? b.url : undefined"
            >{{ b.title }}</a
          >
          <button
            v-if="b.arxiv_id"
            @click="
              doWork('下载中', async () => {
                await api(base + '/papers/download', { arxiv_id: b.arxiv_id });
                external = false;
                message = '下载完成，请确认发布';
              })
            "
          >
            下载暂存
          </button>
        </div>
      </div> </template
    ><template v-else>
      <a
        class="evidence"
        v-for="(b, index) in hits"
        :key="b.id"
        @click.exact.prevent="emit('ask', [b.paper], reference(hits, index))"
        :href="root + '/papers/' + b.paper + '/file#page=' + b.page"
        >第 {{ b.page }} 页 · {{ b.text.slice(0, 300) }}</a
      >
      <div class="between">
        <h3>全部版本 · {{ papers.length }}</h3>
        <button
          :disabled="!selected.length || selected.length > 8"
          @click="emit('ask', selected)"
        >
          选中 {{ selected.length }} 篇提问 <ArrowRight />
        </button>
      </div>
      <section v-if="!papers.length" class="blank">
        <BookOpen />
        <h3>还没有收录论文</h3>
        <p>上传 PDF 或从外部搜索添加，单篇上限 20 MiB。</p>
      </section>
      <div class="list">
        <div class="row" v-for="b in papers" :key="b.id">
          <input
            type="checkbox"
            v-model="selected"
            :aria-label="b.title"
            :value="b.id"
            :disabled="b.status !== 'published'"
          /><FileText />
          <div class="grow">
            <a
              :href="root + '/papers/' + b.id + '/file'"
              title="在对话旁阅读论文"
              @click.exact.prevent="emit('ask', [b.id], paperStart(b))"
              >{{ b.title }}</a><small
              >{{ statuses[b.status] }} · {{ b.pages || "—" }} 页 ·
              {{
                b.index_key
                  ? "混合索引"
                  : b.status === "published"
                    ? "BM25"
                    : "待索引"
              }}
              · {{ b.digest.slice(0, 8) }}</small
            >
          </div>
          <button
            v-if="b.status === 'published'"
            @click="
              doWork('读取参考文献', async () => {
                refs = await api('/papers/' + b.id + '/references');
                message = '参考文献线索 · ' + refs.length + ' 条';
              })
            "
          >
            参考文献
          </button>
          <button
            @click="
              family = b.id;
              file?.click();
            "
          >
            新版本
          </button>
          <button
            v-if="b.status !== 'published'"
            class="chosen"
            @click="publish(b, 'publish')"
          >
            {{ b.status === "staged" ? "确认发布" : "恢复此版" }}
          </button>
          <button v-else class="danger" @click="retract = b">撤回</button>
        </div>
      </div>
      <div class="card" v-if="refs.length">
        <h3>未读参考文献 · 不作为原文证据</h3>
        <p v-for="b in refs" :key="b.id">p.{{ b.page }} · {{ b.text }}</p>
      </div>
    </template>
    <Modal v-if="retract" title="撤回论文？" @close="retract = undefined">
      <p>
        撤回后，「{{
          retract.title
        }}」将不再用于检索。你可以在版本列表中重新发布。
      </p>
      <div class="actions">
        <button
          class="secondary"
          type="button"
          autofocus
          @click="retract = undefined"
        >
          取消
        </button>
        <button
          class="destructive"
          type="button"
          @click="
            publish(retract, 'rollback');
            retract = undefined;
          "
        >
          撤回
        </button>
      </div>
    </Modal>
  </section>
</template>
