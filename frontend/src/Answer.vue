<script setup lang="ts">
import { computed, ref, watchPostEffect } from "vue";
import { FileText, ChevronDown } from "lucide-vue-next";
import type { Msg } from "./api";
import { citedMarkdown, reference, type Reading } from "./reader";

const props = defineProps<{ message: Msg; reading?: Reading }>();
const emit = defineEmits<{ read: [target: Reading, anchor: HTMLElement] }>();
const sources = computed(() => props.message.sources ?? []);
const html = computed(() =>
  citedMarkdown(props.message.content, sources.value),
);
const groups = computed(() => {
  const files = new Map<string, number[]>();
  sources.value.forEach(({ paper }, index) => {
    if (!files.has(paper)) files.set(paper, []);
    files.get(paper)!.push(index);
  });
  return files;
});
const expanded = ref("");
const prose = ref<HTMLElement>();
const active = computed(() => {
  const cite = props.reading?.citation;
  return cite?.sources === sources.value ? cite.index : -1;
});
// Keep the original buttons (and keyboard focus) when only the reader changes.
watchPostEffect(() => {
  if (!prose.value) return;
  for (const button of prose.value.querySelectorAll<HTMLButtonElement>(
    "button[data-cite]",
  )) {
    if (Number(button.dataset.cite) === active.value)
      button.setAttribute("aria-current", "location");
    else button.removeAttribute("aria-current");
  }
});
function open(i: number, event: MouseEvent) {
  const anchor = (event.target as Element).closest("button");
  if (anchor && sources.value[i])
    emit("read", reference(sources.value, i), anchor);
}
function follow(event: MouseEvent) {
  const button = (event.target as Element).closest<HTMLButtonElement>(
    "button[data-cite]",
  );
  if (button) open(Number(button.dataset.cite), event);
}
</script>

<template>
  <div class="prose" ref="prose" @click="follow" v-html="html"></div>
  <div v-if="groups.size" class="sources">
    <div v-for="[id, indexes] in groups" :key="id" class="source">
      <div class="source-row" :class="{ current: reading?.paper === id }">
        <button
          class="citation"
          :title="'阅读 ' + sources[indexes[0]].title"
          @click="open(indexes[0], $event)"
        >
          <FileText />
          <span class="truncate">{{ sources[indexes[0]].title }}</span>
          <span v-if="indexes.length === 1"
            >第 {{ sources[indexes[0]].page }} 页</span
          >
        </button>
        <button
          v-if="indexes.length > 1"
          class="disclose"
          :aria-expanded="expanded === id"
          @click="expanded = expanded === id ? '' : id"
        >
          {{ indexes.length }} 处引用 <ChevronDown />
        </button>
      </div>
      <div v-if="expanded === id" class="locations">
        <button
          v-for="i in indexes"
          :key="i"
          :aria-current="i === active ? 'location' : undefined"
          :title="sources[i].text.slice(0, 140)"
          @click="open(i, $event)"
        >
          [{{ i + 1 }}] 第 {{ sources[i].page }} 页
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.prose :deep(button[data-cite]) {
  display: inline-block;
  vertical-align: 1px;
  font-size: 0.8em;
  font-variant-numeric: tabular-nums;
  line-height: 1.5;
  margin: 0 1px;
  padding: 0 4px;
  border-radius: 5px;
  background: var(--mint);
  color: var(--pine);
}
.prose :deep(button[aria-current="location"]),
.locations button[aria-current="location"],
.prose :deep(button[data-cite]:hover),
.prose :deep(button[data-cite]:focus-visible) {
  background: var(--pine);
  color: white;
}
.sources,
.locations {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.source {
  max-width: 100%;
}
.source-row {
  display: flex;
  width: fit-content;
  max-width: 100%;
  align-items: center;
  border-radius: 10px;
  border: 1px solid var(--line);
  background: white;
}
.source-row.current {
  background: #f3f8f4;
  border-color: #aacabd;
}
.sources button {
  font-size: 12px;
  gap: 6px;
  padding: 6px 9px;
}
.sources svg {
  width: 15px;
}
.citation {
  min-width: 0;
  color: var(--pine);
}
.citation span + span,
.disclose {
  color: var(--dim);
  font-weight: 400;
}
.disclose {
  position: relative;
}
.disclose::before {
  content: "";
  position: absolute;
  left: 0;
  height: 14px;
  border-left: 1px solid var(--line);
}
.disclose[aria-expanded="true"] svg {
  transform: rotate(180deg);
}
.locations {
  margin-top: 7px;
}
.locations button {
  background: var(--mint);
  padding: 3px 8px;
  color: var(--pine);
}
.locations button:hover {
  background: #d6e7dc;
}
</style>
