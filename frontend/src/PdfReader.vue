<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  Crosshair,
  LoaderCircle,
  Minus,
  Plus,
  MoveHorizontal,
} from "lucide-vue-next";
import type { PDFDocumentLoadingTask, PageViewport } from "pdfjs-dist";
import type { PDFViewer } from "pdfjs-dist/legacy/web/pdf_viewer.mjs";
import workerUrl from "pdfjs-dist/legacy/build/pdf.worker.min.mjs?url";
import type { Reading } from "./reader";

// One instance and worker per open paper, shared across jumps within that file.
const props = defineProps<{ target: Reading; url: string }>();
const emit = defineEmits<{ page: [page: number] }>();
const container = ref<HTMLDivElement>();
const current = ref(1);
const count = ref(0);
const percent = ref(100);
const failure = ref(false);
const expanded = ref(false);
const evidence = computed(() => {
  const cite = props.target.citation;
  return cite?.sources[cite.index];
});
let viewer: PDFViewer | undefined;
let task: PDFDocumentLoadingTask | undefined;
let controller: AbortController;
let marker: HTMLElement | undefined;
let pending = false;
let resizeTimer: number;

function mark() {
  marker?.remove();
  const box = evidence.value?.bbox;
  if (!viewer || !box || box.length !== 4 || !box.every(Number.isFinite))
    return;
  const view = viewer.getPageView(props.target.page - 1);
  if (!view?.pdfPage) return;
  // PyMuPDF uses unrotated, top-left points. PDF.js handles the crop and rotation.
  const vp: PageViewport = view.viewport;
  const point = (x: number, y: number) =>
    vp.convertToViewportPoint(
      vp.viewBox[0] + x / vp.userUnit,
      vp.viewBox[3] - y / vp.userUnit,
    );
  const [x, y] = point(box[0], box[1]);
  const [right, bottom] = point(box[2], box[3]);
  marker = document.createElement("div");
  marker.className = "pdf-marker";
  if (box[2] - box[0] < 50) marker.classList.add("cell");
  marker.style.left = (Math.min(x, right) / vp.width) * 100 + "%";
  marker.style.top = (Math.min(y, bottom) / vp.height) * 100 + "%";
  marker.style.width = (Math.abs(right - x) / vp.width) * 100 + "%";
  marker.style.height = (Math.abs(bottom - y) / vp.height) * 100 + "%";
  view.div.append(marker);
  if (pending) {
    marker.scrollIntoView({ block: "center", inline: "nearest" });
    pending = false;
  }
}
function go(page: number) {
  if (!viewer || !count.value || !Number.isInteger(page)) return;
  pending = false;
  viewer.currentPageNumber = Math.max(1, Math.min(count.value, page));
}
function jump() {
  go(props.target.page);
  pending = true;
  mark();
}
function enterPage(event: Event) {
  const field = event.target as HTMLInputElement;
  go(Number(field.value) || current.value);
  field.value = String(current.value);
}
function fit() {
  if (viewer && count.value) viewer.currentScaleValue = "page-width";
}
function zoom(factor: number) {
  if (viewer)
    viewer.currentScale = Math.max(
      0.2,
      Math.min(4, viewer.currentScale * factor),
    );
}
const observer = new ResizeObserver(() => {
  clearTimeout(resizeTimer);
  resizeTimer = window.setTimeout(() => {
    if (viewer?.currentScaleValue !== "page-width") return;
    const frame = container.value!.getBoundingClientRect();
    const rect = marker?.isConnected && marker.getBoundingClientRect();
    const visible = rect && rect.top < frame.bottom && rect.bottom > frame.top;
    fit();
    if (visible) marker?.scrollIntoView({ block: "center", inline: "nearest" });
  }, 90);
});

function stop() {
  controller?.abort();
  clearTimeout(resizeTimer);
  viewer?.setDocument(null);
  viewer = undefined;
  void task?.destroy();
  task = undefined;
}
async function load() {
  stop();
  controller = new AbortController();
  const { signal } = controller;
  failure.value = false;
  count.value = 0;
  current.value = 1;
  try {
    // The viewer module expects the main PDF.js module to have initialized first.
    const pdf = await import("pdfjs-dist/legacy/build/pdf.mjs");
    const [{ PDFViewer, EventBus }] = await Promise.all([
      import("pdfjs-dist/legacy/web/pdf_viewer.mjs"),
      import("pdfjs-dist/legacy/web/pdf_viewer.css"),
    ]);
    if (signal.aborted) return;
    pdf.GlobalWorkerOptions.workerSrc = workerUrl;
    const assets =
      location.origin +
      (import.meta.env.DEV ? "/node_modules/pdfjs-dist/" : "/assets/pdfjs/");
    task = pdf.getDocument({
      url: props.url,
      cMapUrl: assets + "cmaps/",
      standardFontDataUrl: assets + "standard_fonts/",
      wasmUrl: assets + "wasm/",
      iccUrl: assets + "iccs/",
    });
    const doc = await task.promise;
    if (signal.aborted) return;
    const bus = new EventBus();
    const options = {
      container: container.value!,
      eventBus: bus,
      abortSignal: signal,
      annotationMode: pdf.AnnotationMode.DISABLE,
      annotationEditorMode: pdf.AnnotationEditorType.DISABLE,
      enableAutoLinking: false,
      maxCanvasPixels: 6_000_000,
    };
    viewer = new PDFViewer(options);
    bus.on(
      "pagesinit",
      () => {
        count.value = doc.numPages;
        fit();
        jump();
      },
      { signal },
    );
    bus.on(
      "pagechanging",
      ({ pageNumber }: { pageNumber: number }) => {
        current.value = pageNumber;
        emit("page", pageNumber);
      },
      { signal },
    );
    bus.on(
      "scalechanging",
      ({ scale }: { scale: number }) =>
        (percent.value = Math.round(scale * 100)),
      { signal },
    );
    bus.on(
      "pagerendered",
      ({ pageNumber, error }: { pageNumber: number; error?: Error }) => {
        if (error && pageNumber === current.value) failure.value = true;
        if (pageNumber === props.target.page) mark();
      },
      { signal },
    );
    viewer.setDocument(doc);
    await viewer.pagesPromise;
  } catch {
    if (!signal.aborted) failure.value = true;
  }
}
watch(
  () => props.target,
  () => {
    expanded.value = false;
    jump();
  },
);
onMounted(() => {
  observer.observe(container.value!);
  load();
});
onBeforeUnmount(() => {
  observer.disconnect();
  stop();
});
</script>

<template>
  <div class="pdf-tools" v-if="count && !failure">
    <button
      aria-label="上一页"
      title="上一页"
      :disabled="current <= 1"
      @click="go(current - 1)"
    >
      <ChevronLeft />
    </button>
    <input
      :value="current"
      inputmode="numeric"
      aria-label="页码"
      @focus="($event.target as HTMLInputElement).select()"
      @change="enterPage"
      @keydown.enter="($event.target as HTMLInputElement).blur()"
    />
    <span>/ {{ count }}</span>
    <button
      aria-label="下一页"
      title="下一页"
      :disabled="current >= count"
      @click="go(current + 1)"
    >
      <ChevronRight />
    </button>
    <i></i>
    <button
      aria-label="缩小"
      title="缩小"
      :disabled="percent <= 20"
      @click="zoom(1 / 1.2)"
    >
      <Minus />
    </button>
    <span class="percent">{{ percent }}%</span>
    <button
      aria-label="放大"
      title="放大"
      :disabled="percent >= 400"
      @click="zoom(1.2)"
    >
      <Plus />
    </button>
    <button aria-label="适应宽度" title="适应宽度" @click="fit">
      <MoveHorizontal />
    </button>
  </div>
  <div class="paper-surface">
    <div
      ref="container"
      class="pdf-scroll"
      tabindex="0"
      aria-label="PDF 阅读区"
    >
      <div class="pdfViewer"></div>
    </div>
    <div v-if="failure" role="alert" class="pdf-status">
      <p>原文加载失败，请检查文件或访问权限。</p>
      <button @click="load">重试</button>
      <a :href="url + '#page=' + target.page" target="_blank" rel="noopener"
        >单独打开 PDF ↗</a
      >
    </div>
    <div v-else-if="!count" class="pdf-status" role="status">
      <LoaderCircle class="working" />正在打开论文…
    </div>
  </div>
  <div v-if="evidence && target.citation" class="quote">
    <div>
      <button :disabled="!count || failure" @click="jump" title="重新定位引用">
        <Crosshair />引用 [{{ target.citation.index + 1 }}] · 第
        {{ target.page }} 页
      </button>
      <button :aria-expanded="expanded" @click="expanded = !expanded">
        原文摘录 <ChevronDown />
      </button>
    </div>
    <p v-if="expanded">{{ evidence.text }}</p>
  </div>
</template>

<style scoped>
.pdf-tools,
.pdf-status,
.quote > div {
  display: flex;
  align-items: center;
  justify-content: center;
}
.pdf-tools {
  flex: none;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  color: #475750;
  padding: 5px 1px;
  gap: 2px;
  border-bottom: 1px solid var(--line);
}
.pdf-tools input {
  width: 38px;
  padding: 1px 2px;
  text-align: center;
  border-radius: 6px;
}
.pdf-tools i {
  height: 15px;
  border-left: 1px solid var(--line);
  margin: 0 5px;
}
.pdf-tools button {
  padding: 6px;
}
.pdf-tools span {
  margin: 0 2px;
}
.pdf-tools .percent {
  min-width: 35px;
  text-align: center;
}
.paper-surface {
  flex: 1;
  min-height: 0;
  position: relative;
}
.pdf-scroll,
.pdf-status {
  position: absolute;
  inset: 0;
  background: #eef1ef;
}
.pdf-status {
  gap: 10px;
  flex-wrap: wrap;
  align-content: center;
  color: var(--dim);
  font-size: 13px;
}
.pdf-status p {
  flex-basis: 100%;
  text-align: center;
}
.pdf-status button {
  background: white;
  border: 1px solid var(--line);
}
.pdf-scroll {
  overflow: auto;
  overscroll-behavior: contain;
}
.pdf-scroll:focus-visible {
  outline-offset: -2px;
}
.pdfViewer {
  padding-top: 12px;
  min-width: 100%;
  width: max-content;
}
.pdfViewer :deep(.page) {
  margin: 0 auto 14px;
  border: none;
  box-shadow: 0 1px 4px #24322d21;
  overflow: hidden;
}
.pdfViewer :deep(.pdf-marker) {
  position: absolute;
  pointer-events: none;
  z-index: 3;
  background: #ffd04347;
  outline: 1.5px solid #d89c20c7;
  box-shadow: 0 0 0 3px #ffd6542b;
  border-radius: 2px;
  mix-blend-mode: multiply;
}
.pdfViewer :deep(.pdf-marker.cell) {
  background: #ffca2b9c;
  outline: 2px solid #df8305;
  outline-offset: 1px;
  box-shadow: 0 0 0 5px #ffdf855e;
}
.quote {
  border-top: 1px solid var(--line);
  padding: 5px 8px max(5px, env(safe-area-inset-bottom));
}
.quote > div {
  justify-content: space-between;
}
.quote button {
  font-size: 12px;
  color: var(--pine);
  gap: 5px;
  padding: 6px;
}
.quote button:last-child {
  color: var(--dim);
}
.quote [aria-expanded="true"] svg {
  transform: rotate(180deg);
}
.quote p {
  padding: 7px;
  max-height: 18vh;
  overflow: auto;
  overflow-wrap: anywhere;
  font-size: 13px;
}
</style>
