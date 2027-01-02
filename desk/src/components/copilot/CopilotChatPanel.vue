<template>
  <aside
    v-if="store.visible"
    class="flex h-screen flex-col border-l border-outline-gray-2 bg-surface-base"
    :class="docked ? 'relative shrink-0' : 'fixed right-0 top-0 z-20 shadow-xl'"
    :style="{ width: `${width}px` }"
    :aria-label="__('TBO Copilot')"
    @keydown="closeOnShortcut"
  >
    <!-- the edge between the page and the panel: drag it, or the arrow keys; a double click resets it -->
    <div
      role="separator"
      tabindex="0"
      aria-orientation="vertical"
      :aria-label="__('Panel width')"
      :aria-valuenow="width"
      :aria-valuemin="PANEL_MIN_WIDTH"
      :aria-valuemax="maxWidth"
      class="absolute inset-y-0 -left-1 z-10 w-2 cursor-ew-resize touch-none bg-brand transition-opacity hover:opacity-50 focus-visible:opacity-70 focus-visible:outline-none"
      :class="resizing ? 'opacity-70' : 'opacity-0'"
      @pointerdown="startResize"
      @dblclick="store.width = PANEL_DEFAULT_WIDTH"
      @keydown.left.prevent="setWidth(width + 20)"
      @keydown.right.prevent="setWidth(width - 20)"
    />
    <header
      class="flex items-center justify-between border-b border-outline-gray-2 px-4 py-2.5"
    >
      <span class="text-lg-medium text-ink-gray-9">{{
        __("TBO Copilot")
      }}</span>
      <Button
        variant="ghost"
        :tooltip="__('Close ({0})', `${metaIcon} I`)"
        :aria-label="__('Close')"
        @click="store.toggle()"
      >
        <template #icon><LucidePanelRightClose class="size-4" /></template>
      </Button>
    </header>

    <!-- above the chat, so it is in sight however long the chat is -->
    <CopilotToday />

    <div ref="scroller" class="flex-1 space-y-3 overflow-y-auto px-4 py-3">
      <div v-if="!store.messages.length && !store.pending" class="space-y-3">
        <p class="text-p-sm text-ink-gray-6">
          {{
            __(
              "Ask about a ticket or task, approve a fix waiting for you, ask for a change, or report new work for a customer with a screenshot. Nothing happens until you press Yes."
            )
          }}
        </p>
        <div class="flex flex-col items-start gap-1.5">
          <Button
            v-for="question in starters"
            :key="question"
            variant="outline"
            size="sm"
            :disabled="store.busy"
            @click="store.send(question, [], pageTicket)"
          >
            {{ question }}
          </Button>
        </div>
      </div>
      <div
        v-for="m in store.messages"
        :key="m.name"
        class="group"
        :class="m.direction === 'In' ? 'flex flex-col items-end' : ''"
      >
        <span v-if="m.via === 'Teams'" class="mb-0.5 text-xs text-ink-gray-5">
          {{ __("in Teams") }}
        </span>
        <div
          v-if="m.direction === 'In'"
          class="max-w-[85%] whitespace-pre-line rounded-lg bg-surface-gray-3 px-3 py-2 text-base text-ink-gray-9"
        >
          {{ m.text }}
        </div>
        <CopilotSteps
          v-if="m.direction === 'Out' && m.card?.steps?.length"
          class="mb-1.5"
          :steps="m.card.steps"
        />
        <CopilotSteps
          v-if="m.direction === 'Out' && m.card?.working"
          :steps="
            store.steps.length
              ? store.steps
              : [{ now: __('Working on your message') }]
          "
          working
        />
        <CopilotCard
          v-else-if="m.direction === 'Out' && m.card"
          :card="m.card"
          :busy="store.busy"
          @press="(a, values) => store.press(m.name, a.verb, a.data, values)"
        />
        <div
          v-else-if="m.direction === 'Out'"
          class="text-base text-ink-gray-8"
        >
          {{ m.text }}
        </div>
        <!-- an answer; a card with buttons is a decision, not something to rate -->
        <CopilotAnswerBar
          v-if="
            m.direction === 'Out' &&
            !m.status &&
            !m.card?.working &&
            !m.card?.actions?.length
          "
          :text="textOf(m)"
          :rating="m.rating || ''"
          :save="(rating, note) => store.rate(m.name, rating, note)"
          :latest="m.name === store.messages.at(-1)?.name && !store.pending"
        />
      </div>

      <!-- just sent: in sight at once, with what Copilot is doing about it -->
      <template v-if="store.pending">
        <div class="flex flex-col items-end">
          <div
            class="max-w-[85%] whitespace-pre-line rounded-lg bg-surface-gray-3 px-3 py-2 text-base text-ink-gray-9"
          >
            {{ store.pending.text || __("Files") }}
          </div>
          <div
            v-if="store.pending.failed"
            role="alert"
            class="mt-1 flex items-center gap-1.5 text-p-sm text-ink-red-6"
          >
            {{ __("No answer came.") }}
            <Button size="sm" variant="subtle" @click="store.retry()">
              {{ __("Try again") }}
            </Button>
          </div>
        </div>
        <CopilotSteps
          v-if="!store.pending.failed"
          :steps="store.steps"
          working
        />
      </template>
    </div>

    <footer class="border-t border-outline-gray-2 p-3">
      <!-- what "this ticket" means: the ticket open on the page -->
      <div
        v-if="pageTicket"
        class="mb-2 flex w-fit max-w-full items-center gap-1 rounded bg-surface-gray-2 py-0.5 pl-2 pr-0.5 text-sm text-ink-gray-7"
      >
        <LucideTicket class="size-3.5 shrink-0" aria-hidden="true" />
        <span class="truncate">{{ __("About ticket #{0}", pageTicket) }}</span>
        <button
          type="button"
          class="grid size-5 shrink-0 place-items-center rounded hover:bg-surface-gray-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
          :aria-label="__('Do not ask about this ticket')"
          @click="ignoredTicket = pageTicket"
        >
          <LucideX class="size-3" aria-hidden="true" />
        </button>
      </div>
      <div v-if="files.length" class="mb-2 flex flex-wrap gap-1">
        <span
          v-for="f in files"
          :key="f.name"
          class="flex min-w-0 items-center gap-1 rounded bg-surface-gray-2 px-2 py-0.5 text-sm text-ink-gray-7"
        >
          <span class="truncate">{{ f.file_name }}</span>
          <button
            type="button"
            class="grid size-4 shrink-0 place-items-center rounded hover:bg-surface-gray-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
            :aria-label="__('Remove {0}', f.file_name)"
            @click="files = files.filter((other) => other.name !== f.name)"
          >
            <LucideX class="size-3" aria-hidden="true" />
          </button>
        </span>
      </div>
      <textarea
        ref="box"
        v-model="draft"
        :rows="Math.min(8, Math.max(2, draft.split('\n').length))"
        :placeholder="__('Ask in English, മലയാളം or Manglish')"
        :aria-label="__('Message TBO Copilot')"
        class="w-full resize-none rounded border-outline-gray-2 text-base"
        @keydown.enter.exact.prevent="send"
        @paste="onPaste"
      />
      <div class="mt-1.5 flex items-center justify-between">
        <FileUploader
          v-if="store.chat"
          :upload-args="{
            docname: store.chat,
            method: 'helpdesk.api.copilot_chat.attach',
            private: true,
          }"
          @success="(f) => files.push(f)"
          @failure="uploadFailed"
        >
          <template #default="{ openFileSelector, uploading }">
            <Button
              variant="ghost"
              size="sm"
              :loading="uploading || pasting"
              :aria-label="__('Attach a screenshot or video')"
              @click="openFileSelector()"
            >
              <template #icon><LucidePaperclip class="size-4" /></template>
            </Button>
          </template>
        </FileUploader>
        <CopilotVoice
          class="ml-1 mr-auto"
          :disabled="store.busy"
          @text="addSpoken"
        />
        <Button
          variant="solid"
          size="sm"
          :loading="store.busy"
          :disabled="pasting || (!draft.trim() && !files.length)"
          @click="send"
        >
          {{ __("Send") }}
        </Button>
      </div>
    </footer>
  </aside>
</template>

<script setup lang="ts">
import CopilotAnswerBar from "@/components/copilot/CopilotAnswerBar.vue";
import CopilotCard from "@/components/copilot/CopilotCard.vue";
import CopilotSteps from "@/components/copilot/CopilotSteps.vue";
import CopilotToday from "@/components/copilot/CopilotToday.vue";
import CopilotVoice from "@/components/copilot/CopilotVoice.vue";
import { useDevice } from "@/composables";
import {
  uploadFailed,
  useCopilotPaste,
  type CopilotFile,
} from "@/composables/copilotPaste";
import { useScreenSize } from "@/composables/screen";
import { useShortcut } from "@/composables/shortcuts";
import {
  PANEL_DEFAULT_WIDTH,
  PANEL_MAX_WIDTH,
  PANEL_MIN_WIDTH,
  useCopilotChatStore,
  type CopilotMessage,
} from "@/stores/copilotChat";
import { useSidebarStore } from "@/stores/sidebar";
import { __ } from "@/translation";
import { Button, FileUploader } from "frappe-ui";
import { computed, nextTick, onUnmounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import LucidePanelRightClose from "~icons/lucide/panel-right-close";
import LucidePaperclip from "~icons/lucide/paperclip";
import LucideTicket from "~icons/lucide/ticket";
import LucideX from "~icons/lucide/x";

const store = useCopilotChatStore();
const draft = ref("");
const files = ref<CopilotFile[]>([]);
const { onPaste, pasting } = useCopilotPaste(() => store.chat, files);
const scroller = ref<HTMLElement | null>(null);
const sidebar = useSidebarStore();
const route = useRoute();
const { size } = useScreenSize();
const { metaIcon, isMac } = useDevice();

// --- beside the page, not over it -----------------------------------------------------------------
// the page keeps at least this much room; on a narrower window the panel opens over it
const PAGE_MIN_WIDTH = 640;
const resizing = ref(false);

const maxWidth = computed(() =>
  Math.max(PANEL_MIN_WIDTH, Math.min(PANEL_MAX_WIDTH, size.width - 80))
);
const clamp = (value: number) =>
  Math.round(Math.min(Math.max(value, PANEL_MIN_WIDTH), maxWidth.value));
// the saved width is kept as it is; a small window only shows less of it
const width = computed(() => clamp(store.width));
const menuWidth = computed(
  () =>
    parseFloat(sidebar.width) *
    parseFloat(getComputedStyle(document.documentElement).fontSize)
);
const docked = computed(
  () => size.width - menuWidth.value - width.value >= PAGE_MIN_WIDTH
);

function setWidth(value: number) {
  store.width = clamp(value);
}

function startResize(event: PointerEvent) {
  if (event.button !== 0) return;
  event.preventDefault();
  const edge = event.currentTarget as HTMLElement;
  const from = event.clientX;
  const start = width.value;
  resizing.value = true;
  edge.setPointerCapture(event.pointerId);
  const move = (e: PointerEvent) => setWidth(start + from - e.clientX);
  edge.addEventListener("pointermove", move);
  edge.addEventListener(
    "lostpointercapture",
    () => {
      edge.removeEventListener("pointermove", move);
      resizing.value = false;
    },
    { once: true }
  );
}

// what floats at the bottom right (the call box) moves left of the docked panel
const root = document.documentElement;
watch(
  () => (store.visible && docked.value ? width.value : 0),
  (px) => root.style.setProperty("--copilot-dock", `${px}px`),
  { immediate: true }
);
onUnmounted(() => root.style.removeProperty("--copilot-dock"));

useShortcut({ key: "i", meta: true }, () => store.toggle());
// shortcuts rest while someone types, so the panel's own message box closes it here
function closeOnShortcut(event: KeyboardEvent) {
  const meta = isMac ? event.metaKey : event.ctrlKey;
  if (!meta || event.shiftKey || event.altKey || event.defaultPrevented) return;
  if (event.key.toLowerCase() !== "i") return;
  event.preventDefault();
  event.stopPropagation();
  store.toggle();
}

// --- the ticket open on the page ------------------------------------------------------------------
const ignoredTicket = ref("");
const openTicket = computed(() =>
  route.name === "TicketAgent" ? String(route.params.ticketId || "") : ""
);
const pageTicket = computed(() =>
  openTicket.value === ignoredTicket.value ? "" : openTicket.value
);
watch(openTicket, () => (ignoredTicket.value = ""));

const starters = computed(() => [
  ...(pageTicket.value ? [__("What was done on this ticket?")] : []),
  __("What is waiting for my decision?"),
  __("What should I work on today?"),
]);

const box = ref<HTMLTextAreaElement | null>(null);
/** under what is already typed; the person reads it and sends it */
async function addText(text: string) {
  draft.value = draft.value.trim() ? `${draft.value.trimEnd()}\n${text}` : text;
  await nextTick();
  box.value?.focus();
}
function addSpoken(text: string) {
  addText(text);
}
watch(
  () => store.composed,
  (text) => {
    if (!text) return;
    store.composed = "";
    addText(text);
  },
  { immediate: true }
);

async function send() {
  // a pasted picture still on its way would be left out of the message
  if (pasting.value) return;
  if (!draft.value.trim() && !files.value.length) return;
  const text = draft.value;
  const names = files.value.map((f) => f.name);
  draft.value = "";
  files.value = [];
  await store.send(text, names, pageTicket.value, route.fullPath);
}

/** an answer as plain text, as it is read on the card */
function textOf(m: CopilotMessage): string {
  if (!m.card) return m.text;
  return [
    m.card.title,
    ...(m.card.lines || []),
    ...(m.card.items || []).map((item) => `- ${item.title}`),
    ...(m.card.facts || []).map(([k, v]) => `${k}: ${v}`),
  ]
    .filter(Boolean)
    .join("\n");
}

async function toNewest() {
  await nextTick();
  scroller.value?.scrollTo({ top: scroller.value.scrollHeight });
}

watch(
  () => [store.messages.length, store.pending, store.steps.length],
  toNewest
);
// opened by a press, or already open when the page loads
watch(
  () => store.visible,
  (visible) => {
    if (!visible) return;
    store.history.reload();
    store.today.reload();
    toNewest();
  },
  { immediate: true }
);
</script>
