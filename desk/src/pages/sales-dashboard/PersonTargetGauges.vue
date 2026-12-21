<template>
  <!-- each salesperson's invoiced revenue against their month's target, as a small half gauge:
       green once reached, blue on pace for the month, amber behind it -->
  <CcCard
    accent="pink"
    :icon="LucideTarget"
    :title="__('Target vs achieved, by salesperson')"
    :sub="sub"
  >
    <p v-if="note" class="py-6 text-center text-sm text-ink-gray-6">
      {{ note }}
    </p>
    <ul
      v-else
      class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5"
      :aria-label="__('Target vs achieved, by salesperson')"
    >
      <li v-for="row in rows" :key="row.user" class="min-w-0">
        <button
          type="button"
          class="flex w-full min-w-0 flex-col items-center gap-1 rounded-xl border border-outline-gray-1 p-3 hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
          :aria-label="
            __(
              '{0}: {1} invoiced of {2}, {3}%',
              row.full_name,
              fullAmount(row.invoiced, currency),
              fullAmount(row.target, currency),
              String(row.percent)
            )
          "
          @click="emit('open', row.user)"
        >
          <span class="relative w-full max-w-[9rem]" aria-hidden="true">
            <svg viewBox="0 0 180 100" class="w-full">
              <path
                d="M 14 92 A 76 76 0 0 1 166 92"
                fill="none"
                style="stroke: var(--surface-gray-3, #e2e8f0)"
                stroke-width="16"
                stroke-linecap="round"
              />
              <path
                v-if="row.percent"
                d="M 14 92 A 76 76 0 0 1 166 92"
                fill="none"
                :stroke="row.colour"
                stroke-width="16"
                stroke-linecap="round"
                pathLength="100"
                :stroke-dasharray="`${Math.min(row.percent, 100)} 100`"
              />
            </svg>
            <span
              class="absolute inset-x-0 bottom-0 text-center font-mono text-lg font-bold leading-none tabular-nums"
              :style="{ color: row.colour }"
              >{{ row.percent }}%</span
            >
          </span>
          <span
            class="mt-1 w-full truncate text-center text-sm font-semibold text-ink-gray-9"
            aria-hidden="true"
            >{{ row.full_name }}</span
          >
          <span
            class="font-mono text-xs tabular-nums text-ink-gray-7"
            aria-hidden="true"
            >{{ shortAmount(row.invoiced, currency) }} /
            {{ shortAmount(row.target, currency) }}</span
          >
          <span
            class="rounded-full px-2 py-0.5 text-[11px] font-semibold"
            :style="{ color: row.colour, background: row.soft }"
            aria-hidden="true"
            >{{ row.status }}</span
          >
        </button>
      </li>
    </ul>
  </CcCard>
</template>

<script setup lang="ts">
import { fullAmount, shortAmount } from "@/pages/leads/business/businessFormat";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import { computed } from "vue";
import LucideTarget from "~icons/lucide/target";
import CcCard from "./CcCard.vue";

export interface PersonTarget {
  user: string;
  full_name: string;
  /** Sales Invoices posted this month on their leads */
  invoiced: number;
  /** the month's invoiced value target */
  target: number;
}

const props = defineProps<{
  people: PersonTarget[];
  currency: string;
  /** why there is nothing to show (another period picked, no targets set) */
  note?: string;
}>();
const emit = defineEmits<{ open: [user: string] }>();

// how far through the month today is: the share a person on pace has reached
const pace = computed(() => {
  const now = dayjs();
  return Math.round((now.date() / now.daysInMonth()) * 100);
});
const sub = computed(() =>
  props.note
    ? ""
    : __(
        "{0}: on pace is {1}% of target today",
        dayjs().format("MMMM"),
        String(pace.value)
      )
);

const rows = computed(() =>
  [...props.people]
    .map((p) => {
      const percent = p.target ? Math.round((p.invoiced / p.target) * 100) : 0;
      const look =
        percent >= 100
          ? { colour: "#15803d", soft: "#dcfce7", status: __("Reached") }
          : percent >= pace.value
          ? { colour: "#1d4ed8", soft: "#dbeafe", status: __("On pace") }
          : { colour: "#b45309", soft: "#fef3c7", status: __("Behind") };
      return { ...p, percent, ...look };
    })
    .sort((a, b) => b.percent - a.percent)
);
</script>
