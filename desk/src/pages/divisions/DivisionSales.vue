<template>
  <!-- every division's sales against its target, its money and its team's activity, read
       from each division's ERP site (helpdesk.division_overview.division_sales) -->
  <section class="flex flex-col gap-4" :aria-label="__('Sales by division')">
    <div
      v-if="sales.error && !sales.data"
      class="rounded-xl border border-outline-gray-2 bg-surface-base px-5 py-4 text-p-sm text-ink-gray-7"
      role="alert"
    >
      {{
        errorText(sales.error, __("Couldn't load the sales of the divisions."))
      }}
      <Button
        class="ml-2"
        size="sm"
        :label="__('Try again')"
        @click="reload()"
      />
    </div>

    <div
      v-else-if="!sales.data"
      class="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6"
      aria-busy="true"
      :aria-label="__('Loading')"
    >
      <div
        v-for="i in 6"
        :key="i"
        class="h-24 animate-pulse rounded-xl bg-surface-gray-3"
      />
    </div>

    <template v-else>
      <!-- every division together, in the reporting currency -->
      <div
        class="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6"
        :class="sales.loading ? 'opacity-60' : ''"
      >
        <CcStat
          v-for="stat in stats"
          :key="stat.label"
          :label="stat.label"
          :value="stat.value"
          :title="stat.title"
          :sub="stat.sub"
          :icon="stat.icon"
          :accent="stat.accent"
        />
      </div>

      <div class="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <CcCard
          class="xl:col-span-2"
          accent="violet"
          :icon="LucideTarget"
          :title="__('Sales vs target, by division')"
          :sub="periodText"
        >
          <ul
            class="grid grid-cols-1 gap-3 md:grid-cols-2 2xl:grid-cols-3"
            :aria-label="__('Sales vs target, by division')"
          >
            <li v-for="row in rows" :key="row.name" class="min-w-0">
              <RouterLink
                :to="{
                  name: 'DivisionDashboard',
                  params: { division: row.name },
                  query: periodQuery,
                }"
                class="flex h-full flex-col gap-3 rounded-xl border border-outline-gray-1 p-4 transition-colors hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                :style="{ borderTop: `4px solid ${row.colour}` }"
                :aria-label="
                  __('Open the {0} division\'s dashboard', row.division_name)
                "
              >
                <div class="flex items-start justify-between gap-2">
                  <div class="min-w-0">
                    <h3
                      class="truncate text-base font-semibold text-ink-gray-9"
                    >
                      {{ row.division_name }}
                    </h3>
                    <p class="truncate text-xs text-ink-gray-6">
                      {{
                        [row.country, row.currency].filter(Boolean).join(" · ")
                      }}
                    </p>
                  </div>
                  <span
                    v-if="!row.error && row.target"
                    class="shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold"
                    :style="{
                      color: row.status.colour,
                      background: row.status.soft,
                    }"
                  >
                    {{ row.status.label }}
                  </span>
                </div>

                <p
                  v-if="row.error"
                  class="flex flex-1 items-start gap-2 text-p-sm text-ink-amber-3"
                >
                  <LucideTriangleAlert
                    class="mt-0.5 size-4 shrink-0"
                    aria-hidden="true"
                  />
                  <span>{{ row.error }}</span>
                </p>

                <template v-else>
                  <!-- won against target, as the team dashboard's Won revenue gauge -->
                  <div class="relative mx-auto w-full max-w-[11rem]">
                    <svg
                      viewBox="0 0 180 100"
                      class="w-full"
                      aria-hidden="true"
                    >
                      <path
                        d="M 14 92 A 76 76 0 0 1 166 92"
                        fill="none"
                        style="stroke: var(--surface-gray-3, #e2e8f0)"
                        stroke-width="16"
                        stroke-linecap="round"
                      />
                      <path
                        v-if="row.fill"
                        d="M 14 92 A 76 76 0 0 1 166 92"
                        fill="none"
                        :stroke="row.colour"
                        stroke-width="16"
                        stroke-linecap="round"
                        pathLength="100"
                        :stroke-dasharray="`${row.fill} 100`"
                      />
                    </svg>
                    <span
                      class="absolute inset-x-0 bottom-0 text-center font-mono text-xl font-bold leading-none tabular-nums"
                      :style="{ color: row.colour }"
                    >
                      {{
                        row.target
                          ? `${row.percent}%`
                          : money(row.won_value, row.currency)
                      }}
                    </span>
                  </div>
                  <p
                    class="text-center font-mono text-sm tabular-nums text-ink-gray-8"
                  >
                    {{
                      row.target
                        ? __(
                            "{0} won of {1}",
                            money(row.won_value, row.currency),
                            money(row.target, row.currency)
                          )
                        : __("{0} won · no target set", count(row.won))
                    }}
                  </p>

                  <dl class="grid grid-cols-3 gap-2 text-center">
                    <div
                      v-for="figure in row.money"
                      :key="figure.label"
                      class="rounded-lg px-1 py-1.5"
                      :style="{ background: figure.soft }"
                    >
                      <dt class="text-[11px] text-ink-gray-6">
                        {{ figure.label }}
                      </dt>
                      <dd
                        class="font-mono text-sm font-semibold tabular-nums"
                        :style="{ color: figure.colour }"
                      >
                        {{ figure.value }}
                      </dd>
                    </div>
                  </dl>
                  <p v-if="row.moneyNote" class="text-xs text-ink-gray-6">
                    {{ row.moneyNote }}
                  </p>

                  <ul
                    class="mt-auto flex flex-wrap gap-x-3 gap-y-1 border-t border-outline-gray-1 pt-2 text-xs text-ink-gray-7"
                  >
                    <li v-for="item in row.activity" :key="item.label">
                      <span
                        class="font-mono font-semibold tabular-nums"
                        :class="
                          item.danger ? 'text-ink-red-4' : 'text-ink-gray-9'
                        "
                        >{{ item.value }}</span
                      >
                      {{ item.label }}
                    </li>
                  </ul>
                </template>
              </RouterLink>
            </li>
          </ul>
        </CcCard>

        <CcCard
          accent="amber"
          :icon="LucideTrophy"
          :title="__('Top salespeople, all divisions')"
          :sub="
            __('By won revenue in {0}', currency || __('each site\'s currency'))
          "
        >
          <p
            v-if="!people.length"
            class="py-6 text-center text-sm text-ink-gray-6"
          >
            {{ __("Nobody has won a deal in this period yet.") }}
          </p>
          <ol v-else class="flex flex-col gap-1">
            <li
              v-for="(person, index) in people"
              :key="`${person.division}:${person.user}`"
              class="flex items-center gap-3 rounded-lg px-2 py-2"
              :class="index < 3 ? 'bg-surface-gray-1' : ''"
            >
              <span
                class="flex size-7 shrink-0 items-center justify-center rounded-full font-mono text-xs font-bold"
                :style="medal(index)"
                >{{ index + 1 }}</span
              >
              <div class="min-w-0 flex-1">
                <p class="truncate text-sm font-semibold text-ink-gray-9">
                  {{ person.full_name }}
                </p>
                <p class="truncate text-xs text-ink-gray-6">
                  <span
                    class="mr-1 inline-block size-2 rounded-full"
                    :style="{ background: colourOf(person.division) }"
                    aria-hidden="true"
                  />
                  {{
                    __(
                      "{0} · {1} won · {2} calls",
                      person.division_name,
                      count(person.won),
                      count(person.calls)
                    )
                  }}
                </p>
              </div>
              <span
                class="shrink-0 font-mono text-sm font-semibold tabular-nums text-ink-gray-9"
                :title="money(person.won_value, person.currency, 'full')"
              >
                {{ money(person.won_value, person.currency) }}
              </span>
            </li>
          </ol>
        </CcCard>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import CcCard from "@/pages/sales-dashboard/CcCard.vue";
import CcStat from "@/pages/sales-dashboard/CcStat.vue";
import { fullAmount, shortAmount } from "@/pages/leads/business/businessFormat";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, dayjs } from "frappe-ui";
import { computed, watch } from "vue";
import { RouterLink, useRoute } from "vue-router";
import LucideAlarmClock from "~icons/lucide/alarm-clock";
import LucideHandCoins from "~icons/lucide/hand-coins";
import LucidePhone from "~icons/lucide/phone";
import LucideTarget from "~icons/lucide/target";
import LucideTrendingUp from "~icons/lucide/trending-up";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import LucideTrophy from "~icons/lucide/trophy";
import LucideWallet from "~icons/lucide/wallet";
import { formatValue } from "./chartLook";
import { OVERVIEW_API, type DivisionSales } from "./divisions";

const props = defineProps<{
  /** the Divisions page's period */
  range: { from_date: string; to_date: string };
}>();

const route = useRoute();
// a division's dashboard opens on the same period
const periodQuery = computed(() => {
  const { period, from, to } = route.query;
  return Object.fromEntries(
    Object.entries({ period, from, to }).filter(([, v]) => v)
  );
});

const sales = createResource<DivisionSales>({
  url: `${OVERVIEW_API}.get_division_sales`,
});
watch(
  () => props.range,
  () => sales.submit({ ...props.range }),
  {
    immediate: true,
    deep: true,
  }
);
/** the header's Refresh reads the ERP sites again */
function reload() {
  sales.submit({ ...props.range, fresh: 1 });
}
defineExpose({ reload });

const count = (v: number | null | undefined) =>
  formatValue("count", v ?? null, null);
function money(
  v: number | null | undefined,
  currency: string | null,
  size: "short" | "full" = "short"
) {
  if (v === null || v === undefined) return "—";
  return (size === "full" ? fullAmount : shortAmount)(v, currency || "");
}
const currency = computed(() => sales.data?.currency || null);
const periodText = computed(() => {
  const d = sales.data;
  if (!d) return "";
  return __(
    "{0} to {1} · targets of {2} month(s)",
    dayjs(d.from_date).format("D MMM YYYY"),
    dayjs(d.to_date).format("D MMM YYYY"),
    String(d.months.length)
  );
});

const COLOURS = ["#2563eb", "#0d9488", "#7c3aed", "#ea580c", "#db2777"];
function colourOf(division: string) {
  const index = (sales.data?.divisions || []).findIndex(
    (d) => d.name === division
  );
  return COLOURS[Math.max(index, 0) % COLOURS.length];
}
const MONEY_LOOK = {
  in: { colour: "#15803d", soft: "#dcfce7" },
  due: { colour: "#b45309", soft: "#fef3c7" },
  late: { colour: "#b91c1c", soft: "#fee2e2" },
};

const stats = computed(() => {
  const t = sales.data?.totals;
  const cur = currency.value;
  if (!t) return [];
  const percent =
    t.target && t.won_value !== null
      ? Math.round((t.won_value / t.target) * 100)
      : null;
  return [
    {
      label: __("Won revenue"),
      value: money(t.won_value, cur),
      title: money(t.won_value, cur, "full"),
      sub:
        percent === null
          ? __("{0} deals won", count(t.won))
          : __("{0}% of {1} target", String(percent), money(t.target, cur)),
      icon: LucideTrendingUp,
      accent: "green" as const,
    },
    {
      label: __("Advances in"),
      value: money(t.advances, cur),
      title: money(t.advances, cur, "full"),
      sub: __("received on won deals"),
      icon: LucideWallet,
      accent: "cyan" as const,
    },
    {
      label: __("To collect"),
      value: money(t.to_collect, cur),
      title: money(t.to_collect, cur, "full"),
      sub: __("payments still to come"),
      icon: LucideHandCoins,
      accent: "amber" as const,
    },
    {
      label: __("Overdue money"),
      value: money(t.overdue, cur),
      title: money(t.overdue, cur, "full"),
      sub: __("past its due date"),
      icon: LucideTriangleAlert,
      accent: "red" as const,
    },
    {
      label: __("Calls"),
      value: count(t.calls),
      sub: __(
        "{0} contacted · {1} new leads",
        count(t.contacted),
        count(t.new)
      ),
      icon: LucidePhone,
      accent: "blue" as const,
    },
    {
      label: __("Follow-ups overdue"),
      value: count(t.follow_ups_overdue),
      sub: __("open and past their day"),
      icon: LucideAlarmClock,
      accent: "orange" as const,
    },
  ];
});

const rows = computed(() =>
  (sales.data?.divisions || []).map((d, index) => {
    const colour = COLOURS[index % COLOURS.length];
    const percent = d.target ? Math.round((d.won_value / d.target) * 100) : 0;
    const status =
      percent >= 100
        ? { label: __("Target reached"), colour: "#15803d", soft: "#dcfce7" }
        : {
            label: __("{0} to go", money(d.target - d.won_value, d.currency)),
            colour: "#1d4ed8",
            soft: "#dbeafe",
          };
    const m = d.money;
    return {
      ...d,
      colour,
      percent,
      // no target: a full arc once anything is won
      fill: d.target ? Math.min(percent, 100) : d.won_value > 0 ? 100 : 0,
      status,
      money: m
        ? [
            {
              label: __("Advances"),
              value: money(m.advances, d.currency),
              ...MONEY_LOOK.in,
            },
            {
              label: __("To collect"),
              value: money(m.to_collect, d.currency),
              ...MONEY_LOOK.due,
            },
            {
              label: __("Overdue"),
              value: money(m.overdue, d.currency),
              ...MONEY_LOOK.late,
            },
          ]
        : [],
      moneyNote: m
        ? ""
        : __(
            "Money shows once this division's ERP site has the latest TBO Smart."
          ),
      activity: [
        { label: __("new leads"), value: count(d.new) },
        { label: __("calls"), value: count(d.calls) },
        { label: __("contacted"), value: count(d.contacted) },
        { label: __("won"), value: count(d.won) },
        {
          label: __("follow-ups overdue"),
          value: count(d.follow_ups_overdue),
          danger: d.follow_ups_overdue > 0,
        },
      ],
    };
  })
);

const people = computed(() => sales.data?.top_people || []);
const MEDALS = [
  { background: "#fef3c7", color: "#b45309" },
  { background: "#e2e8f0", color: "#475569" },
  { background: "#ffedd5", color: "#c2410c" },
];
function medal(index: number) {
  return (
    MEDALS[index] || { background: "var(--surface-gray-2)", color: "inherit" }
  );
}
</script>
