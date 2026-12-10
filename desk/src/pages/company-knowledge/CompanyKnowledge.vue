<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Company knowledge')"
      :subtitle="
        __(
          'TBO\'s own facts for the AI\'s replies: offers, prices, vacancies, hours. The AI answers only from what is published here.'
        )
      "
    >
      <template #right-header>
        <div class="flex items-center gap-2">
          <Button
            size="sm"
            variant="subtle"
            icon-left="lucide-sparkles"
            :label="__('Ask the AI')"
            @click="openAsk"
          />
          <Button
            v-if="meta?.can_edit"
            size="sm"
            variant="solid"
            icon-left="plus"
            :label="__('New item')"
            @click="openNew"
          />
          <Dropdown v-if="meta?.is_manager" :options="managerActions">
            <Button
              size="sm"
              variant="ghost"
              icon="more-horizontal"
              :aria-label="__('More')"
            />
          </Dropdown>
        </div>
      </template>
    </LayoutHeader>
    <div class="flex min-h-0 flex-1">
      <!-- the items -->
      <section
        class="flex w-full flex-col border-r border-outline-gray-2 md:w-96 md:shrink-0"
        :class="{ 'hidden md:flex': panel }"
        :aria-label="__('Items')"
      >
        <div class="flex flex-wrap gap-1 px-3 pt-3">
          <Button
            v-for="v in views"
            :key="v.value"
            size="sm"
            :variant="view === v.value ? 'solid' : 'subtle'"
            :label="viewLabel(v)"
            @click="view = v.value"
          />
        </div>
        <div class="flex gap-2 px-3 py-2">
          <FormControl
            v-model="kind"
            type="select"
            class="w-40 shrink-0"
            :options="kindOptions"
            :aria-label="__('Kind')"
          />
          <TextInput
            v-model="search"
            class="min-w-0 flex-1"
            type="search"
            :placeholder="__('Search title or text')"
            :debounce="400"
          />
        </div>
        <p
          v-if="meta && meta.search_mode === 'keywords'"
          class="mx-3 mb-2 rounded bg-surface-amber-1 px-2 py-1.5 text-p-xs text-ink-amber-3"
        >
          {{
            __(
              "Keywords only: choose an embedding model for Company knowledge → Search by meaning on AI models."
            )
          }}
        </p>
        <p
          v-if="meta && !meta.in_replies"
          class="mx-3 mb-2 text-p-xs text-ink-gray-5"
        >
          {{
            __(
              "Not in the AI's replies to customers yet. A System Manager turns it on: Company knowledge in AI replies, on the HD Chatwoot Settings page."
            )
          }}
          <!-- the switch is on the desk form only (System Managers may change it) -->
          <a
            v-if="auth.isAdmin"
            href="/app/hd-chatwoot-settings"
            target="_blank"
            rel="noopener noreferrer"
            class="underline underline-offset-2"
          >
            {{ __("Open it") }}
          </a>
        </p>
        <div class="min-h-0 flex-1 overflow-y-auto">
          <div
            v-if="loading && !items.length"
            class="p-4 text-p-sm text-ink-gray-5"
          >
            {{ __("Loading…") }}
          </div>
          <div
            v-else-if="loadError"
            class="m-3 rounded-lg bg-surface-red-1 px-3 py-2 text-p-sm text-ink-red-4"
          >
            {{ loadError }}
          </div>
          <div v-else-if="!items.length" class="p-4 text-p-sm text-ink-gray-5">
            {{ __("No items here.") }}
          </div>
          <template v-for="group in groups" :key="group.kind">
            <div
              class="sticky top-0 z-10 border-b border-outline-gray-1 bg-surface-gray-1 px-3 py-1 text-xs font-medium uppercase tracking-wide text-ink-gray-6"
            >
              {{ __(group.kind) }}
            </div>
            <button
              v-for="r in group.items"
              :key="r.name"
              type="button"
              class="flex w-full flex-col gap-1 border-b border-outline-gray-1 px-3 py-2.5 text-left hover:bg-surface-gray-2"
              :class="{ 'bg-surface-gray-2': selected === r.name }"
              @click="openItem(r.name)"
            >
              <div class="flex items-center gap-2">
                <span class="truncate text-base text-ink-gray-9">{{
                  r.title
                }}</span>
                <span class="ml-auto shrink-0 text-xs text-ink-gray-5">{{
                  r.name
                }}</span>
              </div>
              <div class="flex flex-wrap items-center gap-1">
                <Badge
                  v-if="r.status === 'Draft'"
                  :label="__('Draft')"
                  theme="gray"
                  size="sm"
                />
                <Badge
                  v-if="r.expired"
                  :label="__('Ended {0}', formatDay(r.valid_to))"
                  theme="red"
                  size="sm"
                />
                <Badge
                  v-else-if="r.expiring"
                  :label="__('Ends {0}', formatDay(r.valid_to))"
                  theme="orange"
                  size="sm"
                />
                <Badge
                  v-if="r.review_due"
                  :label="__('Review due')"
                  theme="red"
                  size="sm"
                />
                <Badge
                  v-if="r.price_allowed"
                  :label="__('AI may give the price')"
                  theme="blue"
                  size="sm"
                />
                <span class="text-xs text-ink-gray-5">{{
                  purposesLabel(r.purposes)
                }}</span>
              </div>
            </button>
          </template>
        </div>
      </section>

      <!-- the editor, or Ask the AI -->
      <section
        class="min-w-0 flex-1"
        :class="{ 'hidden md:flex': !panel, flex: panel }"
        :aria-label="panel === 'ask' ? __('Ask the AI') : __('Item')"
      >
        <AskTheAI
          v-if="panel === 'ask'"
          :purposes="meta?.purposes || []"
          class="min-w-0 flex-1"
          @open="openItem"
          @back="closePanel"
        />
        <KnowledgeEditor
          v-else-if="panel === 'item' && meta"
          :key="selected || 'new'"
          :name="selected"
          :meta="meta"
          class="min-w-0 flex-1"
          @saved="onSaved"
          @deleted="onDeleted"
          @back="closePanel"
        />
        <div
          v-else
          class="flex flex-1 items-center justify-center p-8 text-center text-p-base text-ink-gray-5"
        >
          {{ __("Pick an item, or ask the AI a customer's question.") }}
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Badge,
  Button,
  Dropdown,
  FormControl,
  TextInput,
  call,
  dayjs,
  toast,
  usePageMeta,
} from "frappe-ui";
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import AskTheAI from "./AskTheAI.vue";
import KnowledgeEditor from "./KnowledgeEditor.vue";
import type { KnowledgeMeta, KnowledgeRow } from "./knowledge";

const API = "helpdesk.api.company_knowledge";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const views = [
  { value: "all", label: __("All") },
  { value: "expiring", label: __("Expiring soon") },
  { value: "review", label: __("Needs review") },
  { value: "drafts", label: __("Drafts") },
];

const view = ref<string>((route.query.view as string) || "all");
const kind = ref<string>((route.query.kind as string) || "");
const search = ref("");
// the right side: an item ("item", with `selected`, or a new one), or Ask the AI ("ask")
const panel = ref<"" | "item" | "ask">(
  route.query.ask ? "ask" : route.query.item ? "item" : ""
);
const selected = ref<string>((route.query.item as string) || "");

const items = ref<KnowledgeRow[]>([]);
const meta = ref<KnowledgeMeta | null>(null);
const loading = ref(false);
const loadError = ref("");
// a slower, older answer never overwrites a newer one
let asked = 0;

async function load() {
  const ask = ++asked;
  loading.value = true;
  try {
    const data = (await call(`${API}.get_items`, {
      view: view.value,
      kind: kind.value || null,
      search: search.value,
    })) as KnowledgeMeta & { items: KnowledgeRow[] };
    if (ask !== asked) return;
    items.value = data.items;
    meta.value = data;
    loadError.value = "";
  } catch (err) {
    if (ask === asked) loadError.value = errorText(err, __("Not loaded"));
  } finally {
    if (ask === asked) loading.value = false;
  }
}

const kindOptions = computed(() => [
  { label: __("Every kind"), value: "" },
  ...(meta.value?.kinds || []).map((k) => ({ label: __(k), value: k })),
]);

const groups = computed(() => {
  const out: { kind: string; items: KnowledgeRow[] }[] = [];
  for (const row of items.value) {
    let group = out.find((g) => g.kind === row.kind);
    if (!group) {
      group = { kind: row.kind, items: [] };
      out.push(group);
    }
    group.items.push(row);
  }
  return out;
});

function viewLabel(v: { value: string; label: string }) {
  const count = meta.value?.counts?.[v.value];
  return v.value !== "all" && count ? `${v.label} · ${count}` : v.label;
}

function formatDay(day: string | null) {
  return day ? dayjs(day).format("D MMM YYYY") : "";
}

function purposesLabel(purposes: string) {
  return !purposes || purposes === "All" ? __("Every purpose") : purposes;
}

function openItem(name: string) {
  selected.value = name;
  panel.value = "item";
}

function openNew() {
  selected.value = "";
  panel.value = "item";
}

function openAsk() {
  panel.value = "ask";
}

function closePanel() {
  panel.value = "";
  selected.value = "";
}

function onSaved(name: string) {
  selected.value = name;
  load();
}

function onDeleted() {
  closePanel();
  load();
}

const managerActions = computed(() => [
  {
    label: __("Rebuild search"),
    icon: "refresh-cw",
    onClick: rebuild,
  },
]);

async function rebuild() {
  try {
    await call(`${API}.rebuild_search`);
    toast.success(
      __("Every published item and article is being searched again.")
    );
  } catch (err) {
    toast.error(errorText(err, __("Not started")));
  }
}

// the view, the kind and the open item stay in the address
watch([view, kind, panel, selected], () => {
  router.replace({
    query: {
      view: view.value,
      kind: kind.value || undefined,
      item: (panel.value === "item" && selected.value) || undefined,
      ask: panel.value === "ask" ? "1" : undefined,
    },
  });
});
watch([view, kind, search], load);
onMounted(load);

usePageMeta(() => ({ title: __("Company knowledge") }));
</script>
