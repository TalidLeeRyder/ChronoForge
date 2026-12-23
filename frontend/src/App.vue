<script setup lang="ts">
import {
  ref,
  shallowRef,
  computed,
  onMounted,
  onUnmounted,
  watch,
  nextTick,
} from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  PanelLeftOpen,
  PanelRight,
  SquarePen,
  Cloud,
  HardDrive,
  ChevronRight,
  X,
  Trash2,
} from "lucide-vue-next";
import { api, error, report, type Project, type Paper, type Room } from "./api";
import Sidebar from "./Sidebar.vue";
import RoomMenu from "./RoomMenu.vue";
import Modal from "./Modal.vue";
import Login from "./Login.vue";
import Chat from "./Chat.vue";
import ReadingDesk from "./ReadingDesk.vue";
import { paperStart, type Reading } from "./reader";
import Lab from "./Lab.vue";
import Papers from "./Papers.vue";
import Memory from "./Memory.vue";
const router = useRouter(),
  route = useRoute();
const user = ref<{ id: string; name: string }>(),
  loading = ref(true);
const projects = ref<Project[]>([]),
  project = ref(""),
  rooms = ref<Room[]>([]),
  session = ref(""),
  papers = ref<Paper[]>([]),
  selected = ref<string[]>([]);
const current = computed(() =>
  projects.value.find((x) => x.id === project.value),
);
const activeRoom = computed(() =>
  rooms.value.find((r) => r.id === session.value),
);
const draft = ref(0);
const pageNames: Record<string, string> = {
  lab: "时序实验",
  papers: "论文库",
  memory: "研究记忆",
  project: "项目空间",
};
const inspector = ref(false);
const reading = shallowRef<Reading>();
const published = computed(() =>
  papers.value.filter((p) => p.status === "published"),
);
const attachments = computed(() =>
  published.value.filter((p) => selected.value.includes(p.id)),
);
function ask(ids: string[], target?: Reading) {
  if (activeRoom.value?.archived) newChat();
  selected.value = ids.filter((id) => published.value.some((p) => p.id === id));
  const first = attachments.value[0];
  reading.value = target ?? (first && paperStart(first));
  router.push("/chat");
}
watch([project, () => route.name], ([p, name], [last]) => {
  if (p !== last || name !== "chat") reading.value = undefined;
});
const breakpoint = window.matchMedia("(max-width:820px)");
const mobile = ref(breakpoint.matches);
const collapsed = ref(false),
  drawer = ref(false);
const expandButton = ref<HTMLButtonElement>();
const visible = computed({
  get: () => (mobile.value ? drawer.value : !collapsed.value),
  set(value: boolean) {
    if (mobile.value) drawer.value = value;
    else {
      collapsed.value = !value;
      localStorage.setItem(
        "cf:sidebar-closed:" + user.value!.id,
        String(!value),
      );
    }
    if (!value) nextTick(() => expandButton.value?.focus());
  },
});
function resize() {
  mobile.value = breakpoint.matches;
  drawer.value = false;
}
onMounted(async () => {
  breakpoint.addEventListener("change", resize);
  try {
    await ready(await api("/auth/me"));
  } catch (e) {
    if (user.value) report(e);
  } finally {
    loading.value = false;
  }
});
onUnmounted(() => breakpoint.removeEventListener("change", resize));
async function ready(u: { id: string; name: string }) {
  user.value = u;
  collapsed.value =
    localStorage.getItem("cf:sidebar-closed:" + u.id) === "true";
  projects.value = await api("/projects");
  project.value =
    projects.value.find((p) => p.id === localStorage.getItem("project" + u.id))
      ?.id ??
    projects.value[0]?.id ??
    "";
  if (!project.value) createProject();
}
let revision = 0;
async function refresh() {
  if (!project.value) return;
  const p = project.value,
    request = ++revision;
  try {
    const [r, f] = await Promise.all([
      api<Room[]>("/projects/" + p + "/sessions"),
      api<Paper[]>("/projects/" + p + "/papers"),
    ]);
    if (project.value !== p || request !== revision) return;
    rooms.value = r;
    papers.value = f;
    selected.value = selected.value.filter((id) =>
      f.some((b) => b.id === id && b.status === "published"),
    );
  } catch (e) {
    if (p === project.value) report(e);
  }
}
const restoring = ref(false);
watch(project, async (p) => {
  if (!p) return;
  drawer.value = false;
  selected.value = [];
  session.value = "";
  rooms.value = [];
  papers.value = [];
  localStorage.setItem("project" + user.value!.id, p);
  const previous = localStorage.getItem("session" + p);
  restoring.value = true;
  await refresh();
  if (p === project.value) {
    session.value =
      previous === ""
        ? ""
        : (rooms.value.find((x) => x.id === previous && !x.archived)?.id ??
          rooms.value.find((x) => !x.archived)?.id ??
          "");
    restoring.value = false;
  }
});
watch([project, session, () => route.name], () => {
  inspector.value = false;
  drawer.value = false;
});
watch(session, (s) => {
  if (!restoring.value && project.value)
    localStorage.setItem("session" + project.value, s);
});
function choose(id: string) {
  if (!id || id !== session.value) {
    reading.value = undefined;
    selected.value = [];
  }
  session.value = id;
  if (!id) localStorage.setItem("session" + project.value, "");
  router.push("/chat");
}
function newChat() {
  draft.value++;
  inspector.value = false;
  choose("");
}
async function logout() {
  try {
    await api("/auth/logout", {});
    location.reload();
  } catch (e) {
    report(e);
  }
}

const modal = ref<"create" | "delete" | "rename">();
const subject = ref<Room>();
const title = ref(""),
  cloud = ref(false),
  saving = ref(false),
  modalError = ref("");
const dialogTitle = computed(() =>
  modal.value === "create"
    ? "创建研究项目"
    : modal.value === "delete"
      ? "删除会话？"
      : "重命名会话",
);
function createProject() {
  title.value = "";
  cloud.value = false;
  modalError.value = "";
  modal.value = "create";
}
async function confirmModal() {
  if (saving.value) return;
  saving.value = true;
  modalError.value = "";
  try {
    if (modal.value === "create") {
      if (!title.value.trim()) return;
      const item = await api<Project>("/projects", {
        title: title.value.trim(),
        cloud: cloud.value,
      });
      projects.value.push(item);
      project.value = item.id;
      router.push("/chat");
    } else if (subject.value) {
      const s = subject.value,
        path = "/sessions/" + s.id;
      if (modal.value === "delete") {
        const token = await api(path + "/prepare-delete", {});
        await api(path, token, "DELETE");
        sessionStorage.removeItem("cf_chat:" + project.value + ":" + s.id);
        if (session.value === s.id) selectNextRoom(s);
        rooms.value = rooms.value.filter((r) => r.id !== s.id);
      } else {
        if (!title.value.trim()) return;
        await api(path, { title: title.value.trim() }, "PATCH");
        s.title = title.value.trim();
      }
      await refresh();
    }
    modal.value = undefined;
  } catch (e) {
    modalError.value = e instanceof Error ? e.message : String(e);
    if (modalError.value === "请先结束运行") {
      modalError.value =
        "这个会话还有未结束的任务。请先停止生成或处理待确认的请求，再删除会话。";
    }
  } finally {
    saving.value = false;
  }
}
function selectNextRoom(s: Room) {
  reading.value = undefined;
  const others = rooms.value.filter((r) => !r.archived);
  const idx = others.findIndex((r) => r.id === s.id);
  session.value = others[idx + 1]?.id ?? others[idx - 1]?.id ?? "";
  selected.value = [];
}
async function modify(s: Room, action: string) {
  if (action === "rename" || action === "delete") {
    subject.value = s;
    title.value = s.title;
    modalError.value = "";
    modal.value = action;
    return;
  }
  const p = project.value;
  try {
    const path = "/sessions/" + s.id;
    if (action === "branch") {
      const item = await api<Room>(path + "/branch", {});
      if (p === project.value) choose(item.id);
    } else if (action === "title") {
      const res = await api(path + "/suggest-title", {});
      if (res.title === s.title && p === project.value)
        report("标题未变，可以选择「重命名」手动修改。");
    } else if (action === "archive") {
      await api(path, { archived: !s.archived }, "PATCH");
      if (!s.archived && session.value === s.id) selectNextRoom(s);
    }
    if (p === project.value) await refresh();
  } catch (e) {
    report(e);
  }
}
</script>
<template>
  <div v-if="loading" class="center">正在载入工作台…</div>
  <Login v-else-if="!user" @ready="ready" />
  <div v-else class="shell">
    <Sidebar
      v-model:visible="visible"
      :mobile="mobile"
      :user="user"
      :projects="projects"
      v-model:project="project"
      :rooms="rooms"
      :session="session"
      @choose="choose"
      @create="createProject"
      @action="modify"
      @new-chat="newChat"
      @logout="logout"
    />
    <main class="work" :inert="mobile && drawer">
      <header>
        <template v-if="!visible">
          <button
            ref="expandButton"
            class="icon-button"
            title="展开侧栏"
            aria-label="展开侧栏"
            aria-controls="sidebar"
            @click="visible = true"
          >
            <PanelLeftOpen />
          </button>
          <button
            class="icon-button"
            title="新建会话"
            aria-label="新建会话"
            @click="newChat"
          >
            <SquarePen />
          </button>
        </template>
        <div class="breadcrumbs">
          <RouterLink
            :to="'/project'"
            class="project-link"
            :title="current?.title"
            ><span class="truncate">{{ current?.title }}</span></RouterLink
          >
          <ChevronRight />
          <RoomMenu
            v-if="route.name === 'chat' && activeRoom"
            heading
            :room="activeRoom"
            @action="modify"
          />
          <span v-else class="truncate">{{
            pageNames[String(route.name)] || "新会话"
          }}</span>
        </div>
        <span
          class="cloud-state"
          :title="
            current?.cloud
              ? '项目已允许使用云端服务，发送方式可在输入框切换'
              : '仅使用本地检索'
          "
        >
          <Cloud v-if="current?.cloud" /><HardDrive v-else />
          {{ current?.cloud ? "已授权云端" : "本地模式" }}
        </span>
        <button
          v-if="route.name === 'chat' && session"
          class="record-toggle"
          aria-label="研究记录"
          title="研究记录"
          :aria-expanded="inspector"
          @click="inspector = !inspector"
        >
          <PanelRight /><span>研究记录</span>
        </button>
      </header>
      <template v-if="current">
        <ReadingDesk
          v-if="route.name === 'chat' && !restoring"
          v-model="reading"
          :attachments="attachments"
          :can-add="
            !activeRoom?.archived &&
            selected.length < 8 &&
            published.some(
              (p) => p.id === reading?.paper && !selected.includes(p.id),
            )
          "
          :inspecting="inspector"
          @add="(id) => (selected = [...selected, id])"
          v-slot="{ covered }"
        >
          <Chat
            :inert="covered"
            :reading="reading"
            @read="reading = $event"
            :key="project + ':' + (session || 'draft-' + draft)"
            :project="current"
            :session="session"
            :archived="!!activeRoom?.archived"
            v-model:show="inspector"
            :papers="papers"
            :attachments="attachments"
            v-model:selected="selected"
            @opened="
              (id) => {
                session = id;
                refresh();
              }
            "
            @refresh="refresh"
            @restore="activeRoom && modify(activeRoom, 'archive')"
          />
        </ReadingDesk>
        <Papers
          v-else-if="route.name === 'papers'"
          :key="project"
          :project="current"
          :papers="papers"
          @refresh="refresh"
          @ask="ask"
        />
        <Lab
          v-else-if="route.name === 'lab'"
          :key="project"
          :project="current"
        />
        <Memory
          v-else-if="route.name === 'memory'"
          :key="project"
          :project="current"
        />
        <section v-else-if="route.name === 'project'" class="page">
          <h1>{{ current.title }}</h1>
          <p class="muted">
            {{ papers.length }} 篇论文版本 · {{ rooms.length }} 个会话
          </p>
          <div class="between">
            <h3>会话管理</h3>
            <button class="primary" @click="newChat">
              <SquarePen />新建会话
            </button>
          </div>
          <section class="list">
            <div v-for="s in rooms" :key="s.id" class="row">
              <button class="grow" @click="choose(s.id)">{{ s.title }}</button>
              <span v-if="s.archived" class="badge">已归档</span>
              <RoomMenu :room="s" @action="modify" />
            </div>
            <p class="no-rooms" v-if="!rooms.length">暂无会话</p>
          </section>
        </section>
      </template>
    </main>
    <Modal
      v-if="modal"
      :title="dialogTitle"
      :busy="saving"
      :closable="!!project"
      @close="modal = undefined"
    >
      <form @submit.prevent="confirmModal">
        <template v-if="modal === 'delete'">
          <p>
            将删除「<strong>{{ subject?.title }}</strong
            >」及其中的消息。此操作无法撤销。
          </p>
          <p class="muted">已入库的论文和独立保存的研究记忆会保留。</p>
        </template>
        <template v-else>
          <label
            >{{ modal === "create" ? "项目名称" : "会话名称"
            }}<input
              required
              maxlength="120"
              v-model="title"
              autofocus
              @focus="($event.target as HTMLInputElement).select()"
              :placeholder="
                modal === 'create' ? '例如：时序预测与数据清洗' : '输入会话名称'
              "
          /></label>
          <template v-if="modal === 'create'">
            <label class="check"
              ><input
                type="checkbox"
                v-model="cloud"
              />允许云端模型与向量服务</label
            >
            <p class="muted">
              默认本地检索。勾选后，论文片段可发送至向量服务，在线问题和引用片段可发送至模型。私有背景仅在本机读取。
            </p>
          </template>
        </template>
        <p role="alert" class="danger" v-if="modalError">{{ modalError }}</p>
        <div class="actions">
          <button
            v-if="project"
            class="secondary"
            type="button"
            :autofocus="modal === 'delete'"
            :disabled="saving"
            @click="modal = undefined"
          >
            取消
          </button>
          <button v-else class="secondary" type="button" @click="logout">
            退出登录
          </button>
          <button
            v-if="modal === 'delete'"
            class="destructive"
            :disabled="saving"
          >
            <Trash2 />{{ saving ? "删除中…" : "删除会话" }}
          </button>
          <button v-else class="primary" :disabled="saving || !title.trim()">
            {{ saving ? "保存中…" : modal === "create" ? "创建项目" : "保存" }}
          </button>
        </div>
      </form>
    </Modal>
    <div v-if="error" class="toast" role="alert">
      {{ error
      }}<button aria-label="关闭提示" @click="error = ''"><X /></button>
    </div>
  </div>
</template>
