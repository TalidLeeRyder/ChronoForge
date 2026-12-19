<script setup lang="ts">
import { onMounted, ref } from "vue";
import { Plus, Search, Upload } from "lucide-vue-next";
import { api, report, upload, statuses, type Project } from "./api";
const props = defineProps<{ project: Project }>();
const base = "/projects/" + props.project.id;
const kinds: Record<string, string> = {
  goal: "研究目标",
  procedure: "有效方法",
  episode: "研究经历",
  hypothesis: "研究假设",
  conclusion: "结论",
  decision: "研究决策",
  feedback: "导师反馈",
  experiment: "实验记录",
  open: "待解决问题",
  preference: "用户偏好（跨项目）",
};
const kind = ref("goal"),
  content = ref(""),
  privateTab = ref(false),
  records = ref<any[]>([]),
  docs = ref<any[]>([]),
  results = ref<any[]>([]),
  query = ref(""),
  versions = ref<any[]>([]),
  file = ref<HTMLInputElement>(),
  busy = ref(false);
async function refresh() {
  records.value = await api(base + "/memories");
  docs.value = await api(base + "/context-docs");
}
onMounted(() => refresh().catch(report));
async function work(fn: () => Promise<any>) {
  if (busy.value) return;
  busy.value = true;
  try {
    await fn();
    await refresh();
  } catch (e) {
    report(e);
  } finally {
    busy.value = false;
  }
}
function create() {
  if (
    records.value.some(
      (m) =>
        m.state !== "revoked" &&
        m.kind === kind.value &&
        m.content === content.value.trim(),
    )
  ) {
    report("同类记忆已存在，请直接修订。");
    return;
  }
  work(async () => {
    await api(base + "/memories", { kind: kind.value, content: content.value });
    content.value = "";
  });
}
function change(m: any, state: string) {
  const value =
    state === "proposed"
      ? prompt("修订记忆，需重新确认", m.content)
      : m.content;
  if (!value) return;
  work(() =>
    api(
      "/memories/" + m.id,
      { content: value, state, expected_revision: m.revision },
      "PATCH",
    ),
  );
}
function add() {
  const f = file.value?.files?.[0];
  if (f) work(() => upload(base + "/context-docs", f));
  if (file.value) file.value.value = "";
}
function search() {
  work(
    async () =>
      (results.value = await api(
        base + "/context-docs/search?q=" + encodeURIComponent(query.value),
      )),
  );
}
</script>
<template>
  <section class="page">
    <p class="eyebrow">RESEARCH MEMORY</p>
    <h1>研究记忆</h1>
    <div class="tabs">
      <button :class="{ chosen: !privateTab }" @click="privateTab = false">
        项目记忆 · {{ records.length }}</button
      ><button :class="{ chosen: privateTab }" @click="privateTab = true">
        私有资料 · {{ docs.length }}
      </button>
    </div>
    <template v-if="!privateTab"
      ><p class="muted">
        确认后可在新会话中回顾。修订保留历史版本，撤销后退出召回。
      </p>
      <form class="card" @submit.prevent="create">
        <textarea
          required
          v-model="content"
          maxlength="4000"
          rows="3"
          placeholder="记录一条研究目标、决策或待验证的假设…"
        ></textarea>
        <div class="between">
          <select v-model="kind">
            <option v-for="(label, k) in kinds" :key="k" :value="k">
              {{ label }}
            </option></select
          ><button class="primary" :disabled="busy"><Plus />添加记忆</button>
        </div>
      </form>
      <div class="card" v-for="m in records" :key="m.id">
        <div class="between">
          <strong>{{ kinds[m.kind] }} · v{{ m.revision }}</strong
          ><span class="badge">{{ statuses[m.state] }}</span>
        </div>
        <p class="excerpt">{{ m.content }}</p>
        <small v-if="m.source?.run">来源运行 {{ m.source.run }}</small>
        <div class="actions">
          <button
            @click="
              work(
                async () =>
                  (versions = await api('/memories/' + m.id + '/versions')),
              )
            "
          >
            版本历史
          </button>
          <template v-if="m.state !== 'revoked'"
            ><button @click="change(m, 'proposed')">修订</button
            ><button @click="change(m, 'revoked')">撤销</button
            ><button
              class="chosen"
              v-if="m.state === 'proposed'"
              @click="change(m, 'confirmed')"
            >
              确认记忆
            </button></template
          >
        </div>
      </div>
      <div v-if="versions.length" class="overlay" @click.self="versions = []">
        <div class="dialog">
          <h3>版本历史</h3>
          <p v-for="v in versions" :key="v.id">
            v{{ v.revision }} · {{ statuses[v.snapshot.state] }} ·
            {{ v.snapshot.content }}
          </p>
          <button @click="versions = []">关闭</button>
        </div>
      </div></template
    >
    <template v-else
      ><p class="muted">
        用于导师批注和科研笔记。仅在本地检索，不能作为论文证据。
      </p>
      <input
        hidden
        type="file"
        accept=".md,.txt,.docx,.pdf"
        ref="file"
        @change="add"
      />
      <button class="primary" @click="file?.click()" :disabled="busy">
        <Upload />上传私有资料
      </button>
      <form class="bar" @submit.prevent="search">
        <input required v-model="query" placeholder="检索私有片段" /><button>
          <Search />搜索
        </button>
      </form>
      <div v-for="b in results" :key="b.id + b.ordinal" class="card">
        <strong>{{ b.title }} · 非论文证据</strong>
        <p>{{ b.text }}</p>
      </div>
      <div v-for="d in docs" :key="d.id" class="row">
        <strong class="grow">{{ d.title }}</strong>{{ d.count }} 个片段
      </div></template
    >
  </section>
</template>
