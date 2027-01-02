<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Customer chats')"
      :subtitle="
        __(
          'The Support chat in each customer\'s ERP: watch while the AI talks, then step in.'
        )
      "
    />
    <div class="flex min-h-0 flex-1">
      <section
        class="flex w-full flex-col border-r border-outline-gray-2 bg-surface-base md:w-[22.5rem] md:shrink-0"
        :class="{ 'hidden md:flex': selected }"
        :aria-label="__('Chats')"
      >
        <div
          class="flex items-stretch gap-5 border-b border-outline-gray-2 px-4"
        >
          <button
            v-for="v in tabs"
            :key="v.value"
            type="button"
            class="inbox-tab"
            :aria-pressed="view === v.value"
            @click="view = v.value"
          >
            {{ v.label }}
          </button>
          <Dropdown :options="moreViews" placement="right">
            <button
              type="button"
              class="inbox-tab inline-flex items-center gap-1"
              :aria-pressed="!!moreLabel"
            >
              {{ moreLabel || __("More") }}
              <LucideChevronDown class="size-3.5" aria-hidden="true" />
            </button>
          </Dropdown>
        </div>
        <div class="px-4 py-3">
          <TextInput
            v-model="search"
            type="search"
            :placeholder="__('Customer, user, title or ticket')"
            :aria-label="__('Search')"
            :debounce="400"
          />
        </div>
        <div class="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
          <div
            v-if="loading && !rows.length"
            class="p-4 text-p-sm text-ink-gray-5"
          >
            {{ __("Loading…") }}
          </div>
          <div
            v-else-if="loadError"
            class="m-3 rounded-lg bg-surface-red-1 px-3 py-2 text-p-sm inbox-alert"
          >
            {{ loadError }}
          </div>
          <div v-else-if="!rows.length" class="p-4 text-p-sm text-ink-gray-5">
            {{ __("No chats here.") }}
          </div>
          <InboxListRow
            v-for="r in rows"
            :key="r.name"
            :row="inboxRow(r)"
            :open="selected === r.name"
            @click="selected = r.name"
          />
          <div v-if="nextCursor" class="p-3">
            <Button
              :label="__('More')"
              class="w-full"
              :loading="loading"
              @click="load(nextCursor)"
            />
          </div>
        </div>
      </section>

      <section
        class="min-w-0 flex-1 bg-surface-base"
        :class="{ 'hidden md:flex': !selected, flex: selected }"
        :aria-label="__('Chat')"
      >
        <CustomerChatThread
          v-if="selected"
          :key="selected"
          :name="selected"
          class="min-w-0 flex-1"
          @back="selected = ''"
          @changed="refreshList"
        />
        <div
          v-else
          class="flex flex-1 items-center justify-center p-8 text-p-base text-ink-gray-5"
        >
          {{ __("Pick a chat.") }}
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import { globalStore } from "@/stores/globalStore";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { useDebounceFn } from "@vueuse/core";
import InboxListRow from "@/components/inbox/InboxListRow.vue";
import type { InboxRow } from "@/components/inbox/inbox";
import { Button, Dropdown, TextInput, call, usePageMeta } from "frappe-ui";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideChevronDown from "~icons/lucide/chevron-down";
import CustomerChatThread from "./CustomerChatThread.vue";

const API = "helpdesk.api.customer_chats";
// live updates do the work; this only covers a lost socket
const REFRESH_MS = 60000;

type Row = {
  name: string;
  customer: string;
  user: string;
  title: string;
  state: string;
  asked_for_person: boolean;
  ticket: string;
  assignees: { user: string; name: string }[];
  last_message: string;
  last_message_at: string | null;
};

const route = useRoute();
const router = useRouter();

const tabs = [
  { value: "waiting", label: __("To answer") },
  { value: "mine", label: __("Mine") },
  { value: "ai", label: __("With the AI") },
];
const otherViews = [
  { value: "answered", label: __("Answered by the AI") },
  { value: "all", label: __("All") },
];
const moreViews = otherViews.map((v) => ({
  label: v.label,
  onClick: () => (view.value = v.value),
}));
const moreLabel = computed(
  () => otherViews.find((v) => v.value === view.value)?.label || ""
);
const view = ref<string>((route.query.view as string) || "waiting");
const search = ref("");
const selected = ref<string>((route.query.c as string) || "");
const rows = ref<Row[]>([]);
const nextCursor = ref<number | null>(null);
const loading = ref(false);
const loadError = ref("");
// a slower, older answer never overwrites a newer one
let asked = 0;

async function load(cursor = 0) {
  const ask = ++asked;
  loading.value = true;
  try {
    const data = (await call(`${API}.get_customer_chats`, {
      view: view.value,
      search: search.value,
      cursor,
    })) as { data: Row[]; next_cursor: number | null };
    if (ask !== asked) return;
    rows.value = cursor ? [...rows.value, ...data.data] : data.data;
    nextCursor.value = data.next_cursor;
    loadError.value = "";
  } catch (err) {
    if (ask === asked) loadError.value = errorText(err, __("Not loaded"));
  } finally {
    if (ask === asked) loading.value = false;
  }
}

function refreshList() {
  load(0);
}

function stateLabel(state: string) {
  return (
    {
      "AI talking": __("AI talking"),
      "Waiting for a person": __("Waiting for a person"),
      "Ticket raised": __("Ticket raised"),
      "With a person": __("With a person"),
      Closed: __("Closed"),
    }[state] || state
  );
}

function inboxRow(r: Row): InboxRow {
  const people = (r.assignees || []).map((a) => a.name).join(", ");
  return {
    key: r.name,
    source: "erp",
    name: r.name,
    title: r.customer || r.user,
    channelKey: "erp",
    channel: __("ERP support"),
    subject: r.title,
    preview: r.last_message,
    at: r.last_message_at,
    unread: false,
    window: null,
    group: "",
    about: r.user,
    people: people || (r.ticket ? __("Ticket #{0}", r.ticket) : ""),
    holder: people ? "person" : "",
    flag: r.asked_for_person ? __("Asked for a person") : stateLabel(r.state),
  };
}

watch([view, selected], () => {
  router.replace({
    query: { ...route.query, view: view.value, c: selected.value || undefined },
  });
});
watch([view, search], refreshList);
// a link to a view or a chat, while this page is open (Copilot's Today card)
watch(
  () => route.query,
  (query) => {
    // the address of the page being opened next is not this one's
    if (route.name !== "CustomerChats") return;
    if (query.view) view.value = String(query.view);
    if (query.c) selected.value = String(query.c);
  }
);

const { $socket } = globalStore();
const refreshSoon = useDebounceFn(refreshList, 700);

let timer: number | undefined;
onMounted(() => {
  refreshList();
  // sent to each person who may see the chats (their own room)
  $socket?.on("helpdesk:customer-chat", refreshSoon);
  timer = window.setInterval(refreshList, REFRESH_MS);
});
onBeforeUnmount(() => {
  $socket?.off("helpdesk:customer-chat", refreshSoon);
  window.clearInterval(timer);
});

usePageMeta(() => ({ title: __("Customer chats") }));
</script>

<style>
@import "@/components/inbox/tabs.css";
</style>
