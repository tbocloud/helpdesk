<template>
  <HrCard
    accent="green"
    :icon="LucideWallet"
    :title="__('Payroll')"
    :subtitle="periodLine"
  >
    <HrPartState
      :loading="part.loading"
      :error="part.error"
      :data="part.data"
      :rows="3"
      @retry="emit('retry')"
    >
      <p
        v-if="data && !period"
        class="py-6 text-center text-p-sm text-ink-gray-6"
      >
        {{ __("No salary slips in the last two months.") }}
      </p>
      <div v-else-if="data && period" class="flex flex-col gap-5">
        <dl class="grid grid-cols-2 gap-2">
          <div
            v-for="figure in figures"
            :key="figure.key"
            class="flex min-w-0 flex-col gap-0.5 rounded-lg px-3 py-2.5"
            :class="
              figure.key === 'net'
                ? 'col-span-2 bg-success-soft'
                : 'bg-surface-gray-1'
            "
          >
            <dt
              class="text-xs"
              :class="figure.key === 'net' ? 'text-success' : 'text-ink-gray-6'"
            >
              {{ figure.label }}
            </dt>
            <dd
              class="truncate font-mono font-semibold tabular-nums text-ink-gray-9"
              :class="figure.key === 'net' ? 'text-2xl' : 'text-lg'"
            >
              {{ moneyText(figure.value, data.currency) }}
            </dd>
            <dd v-if="figure.before != null" class="text-xs text-ink-gray-6">
              {{ changeText(figure.value, figure.before) }}
            </dd>
          </div>
        </dl>

        <div class="flex flex-col gap-1.5">
          <span class="flex items-baseline justify-between gap-2 text-sm">
            <span class="text-ink-gray-7">{{
              __("Salary slips submitted")
            }}</span>
            <span class="font-mono tabular-nums text-ink-gray-9">
              {{ period.submitted }} / {{ period.slips }}
            </span>
          </span>
          <span
            class="block h-2 overflow-hidden rounded-full bg-surface-gray-2"
            aria-hidden="true"
          >
            <span
              class="block h-full rounded-full bg-success"
              :style="{
                width: `${(period.submitted * 100) / (period.slips || 1)}%`,
              }"
            />
          </span>
          <span
            v-if="period.draft"
            class="flex items-center gap-1.5 text-xs text-warning"
          >
            <LucideTriangleAlert class="size-3.5" aria-hidden="true" />
            {{
              period.draft === 1
                ? __("1 slip is still a draft.")
                : __("{0} slips are still drafts.", String(period.draft))
            }}
          </span>
        </div>

        <div v-if="data.by_department.length" class="flex flex-col gap-2.5">
          <h3
            class="text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
          >
            {{ __("Gross pay by department") }}
          </h3>
          <ul class="flex flex-col gap-2.5" role="list">
            <li
              v-for="d in data.by_department"
              :key="d.department"
              class="flex flex-col gap-1"
            >
              <span class="flex items-baseline justify-between gap-2 text-sm">
                <span class="truncate text-ink-gray-8">
                  {{ d.department }}
                  <span class="text-xs text-ink-gray-6">· {{ d.people }}</span>
                </span>
                <span class="shrink-0 font-mono tabular-nums text-ink-gray-9">{{
                  moneyText(d.gross, data.currency)
                }}</span>
              </span>
              <span
                class="block h-2 overflow-hidden rounded-full bg-surface-gray-2"
                aria-hidden="true"
              >
                <span
                  class="block h-full rounded-full"
                  :style="{
                    width: `${barWidth(d.gross, largest)}%`,
                    background: 'var(--cc-green)',
                  }"
                />
              </span>
            </li>
          </ul>
        </div>
      </div>
    </HrPartState>
  </HrCard>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import { computed } from "vue";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import LucideWallet from "~icons/lucide/wallet";
import HrCard from "./HrCard.vue";
import HrPartState from "./HrPartState.vue";
import { barWidth, moneyText, type Payroll } from "./hrDashboard";

const props = defineProps<{
  part: { loading: boolean; error: unknown; data: Payroll | null };
}>();
const emit = defineEmits<{ (e: "retry"): void }>();

const data = computed(() =>
  props.part.data && !props.part.data.error && !props.part.data.missing
    ? props.part.data
    : null
);
const period = computed(() => data.value?.period ?? null);

const periodLine = computed(() =>
  period.value
    ? __(
        "{0}: {1} salary slips, from HRMS.",
        dayjs(period.value.start).format("MMMM YYYY"),
        String(period.value.slips)
      )
    : __("The latest pay period's salary slips, from HRMS.")
);

const figures = computed(() => {
  const p = period.value;
  if (!p) return [];
  const before = data.value?.previous;
  return [
    {
      key: "net",
      label: __("Net pay"),
      value: p.net,
      before: before?.net ?? null,
    },
    {
      key: "gross",
      label: __("Gross pay"),
      value: p.gross,
      before: before?.gross ?? null,
    },
    {
      key: "deductions",
      label: __("Deductions"),
      value: p.deductions,
      before: before?.deductions ?? null,
    },
  ];
});

const largest = computed(() =>
  Math.max(0, ...(data.value?.by_department ?? []).map((d) => d.gross))
);

/** "Up 4% on October", in words: a change in pay is neither good nor bad. */
function changeText(now: number, before: number) {
  const month = dayjs(data.value?.previous?.start).format("MMMM");
  if (!before) return __("Nothing in {0}", month);
  const change = Math.round(((now - before) * 100) / before);
  if (change === 0) return __("Same as {0}", month);
  return change > 0
    ? __("Up {0}% on {1}", String(change), month)
    : __("Down {0}% on {1}", String(-change), month);
}
</script>
