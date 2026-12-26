<template>
  <!-- the period against the same days of the one before, figure by figure -->
  <CcCard
    accent="violet"
    :icon="LucideChartLine"
    :title="__('Period performance')"
    :sub="
      whole
        ? __('{0} against {1}', periodLabel, range)
        : __('{0} against the same days of {1}', periodLabel, range)
    "
  >
    <table class="w-full text-sm">
      <thead>
        <tr class="text-left text-xs text-ink-gray-6">
          <th scope="col" class="py-1.5 font-medium">
            <span class="sr-only">{{ __("Figure") }}</span>
          </th>
          <th scope="col" class="py-1.5 text-right font-medium">
            {{ __("Now") }}
          </th>
          <th scope="col" class="py-1.5 text-right font-medium">
            {{ __("Before") }}
          </th>
          <th scope="col" class="py-1.5 pl-3 text-right font-medium">
            {{ __("Change") }}
          </th>
        </tr>
      </thead>
      <tbody>
        <!-- the row's link covers it: a click anywhere opens this period's leads -->
        <tr
          v-for="row in rows"
          :key="row.label"
          class="relative border-t border-outline-gray-1 hover:bg-surface-gray-1"
        >
          <th scope="row" class="py-2.5 text-left font-normal text-ink-gray-7">
            <RouterLink
              v-if="row.metric"
              :to="link(row.metric)"
              class="after:absolute after:inset-0 after:rounded focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-highlight"
              >{{ row.label }}</RouterLink
            >
            <template v-else>{{ row.label }}</template>
          </th>
          <td
            class="py-2.5 text-right font-mono font-semibold tabular-nums text-ink-gray-9"
            :title="row.title"
          >
            {{ row.now }}
          </td>
          <td class="py-2.5 text-right font-mono tabular-nums text-ink-gray-6">
            {{ row.before }}
          </td>
          <td class="py-2.5 pl-3 text-right">
            <span
              class="cc-pill inline-flex items-center gap-0.5 rounded-md px-1.5 py-0.5 text-xs font-semibold tabular-nums"
              :style="accentStyle(CHANGE_LOOK[row.change.look].accent)"
            >
              <component
                :is="CHANGE_LOOK[row.change.look].icon"
                class="size-3"
                aria-hidden="true"
              />
              {{ row.change.text }}
            </span>
          </td>
        </tr>
      </tbody>
    </table>
  </CcCard>
</template>

<script setup lang="ts">
import { fullAmount, shortAmount } from "@/pages/leads/business/businessFormat";
import { __ } from "@/translation";
import { computed } from "vue";
import { RouterLink, type RouteLocationRaw } from "vue-router";
import LucideArrowDownRight from "~icons/lucide/arrow-down-right";
import LucideArrowUpRight from "~icons/lucide/arrow-up-right";
import LucideChartLine from "~icons/lucide/chart-line";
import LucideMinus from "~icons/lucide/minus";
import CcCard from "./CcCard.vue";
import { accentStyle, type Accent } from "./salesDashboard";

type Figures = {
  new: number;
  contacted: number;
  meetings: number;
  quotations_sent: number;
  won: number;
  /** Sales Invoices posted in the days; null: not counted, so the row is left out */
  invoiced: number | null;
};

const props = defineProps<{
  now: Partial<Figures>;
  before: Partial<Figures>;
  /** "This month" */
  periodLabel: string;
  /** the days before, in words */
  range: string;
  /** a period that has ended, set against the whole period before */
  whole?: boolean;
  currency: string;
  /** the Leads list behind a figure, for the period now */
  link: (metric: string) => RouteLocationRaw;
}>();

// more is better for every figure here: up green, down red, each with its arrow
const CHANGE_LOOK: Record<string, { accent?: Accent; icon: unknown }> = {
  up: { accent: "green", icon: LucideArrowUpRight },
  down: { accent: "red", icon: LucideArrowDownRight },
  same: { icon: LucideMinus },
};

const FIGURES: {
  key: keyof Figures;
  label: string;
  /** the Leads list behind it; none for the invoiced money */
  metric: string | null;
  money?: boolean;
}[] = [
  { key: "new", label: __("New leads"), metric: "new" },
  { key: "contacted", label: __("Contacted"), metric: "contacted" },
  { key: "meetings", label: __("Meetings held"), metric: "meetings" },
  { key: "quotations_sent", label: __("Proposals sent"), metric: "quotations" },
  { key: "won", label: __("Won"), metric: "won" },
  { key: "invoiced", label: __("Invoiced"), metric: null, money: true },
];

function changeOf(now: number, before: number) {
  if (now === before) return { look: "same" as const, text: __("Same") };
  const look = now > before ? ("up" as const) : ("down" as const);
  if (!before) return { look, text: __("New") };
  const delta = Math.round(((now - before) / before) * 100);
  return { look, text: `${delta > 0 ? "+" : ""}${delta}%` };
}

const rows = computed(() =>
  FIGURES.filter(
    (figure) =>
      figure.key !== "invoiced" ||
      (props.now.invoiced != null && props.before.invoiced != null)
  ).map((figure) => {
    const now = props.now[figure.key] ?? 0;
    const before = props.before[figure.key] ?? 0;
    const show = (value: number) =>
      figure.money
        ? shortAmount(value, props.currency)
        : value.toLocaleString();
    return {
      label: figure.label,
      metric: figure.metric,
      now: show(now),
      before: show(before),
      title: figure.money ? fullAmount(now, props.currency) : undefined,
      change: changeOf(now, before),
    };
  })
);
</script>
