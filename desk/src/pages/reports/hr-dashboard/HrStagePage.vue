<template>
  <!-- one stage of a step: an ERP record type's own list (docs/hr-dashboard.md), read and
       worked on through TBO Smart as the signed-in person -->
  <div class="flex h-full flex-col">
    <LayoutHeader :title="doctype" :subtitle="subtitle">
      <template #right-header>
        <Button
          size="md"
          variant="ghost"
          :label="__('Refresh')"
          :tooltip="__('Read this list again from the ERP site')"
          :loading="list.loading && !!list.data"
          @click="list.reload()"
        >
          <template #icon
            ><LucideRefreshCw class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
        <Button
          size="md"
          :label="stepDef.label"
          :route="{ name: hrStepRoute(step) }"
        >
          <template #prefix
            ><component
              :is="stepDef.icon"
              class="size-[18px]"
              aria-hidden="true"
          /></template>
        </Button>
        <Button
          v-if="list.data?.can_create"
          size="md"
          variant="solid"
          :label="__('New {0}', doctype)"
          @click="startCreating(doctype)"
        >
          <template #prefix
            ><LucidePlus class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
      </template>
    </LayoutHeader>
    <HrRecordDialog
      v-if="creating"
      v-model:open="dialogOpen"
      :doctype="creating.doctype"
      :from-doctype="creating.fromName ? doctype : undefined"
      :from-name="creating.fromName"
      @created="list.reload()"
    />

    <div class="min-h-0 flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <!-- narrow the list: words in the ID or title, and a value of a column -->
        <div
          v-if="columns.length || list.data?.submittable"
          class="flex flex-wrap items-end gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-3"
          role="search"
          :aria-label="__('Filter {0}', doctype)"
        >
          <FormControl
            v-model="search"
            class="w-full sm:w-56"
            type="text"
            :label="__('Search')"
            :placeholder="__('ID or name')"
          >
            <template #prefix
              ><LucideSearch class="size-4 text-ink-gray-5" aria-hidden="true"
            /></template>
          </FormControl>
          <template v-for="column in filterColumns" :key="column.fieldname">
            <FormControl
              v-if="column.fieldtype === 'Select'"
              v-model="filters[column.fieldname]"
              class="w-full sm:w-44"
              type="select"
              :label="column.label"
              :options="selectOptions(column)"
            />
            <HrLinkField
              v-else
              v-model="filters[column.fieldname]"
              class="w-full sm:w-56"
              :doctype="column.options!"
              :label="column.label"
              :placeholder="__('Any')"
            />
          </template>
          <FormControl
            v-if="list.data?.submittable"
            v-model="filters.docstatus"
            class="w-full sm:w-40"
            type="select"
            :label="__('State')"
            :options="STATES"
          />
          <Button
            v-if="filtered"
            :label="__('Clear filters')"
            variant="ghost"
            @click="clearFilters"
          />
        </div>

        <div
          v-if="list.loading && !list.data"
          class="h-64 animate-pulse rounded-xl bg-surface-gray-2"
          :aria-label="__('Loading')"
        />
        <div
          v-else-if="list.error"
          class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-[13px] text-danger"
          role="alert"
        >
          {{
            errorText(
              list.error,
              __("Couldn't read {0} from the ERP site.", doctype)
            )
          }}
          <Button size="sm" :label="__('Retry')" @click="list.reload()" />
        </div>
        <p
          v-else-if="list.data?.missing"
          class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-8 text-center text-p-sm text-ink-gray-6"
        >
          {{
            __(
              "The ERP site hasn't {0}: HRMS (or the app it is in) isn't installed there.",
              doctype
            )
          }}
        </p>
        <HrRecordsTable
          v-else-if="table"
          :table="table"
          :rows="list.data.rows"
          :accent="phase.accent"
          :erp-url="list.data.erp_url"
          @changed="list.reload()"
          @create="(target, name) => startCreating(target, name)"
        />
        <p class="text-xs leading-relaxed text-ink-gray-6">
          {{
            __(
              "The latest 100 you may see on the ERP site that match the filters, newest first; each opens there. What you create, approve or submit here is done there as you."
            )
          }}
        </p>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { watchDebounced } from "@vueuse/core";
import { Button, createResource, FormControl } from "frappe-ui";
import { computed, reactive, ref, watch } from "vue";
import LucidePlus from "~icons/lucide/plus";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import LucideSearch from "~icons/lucide/search";
import HrLinkField from "./HrLinkField.vue";
import HrRecordDialog from "./HrRecordDialog.vue";
import HrRecordsTable from "./HrRecordsTable.vue";
import { hrStepRoute, type HrStepKey } from "./hrStepRoutes";
import {
  phaseOf,
  stepNumber,
  stepOf,
  type Column,
  type RecordAction,
  type Table,
} from "./hrSteps";

const props = defineProps<{ step: HrStepKey; doctype: string }>();

const stepDef = stepOf(props.step);
const phase = phaseOf(stepDef.phase);
const subtitle = `${stepNumber(stepDef)} · ${stepDef.label}`;

// the form open: a new record of this list, or one made from a row (an Employee from its
// onboarding)
const creating = ref<{ doctype: string; fromName?: string } | null>(null);
const dialogOpen = computed({
  get: () => !!creating.value,
  set: (isOpen) => {
    if (!isOpen) creating.value = null;
  },
});
function startCreating(doctype: string, fromName?: string) {
  creating.value = { doctype, fromName };
}

type ListColumn = {
  fieldname: string;
  label: string;
  fieldtype: string;
  options: string | null;
};

type ListAnswer = {
  missing?: boolean;
  columns: ListColumn[];
  rows: Record<string, any>[];
  actions: RecordAction[];
  submittable?: boolean;
  can_create: boolean;
  erp_url: string;
};

// asked of the ERP site, so they reach past the latest 100
const search = ref("");
const filters = reactive<Record<string, string>>({});
const asked = computed(() =>
  Object.fromEntries(Object.entries(filters).filter(([, v]) => v !== ""))
);
const filtered = computed(
  () => !!search.value.trim() || Object.keys(asked.value).length > 0
);

const list = createResource({
  url: "helpdesk.api.hr_actions.get_hr_list",
  makeParams: () => ({
    doctype: props.doctype,
    filters: JSON.stringify(asked.value),
    search: search.value.trim(),
  }),
  auto: true,
}) as ReturnType<typeof createResource> & { data: ListAnswer | null };

// a newer ask drops the one still on its way, so a slow answer can't land last
function relist() {
  if (list.loading) list.abort();
  list.reload();
}
watch(asked, relist, { deep: true });
watchDebounced(search, relist, { debounce: 300 });

function clearFilters() {
  search.value = "";
  for (const key of Object.keys(filters)) filters[key] = "";
}

// the columns kept once the list has come: a filtered list still has them
const columns = ref<ListColumn[]>([]);
watch(
  () => list.data?.columns,
  (found) => {
    if (found?.length) columns.value = found;
  }
);
// a filter for each column with a fixed set of values: its options, or a record it links to
const filterColumns = computed(() =>
  columns.value.filter(
    (c) =>
      (c.fieldtype === "Select" || c.fieldtype === "Link") &&
      !!c.options &&
      c.fieldname !== "name"
  )
);
const STATES = [
  { label: __("Any"), value: "" },
  { label: __("Draft"), value: "0" },
  { label: __("Submitted"), value: "1" },
  { label: __("Cancelled"), value: "2" },
];
function selectOptions(column: ListColumn) {
  return [
    { label: __("Any"), value: "" },
    ...(column.options ?? "")
      .split("\n")
      .filter(Boolean)
      .map((o) => ({ label: o, value: o })),
  ];
}

const KINDS: Record<string, Column["kind"]> = {
  Date: "date",
  Datetime: "datetime",
  Currency: "money",
  Check: "yes",
};

// the ERP site's list, as the step pages' tables are: the record's ID first, then its columns
const table = computed<Table | null>(() => {
  const data = list.data;
  if (!data || data.missing) return null;
  return {
    key: "records",
    title: props.doctype,
    empty: filtered.value
      ? __("No {0} matches these filters.", props.doctype)
      : __("No {0} on the ERP site yet.", props.doctype),
    doctype: props.doctype,
    actions: data.actions,
    columns: [
      { key: "name", label: __("ID") },
      ...data.columns.map((c) => ({
        key: c.fieldname,
        label: c.label,
        kind: KINDS[c.fieldtype],
      })),
    ],
  };
});
</script>
