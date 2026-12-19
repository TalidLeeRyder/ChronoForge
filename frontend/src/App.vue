<script setup lang="ts">
import { ref, computed, onMounted, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  MessageSquare,
  Library,
  FlaskConical,
  NotebookPen,
  FolderKanban,
  Plus,
  LogOut,
  PanelLeft,
  ChevronDown,
  ArrowRight,
  X,
} from "lucide-vue-next";
import { api, error, report, type Project, type Paper, type Room } from "./api";
import Brand from "./Brand.vue";
import Login from "./Login.vue";
import Chat from "./Chat.vue";
import Lab from "./Lab.vue";
import Papers from "./Papers.vue";
import Memory from "./Memory.vue";
const router = useRouter(),
  route = useRoute();
const user = ref<{ id: string; name: string }>(),
  loading = ref(true),
  menu = ref(false),
  create = ref(false);
const projects = ref<Project[]>([]),
  project = ref(""),
  rooms = ref<Room[]>([]),
  session = ref(""),
  papers = ref<Paper[]>([]),
  selected = ref<string[]>([]);
const title = ref(""),
  cloud = ref(false);
const current = computed(() =>
  projects.value.find((x) => x.id === project.value),
);
const nav = [
  { id: "chat", label: "科研对话", icon: MessageSquare },
  { id: "lab", label: "时序实验", icon: FlaskConical },
  { id: "papers", label: "论文库", icon: Library },
  { id: "memory", label: "研究记忆", icon: NotebookPen },
  { id: "project", label: "项目空间", icon: FolderKanban },
];
const here = computed(() => nav.find((x) => x.id === route.name)?.label);
onMounted(async () => {
  try {
    await ready(await api("/auth/me"));
  } catch (e) {
    if (user.value) report(e);
  } finally {
    loading.value = false;
  }
});
async function ready(u: { id: string; name: string }) {
  user.value = u;
  projects.value = await api("/projects");
  project.value =
    projects.value.find((p) => p.id === localStorage.getItem("project" + u.id))
      ?.id ??
    projects.value[0]?.id ??
    "";
  create.value = !project.value;
}
async function refresh() {
  if (!project.value) return;
  const p = project.value;
  const [r, f] = await Promise.all([
    api<Room[]>("/projects/" + p + "/sessions"),
    api<Paper[]>("/projects/" + p + "/papers"),
  ]);
  if (project.value !== p) return;
  rooms.value = r;
  papers.value = f;
  selected.value = selected.value.filter((id) =>
    f.some((b) => b.id === id && b.status === "published"),
  );
}
watch(project, async (p) => {
  if (!p) return;
  menu.value = false;
  selected.value = [];
  session.value = "";
  rooms.value = [];
  papers.value = [];
  localStorage.setItem("project" + user.value!.id, p);
  try {
    await refresh();
    if (p === project.value)
      session.value =
        rooms.value.find((x) => x.id === localStorage.getItem("session" + p))
          ?.id ??
        rooms.value.find((x) => !x.archived)?.id ??
        "";
  } catch (e) {
    report(e);
  }
});
watch(session, (s) => {
  if (s) localStorage.setItem("session" + project.value, s);
});
async function addProject() {
  try {
    const item = await api<Project>("/projects", {
      title: title.value,
      cloud: cloud.value,
    });
    projects.value.push(item);
    project.value = item.id;
    create.value = false;
    title.value = "";
    cloud.value = false;
    router.push("/chat");
  } catch (e) {
    report(e);
  }
}
function choose(id: string) {
  session.value = id;
  router.push("/chat");
  menu.value = false;
}
async function newChat() {
  try {
    const item = await api<Room>("/projects/" + project.value + "/sessions", {
      title: "新会话",
    });
    await refresh();
    choose(item.id);
  } catch (e) {
    report(e);
  }
}
async function logout() {
  await api("/auth/logout", {});
  location.reload();
}
async function modify(s: Room, action: string) {
  try {
    const path = "/sessions/" + s.id;
    if (action === "branch") {
      const r = await api(path + "/branch", {});
      await refresh();
      choose(r.id);
      return;
    }
    if (action === "delete") {
      const token = await api(path + "/prepare-delete", {});
      if (
        !confirm(
          "确定删除会话「" + s.title + "」？已入库论文与独立记忆会保留。",
        )
      )
        return;
      await api(path, token, "DELETE");
      if (session.value === s.id) session.value = "";
    } else if (action === "title") {
      await api(path + "/suggest-title", {});
    } else if (action === "rename") {
      const t = prompt("修改会话名", s.title);
      if (t?.trim()) await api(path, { title: t }, "PATCH");
    } else await api(path, { archived: !s.archived }, "PATCH");
    await refresh();
  } catch (e) {
    report(e);
  }
}
</script>
<template>
  <div v-if="loading" class="center">正在载入工作台…</div>
  <Login v-else-if="!user" @ready="ready" />
  <div v-else class="shell">
    <div class="veil" v-if="menu" @click="menu = false" />
    <aside :class="{ open: menu }">
      <Brand />
      <div class="project-select">
        <select v-model="project" aria-label="选择项目">
          <option v-for="p in projects" :key="p.id" :value="p.id">
            {{ p.title }}
          </option></select
        ><ChevronDown /><button title="创建项目" @click="create = true">
          <Plus />
        </button>
      </div>
      <nav>
        <RouterLink
          v-for="it in nav"
          :key="it.id"
          :to="'/' + it.id"
          @click="menu = false"
          ><component :is="it.icon" />{{ it.label }}</RouterLink
        >
      </nav>
      <button class="new" @click="newChat"><Plus />新建会话</button>
      <small>近期会话</small>
      <div class="recents">
        <button
          v-for="r in rooms.filter((x) => !x.archived)"
          :key="r.id"
          :class="{ selected: session === r.id && route.name === 'chat' }"
          @click="choose(r.id)"
        >
          {{ r.title }}
        </button>
      </div>
      <footer>
        <b>{{ user.name.slice(0, 1).toUpperCase() }}</b><span>{{
          user.name
        }}</span
        ><button title="退出登录" @click="logout"><LogOut /></button>
      </footer>
    </aside>
    <main class="work">
      <header>
        <button class="mobile" @click="menu = true"><PanelLeft /></button
        >{{ here }}<span>/</span><span>{{ current?.title }}</span
        ><small class="badge">{{
          current?.cloud ? "已授权云端" : "本地模式"
        }}</small>
      </header>
      <template v-if="current">
        <Chat
          v-if="route.name === 'chat'"
          :key="project + session"
          :project="current"
          :session="session"
          :papers="papers.filter((x) => x.status === 'published')"
          v-model:selected="selected"
          @opened="
            (id) => {
              session = id;
              refresh();
            }
          "
          @refresh="refresh"
        />
        <Papers
          v-else-if="route.name === 'papers'"
          :key="project"
          :project="current"
          :papers="papers"
          @refresh="refresh"
          @ask="
            (ids) => {
              selected = ids;
              router.push('/chat');
            }
          "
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
        <section v-else class="page">
          <p class="eyebrow">PROJECT</p>
          <h1>{{ current.title }}</h1>
          <p class="muted">
            {{ papers.length }} 篇论文版本 · {{ rooms.length }} 个会话
          </p>
          <h3>会话管理</h3>
          <section class="list">
            <div v-for="s in rooms" :key="s.id" class="row">
              <button class="grow" @click="choose(s.id)">
                {{ s.title }} {{ s.archived ? " · 已归档" : "" }}
              </button>
              <button @click="modify(s, 'branch')">分支</button
              ><button @click="modify(s, 'rename')">改名</button
              ><button @click="modify(s, 'title')">建议标题</button
              ><button @click="modify(s, 'archive')">
                {{ s.archived ? "恢复" : "归档" }}</button
              ><button class="danger" @click="modify(s, 'delete')">删除</button>
            </div>
          </section>
          <button class="primary" @click="newChat"><Plus />新建会话</button>
        </section>
      </template>
    </main>
    <div v-if="create" class="overlay">
      <form class="dialog" @submit.prevent="addProject">
        <p class="eyebrow">RESEARCH PROJECT</p>
        <h2>创建研究项目</h2>
        <label
          >项目名称<input
            required
            maxlength="100"
            v-model="title"
            placeholder="例如：时序预测与数据清洗"
        /></label>
        <label class="check"
          ><input
            type="checkbox"
            v-model="cloud"
          />允许云端模型与向量服务</label
        >
        <p class="muted">
          默认本地检索。勾选后，发布的论文片段可发送至配置的向量服务，在线提问和引用片段可发送至模型。私有背景仅在本机读取。
        </p>
        <div class="actions">
          <button v-if="project" type="button" @click="create = false">
            取消</button
          ><button class="primary">创建项目 <ArrowRight /></button>
        </div>
      </form>
    </div>
    <div v-if="error" class="toast">
      {{ error }}<button @click="error = ''"><X /></button>
    </div>
  </div>
</template>
