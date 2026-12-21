<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, useId } from "vue";
import { X } from "lucide-vue-next";
const props = withDefaults(
  defineProps<{ title: string; busy?: boolean; closable?: boolean }>(),
  { closable: true },
);
const emit = defineEmits<{ close: [] }>();
const dialog = ref<HTMLDialogElement>();
const titleId = useId();
function dismiss() {
  if (props.closable && !props.busy) emit("close");
}
onMounted(() => dialog.value?.showModal());
onBeforeUnmount(() => dialog.value?.close());
</script>
<template>
  <dialog
    ref="dialog"
    class="modal"
    :aria-labelledby="titleId"
    @cancel.prevent="dismiss"
    @click.self="dismiss"
  >
    <div class="dialog">
      <div class="dialog-title">
        <h2 :id="titleId">{{ title }}</h2>
        <button
          v-if="closable"
          class="icon-button"
          type="button"
          aria-label="关闭"
          :disabled="busy"
          @click="dismiss"
        >
          <X />
        </button>
      </div>
      <slot />
    </div>
  </dialog>
</template>
