<template>
  <!-- the reply box in the chat's look (phase 39): a reply to the customer, or with Note an
       internal note that is never sent -->
  <div class="chl-composer" :class="`chl-${look.name}`">
    <slot name="above" />
    <div class="chl-composer-row">
      <div v-if="$slots.tools" class="flex shrink-0 items-center gap-1">
        <slot name="tools" />
      </div>
      <label class="chl-input" :class="{ 'chl-input-note': note }">
        <span class="sr-only">{{
          note ? __("Internal note") : __("Reply to {0}", look.label)
        }}</span>
        <textarea
          ref="box"
          :value="modelValue"
          rows="1"
          :placeholder="
            note
              ? __('An internal note, for staff only')
              : locked
              ? __('The reply window is closed')
              : __('Reply to the customer (Ctrl+Enter sends)')
          "
          :disabled="sending || (locked && !note)"
          @input="onInput"
          @keydown.enter.ctrl.prevent="emit('send')"
          @keydown.enter.meta.prevent="emit('send')"
        />
      </label>
      <button
        v-if="noteAllowed"
        type="button"
        class="chl-note-toggle"
        :aria-pressed="note"
        :disabled="sending"
        @click="emit('update:note', !note)"
      >
        <LucideStickyNote class="size-4" aria-hidden="true" />
        {{ __("Note") }}
      </button>
      <button
        type="button"
        class="chl-send"
        :class="
          look.send === 'round' && !note ? 'chl-send-round' : 'chl-send-word'
        "
        :aria-label="note ? __('Add note') : __('Send')"
        :disabled="!canSend || sending"
        :aria-busy="sending"
        @click="emit('send')"
      >
        <LoadingIndicator v-if="sending" class="size-4" />
        <LucideSendHorizontal
          v-else-if="look.send === 'round' && !note"
          class="size-5"
          aria-hidden="true"
        />
        <span v-else>{{ note ? __("Add note") : __("Send") }}</span>
      </button>
    </div>
    <slot name="below" />
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { LoadingIndicator } from "frappe-ui";
import { computed, nextTick, ref, watch } from "vue";
import LucideSendHorizontal from "~icons/lucide/send-horizontal";
import LucideStickyNote from "~icons/lucide/sticky-note";
import { lookOf } from "./channelLooks";

const props = withDefaults(
  defineProps<{
    channelKey: string;
    modelValue: string;
    note?: boolean;
    sending?: boolean;
    /** the reply window has closed: only a note may be written */
    locked?: boolean;
    canSend?: boolean;
    noteAllowed?: boolean;
  }>(),
  {
    note: false,
    sending: false,
    locked: false,
    canSend: false,
    noteAllowed: true,
  }
);
const emit = defineEmits<{
  (e: "update:modelValue", value: string): void;
  (e: "update:note", value: boolean): void;
  (e: "send"): void;
}>();

const look = computed(() => lookOf(props.channelKey));
const box = ref<HTMLTextAreaElement | null>(null);

function onInput(event: Event) {
  emit("update:modelValue", (event.target as HTMLTextAreaElement).value);
  grow();
}

// the box grows with the text, up to its max height
function grow() {
  const el = box.value;
  if (!el) return;
  el.style.height = "auto";
  el.style.height = `${el.scrollHeight}px`;
}
watch(
  () => props.modelValue,
  () => nextTick(grow)
);

function focus() {
  box.value?.focus();
}
defineExpose({ focus });
</script>

<style>
.chl-composer {
  --chl-bar-bg: var(--surface-base);
  --chl-field-bg: var(--surface-base);
  --chl-field-ink: var(--ink-gray-9);
  --chl-field-border: var(--outline-gray-3, #cbd5e1);
  --chl-send-bg: var(--brand, #17657f);
  --chl-send-ink: #ffffff;
  --chl-word-ink: #ffffff;
  --chl-field-radius: 8px;
  padding: 10px 14px 12px;
  border-top: 1px solid var(--outline-gray-2);
  background: var(--chl-bar-bg);
}
.chl-composer.chl-whatsapp {
  --chl-bar-bg: #f0f2f5;
  --chl-field-bg: #ffffff;
  --chl-field-ink: #111b21;
  --chl-field-border: transparent;
  --chl-send-bg: #008069;
  --chl-send-ink: #ffffff;
}
.chl-composer.chl-instagram {
  --chl-bar-bg: #ffffff;
  --chl-field-bg: #ffffff;
  --chl-field-ink: #0c1014;
  --chl-field-border: #dbdbdb;
  --chl-send-bg: transparent;
  --chl-word-ink: #0064e0;
  --chl-field-radius: 22px;
}
.chl-composer.chl-messenger {
  --chl-bar-bg: #ffffff;
  --chl-field-bg: #f0f2f5;
  --chl-field-ink: #050505;
  --chl-field-border: transparent;
  --chl-send-bg: #0866ff;
  --chl-send-ink: #ffffff;
  --chl-field-radius: 20px;
}
[data-theme="dark"] .chl-composer.chl-whatsapp {
  --chl-bar-bg: #202c33;
  --chl-field-bg: #2a3942;
  --chl-field-ink: #e9edef;
  --chl-send-bg: #00a884;
  --chl-send-ink: #0b141a;
}
[data-theme="dark"] .chl-composer.chl-instagram {
  --chl-bar-bg: #000000;
  --chl-field-bg: #000000;
  --chl-field-ink: #f5f5f5;
  --chl-field-border: #363636;
  --chl-word-ink: #7cb4ff;
}
[data-theme="dark"] .chl-composer.chl-messenger {
  --chl-bar-bg: #18191a;
  --chl-field-bg: #303030;
  --chl-field-ink: #e4e6eb;
}
.chl-composer-row {
  display: flex;
  align-items: flex-end;
  gap: 8px;
}
.chl-input {
  display: flex;
  min-width: 0;
  flex: 1;
}
.chl-input textarea {
  width: 100%;
  min-height: 44px;
  max-height: 180px;
  resize: none;
  overflow-y: auto;
  padding: 11px 14px;
  border: 1px solid var(--chl-field-border);
  border-radius: var(--chl-field-radius);
  background: var(--chl-field-bg);
  color: var(--chl-field-ink);
  font-size: 14px;
  line-height: 20px;
}
.chl-input textarea:focus-visible {
  outline: 2px solid var(--brand, #17657f);
  outline-offset: 1px;
}
.chl-input textarea:disabled {
  opacity: 0.7;
}
.chl-input-note textarea {
  border: 1px dashed #b38600;
  background: #fff7d6;
  color: #4a3b00;
}
[data-theme="dark"] .chl-input-note textarea {
  background: #3a2f05;
  color: #f5e6a8;
}
.chl-note-toggle {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  gap: 4px;
  height: 44px;
  padding: 0 12px;
  border: 1px solid #b38600;
  border-radius: 999px;
  background: transparent;
  color: var(--chl-field-ink);
  font-size: 13px;
  font-weight: 500;
}
.chl-note-toggle[aria-pressed="true"] {
  background: #fff7d6;
  color: #4a3b00;
}
[data-theme="dark"] .chl-note-toggle[aria-pressed="true"] {
  background: #3a2f05;
  color: #f5e6a8;
}
.chl-send {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  height: 44px;
  border: 0;
  font-weight: 600;
}
.chl-send:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.chl-send-round {
  width: 44px;
  border-radius: 50%;
  background: var(--chl-send-bg);
  color: var(--chl-send-ink);
}
.chl-send-word {
  padding: 0 16px;
  border-radius: 10px;
  background: var(--chl-send-bg);
  color: var(--chl-send-ink);
  font-size: 14px;
}
.chl-composer.chl-instagram .chl-send-word {
  color: var(--chl-word-ink);
}
.chl-composer .chl-note-toggle:focus-visible,
.chl-composer .chl-send:focus-visible {
  outline: 2px solid var(--brand, #17657f);
  outline-offset: 2px;
}
</style>
