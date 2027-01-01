<template>
  <!-- the records behind a step: each opens on its own page here (and on the ERP site from
       its icon), and a waiting one has the table's actions (approve, reject, submit), done there as the signed-in person; a
       submitted one what it offers after (`done_actions`: an onboarding's Create employee
       and Mark completed) -->
  <section
    class="flex min-w-0 flex-col overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base"
    :style="{ '--accent': `var(--cc-${accent})` }"
    :aria-labelledby="headingId"
  >
    <header class="flex items-baseline justify-between gap-3 px-4 py-3.5">
      <h2 :id="headingId" class="text-base font-semibold text-ink-gray-9">
        {{ table.title }}
      </h2>
      <span class="font-mono text-xs tabular-nums text-ink-gray-6">{{
        rows.length
      }}</span>
    </header>

    <p
      v-if="!rows.length"
      class="border-t border-outline-gray-1 px-4 py-8 text-center text-p-sm text-ink-gray-6"
    >
      {{ table.empty }}
    </p>
    <div v-else class="overflow-x-auto border-t border-outline-gray-1">
      <table class="w-full min-w-[560px] text-left text-sm">
        <thead>
          <tr
            class="h-10 bg-surface-gray-1 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
          >
            <th
              v-for="column in table.columns"
              :key="column.key"
              scope="col"
              class="px-3 font-semibold first:pl-4 last:pr-4"
              :class="column.kind === 'money' ? 'text-right' : ''"
            >
              {{ column.label }}
            </th>
            <th v-if="hasActions" scope="col" class="pr-4">
              <span class="sr-only">{{ __("Actions") }}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="(row, index) in rows.slice(0, shown)"
            :key="row[idKey] ?? index"
            class="h-12 border-b border-outline-gray-1 last:border-b-0 hover:bg-surface-gray-1"
            :class="recordOf(row) ? 'cursor-pointer' : ''"
            @click="openRow($event, recordOf(row))"
          >
            <td
              v-for="(column, c) in table.columns"
              :key="column.key"
              class="px-3 first:pl-4 last:pr-4"
              :class="[
                column.kind === 'money'
                  ? 'text-right font-mono tabular-nums'
                  : '',
                c === 0 ? 'font-medium text-ink-gray-9' : 'text-ink-gray-7',
              ]"
            >
              <span
                v-if="c === 0 && table.doctype && row[idKey]"
                class="inline-flex items-center gap-1.5"
              >
                <RouterLink
                  :to="recordRoute(table.doctype, row[idKey])"
                  class="rounded hover:text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                >
                  {{ cell(row, column) }}
                </RouterLink>
                <a
                  v-if="link(row)"
                  :href="link(row)!"
                  target="_blank"
                  rel="noopener"
                  class="rounded p-0.5 text-ink-gray-5 hover:text-brand-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                  :title="__('Open on the ERP site')"
                >
                  <LucideExternalLink class="size-3" aria-hidden="true" />
                  <span class="sr-only">{{
                    __("Open {0} on the ERP site", row[idKey])
                  }}</span>
                </a>
              </span>
              <template v-else>{{ cell(row, column) }}</template>
            </td>
            <td
              v-if="hasActions && table.doctype"
              class="cursor-default pr-4"
              @click.stop
            >
              <!-- only a record still in draft waits on a decision -->
              <HrRecordActions
                v-if="
                  table.actions?.length &&
                  (row.docstatus == null || Number(row.docstatus) === 0)
                "
                :doctype="table.doctype"
                :name="row[idKey]"
                :actions="table.actions"
                @done="emit('changed')"
              />
              <div
                v-else-if="row.done_actions?.length"
                class="flex items-center justify-end gap-1.5"
              >
                <Button
                  v-if="row.done_actions.includes('create_employee')"
                  size="sm"
                  variant="subtle"
                  :label="__('Create employee')"
                  :aria-label="__('Create the employee of {0}', row[idKey])"
                  @click="emit('create', 'Employee', row[idKey])"
                />
                <HrRecordActions
                  v-if="row.done_actions.includes('complete')"
                  :doctype="table.doctype"
                  :name="row[idKey]"
                  :actions="['complete']"
                  @done="emit('changed')"
                />
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <footer
      v-if="rows.length > shown"
      class="flex items-center justify-between gap-3 border-t border-outline-gray-1 px-4 py-3 text-sm text-ink-gray-6"
    >
      <span class="tabular-nums">{{
        __("Showing {0} of {1}", String(shown), String(rows.length))
      }}</span>
      <Button :label="__('Show all')" @click="shown = rows.length" />
    </footer>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button, dayjs } from "frappe-ui";
import { computed, ref, useId } from "vue";
import LucideExternalLink from "~icons/lucide/external-link";
import HrRecordActions from "./HrRecordActions.vue";
import { recordRoute } from "./hrRecord";
import { moneyText } from "./hrDashboard";
import { useOpenRow } from "./rowClick";
import type { Accent, Column, Table } from "./hrSteps";

const PAGE = 20;

const props = defineProps<{
  table: Table;
  rows: Record<string, any>[];
  accent: Accent;
  /** the ERP site, to open each record there */
  erpUrl?: string | null;
}>();
const emit = defineEmits<{
  (e: "changed"): void;
  /** make a `doctype` from the row `name` (an Employee from its onboarding) */
  (e: "create", doctype: string, name: string): void;
}>();

const openRow = useOpenRow();
const headingId = `hr-records-${useId()}`;
const shown = ref(PAGE);
const idKey = computed(() => props.table.id ?? "name");
const hasActions = computed(
  () =>
    !!props.table.actions?.length ||
    props.rows.some((row) => row.done_actions?.length)
);

function recordOf(row: Record<string, any>) {
  const name = row[idKey.value];
  return props.table.doctype && name
    ? recordRoute(props.table.doctype, name)
    : null;
}

function link(row: Record<string, any>) {
  const name = row[idKey.value];
  if (!props.table.doctype || !props.erpUrl || !name) return null;
  const slug = props.table.doctype.toLowerCase().replace(/ /g, "-");
  return `${props.erpUrl}/app/${slug}/${encodeURIComponent(name)}`;
}

function cell(row: Record<string, any>, column: Column) {
  const value = row[column.key];
  if (column.kind === "yes") return value ? __("Yes") : __("No");
  if (value == null || value === "") return "—";
  if (column.kind === "date") return dayjs(value).format("D MMM YYYY");
  if (column.kind === "datetime")
    return dayjs(value).format("D MMM YYYY, HH:mm");
  if (column.kind === "money") return moneyText(value, row.currency ?? null);
  return value;
}
</script>
