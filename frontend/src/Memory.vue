<script setup lang="ts">
import Modal from "./Modal.vue";
import MenuButton from "./MenuButton.vue";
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
const editing = ref<{ id: string; content: string; revision: number }>();
const draft = ref(""),
  revoke = ref(false),
  problem = ref("");
function edit(m: typeof editing.value, remove = false) {
  editing.value = m;
  draft.value = m?.content ?? "";
  revoke.value = remove;
  problem.value = "";
}
async function change(
  m: { id: string; revision: number; content: string },
  state: string,
) {
  if (busy.value) return;
  busy.value = true;
  try {
    await api(
      "/memories/" + m.id,
      {
        content: state === "proposed" ? draft.value.trim() : m.content,
        state,
        expected_revision: m.revision,
      },
      "PATCH",
    );
    editing.value = undefined;
    await refresh();
  } catch (e) {
    if (editing.value)
      problem.value = e instanceof Error ? e.message : String(e);
    else report(e);
  } finally {
    busy.value = false;
  }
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
          <MenuButton
            label="记忆类型"
            v-model="kind"
            :items="
              Object.entries(kinds).map(([value, label]) => ({ value, label }))
            "
          />
          <button class="primary" :disabled="busy"><Plus />添加记忆</button>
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
            ><button @click="edit(m)">修订</button
            ><button @click="edit(m, true)">撤销</button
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
      <Modal v-if="versions.length" title="版本历史" @close="versions = []">
        <article v-for="v in versions" :key="v.revision" class="revision">
          <small>v{{ v.revision }} · {{ statuses[v.snapshot.state] }}</small>
          <p class="excerpt">{{ v.snapshot.content }}</p>
        </article>
      </Modal>
      <Modal
        v-if="editing"
        :title="revoke ? '撤销记忆？' : '修订记忆'"
        :busy="busy"
        @close="editing = undefined"
      >
        <form
          @submit.prevent="change(editing, revoke ? 'revoked' : 'proposed')"
        >
          <p v-if="revoke">撤销后，这条记忆将不再参与检索。</p>
          <p v-if="revoke" class="excerpt">{{ editing.content }}</p>
          <template v-else>
            <textarea
              aria-label="记忆内容"
              v-model="draft"
              rows="6"
              maxlength="4000"
              required
              autofocus
            ></textarea>
            <p class="muted">修改后需要重新确认，历史版本将保留。</p>
          </template>
          <p v-if="problem" role="alert" class="danger">{{ problem }}</p>
          <div class="actions">
            <button
              type="button"
              class="secondary"
              :autofocus="revoke"
              @click="editing = undefined"
              :disabled="busy"
            >
              取消
            </button>
            <button
              :class="revoke ? 'destructive' : 'primary'"
              :disabled="busy || !draft.trim()"
            >
              {{ revoke ? "撤销记忆" : "保存修订" }}
            </button>
          </div>
        </form>
      </Modal>
    </template>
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
