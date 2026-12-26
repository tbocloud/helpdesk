<template>
  <!-- the top row: the revenue (what was invoiced, never the won value) against the target,
       the top three by invoiced value, and the period's money in four small cards -->
  <div class="grid grid-cols-1 gap-4 lg:grid-cols-12">
    <!-- invoiced revenue against the month's target, as a half gauge -->
    <CcCard
      :class="personal ? 'lg:col-span-4' : 'lg:col-span-3'"
      accent="pink"
      :icon="LucideTarget"
      :to="moneyLink"
      :title="
        target ? __('Invoiced revenue vs target') : __('Invoiced revenue')
      "
    >
      <template v-if="target" #actions>
        <span
          class="cc-pill rounded-md px-1.5 py-0.5 text-xs font-bold tabular-nums"
          >{{ targetPercent }}%</span
        >
      </template>
      <div class="relative mx-auto w-full max-w-[15rem]">
        <svg
          viewBox="0 0 180 100"
          class="w-full"
          role="img"
          :aria-label="
            target
              ? __(
                  '{0} invoiced, {1}% of the {2} target',
                  fullAmount(amount, currency),
                  String(targetPercent),
                  fullAmount(target, currency)
                )
              : __('{0} invoiced', fullAmount(amount, currency))
          "
        >
          <path
            d="M 14 92 A 76 76 0 0 1 166 92"
            fill="none"
            style="stroke: var(--surface-gray-3, #e2e8f0)"
            stroke-width="14"
            stroke-linecap="round"
          />
          <!-- each salesperson's part of the invoiced revenue, in their own colour -->
          <template v-if="segments.length">
            <path
              v-for="seg in segments"
              :key="seg.key"
              d="M 14 92 A 76 76 0 0 1 166 92"
              fill="none"
              :stroke="seg.color"
              class="cc-arc"
              stroke-width="14"
              pathLength="100"
              :stroke-dasharray="`${seg.length} 100`"
              :stroke-dashoffset="-seg.start"
            />
          </template>
          <path
            v-else-if="fillPercent"
            d="M 14 92 A 76 76 0 0 1 166 92"
            fill="none"
            :stroke="fillColour"
            class="cc-arc"
            stroke-width="14"
            stroke-linecap="round"
            pathLength="100"
            :stroke-dasharray="`${fillPercent} 100`"
          />
        </svg>
        <div
          class="absolute inset-x-0 bottom-0 flex flex-col items-center"
          aria-hidden="true"
        >
          <span
            class="cc-ink cc-glow font-mono text-[22px] font-bold leading-none tabular-nums"
            :title="revenue == null ? undefined : fullAmount(revenue, currency)"
            >{{ revenue == null ? "—" : shortAmount(revenue, currency) }}</span
          >
          <span class="mt-1 text-[11px] text-ink-gray-6">{{
            target ? __("{0}% of target", String(targetPercent)) : periodWord
          }}</span>
        </div>
      </div>
      <!-- who the colours are: each salesperson's invoiced revenue and share -->
      <ul
        v-if="segments.length"
        class="flex flex-col gap-0.5"
        :aria-label="__('Invoiced revenue by salesperson')"
      >
        <li v-for="seg in segments" :key="seg.key">
          <component
            :is="seg.user ? 'button' : 'span'"
            :type="seg.user ? 'button' : undefined"
            class="flex w-full items-center gap-2 rounded px-1 py-0.5 text-left text-xs"
            :class="
              seg.user
                ? 'hover:bg-surface-gray-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight'
                : ''
            "
            @click="seg.user && emit('open', seg.user)"
          >
            <span
              class="size-2.5 shrink-0 rounded-sm"
              :style="{ background: seg.color }"
              aria-hidden="true"
            />
            <span class="min-w-0 flex-1 truncate text-ink-gray-8">{{
              seg.name
            }}</span>
            <span
              class="font-mono font-semibold tabular-nums text-ink-gray-9"
              :title="fullAmount(seg.value, currency)"
              >{{ shortAmount(seg.value, currency) }}</span
            >
            <span class="w-8 text-right tabular-nums text-ink-gray-6"
              >{{ seg.share }}%</span
            >
          </component>
        </li>
      </ul>
      <p
        v-if="revenue == null"
        class="cc-pill flex items-start gap-1.5 rounded-md px-2 py-1 text-[11px]"
        :style="accentStyle('amber')"
      >
        <LucideTriangleAlert class="mt-px size-3 shrink-0" aria-hidden="true" />
        {{
          moneyNote ||
          __("The ERP site doesn't count invoiced money yet, so it can't show.")
        }}
      </p>
      <!-- one person against their target: how they stand on the period's pace -->
      <p v-if="paceStatus" class="text-center">
        <span
          class="rounded-full px-2 py-0.5 text-[11px] font-semibold"
          :style="{ color: paceStatus.colour, background: paceStatus.soft }"
          >{{ paceStatus.label }}</span
        >
      </p>
      <!-- with a target: what it is, what is achieved and what is still to reach -->
      <dl v-if="target" class="grid grid-cols-3 gap-2 text-center text-xs">
        <div
          v-for="box in targetBoxes"
          :key="box.label"
          class="rounded-lg px-1 py-1.5"
          :style="{ background: box.soft }"
        >
          <dt :style="{ color: box.colour }">{{ box.label }}</dt>
          <dd
            class="font-mono text-sm font-bold tabular-nums"
            :style="{ color: box.colour }"
            :title="fullAmount(box.value, currency)"
          >
            {{ shortAmount(box.value, currency) }}
          </dd>
        </div>
      </dl>
      <dl v-else class="flex justify-between gap-3 text-xs">
        <div class="flex flex-col">
          <dt class="text-ink-gray-6">
            {{ target ? __("Still to target") : __("Deals won") }}
          </dt>
          <dd class="font-mono font-semibold tabular-nums text-ink-gray-9">
            {{
              target
                ? shortAmount(Math.max(target - amount, 0), currency)
                : wonCount
            }}
          </dd>
        </div>
        <div class="flex flex-col items-end">
          <!-- without a target: what was invoiced on the same days just before, said
               with its dates so the figure needs no guessing -->
          <dt
            class="text-right text-ink-gray-6"
            :title="
              target ? undefined : __('Invoiced on the same days just before')
            "
          >
            {{
              target
                ? __("Target")
                : previous?.range
                ? __("Invoiced {0}", previous.range)
                : __("Invoiced the period before")
            }}
          </dt>
          <dd class="font-mono font-semibold tabular-nums text-ink-gray-9">
            {{
              target
                ? shortAmount(target, currency)
                : previous?.value != null
                ? shortAmount(previous.value, currency)
                : "—"
            }}
          </dd>
        </div>
      </dl>
    </CcCard>

    <!-- the top three by invoiced value: first in the middle, raised, with the crown -->
    <CcCard
      v-if="!personal"
      class="lg:col-span-6"
      accent="amber"
      :icon="LucideTrophy"
      :title="__('Top revenue by salesperson')"
      :to="moneyLink"
    >
      <template #actions>
        <span class="cc-pill rounded-md px-2 py-0.5 text-xs font-semibold">{{
          __("Top 3 podium")
        }}</span>
      </template>
      <p
        v-if="!podium.length"
        class="flex flex-1 items-center justify-center py-8 text-sm text-ink-gray-6"
      >
        {{
          !showsPodium
            ? __("Pick everyone to see the podium.")
            : revenue == null
            ? moneyNote || __("The ERP site doesn't count invoiced money yet.")
            : __("Nothing invoiced yet in this period.")
        }}
      </p>
      <ol
        v-else
        class="grid flex-1 grid-cols-3 items-end gap-2 pt-2"
        :aria-label="__('Top revenue by salesperson')"
      >
        <li
          v-for="spot in spots"
          :key="spot.place"
          class="min-w-0"
          :style="{ order: spot.order }"
        >
          <button
            v-if="spot.entry"
            type="button"
            class="relative z-[1] flex w-full min-w-0 flex-col items-center gap-1 rounded-xl px-1 py-2 hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
            :class="spot.place === 1 ? '' : 'mt-6'"
            :aria-label="
              __(
                'Place {0}: {1}, {2} invoiced, {3} deals won',
                String(spot.entry.rank),
                spot.entry.full_name,
                fullAmount(spot.entry.invoiced, currency),
                String(spot.entry.won)
              )
            "
            @click="emit('open', spot.entry.user)"
          >
            <span
              class="flex flex-col items-center"
              :style="accentStyle(spot.accent)"
              aria-hidden="true"
            >
              <LucideCrown
                v-if="spot.place === 1"
                class="cc-ink mb-0.5 size-6 fill-current"
              />
              <span
                v-else
                class="cc-pill mb-1 rounded-md px-1.5 text-[11px] font-bold"
                >#{{ spot.entry.rank }}</span
              >
              <span class="relative">
                <PersonAvatar
                  :name="spot.entry.full_name"
                  size="xl"
                  class="ring-[3px] ring-[color:var(--accent)]"
                  :class="spot.place === 1 ? 'scale-110' : ''"
                />
                <span
                  v-if="spot.place === 1"
                  class="cc-fill absolute -bottom-1 -right-2 rounded-md px-1 text-[10px] font-bold text-white"
                  >#1</span
                >
              </span>
            </span>
            <span
              class="mt-2 w-full truncate text-center text-sm font-semibold text-ink-gray-9"
              aria-hidden="true"
              >{{ spot.entry.full_name }}</span
            >
            <span
              class="cc-ink font-mono text-base font-bold tabular-nums"
              :style="accentStyle('green')"
              aria-hidden="true"
              >{{ shortAmount(spot.entry.invoiced, currency) }}</span
            >
            <span class="text-[11px] text-ink-gray-6" aria-hidden="true">{{
              spot.entry.won === 1
                ? __("1 deal won")
                : __("{0} deals won", String(spot.entry.won))
            }}</span>
          </button>
          <span
            v-else
            class="mx-auto block size-14 rounded-full border border-dashed border-outline-gray-3"
            aria-hidden="true"
          />
        </li>
      </ol>
    </CcCard>

    <!-- the period's money in four small cards -->
    <div
      class="grid grid-cols-2 content-start gap-4"
      :class="personal ? 'lg:col-span-4' : 'lg:col-span-3'"
    >
      <component
        :is="mini.to ? RouterLink : 'div'"
        v-for="mini in minis"
        :key="mini.label"
        v-bind="mini.to ? { to: mini.to } : {}"
        class="cc-card flex min-w-0 flex-col gap-1 p-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
        :style="accentStyle(mini.accent)"
      >
        <span
          class="flex items-center gap-1 text-[10px] font-bold uppercase tracking-[0.06em] text-ink-gray-7"
        >
          <component
            :is="mini.icon"
            class="cc-ink size-3.5 shrink-0"
            aria-hidden="true"
          />
          <span class="truncate">{{ mini.label }}</span>
        </span>
        <span
          class="cc-ink cc-glow truncate font-mono text-lg font-bold tabular-nums"
          :title="mini.title"
          >{{ mini.value }}</span
        >
        <span
          v-if="mini.change"
          class="cc-ink inline-flex items-center gap-0.5 text-[11px] font-medium tabular-nums"
          :style="accentStyle(mini.change.up ? 'green' : 'red')"
        >
          <component
            :is="mini.change.up ? LucideArrowUp : LucideArrowDown"
            class="size-3 shrink-0"
            aria-hidden="true"
          />
          {{ mini.change.text }}
        </span>
        <span v-else-if="mini.sub" class="text-[11px] text-ink-gray-6">{{
          mini.sub
        }}</span>
      </component>
      <p v-if="moneyNote" class="col-span-2 text-xs text-ink-gray-6">
        {{ moneyNote }}
      </p>
    </div>
    <!-- a salesperson's own: the third card of the row, given by the page -->
    <div v-if="personal && $slots.side" class="flex min-w-0 lg:col-span-4">
      <slot name="side" />
    </div>
  </div>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { fullAmount, shortAmount } from "@/pages/leads/business/businessFormat";
import { __ } from "@/translation";
import { computed, type Component } from "vue";
import { RouterLink, type RouteLocationRaw } from "vue-router";
import LucideArrowDown from "~icons/lucide/arrow-down";
import LucideArrowUp from "~icons/lucide/arrow-up";
import LucideCalendar from "~icons/lucide/calendar";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideCrown from "~icons/lucide/crown";
import LucideTarget from "~icons/lucide/target";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import LucideTrophy from "~icons/lucide/trophy";
import LucideWallet from "~icons/lucide/wallet";
import CcCard from "./CcCard.vue";
import { accentStyle, percent, type Accent } from "./salesDashboard";

export interface PodiumPerson {
  user: string;
  full_name: string;
  won: number;
  /** Sales Invoices posted in the period on their leads */
  invoiced: number;
  /** 1, 2, 2, 4: people level share a place */
  rank: number;
}

const props = defineProps<{
  currency: string;
  /** "This month", "Today"… */
  periodLabel: string;
  /** the period in a sentence: "this month", "in October 2026" */
  periodWord: string;
  /** what was invoiced in the period; null when it isn't counted (`moneyNote` says why) */
  revenue: number | null;
  wonCount: number;
  /** the same days of the period before: invoiced (null: not counted) and deals won */
  previous: { value: number | null; won: number; range?: string } | null;
  /** the month's invoiced value target; null outside the month view or without targets */
  target: number | null;
  /** collected and still to collect; null when the ERP site didn't count it */
  money: { advances: number; to_collect: number } | null;
  /** why the money is missing, when it is */
  moneyNote: string;
  /** everyone ranked, first first */
  podium: PodiumPerson[];
  /** false with one person picked: there is no podium to show */
  showsPodium: boolean;
  /** the won leads behind the deals won */
  wonLink: RouteLocationRaw;
  /** the payments behind collected and still to collect */
  moneyLink: RouteLocationRaw;
  /** a salesperson's own dashboard: no podium, the gauge and the money cards share the row */
  personal?: boolean;
  /** how far through the target's months today is (0-100): one person's gauge turns
   *  amber when behind it, blue on it, green once the target is reached */
  pace?: number | null;
}>();
const emit = defineEmits<{ open: [user: string] }>();

const amount = computed(() => props.revenue ?? 0);
const targetPercent = computed(() =>
  props.target ? percent(amount.value, props.target) : 0
);
const gaugePercent = computed(() =>
  props.target ? Math.min(targetPercent.value, 100) : 0
);

// the gauge split by salesperson (the team's view): the top five in their own colours, the rest
// together; against the target when there is one, else the whole arc is the period's revenue
const PERSON_COLOURS = ["#2563eb", "#ea580c", "#7c3aed", "#0d9488", "#db2777"];
const OTHERS_COLOUR = "#94a3b8";
const segments = computed(() => {
  const earners = props.showsPodium
    ? props.podium.filter((p) => p.invoiced > 0)
    : [];
  const total = earners.reduce((sum, p) => sum + p.invoiced, 0);
  if (!total) return [];
  const top = earners.slice(0, PERSON_COLOURS.length);
  const rest = earners.slice(PERSON_COLOURS.length);
  const parts = top.map((p, i) => ({
    key: p.user,
    user: p.user as string | null,
    name: p.full_name,
    value: p.invoiced,
    color: PERSON_COLOURS[i],
  }));
  if (rest.length)
    parts.push({
      key: "others",
      user: null,
      name: __("Others ({0})", String(rest.length)),
      value: rest.reduce((sum, p) => sum + p.invoiced, 0),
      color: OTHERS_COLOUR,
    });
  // how much of the arc the invoiced revenue fills: its share of the target, else all of it
  const filled = props.target ? Math.min(gaugePercent.value, 100) : 100;
  let start = 0;
  return parts.map((part) => {
    const length = (part.value / total) * filled;
    const seg = {
      ...part,
      share: Math.round((part.value / total) * 100),
      start,
      // a hair's gap between two people's parts
      length: Math.max(length - 0.6, 0.4),
    };
    start += length;
    return seg;
  });
});

// Target, Achieved and Balance under the gauge
const targetBoxes = computed(() =>
  props.target
    ? [
        {
          label: __("Target"),
          value: props.target,
          colour: "#1d4ed8",
          soft: "#dbeafe",
        },
        {
          label: __("Achieved"),
          value: amount.value,
          colour: "#15803d",
          soft: "#dcfce7",
        },
        {
          label: __("Balance"),
          value: Math.max(props.target - amount.value, 0),
          colour: "#b45309",
          soft: "#fef3c7",
        },
      ]
    : []
);
// one person (no split by salesperson) against a target: reached, on pace or behind
const paceStatus = computed(() => {
  if (!props.target || segments.value.length) return null;
  if (targetPercent.value >= 100)
    return { label: __("Target reached"), colour: "#15803d", soft: "#dcfce7" };
  if (props.pace != null && targetPercent.value < props.pace)
    return { label: __("Behind pace"), colour: "#b45309", soft: "#fef3c7" };
  return { label: __("On pace"), colour: "#1d4ed8", soft: "#dbeafe" };
});
const fillColour = computed(() => paceStatus.value?.colour || "var(--accent)");

// one colour for the whole: the target's share, else (a salesperson's own) all of the arc
const fillPercent = computed(() =>
  props.target
    ? gaugePercent.value
    : props.personal && amount.value > 0
    ? 100
    : 0
);

const SPOTS: { place: number; order: number; accent: Accent }[] = [
  { place: 1, order: 2, accent: "amber" },
  { place: 2, order: 1, accent: "blue" },
  { place: 3, order: 3, accent: "orange" },
];
const spots = computed(() =>
  SPOTS.map((spot) => ({
    ...spot,
    entry: props.podium[spot.place - 1] ?? null,
  }))
);

// against the same days before: the sign and the share, never colour alone
function changeOf(now: number, before: number | undefined, money: boolean) {
  if (before == null || now === before) return null;
  const up = now > before;
  const shown = money
    ? shortAmount(before, props.currency)
    : before.toLocaleString();
  const text = before
    ? __(
        "{0}{1}% vs {2}",
        up ? "+" : "",
        String(Math.round(((now - before) / before) * 100)),
        shown
      )
    : __("vs {0} before", shown);
  return { up, text };
}

const minis = computed(() => {
  const c = props.currency;
  const before = props.previous;
  const list: {
    label: string;
    value: string;
    title?: string;
    sub?: string;
    accent: Accent;
    icon: Component;
    change?: { up: boolean; text: string } | null;
    to?: RouteLocationRaw;
  }[] = [
    {
      label: props.periodLabel,
      value: props.revenue == null ? "—" : shortAmount(props.revenue, c),
      title: props.revenue == null ? undefined : fullAmount(props.revenue, c),
      accent: "blue",
      icon: LucideCalendar,
      change:
        props.revenue == null
          ? null
          : changeOf(props.revenue, before?.value ?? undefined, true),
      sub: __("invoiced"),
      to: props.moneyLink,
    },
    {
      label: __("Total won"),
      value: __("{0} deals", String(props.wonCount)),
      accent: "orange",
      icon: LucideTrophy,
      change: changeOf(props.wonCount, before?.won, false),
      sub: before ? __("same as before") : undefined,
      to: props.wonLink,
    },
  ];
  if (props.money)
    list.push(
      {
        label: __("Collected"),
        value: shortAmount(props.money.advances, c),
        title: fullAmount(props.money.advances, c),
        accent: "cyan",
        icon: LucideCircleCheck,
        sub: __("received in the period"),
        to: props.moneyLink,
      },
      {
        label: __("To collect"),
        value: shortAmount(props.money.to_collect, c),
        title: fullAmount(props.money.to_collect, c),
        accent: "red",
        icon: LucideWallet,
        sub: __("outstanding now"),
        to: props.moneyLink,
      }
    );
  return list;
});
</script>
