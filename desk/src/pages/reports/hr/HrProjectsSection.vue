<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("5. Project cost & salary performance") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">{{ note }}</p>
    </div>

    <p
      v-if="!projects.length"
      class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-14 text-center text-p-sm text-ink-gray-6"
    >
      {{ __("No project had tasks or hours this month.") }}
    </p>

    <ul v-else class="grid grid-cols-1 gap-3 xl:grid-cols-2">
      <li
        v-for="p in projects"
        :key="p.project"
        class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
      >
        <div class="flex items-start justify-between gap-3">
          <button
            type="button"
            aria-haspopup="dialog"
            class="flex min-w-0 flex-col rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
            @click="emit('drill', p.project)"
          >
            <span class="truncate font-medium text-ink-gray-9">{{
              p.project_name
            }}</span>
            <span class="truncate text-xs text-ink-gray-6">
              {{
                [
                  p.customer || __("No client"),
                  p.billing_type,
                  datesText(p.start, p.end),
                ]
                  .filter(Boolean)
                  .join(" · ")
              }}
            </span>
          </button>
          <span
            v-if="p.status_label"
            class="shrink-0 rounded-full px-2 py-0.5 text-xs font-medium"
            :class="TONE_CLASSES[AFFORDABILITY[p.status_label].tone]"
            >{{ AFFORDABILITY[p.status_label].label }}</span
          >
        </div>
        <dl class="grid grid-cols-2 gap-x-4 gap-y-2 text-xs sm:grid-cols-4">
          <div v-for="figure in figures(p)" :key="figure.label">
            <dt class="text-ink-gray-6">{{ figure.label }}</dt>
            <dd
              class="text-sm tabular-nums"
              :class="
                figure.restricted
                  ? 'text-ink-gray-5'
                  : figure.tone
                  ? INK[figure.tone]
                  : 'font-mono text-ink-gray-9'
              "
            >
              {{ figure.restricted ? __("Restricted") : figure.value }}
            </dd>
          </div>
        </dl>
        <p class="text-xs text-ink-gray-6">
          {{ __("Team:") }} {{ p.employees.join(", ") || "—" }}
        </p>
      </li>
    </ul>

    <!-- items 57 and 58: each person's salary against what their work was worth -->
    <div
      v-if="erp.salaries && costed.length"
      class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base"
    >
      <table class="w-full min-w-[560px] text-left text-sm">
        <caption
          class="px-4 pb-2 pt-3 text-left text-[11px] font-bold uppercase tracking-[0.06em] text-ink-gray-7"
        >
          {{
            __("Salary cost vs value of work")
          }}
        </caption>
        <thead class="border-y border-outline-gray-2 bg-surface-gray-1">
          <tr class="text-xs text-ink-gray-6">
            <th scope="col" class="h-9 px-3 pl-4 font-medium">
              {{ __("Employee") }}
            </th>
            <th scope="col" class="px-3 text-right font-medium">
              {{ __("Salary") }}
            </th>
            <th scope="col" class="px-3 text-right font-medium">
              {{ __("Value of work") }}
            </th>
            <th scope="col" class="px-3 text-right font-medium">
              {{ __("Billable hours") }}
            </th>
            <th scope="col" class="px-3 pr-4 text-right font-medium">
              {{ __("Utilization") }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="person in costed"
            :key="person.user"
            class="border-b border-outline-gray-1 last:border-0"
          >
            <th scope="row" class="px-3 py-2 pl-4 font-normal text-ink-gray-8">
              {{ person.name }}
            </th>
            <td class="px-3 text-right font-mono tabular-nums">
              {{ moneyText(person.salary, currency) }}
            </td>
            <td class="px-3 text-right font-mono tabular-nums">
              {{ moneyText(person.work_value, currency) }}
            </td>
            <td class="px-3 text-right font-mono tabular-nums">
              {{ person.billable_hours }}
            </td>
            <td class="px-3 pr-4 text-right font-mono tabular-nums">
              {{ pctText(person.utilization_pct) }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup lang="ts">
import { INK, TONE_CLASSES, type Tone } from "@/components/tone";
import { __ } from "@/translation";
import { computed, useId } from "vue";
import {
  AFFORDABILITY,
  dateText,
  moneyText,
  numberText,
  pctText,
  type HrReport,
  type Person,
  type ProjectRow,
} from "./hrReport";

const props = defineProps<{
  projects: ProjectRow[];
  people: Person[];
  erp: HrReport["erp"];
  currency: string | null;
}>();
const emit = defineEmits<{ drill: [project: string] }>();
const headingId = useId();

const note = computed(() =>
  !props.erp.available
    ? __(
        "Hours come from the hub's timesheets. Amounts and costs need the ERP site: {0}",
        props.erp.reason ?? ""
      )
    : props.erp.salaries
    ? __(
        "Cost is each person's hours on the project at their salary's hourly rate. A monthly project's value is its amount; a fixed one is spread over its months. Salary details are for HR and admins only."
      )
    : __(
        "Salary and cost figures are restricted to HR and admins on the ERP site."
      )
);

const costed = computed(() => props.people.filter((p) => p.salary != null));

const datesText = (start: string | null, end: string | null) =>
  start || end ? `${dateText(start)} – ${dateText(end)}` : "";

function figures(p: ProjectRow) {
  const restricted = !props.erp.salaries;
  const marginTone: Tone | undefined =
    p.margin == null ? undefined : p.margin < 0 ? "danger" : undefined;
  return [
    { label: __("Amount"), value: moneyText(p.amount, props.currency) },
    {
      label: __("Hours est. / actual"),
      value: `${numberText(p.estimated_hours)} / ${numberText(p.actual_hours)}`,
    },
    { label: __("Hours this month"), value: numberText(p.month_hours) },
    {
      label: __("Value this month"),
      value: moneyText(p.month_value, props.currency),
    },
    {
      label: __("Cost this month"),
      value: moneyText(p.cost, props.currency),
      restricted,
    },
    {
      label: __("Margin"),
      value: `${moneyText(p.margin, props.currency)}${
        p.margin_pct == null ? "" : ` (${p.margin_pct}%)`
      }`,
      restricted,
      tone: marginTone,
    },
    { label: __("Cost ratio"), value: pctText(p.cost_ratio), restricted },
  ];
}
</script>
