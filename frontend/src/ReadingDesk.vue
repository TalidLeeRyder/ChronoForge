<script setup lang="ts">
import {
  computed,
  watch,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
} from "vue";
import {
  ArrowLeft,
  ChevronDown,
  ExternalLink,
  FileText,
  Plus,
  X,
} from "lucide-vue-next";
import MenuButton from "./MenuButton.vue";
import PdfReader from "./PdfReader.vue";
import { root, type Paper } from "./api";
import { paperStart, reference, type Reading } from "./reader";

const props = defineProps<{
  attachments: Paper[];
  inspecting: boolean;
  canAdd: boolean;
}>();
const emit = defineEmits<{ add: [id: string] }>();
const target = defineModel<Reading>();
const desk = ref<HTMLElement>();
const closeButton = ref<HTMLButtonElement>();
const page = ref(target.value?.page ?? 1);
const width = ref(0);
const narrow = computed(() => width.value < 740);
const fraction = ref(0.5);
const minimum = computed(() => Math.max(0.28, 350 / (width.value || 1)));
const portion = computed(() =>
  Math.min(1 - minimum.value, Math.max(minimum.value, fraction.value)),
);
const observer = new ResizeObserver(([entry]) => {
  width.value = entry.contentRect.width;
});
onMounted(() => observer.observe(desk.value!));
onBeforeUnmount(() => observer.disconnect());
function drag(event: PointerEvent) {
  if (!(event.currentTarget as HTMLElement).hasPointerCapture(event.pointerId))
    return;
  const rect = desk.value!.getBoundingClientRect();
  fraction.value = Math.min(
    1 - minimum.value,
    Math.max(minimum.value, (event.clientX - rect.left) / rect.width),
  );
}

const files = computed(() => {
  const list = new Map<string, Reading>();
  const current = target.value;
  if (current) {
    const sources = current.citation?.sources;
    sources?.forEach((s, i) => {
      if (!list.has(s.paper)) list.set(s.paper, reference(sources, i));
    });
    for (const p of props.attachments)
      if (!list.has(p.id)) list.set(p.id, paperStart(p));
    list.set(current.paper, current);
  }
  return list;
});
const items = computed(() =>
  Array.from(files.value, ([value, file]) => ({ value, label: file.title })),
);
const url = computed(
  () =>
    root + "/papers/" + encodeURIComponent(target.value?.paper ?? "") + "/file",
);

let origin: HTMLElement | null;
watch(target, (now, before) => {
  if (!now) {
    nextTick(() => origin?.focus({ preventScroll: true }));
    fraction.value = 0.5;
    return;
  }
  page.value = now.page;
  if (!before) {
    origin = document.activeElement as HTMLElement;
    nextTick(() => {
      if (narrow.value) closeButton.value?.focus({ preventScroll: true });
    });
  }
});
function escape(event: KeyboardEvent) {
  if (
    props.inspecting ||
    event.defaultPrevented ||
    (event.target as Element).closest("input, textarea, [aria-expanded=true]")
  )
    return;
  target.value = undefined;
}
</script>

<template>
  <div
    ref="desk"
    class="reading-desk"
    :class="{ compact: target || width < 880, narrow }"
    @keydown.esc="escape"
  >
    <slot :covered="!!target && narrow && !inspecting" />
    <section
      v-if="target"
      class="reader"
      aria-label="论文原文"
      :inert="inspecting"
      :style="{ width: narrow ? '100%' : (1 - portion) * 100 + '%' }"
    >
      <div
        v-if="!narrow"
        class="reader-handle"
        role="separator"
        tabindex="0"
        aria-label="调整对话和论文宽度"
        aria-orientation="vertical"
        :aria-valuenow="Math.round(portion * 100)"
        :aria-valuemin="Math.round(minimum * 100)"
        :aria-valuemax="Math.round((1 - minimum) * 100)"
        title="拖动调整宽度，双击平分"
        @pointerdown.prevent="
          ($event.currentTarget as HTMLElement).setPointerCapture(
            $event.pointerId,
          )
        "
        @pointermove="drag"
        @dblclick="fraction = 0.5"
        @keydown.left.prevent="fraction = portion - 0.04"
        @keydown.right.prevent="fraction = portion + 0.04"
        @keydown.enter="fraction = 0.5"
      ></div>
      <div class="reader-title">
        <button
          v-if="narrow"
          ref="closeButton"
          class="back"
          @click="target = undefined"
        >
          <ArrowLeft />返回对话
        </button>
        <FileText v-else />
        <MenuButton
          v-if="items.length > 1"
          class="file-switch"
          :width="280"
          label="切换论文"
          :items="items"
          :model-value="target.paper"
          @choose="(id) => (target = files.get(id))"
        >
          <span class="truncate" :title="target.title">{{
            target.title
          }}</span><ChevronDown />
        </MenuButton>
        <strong v-else class="truncate" :title="target.title">{{
          target.title
        }}</strong>
        <span class="grow"></span>
        <button
          v-if="canAdd"
          class="attach"
          title="将这篇论文用于下一次提问"
          @click="
            emit('add', target.paper);
            if (narrow) target = undefined;
          "
        >
          <Plus />加入提问
        </button>
        <a
          class="icon-button"
          :href="url + '#page=' + page"
          target="_blank"
          rel="noopener"
          title="在新标签页打开原文"
          aria-label="在新标签页打开原文"
          ><ExternalLink
        /></a>
        <button
          v-if="!narrow"
          class="icon-button"
          title="关闭论文"
          aria-label="关闭论文"
          @click="target = undefined"
        >
          <X />
        </button>
      </div>
      <PdfReader
        :key="target.paper"
        :target="target"
        :url="url"
        @page="page = $event"
      />
    </section>
  </div>
</template>

<style scoped>
.reading-desk {
  display: flex;
  flex: 1;
  min-height: 0;
  position: relative;
}
.reader {
  position: relative;
  display: flex;
  flex: none;
  flex-direction: column;
  min-width: 0;
  border-left: 1px solid var(--line);
  background: white;
}
.narrow .reader {
  position: absolute;
  inset: 0;
  border-left: 0;
  z-index: 6;
}
.reader-handle {
  position: absolute;
  inset: 0 auto 0 -6px;
  width: 11px;
  cursor: col-resize;
  touch-action: none;
  z-index: 2;
  display: grid;
  place-items: center;
}
.reader-handle::before {
  content: "";
  width: 4px;
  height: 38px;
  border-radius: 3px;
  background: #c3cec7;
}
.reader-handle:is(:hover, :active, :focus-visible)::before {
  background: var(--pine);
}
.reader-title {
  display: flex;
  align-items: center;
  color: var(--pine);
  padding: 6px 10px 6px 16px;
  gap: 6px;
  min-height: 48px;
  border-block: 1px solid var(--line);
}
.reader-title strong,
.reader-title .file-switch {
  font-weight: 550;
  font-size: 13px;
  min-width: 0;
  color: var(--dark);
  padding: 4px;
}
.reader-title .icon-button {
  flex: none;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 8px;
  color: var(--dim);
}
.reader-title .attach,
.reader-title .back {
  font-size: 12px;
  gap: 3px;
  padding: 5px;
}
.reader-title .attach {
  background: var(--mint);
}
.narrow .reader-title {
  padding-inline: 6px;
  gap: 3px;
}
</style>
