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
          @click="creating = true"
        >
          <template #prefix
            ><LucidePlus class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
      </template>
    </LayoutHeader>
    <HrRecordDialog
      v-if="creating"
      v-model:open="creating"
      :doctype="doctype"
      @created="list.reload()"
    />

    <div class="min-h-0 flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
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
        />
        <p class="text-xs leading-relaxed text-ink-gray-6">
          {{
            __(
              "The latest 100 you may see on the ERP site, newest first; each opens there. What you create, approve or submit here is done there as you."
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
import { Button, createResource } from "frappe-ui";
import { computed, ref } from "vue";
import LucidePlus from "~icons/lucide/plus";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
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
const creating = ref(false);

type ListAnswer = {
  missing?: boolean;
  columns: { fieldname: string; label: string; fieldtype: string }[];
  rows: Record<string, any>[];
  actions: RecordAction[];
  can_create: boolean;
  erp_url: string;
};

const list = createResource({
  url: "helpdesk.api.hr_actions.get_hr_list",
  params: { doctype: props.doctype },
  auto: true,
}) as ReturnType<typeof createResource> & { data: ListAnswer | null };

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
    empty: __("No {0} on the ERP site yet.", props.doctype),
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
