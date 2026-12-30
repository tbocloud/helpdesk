<template>
  <!-- the inbox's reply box: a reply to the customer, or a team note that is never sent -->
  <div class="inbox-composer">
    <div class="mx-auto w-full max-w-[52rem]">
      <slot name="above" />
      <div class="inbox-box" :class="{ 'inbox-box-note': note }">
        <div class="flex items-center gap-4 px-3.5 pt-2 text-p-sm">
          <template v-if="noteAllowed">
            <button
              type="button"
              class="inbox-mode"
              :aria-pressed="!note"
              :disabled="sending"
              @click="emit('update:note', false)"
            >
              {{ __("Reply") }}
            </button>
            <button
              type="button"
              class="inbox-mode"
              :aria-pressed="note"
              :disabled="sending"
              @click="emit('update:note', true)"
            >
              {{ __("Team note") }}
            </button>
          </template>
          <span v-else class="inbox-mode" aria-hidden="true">{{
            __("Reply")
          }}</span>
          <span
            class="ml-auto text-right tabular-nums"
            :class="note ? 'text-ink-gray-8' : hintClass || 'text-ink-gray-6'"
            >{{ note ? __("Only the team sees this") : hint }}</span
          >
        </div>
        <textarea
          ref="box"
          :value="modelValue"
          rows="2"
          :aria-label="note ? __('Team note') : __('Reply')"
          :placeholder="note ? __('Write a note for the team') : placeholder"
          :disabled="sending || (locked && !note)"
          @input="onInput"
          @keydown.enter.ctrl.prevent="emit('send')"
          @keydown.enter.meta.prevent="emit('send')"
        />
        <div class="flex flex-wrap items-center gap-1 px-2 pb-2">
          <slot name="tools" />
          <span
            class="ml-auto mr-2 hidden text-xs text-ink-gray-6 lg:inline"
            aria-hidden="true"
            >{{ __("Ctrl+Enter sends") }}</span
          >
          <Button
            class="max-lg:ml-auto"
            variant="solid"
            :label="note ? __('Save note') : __('Send')"
            :loading="!!sending"
            :disabled="!canSend"
            @click="emit('send')"
          />
        </div>
      </div>
      <slot name="below" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button } from "frappe-ui";
import { nextTick, ref, watch } from "vue";

const props = withDefaults(
  defineProps<{
    modelValue: string;
    note?: boolean;
    noteAllowed?: boolean;
    sending?: boolean;
    /** no reply may go out now: only a note may be written */
    locked?: boolean;
    canSend?: boolean;
    placeholder?: string;
    /** a few words beside the tabs: how long is left to reply */
    hint?: string;
    hintClass?: string;
  }>(),
  {
    note: false,
    noteAllowed: true,
    sending: false,
    locked: false,
    canSend: false,
    placeholder: "",
    hint: "",
    hintClass: "",
  }
);
const emit = defineEmits<{
  (e: "update:modelValue", value: string): void;
  (e: "update:note", value: boolean): void;
  (e: "send"): void;
}>();

const box = ref<HTMLTextAreaElement | null>(null);

function onInput(event: Event) {
  emit("update:modelValue", (event.target as HTMLTextAreaElement).value);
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
</script>

<style>
.inbox-composer {
  padding: 0 16px 14px;
  background: var(--surface-gray-1);
}
.inbox-box {
  border: 1px solid var(--outline-gray-3);
  border-radius: 12px;
  background: var(--surface-base);
}
.inbox-box:focus-within {
  border-color: var(--brand, #17657f);
}
.inbox-box-note {
  background: #fff6dd;
}
.inbox-box textarea {
  display: block;
  width: 100%;
  min-height: 60px;
  max-height: 200px;
  resize: none;
  overflow-y: auto;
  padding: 8px 14px;
  border: 0;
  outline: 0;
  box-shadow: none;
  background: transparent;
  color: var(--ink-gray-9);
  font-size: 14px;
  line-height: 21px;
}
.inbox-box textarea::placeholder {
  color: var(--ink-gray-6);
}
.inbox-box-note textarea,
.inbox-box-note textarea::placeholder {
  color: #6b4a00;
}
.inbox-mode {
  padding: 3px 0;
  border-bottom: 2px solid transparent;
  color: var(--ink-gray-6);
  font-weight: 500;
}
.inbox-mode[aria-pressed="true"] {
  border-color: var(--brand, #17657f);
  color: var(--ink-gray-9);
}
.inbox-mode:focus-visible {
  outline: 2px solid var(--brand, #17657f);
  outline-offset: 2px;
}
[data-theme="dark"] .inbox-box-note {
  background: #332a10;
}
[data-theme="dark"] .inbox-box-note textarea,
[data-theme="dark"] .inbox-box-note textarea::placeholder {
  color: #f2d998;
}
/* the details beside a chat, the same for Messages and ERP chats */
.inbox-side section {
  padding: 16px 0;
  border-bottom: 1px solid var(--outline-gray-2);
}
.inbox-side section:last-child {
  border-bottom: 0;
}
.inbox-side h3 {
  margin-bottom: 8px;
  color: var(--ink-gray-9);
  font-size: 13px;
  font-weight: 600;
}
.inbox-side dl {
  display: grid;
  grid-template-columns: 5.25rem minmax(0, 1fr);
  gap: 7px 10px;
  font-size: 13px;
  line-height: 19px;
}
.inbox-side dt {
  color: var(--ink-gray-6);
}
.inbox-side dd {
  color: var(--ink-gray-9);
  overflow-wrap: anywhere;
}
.inbox-link {
  color: var(--brand-ink, #17657f);
  font-size: 13px;
  font-weight: 500;
  text-align: left;
}
.inbox-link:hover {
  text-decoration: underline;
}
</style>
