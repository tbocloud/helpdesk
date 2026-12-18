<template>
  <!-- The staff assistant's panel. Docked beside the page when the page keeps room for itself
       (the page shrinks, like an editor's side panel); over the page on narrower windows. -->
  <aside
    v-if="store.visible"
    class="flex shrink-0 flex-col bg-surface-base"
    :class="
      docked
        ? 'relative my-2.5 me-2.5 rounded-2xl border border-outline-gray-2 shadow-sm'
        : 'fixed inset-y-0 end-0 z-20 border-s border-outline-gray-2 shadow-xl'
    "
    :style="{ width: `${panelWidth}px` }"
    :aria-label="__('TBO Copilot')"
    @keydown="onKeydown"
  >
    <!-- the inner edge: drag it, or focus it and use the arrow keys; double-click resets -->
    <div
      role="separator"
      tabindex="0"
      aria-orientation="vertical"
      :aria-label="__('Resize TBO Copilot')"
      :aria-valuenow="panelWidth"
      :aria-valuemin="MIN_WIDTH"
      :aria-valuemax="maxWidth"
      class="group absolute inset-y-0 z-10 flex w-2.5 cursor-col-resize touch-none justify-center rounded-full"
      :class="docked ? '-start-2.5' : '-start-1'"
      @pointerdown="startResize"
      @keydown="resizeByKey"
      @dblclick="width = DEFAULT_WIDTH"
    >
      <span
        class="my-auto h-12 w-1 rounded-full transition-opacity"
        :class="
          resizing
            ? 'bg-brand opacity-100'
            : 'bg-surface-gray-5 opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100'
        "
      />
    </div>

    <header
      class="flex items-center gap-2.5 border-b border-outline-gray-2 px-4 py-2.5"
    >
      <LucideBot class="size-4 shrink-0 text-ink-gray-6" aria-hidden="true" />
      <div class="min-w-0 flex-1">
        <h2 class="text-base-medium text-ink-gray-9">
          {{ __("TBO Copilot") }}
        </h2>
        <p class="truncate text-xs text-ink-gray-5">
          {{ __("Works as you. Nothing happens until you press Yes.") }}
        </p>
      </div>
      <!-- frappe-ui's Button sets aria-label from `label`, over any aria-label passed to it -->
      <Button
        variant="ghost"
        :label="__('Close TBO Copilot')"
        :tooltip="__('Close ({0})', closeKeys)"
        @click="close"
      >
        <template #icon><LucideX class="size-4" /></template>
      </Button>
    </header>

    <div class="relative min-h-0 flex-1">
      <div
        ref="scroller"
        class="h-full overflow-y-auto px-4 py-3"
        @scroll="onScroll"
      >
        <div
          v-if="firstLoad"
          class="space-y-3 pt-1"
          aria-busy="true"
          :aria-label="__('Loading your chat')"
        >
          <div
            v-for="w in ['w-2/3', 'w-1/2 ms-auto', 'w-3/4']"
            :key="w"
            class="h-3 animate-pulse rounded bg-surface-gray-2"
            :class="w"
          />
        </div>

        <TaskyState
          v-else-if="loadError"
          error
          :icon="LucideCloudOff"
          :title="__('Your chat did not load')"
          :message="loadError"
        >
          <Button :label="__('Try again')" @click="store.history.reload()" />
        </TaskyState>

        <TaskyState
          v-else-if="!store.messages.length && !store.pending"
          :icon="LucideBot"
          :title="greeting"
          :message="
            __(
              'Ask about a ticket or task, approve a fix waiting for you, ask for a change, or report new work for a customer with a screenshot.'
            )
          "
        >
          <Button
            v-for="s in starters"
            :key="s.label"
            variant="outline"
            :label="s.label"
            :disabled="store.busy"
            @click="s.run"
          />
        </TaskyState>

        <ol
          v-else
          role="log"
          :aria-label="__('Conversation with TBO Copilot')"
          class="space-y-3"
        >
          <template v-for="row in rows" :key="row.key">
            <li
              v-if="row.day"
              role="presentation"
              class="flex items-center gap-2 pt-1 text-xs text-ink-gray-5"
            >
              <span class="h-px flex-1 bg-surface-gray-3" />
              {{ row.day }}
              <span class="h-px flex-1 bg-surface-gray-3" />
            </li>
            <li
              v-else-if="row.message"
              :class="
                row.message.direction === 'In' && 'flex flex-col items-end'
              "
            >
              <span
                v-if="row.message.via === 'Teams'"
                class="mb-0.5 text-xs text-ink-gray-5"
              >
                {{ __("in Teams") }}
              </span>
              <div
                v-if="row.message.direction === 'In'"
                class="max-w-[85%] whitespace-pre-line break-words rounded-xl rounded-ee-sm bg-surface-gray-2 px-3 py-2 text-base text-ink-gray-9"
                :title="exactTime(row.message.at)"
              >
                {{ row.message.text || __("Sent files") }}
              </div>
              <CopilotCard
                v-else-if="row.message.card"
                :card="row.message.card"
                :busy="store.busy"
                :status="statusLabel(row.message.status)"
                @press="(a, values) => press(row.key, a, values)"
              />
              <div
                v-else
                class="whitespace-pre-line break-words text-base text-ink-gray-8"
                :title="exactTime(row.message.at)"
              >
                {{ row.message.text }}
              </div>
            </li>
          </template>

          <li v-if="store.pending" class="flex flex-col items-end">
            <div
              class="max-w-[85%] whitespace-pre-line break-words rounded-xl rounded-ee-sm bg-surface-gray-2 px-3 py-2 text-base text-ink-gray-9"
            >
              {{ store.pending.text || __("Sent files") }}
            </div>
            <span
              v-if="store.pending.fileNames.length"
              class="mt-0.5 max-w-[85%] truncate text-xs text-ink-gray-5"
            >
              <LucidePaperclip class="inline size-3" aria-hidden="true" />
              {{ store.pending.fileNames.join(", ") }}
            </span>
          </li>
          <li
            v-if="store.busy"
            class="flex items-center gap-2 text-sm text-ink-gray-6"
          >
            <LucideBot class="size-4 shrink-0" aria-hidden="true" />
            {{ __("Working on it") }}
            <span class="flex gap-0.5" aria-hidden="true">
              <span
                v-for="i in 3"
                :key="i"
                class="size-1 animate-pulse rounded-full bg-surface-gray-6"
                :style="{ animationDelay: `${i * 150}ms` }"
              />
            </span>
          </li>
        </ol>
      </div>

      <Button
        v-if="showJump"
        size="sm"
        class="absolute bottom-3 start-1/2 -translate-x-1/2 shadow-md rtl:translate-x-1/2"
        :label="__('Jump to latest')"
        @click="scrollToEnd('smooth')"
      >
        <template #prefix>
          <LucideArrowDown class="size-3.5" aria-hidden="true" />
        </template>
      </Button>
    </div>

    <footer class="border-t border-outline-gray-2 p-3">
      <div
        v-if="store.error"
        role="alert"
        class="mb-2 flex items-start gap-2 rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger"
      >
        <LucideAlertCircle class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <p class="min-w-0 flex-1 break-words">
          {{ store.error }}
          <template v-if="unsent">
            {{ __("Your message is back in the box.") }}
          </template>
        </p>
        <Button
          v-if="unsent"
          size="sm"
          variant="subtle"
          :label="__('Try again')"
          :disabled="store.busy"
          @click="send"
        />
        <Button
          size="sm"
          variant="ghost"
          :label="__('Dismiss')"
          @click="dismissError"
        >
          <template #icon><LucideX class="size-3.5" /></template>
        </Button>
      </div>

      <ul
        v-if="files.length"
        class="mb-2 flex flex-wrap gap-1"
        :aria-label="__('Files to send')"
      >
        <li
          v-for="(f, i) in files"
          :key="f.name"
          class="flex min-w-0 max-w-full items-center gap-1 rounded bg-surface-gray-2 py-0.5 pe-0.5 ps-2 text-sm text-ink-gray-7"
        >
          <LucidePaperclip class="size-3 shrink-0" aria-hidden="true" />
          <span class="truncate" :title="f.file_name">{{ f.file_name }}</span>
          <button
            type="button"
            class="rounded p-1 text-ink-gray-5 hover:text-ink-gray-8"
            :aria-label="__('Remove {0}', f.file_name)"
            @click="files.splice(i, 1)"
          >
            <LucideX class="size-3" />
          </button>
        </li>
      </ul>

      <textarea
        ref="composer"
        v-model="draft"
        rows="1"
        :placeholder="placeholder"
        :aria-label="__('Message TBO Copilot')"
        class="block max-h-36 w-full resize-none rounded-lg border-outline-gray-2 bg-surface-base text-base text-ink-gray-9 placeholder:text-ink-gray-4"
        @input="grow"
        @keydown.enter="onEnter"
      />
      <div class="mt-2 flex items-center gap-2">
        <FileUploader
          v-if="store.chat"
          :upload-args="{
            doctype: 'HDS Copilot Chat',
            docname: store.chat,
            private: true,
          }"
          @success="(f) => files.push(f)"
        >
          <template #default="{ openFileSelector, uploading }">
            <Button
              variant="ghost"
              :loading="uploading"
              :label="__('Attach a screenshot or video')"
              :tooltip="__('Attach a screenshot or video')"
              @click="openFileSelector()"
            >
              <template #icon><LucidePaperclip class="size-4" /></template>
            </Button>
          </template>
        </FileUploader>
        <p class="min-w-0 flex-1 truncate text-xs text-ink-gray-5">
          {{ __("Enter to send, Shift + Enter for a new line") }}
        </p>
        <Button
          variant="solid"
          :loading="store.busy"
          :disabled="!canSend"
          :label="__('Send')"
          @click="send"
        />
      </div>
    </footer>
  </aside>
</template>

<script setup lang="ts">
import CopilotCard, {
  type CopilotAction,
} from "@/components/copilot/CopilotCard.vue";
import TaskyState from "@/components/TaskyState.vue";
import { useDevice } from "@/composables/device";
import { useScreenSize } from "@/composables/screen";
import { useShortcut } from "@/composables/shortcuts";
import { useAuthStore } from "@/stores/auth";
import { useCopilotChatStore, type CopilotMessage } from "@/stores/copilotChat";
import { useSidebarStore } from "@/stores/sidebar";
import { __ } from "@/translation";
import { dateTooltipFormat } from "@/utils";
import { useLocalStorage } from "@vueuse/core";
import { Button, FileUploader, dayjsLocal } from "frappe-ui";
import { computed, nextTick, onMounted, ref, watch } from "vue";
import LucideAlertCircle from "~icons/lucide/alert-circle";
import LucideArrowDown from "~icons/lucide/arrow-down";
import LucideBot from "~icons/lucide/bot";
import LucideCloudOff from "~icons/lucide/cloud-off";
import LucidePaperclip from "~icons/lucide/paperclip";
import LucideX from "~icons/lucide/x";

const MIN_WIDTH = 320;
const MAX_WIDTH = 720;
const DEFAULT_WIDTH = 400;
// the page keeps at least this much beside a docked panel; below it the panel floats over it
const PAGE_MIN_WIDTH = 560;
const GAPS = 20;
const KEY_STEP = 16;

const store = useCopilotChatStore();
const auth = useAuthStore();
const sidebar = useSidebarStore();
const { size } = useScreenSize();
const { isMac, metaIcon } = useDevice();
const closeKeys = `Esc, ${metaIcon} J`;

const draft = ref("");
const files = ref<{ name: string; file_name: string }[]>([]);
const unsent = ref(false);
const newWork = ref(false);
const scroller = ref<HTMLElement | null>(null);
const composer = ref<HTMLTextAreaElement | null>(null);
const atEnd = ref(true);
const showJump = ref(false);

// width: kept per browser; the page shrinks to make room when docked
const width = useLocalStorage("tbo-copilot-width", DEFAULT_WIDTH);
const resizing = ref(false);
const sidebarWidth = computed(() => (sidebar.isPinned ? 240 : 48));
const docked = computed(
  () => size.width - sidebarWidth.value - GAPS - MIN_WIDTH >= PAGE_MIN_WIDTH
);
const maxWidth = computed(() => {
  const room = docked.value
    ? size.width - sidebarWidth.value - GAPS - PAGE_MIN_WIDTH
    : size.width - 48;
  return Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, room));
});
const panelWidth = computed(() => clamp(width.value));

function clamp(value: number) {
  return Math.round(Math.min(maxWidth.value, Math.max(MIN_WIDTH, value)));
}

/** Towards the page makes the panel wider, whichever side the page is on. */
function towardsPage(): number {
  return document.documentElement.dir === "rtl" ? -1 : 1;
}

function startResize(e: PointerEvent) {
  if (e.button !== 0) return;
  const handle = e.currentTarget as HTMLElement;
  const startX = e.clientX;
  const startWidth = panelWidth.value;
  resizing.value = true;
  handle.setPointerCapture(e.pointerId);
  const move = (ev: PointerEvent) => {
    width.value = clamp(startWidth + (startX - ev.clientX) * towardsPage());
  };
  const stop = () => {
    resizing.value = false;
    handle.removeEventListener("pointermove", move);
    handle.removeEventListener("pointerup", stop);
    handle.removeEventListener("pointercancel", stop);
  };
  handle.addEventListener("pointermove", move);
  handle.addEventListener("pointerup", stop);
  handle.addEventListener("pointercancel", stop);
}

function resizeByKey(e: KeyboardEvent) {
  const wider = towardsPage() > 0 ? "ArrowLeft" : "ArrowRight";
  const narrower = towardsPage() > 0 ? "ArrowRight" : "ArrowLeft";
  if (e.key === wider) width.value = clamp(panelWidth.value + KEY_STEP);
  else if (e.key === narrower) width.value = clamp(panelWidth.value - KEY_STEP);
  else if (e.key === "Home") width.value = MIN_WIDTH;
  else if (e.key === "End") width.value = maxWidth.value;
  else return;
  e.preventDefault();
}

// open and close
function close() {
  if (store.visible) store.toggle();
  nextTick(() => {
    const trigger = document.getElementById("copilot-btn");
    if (trigger?.offsetParent) trigger.focus();
    else document.querySelector<HTMLElement>("main")?.focus();
  });
}

function onKeydown(e: KeyboardEvent) {
  if (e.defaultPrevented) return;
  if (e.key === "Escape") {
    // a menu or a dialog opened from a card closes first
    if ((e.target as HTMLElement)?.closest("[role=dialog]")) return;
    close();
  } else if (e.key.toLowerCase() === "j" && (isMac ? e.metaKey : e.ctrlKey)) {
    // the app's shortcut is off while typing; inside the panel it still closes it
    e.preventDefault();
    e.stopPropagation();
    close();
  }
}

useShortcut({ key: "j", meta: true }, () => store.toggle());

watch(
  () => store.visible,
  async (open) => {
    if (!open) return;
    atEnd.value = true;
    await nextTick();
    composer.value?.focus();
    scrollToEnd();
  }
);

onMounted(() => {
  // open since the last visit: load the chat, but leave the focus where the page put it
  if (store.visible) store.history.reload();
});

// the conversation
const firstLoad = computed(
  () => store.history.loading && !store.history.fetched
);
const loadError = computed(() =>
  store.history.error && !store.messages.length
    ? store.history.error.messages?.[0] ||
      __("Check your connection, then try again.")
    : ""
);

const greeting = computed(() =>
  auth.userFirstName
    ? __("Hi {0}, what can I help with?", auth.userFirstName)
    : __("What can I help with?")
);

const placeholder = computed(() =>
  newWork.value
    ? __(
        'Name the customer and what they need, like "Alpha Trading: the VAT is wrong on invoice prints". Attach a screenshot if you have one.'
      )
    : __("Message TBO Copilot")
);

const starters = computed(() => [
  {
    label: __("What's waiting for me?"),
    run: () => sendText(__("What's waiting for me?")),
  },
  { label: __("Report new work"), run: startNewWork },
  {
    label: __("What can you do?"),
    run: () => sendText(__("What can you do?")),
  },
]);

type Row = { key: string; day?: string; message?: CopilotMessage };

const rows = computed<Row[]>(() => {
  const out: Row[] = [];
  let lastDay = "";
  for (const message of store.messages) {
    const at = dayjsLocal(message.at);
    const day = at.format("YYYY-MM-DD");
    if (day !== lastDay) {
      out.push({ key: `day-${day}`, day: dayLabel(at) });
      lastDay = day;
    }
    out.push({ key: message.name, message });
  }
  return out;
});

function dayLabel(at: ReturnType<typeof dayjsLocal>) {
  const today = dayjsLocal().startOf("day");
  if (at.isSame(today, "day")) return __("Today");
  if (at.isSame(today.subtract(1, "day"), "day")) return __("Yesterday");
  return at.format(at.isSame(today, "year") ? "ddd, D MMM" : "D MMM YYYY");
}

function exactTime(at: string) {
  return dayjsLocal(at).format(dateTooltipFormat);
}

const STATUS_LABELS: Record<string, string> = {
  Done: __("Done"),
  Cancelled: __("Cancelled"),
  Failed: __("Did not go through"),
  Expired: __("Expired: ask again"),
};

function statusLabel(status: string | null) {
  return (status && STATUS_LABELS[status]) || null;
}

// scrolling: follow new messages only when the person is already at the end
function onScroll() {
  const el = scroller.value;
  if (!el) return;
  atEnd.value = el.scrollHeight - el.scrollTop - el.clientHeight < 48;
  if (atEnd.value) showJump.value = false;
}

function scrollToEnd(behavior: ScrollBehavior = "auto") {
  scroller.value?.scrollTo({ top: scroller.value.scrollHeight, behavior });
  showJump.value = false;
}

watch(
  () => [store.messages.length, store.pending, store.busy],
  async () => {
    const follow = atEnd.value || Boolean(store.pending);
    await nextTick();
    if (follow) scrollToEnd();
    else showJump.value = true;
  }
);

// the composer
const canSend = computed(
  () => !store.busy && Boolean(draft.value.trim() || files.value.length)
);

function grow() {
  const el = composer.value;
  if (!el) return;
  el.style.height = "auto";
  el.style.height = `${el.scrollHeight}px`;
}

function onEnter(e: KeyboardEvent) {
  if (e.shiftKey || e.isComposing) return;
  e.preventDefault();
  send();
}

function startNewWork() {
  newWork.value = true;
  composer.value?.focus();
}

function sendText(text: string) {
  draft.value = text;
  send();
}

async function send() {
  if (!canSend.value) return;
  const text = draft.value;
  const sent = files.value;
  draft.value = "";
  files.value = [];
  unsent.value = false;
  await nextTick();
  grow();
  const ok = await store.send(
    text,
    sent.map((f) => f.name),
    sent.map((f) => f.file_name)
  );
  if (ok) {
    newWork.value = false;
    return;
  }
  // nothing is lost: the words and the files go back into the box
  draft.value = text;
  files.value = sent;
  unsent.value = true;
  await nextTick();
  grow();
}

function press(
  cardMessage: string,
  action: CopilotAction,
  values: Record<string, string>
) {
  unsent.value = false;
  store.press(cardMessage, action.verb, action.data, values);
}

function dismissError() {
  store.error = "";
  unsent.value = false;
}
</script>
