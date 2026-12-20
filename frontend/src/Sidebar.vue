<script setup lang="ts">
import { computed, ref, nextTick, onMounted, onUnmounted, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  MessageSquare,
  Library,
  FlaskConical,
  NotebookPen,
  FolderKanban,
  Plus,
  LogOut,
  PanelLeftClose,
  ChevronsUpDown,
  Folders,
  SquarePen,
  Search,
  X,
  Archive,
  ArrowLeft,
} from "lucide-vue-next";
import type { Project, Room } from "./api";
import Brand from "./Brand.vue";
import MenuButton from "./MenuButton.vue";
import RoomMenu from "./RoomMenu.vue";

const props = defineProps<{
  user: { id: string; name: string };
  projects: Project[];
  rooms: Room[];
  session: string;
  mobile: boolean;
}>();
const project = defineModel<string>("project", { required: true });
const visible = defineModel<boolean>("visible", { required: true });
const emit = defineEmits<{
  create: [];
  choose: [id: string];
  newChat: [];
  logout: [];
  action: [room: Room, action: string];
}>();
const route = useRoute(),
  router = useRouter();
const nav = [
  { id: "chat", label: "科研对话", icon: MessageSquare },
  { id: "lab", label: "时序实验", icon: FlaskConical },
  { id: "papers", label: "论文库", icon: Library },
  { id: "memory", label: "研究记忆", icon: NotebookPen },
];
const projectItems = computed(() => [
  ...props.projects.map((p) => ({ value: p.id, label: p.title })),
  {
    value: "space",
    icon: FolderKanban,
    label: "项目空间",
    divider: true,
    action: true,
  },
  { value: "create", icon: Plus, label: "创建项目", action: true },
]);
function navigate() {
  if (props.mobile) visible.value = false;
}
function selectProject(id: string) {
  if (id === "create") {
    emit("create");
    return;
  }
  if (id === "space") router.push("/project");
  else project.value = id;
  navigate();
}
const search = ref(false),
  query = ref(""),
  archived = ref(false);
const searchBox = ref<HTMLInputElement>();
const searchButton = ref<HTMLButtonElement>();
const collapseButton = ref<HTMLButtonElement>();
const list = ref<HTMLElement>();
const filtered = computed(() => {
  const keyword = query.value.toLocaleLowerCase().trim();
  return props.rooms.filter(
    (r) =>
      r.archived === archived.value &&
      r.title.toLocaleLowerCase().includes(keyword),
  );
});
function reset() {
  archived.value = false;
  search.value = false;
  query.value = "";
}
function toggleSearch() {
  search.value = !search.value;
  query.value = "";
  nextTick(() => (search.value ? searchBox : searchButton).value?.focus());
}
function newChat() {
  reset();
  emit("newChat");
  navigate();
}
watch(project, reset);
watch(visible, (value) => {
  if (!value) reset();
  else if (props.mobile) nextTick(() => collapseButton.value?.focus());
});
watch([query, archived], () => list.value?.scrollTo(0, 0));
watch(
  () => props.session,
  () =>
    nextTick(() =>
      list.value
        ?.querySelector(".selected")
        ?.scrollIntoView({ block: "nearest" }),
    ),
);

const storageKey = "cf:sidebar-width:" + props.user.id;
const minWidth = 220;
const initialWidth = 268;
const limit = () =>
  Math.min(440, Math.floor(window.innerWidth * 0.42), window.innerWidth - 500);
const maximum = ref(limit());
const preference = ref(
  Number(localStorage.getItem(storageKey)) || initialWidth,
);
const width = computed(() =>
  Math.min(maximum.value, Math.max(minWidth, preference.value)),
);
const dragging = ref(false);
let origin = 0;
function measure() {
  maximum.value = limit();
}
function startDrag(e: PointerEvent) {
  if (e.button !== 0 || !e.isPrimary) return;
  const handle = e.currentTarget as HTMLElement;
  handle.setPointerCapture(e.pointerId);
  origin = width.value - e.clientX;
  dragging.value = true;
}
function setWidth(w: number) {
  preference.value = Math.round(Math.max(minWidth, Math.min(maximum.value, w)));
  if (!dragging.value)
    localStorage.setItem(storageKey, String(preference.value));
}
function endDrag() {
  if (!dragging.value) return;
  dragging.value = false;
  localStorage.setItem(storageKey, String(width.value));
}
onMounted(() => window.addEventListener("resize", measure));
onUnmounted(() => window.removeEventListener("resize", measure));
</script>
<template>
  <div v-if="mobile && visible" class="veil" @click="visible = false"></div>
  <aside
    v-show="visible"
    id="sidebar"
    aria-label="工作台侧栏"
    :class="{ dragging }"
    :style="{ '--rail': width + 'px' }"
    @keydown.esc="visible = false"
  >
    <div class="side-top">
      <Brand />
      <button
        ref="collapseButton"
        class="icon-button"
        aria-label="收起侧栏"
        title="收起侧栏"
        @click="visible = false"
      >
        <PanelLeftClose />
      </button>
    </div>
    <MenuButton
      class="project-switch"
      label="选择项目"
      heading="切换项目"
      :items="projectItems"
      :model-value="project"
      @choose="selectProject"
    >
      <Folders /><span class="truncate">{{
        projects.find((p) => p.id === project)?.title || "选择项目"
      }}</span
      ><ChevronsUpDown />
    </MenuButton>
    <button class="new" @click="newChat"><SquarePen />新建会话</button>
    <div class="side-body">
      <nav aria-label="主要功能">
        <RouterLink
          v-for="it in nav"
          :key="it.id"
          :to="'/' + it.id"
          @click="navigate"
        >
          <component :is="it.icon" />{{ it.label }}
        </RouterLink>
      </nav>
      <div class="recents-head">
        <template v-if="search">
          <div class="session-search">
            <Search /><input
              ref="searchBox"
              type="search"
              v-model="query"
              :placeholder="archived ? '搜索已归档会话' : '搜索会话'"
              aria-label="搜索会话标题"
              @keydown.esc.stop.prevent="toggleSearch"
            />
            <button
              class="icon-button"
              aria-label="关闭搜索"
              @click="toggleSearch"
            >
              <X />
            </button>
          </div>
        </template>
        <template v-else>
          <button
            v-if="archived"
            class="icon-button"
            title="返回近期会话"
            aria-label="返回近期会话"
            @click="archived = false"
          >
            <ArrowLeft />
          </button>
          <span>{{ archived ? "已归档" : "近期会话" }}</span>
          <button
            ref="searchButton"
            class="icon-button"
            title="搜索会话"
            aria-label="搜索会话"
            @click="toggleSearch"
          >
            <Search />
          </button>
          <button
            v-if="!archived"
            class="icon-button"
            aria-label="查看归档"
            title="查看归档"
            @click="archived = true"
          >
            <Archive />
          </button>
        </template>
      </div>
      <div class="recents" ref="list">
        <div
          v-for="r in filtered"
          :key="r.id"
          class="room-row"
          :class="{ selected: session === r.id && route.name === 'chat' }"
        >
          <button
            class="room-link"
            :title="r.title"
            :aria-current="
              session === r.id && route.name === 'chat' ? 'page' : undefined
            "
            @click="
              emit('choose', r.id);
              navigate();
            "
          >
            <span class="truncate">{{ r.title }}</span>
          </button>
          <RoomMenu :room="r" @action="(r, a) => emit('action', r, a)" />
        </div>
        <p v-if="!filtered.length" class="no-rooms">
          {{
            query.trim()
              ? "没有匹配的会话"
              : archived
                ? "暂无归档会话"
                : "还没有会话"
          }}
        </p>
      </div>
    </div>
    <footer>
      <b>{{ user.name.slice(0, 1).toUpperCase() }}</b><span class="truncate">{{
        user.name
      }}</span>
      <button
        title="退出登录"
        aria-label="退出登录"
        class="icon-button"
        @click="emit('logout')"
      >
        <LogOut />
      </button>
    </footer>
    <div
      v-if="!mobile"
      class="resize-handle"
      role="separator"
      aria-orientation="vertical"
      aria-label="调整侧栏宽度"
      tabindex="0"
      :aria-valuemin="minWidth"
      :aria-valuemax="maximum"
      :aria-valuenow="width"
      title="拖动调整宽度，双击恢复默认"
      @pointerdown.prevent="startDrag"
      @pointermove="dragging && setWidth($event.clientX + origin)"
      @lostpointercapture="endDrag"
      @dblclick="setWidth(initialWidth)"
      @keydown.left.prevent="setWidth(width - 16)"
      @keydown.right.prevent="setWidth(width + 16)"
      @keydown.home.prevent="setWidth(minWidth)"
      @keydown.end.prevent="setWidth(maximum)"
    />
  </aside>
</template>
