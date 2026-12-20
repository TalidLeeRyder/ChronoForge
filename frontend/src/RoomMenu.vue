<script setup lang="ts">
import { computed } from "vue";
import {
  Archive,
  ArchiveRestore,
  ChevronDown,
  Ellipsis,
  GitBranch,
  Pencil,
  TextCursorInput,
  Trash2,
} from "lucide-vue-next";
import MenuButton from "./MenuButton.vue";
import type { Room } from "./api";

const props = defineProps<{ room: Room; heading?: boolean }>();
const emit = defineEmits<{ action: [room: Room, action: string] }>();
const items = computed(() => [
  { value: "rename", label: "重命名", icon: Pencil },
  { value: "title", label: "建议标题", icon: TextCursorInput },
  { value: "branch", label: "创建分支", icon: GitBranch },
  {
    value: "archive",
    label: props.room.archived ? "取消归档" : "归档",
    icon: props.room.archived ? ArchiveRestore : Archive,
  },
  {
    value: "delete",
    label: "删除会话",
    icon: Trash2,
    danger: true,
    divider: true,
  },
]);
</script>

<template>
  <MenuButton
    :label="'会话操作 · ' + room.title"
    :items="items"
    :align="heading ? 'start' : 'end'"
    :class="heading ? 'session-heading' : 'room-more icon-button'"
    :title="heading ? room.title : '会话操作'"
    @choose="emit('action', room, $event)"
  >
    <template v-if="heading"
      ><span class="truncate">{{ room.title }}</span
      ><ChevronDown
    /></template>
    <Ellipsis v-else />
  </MenuButton>
</template>
