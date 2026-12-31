<template>
  <div class="relative flex h-full flex-col">
    <LayoutHeader
      :title="__('Waiting for a reply')"
      :subtitle="
        __(
          'Every customer who waits for a person, on every channel. The longest wait is first.'
        )
      "
    >
      <template #right-header>
        <Button
          size="sm"
          variant="subtle"
          icon-left="lucide-arrow-left"
          :label="__('Messages')"
          @click="router.push({ name: 'Messages' })"
        />
      </template>
    </LayoutHeader>
    <div
      class="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4"
      :class="{ 'pb-24': chosen.length }"
    >
      <TaskyState
        v-if="error && !data"
        class="rounded-xl border border-outline-gray-2 bg-surface-base py-14"
        error
        :icon="LucideCircleAlert"
        :title="__('Couldn\'t load the chats')"
        :message="error"
      >
        <Button :label="__('Retry')" @click="load" />
      </TaskyState>
      <div
        v-else-if="!data"
        class="h-64 animate-pulse rounded-xl bg-surface-gray-3"
        role="status"
        :aria-label="__('Loading')"
      />
      <template v-else>
        <LateNoticesBar
          v-if="data.notices"
          :notices="data.notices"
          :people="people"
          :loading-people="loadingPeople"
          @people="loadPeople"
          @saved="saved"
        />
        <div
          v-if="data.rows.length"
          class="flex flex-wrap items-center justify-between gap-3"
        >
          <ViewTabs
            v-model="show"
            :aria-label="__('Which chats')"
            :options="tabs"
          />
          <FormControl
            v-model="channel"
            class="w-40 shrink-0"
            type="select"
            :aria-label="__('Channel')"
            :options="channels"
          />
        </div>
        <TaskyState
          v-if="!rows.length"
          class="rounded-xl border border-outline-gray-2 bg-surface-base py-14"
          :icon="LucideCheckCheck"
          :title="
            data.rows.length
              ? __('No chats here')
              : __('Nobody is waiting for a reply')
          "
          :message="
            data.rows.length
              ? __('Choose another view or channel.')
              : __(
                  'A chat shows here when a customer writes and the AI hands it to a person.'
                )
          "
        />
        <SectionCard
          v-for="part in parts"
          :key="part.id"
          class="shrink-0 overflow-hidden"
          :title="part.title"
          :description="part.description"
          :count="part.rows.length"
        >
          <template #actions>
            <Button
              v-if="part.free.length > 1"
              size="sm"
              variant="ghost"
              :label="
                part.free.every((r) => picked.has(r.key))
                  ? __('Clear')
                  : __('Choose all')
              "
              @click="chooseAll(part.free)"
            />
          </template>
          <ul role="list">
            <WaitingChatRow
              v-for="row in part.rows"
              :key="row.key"
              :row="row"
              :chosen="picked.has(row.key)"
              @choose="choose(row)"
            />
          </ul>
        </SectionCard>
        <p v-if="data.more" class="text-p-sm text-ink-gray-6">
          {{ __("There are more. Close or answer some to see the rest.") }}
        </p>
      </template>
    </div>
    <div
      v-if="chosen.length"
      class="fixed inset-x-4 bottom-20 z-10 flex max-w-md flex-wrap items-center gap-2 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3 shadow-xl md:absolute md:bottom-4"
      role="region"
      :aria-label="__('Chosen chats')"
    >
      <span
        class="flex-1 whitespace-nowrap text-sm font-medium text-ink-gray-9"
      >
        {{
          chosen.length === 1
            ? __("1 chosen")
            : __("{0} chosen", String(chosen.length))
        }}
      </span>
      <Button :label="__('Clear')" variant="ghost" @click="picked.clear()" />
      <Button :label="__('Close')" @click="action = 'close'" />
      <Button :label="__('Give to')" variant="solid" @click="give" />
    </div>
    <WaitingDialogs
      v-model:action="action"
      :chats="chosen"
      :outcomes="data?.outcomes || []"
      :people="people"
      :loading-people="loadingPeople"
      @done="done"
    />
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import SectionCard from "@/components/SectionCard.vue";
import TaskyState from "@/components/TaskyState.vue";
import ViewTabs from "@/components/ViewTabs.vue";
import { useAuthStore } from "@/stores/auth";
import { globalStore } from "@/stores/globalStore";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { useDebounceFn } from "@vueuse/core";
import { Button, FormControl, call, toast, usePageMeta } from "frappe-ui";
import {
  computed,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  watch,
} from "vue";
import { useRouter } from "vue-router";
import LucideCheckCheck from "~icons/lucide/check-check";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LateNoticesBar from "./LateNoticesBar.vue";
import WaitingChatRow from "./WaitingChatRow.vue";
import WaitingDialogs from "./WaitingDialogs.vue";
import {
  WAITING_API,
  type LateNotices,
  type Waiting,
  type WaitingRow,
} from "./waiting";

// live updates do the work; this keeps the waits' minutes right and covers a lost socket
const REFRESH_MS = 60000;
// helpdesk.escalations.CLOSE_AT_MOST
const AT_MOST = 50;

const auth = useAuthStore();
const router = useRouter();

const data = ref<Waiting | null>(null);
const error = ref("");
const show = ref("all");
const channel = ref("");
const action = ref<"" | "give" | "close">("");
const picked = reactive(new Set<string>());
let asked = 0;

async function load() {
  const ask = ++asked;
  try {
    const answer = (await call(`${WAITING_API}.get_waiting`)) as Waiting;
    if (ask !== asked) return;
    data.value = answer;
    error.value = "";
    // answered by someone meanwhile: no longer chosen
    const here = new Set(answer.rows.map((r) => r.key));
    for (const key of [...picked]) if (!here.has(key)) picked.delete(key);
  } catch (e) {
    if (ask === asked)
      error.value = errorText(e, __("Check your connection and try again."));
  }
}

// --- which chats ---------------------------------------------------------------------------

const isMine = (r: WaitingRow) =>
  r.assignees.some((a) => a.user === auth.userId);
const isNobodys = (r: WaitingRow) => !r.assignees.length;

const inChannel = computed(() =>
  (data.value?.rows || []).filter(
    (r) => !channel.value || r.channel_key === channel.value
  )
);
const tabs = computed(() => {
  const count = (test: (r: WaitingRow) => boolean) =>
    inChannel.value.filter(test).length || undefined;
  return [
    {
      value: "all",
      label: __("All"),
      count: inChannel.value.length || undefined,
    },
    { value: "nobody", label: __("Nobody has it"), count: count(isNobodys) },
    { value: "mine", label: __("Mine"), count: count(isMine) },
  ];
});
const channels = computed(() => {
  const found = new Map(
    (data.value?.rows || []).map((r) => [r.channel_key, r.channel])
  );
  return [
    { label: __("All channels"), value: "" },
    ...[...found].map(([value, label]) => ({ value, label })),
  ];
});
const rows = computed(() =>
  inChannel.value.filter(
    (r) =>
      show.value === "all" || (show.value === "mine" ? isMine(r) : isNobodys(r))
  )
);
const parts = computed(() =>
  [
    {
      id: "now",
      title: __("Can be answered now"),
      description: "",
      rows: rows.value.filter((r) => !r.over),
    },
    {
      id: "over",
      title: __("Reply time is over"),
      description: __(
        "These channels take only an approved template now. Close what needs no reply; the customer's next message opens it again."
      ),
      rows: rows.value.filter((r) => r.over),
    },
  ]
    .filter((p) => p.rows.length)
    .map((p) => ({ ...p, free: p.rows.filter((r) => !r.erp) }))
);

// a chat out of sight is never closed with the others
watch([show, channel], () => picked.clear());

// --- the chosen ones --------------------------------------------------------------------------

const chosen = computed(() => rows.value.filter((r) => picked.has(r.key)));

function choose(row: WaitingRow) {
  if (picked.delete(row.key)) return;
  if (picked.size >= AT_MOST) return tooMany();
  picked.add(row.key);
}

function chooseAll(free: WaitingRow[]) {
  if (free.every((r) => picked.has(r.key))) {
    free.forEach((r) => picked.delete(r.key));
    return;
  }
  for (const row of free) {
    if (picked.size >= AT_MOST) return tooMany();
    picked.add(row.key);
  }
}

function tooMany() {
  toast.info(__("At most {0} at a time.", String(AT_MOST)));
}

function give() {
  loadPeople();
  action.value = "give";
}

function done(names: string[]) {
  names.forEach((name) => picked.delete(name));
  load();
}

// --- people and notices -------------------------------------------------------------------------

const people = ref<{ label: string; value: string }[]>([]);
const loadingPeople = ref(false);

async function loadPeople() {
  if (people.value.length || loadingPeople.value) return;
  loadingPeople.value = true;
  try {
    const found = (await call(`${WAITING_API}.get_people`)) as {
      user: string;
      name: string;
    }[];
    people.value = found.map((p) => ({ label: p.name, value: p.user }));
  } catch (e) {
    toast.error(errorText(e, __("Couldn't load the people.")));
  } finally {
    loadingPeople.value = false;
  }
}

function saved(notices: LateNotices) {
  if (data.value) data.value.notices = notices;
  // which chats are late follows the new target
  load();
}

// --- live ------------------------------------------------------------------------------------------

const { $socket } = globalStore();
const loadSoon = useDebounceFn(load, 700);
let timer: number | undefined;

onMounted(() => {
  load();
  $socket?.emit("doctype_subscribe", "HD Chat Conversation");
  $socket?.on("helpdesk:chat-message", loadSoon);
  $socket?.on("helpdesk:customer-chat", loadSoon);
  timer = window.setInterval(load, REFRESH_MS);
});
onBeforeUnmount(() => {
  $socket?.off("helpdesk:chat-message", loadSoon);
  $socket?.off("helpdesk:customer-chat", loadSoon);
  $socket?.emit("doctype_unsubscribe", "HD Chat Conversation");
  window.clearInterval(timer);
});

usePageMeta(() => ({ title: __("Waiting for a reply") }));
</script>
