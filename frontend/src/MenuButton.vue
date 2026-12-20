<script lang="ts">
import type { Component } from "vue";
export type MenuItem = {
  value: string;
  label: string;
  icon?: Component;
  action?: boolean;
  divider?: boolean;
  danger?: boolean;
};
</script>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, useId } from "vue";
import { Check, ChevronDown } from "lucide-vue-next";

defineOptions({ inheritAttrs: false });
const props = defineProps<{
  label: string;
  items: MenuItem[];
  modelValue?: string;
  align?: "start" | "end";
  heading?: string;
  width?: number;
}>();
const emit = defineEmits<{
  choose: [key: string];
  "update:modelValue": [key: string];
}>();
const current = computed(() =>
  props.items.find((item) => item.value === props.modelValue),
);
const selectable = (item: MenuItem) =>
  props.modelValue !== undefined && !item.action;
const id = useId();
const trigger = ref<HTMLButtonElement>();
const menu = ref<HTMLDivElement>();
const open = ref(false);
const buttons = () => [...(menu.value?.querySelectorAll("button") ?? [])];

function place() {
  if (!trigger.value || !menu.value) return;
  const rect = trigger.value.getBoundingClientRect();
  const el = menu.value;
  const margin = 8,
    gap = 5;
  const vw = document.documentElement.clientWidth;
  const above = rect.top - gap - margin;
  const below = window.innerHeight - rect.bottom - gap - margin;
  el.style.width =
    Math.min(vw - margin * 2, Math.max(props.width ?? 190, rect.width)) + "px";
  const up = below < Math.min(356, el.scrollHeight + 2) && above > below;
  el.style.maxHeight = Math.min(356, Math.max(0, up ? above : below)) + "px";
  const start = props.align === "end" ? rect.right - el.offsetWidth : rect.left;
  el.style.left =
    Math.max(margin, Math.min(start, vw - el.offsetWidth - margin)) + "px";
  el.style.top =
    (up ? rect.top - gap - el.offsetHeight : rect.bottom + gap) + "px";
}
function outside(e: Event) {
  const target = e.target as Node;
  if (!menu.value?.contains(target) && !trigger.value?.contains(target))
    close(false);
}
function onScroll(e: Event) {
  const container = e.target;
  if (
    !trigger.value ||
    !(container instanceof Element) ||
    !container.contains(trigger.value)
  )
    return;
  const bounds = container.getBoundingClientRect();
  const anchor = trigger.value.getBoundingClientRect();
  if (anchor.bottom <= bounds.top || anchor.top >= bounds.bottom) close(false);
  else place();
}
function focusItem(button?: HTMLButtonElement) {
  button?.focus({ preventScroll: true });
  button?.scrollIntoView({ block: "nearest" });
}
async function expand(last = false) {
  if (open.value) return;
  open.value = true;
  await nextTick();
  if (!menu.value) return;
  place();
  const list = buttons();
  const index = props.items.findIndex(
    (item) => item.value === props.modelValue,
  );
  focusItem(list[last ? list.length - 1 : Math.max(0, index)]);
  document.addEventListener("pointerdown", outside, true);
  document.addEventListener("focusin", outside);
  window.addEventListener("resize", place);
  document.addEventListener("scroll", onScroll, true);
}
function close(restore = true) {
  if (!open.value) return;
  open.value = false;
  document.removeEventListener("pointerdown", outside, true);
  document.removeEventListener("focusin", outside);
  document.removeEventListener("scroll", onScroll, true);
  window.removeEventListener("resize", place);
  if (restore) trigger.value?.focus({ preventScroll: true });
}
function choose(item: MenuItem) {
  close();
  if (selectable(item)) emit("update:modelValue", item.value);
  emit("choose", item.value);
}
function navigate(e: KeyboardEvent) {
  if (e.key === "Tab") {
    close();
    return;
  }
  const list = buttons();
  const i = list.indexOf(document.activeElement as HTMLButtonElement);
  const targets: Record<string, number> = {
    ArrowDown: (i + 1) % list.length,
    ArrowUp: (i + list.length - 1) % list.length,
    Home: 0,
    End: list.length - 1,
  };
  if (Object.hasOwn(targets, e.key)) {
    e.preventDefault();
    focusItem(list[targets[e.key]]);
  }
}
onBeforeUnmount(() => close(false));
</script>

<template>
  <button
    type="button"
    ref="trigger"
    v-bind="$attrs"
    :class="{ 'select-trigger': !$slots.default }"
    :aria-label="label"
    :aria-expanded="open"
    aria-haspopup="menu"
    :aria-controls="open ? id : undefined"
    @click="open ? close() : expand()"
    @keydown.down.prevent="expand()"
    @keydown.up.prevent="expand(true)"
  >
    <slot
      ><span class="truncate">{{ current?.label || label }}</span
      ><ChevronDown
    /></slot>
  </button>
  <Teleport to="body">
    <div
      v-if="open"
      ref="menu"
      :id="id"
      class="flyout"
      :aria-label="label"
      role="menu"
      @keydown.esc.stop.prevent="close()"
      @keydown="navigate"
    >
      <div v-if="heading" class="menu-caption">{{ heading }}</div>
      <template v-for="item in items" :key="item.value">
        <div v-if="item.divider" class="menu-rule" role="separator"></div>
        <button
          type="button"
          :role="selectable(item) ? 'menuitemradio' : 'menuitem'"
          :aria-checked="
            selectable(item) ? item.value === modelValue : undefined
          "
          :class="{ danger: item.danger, checked: item.value === modelValue }"
          tabindex="-1"
          @click="choose(item)"
        >
          <component v-if="item.icon" :is="item.icon" />
          <span>{{ item.label }}</span><Check
            v-if="item.value === modelValue"
            class="tick"
          />
        </button>
      </template>
    </div>
  </Teleport>
</template>
