<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-wrap items-baseline justify-between gap-2">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("1. Overall department performance") }}
      </h2>
      <p v-if="customer" class="text-p-sm text-ink-gray-6">
        {{ __("For the whole department, not only {0}", customer) }}
      </p>
    </div>

    <div class="grid grid-cols-1 gap-3 lg:grid-cols-[minmax(0,1fr)_320px]">
      <div
        class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4"
      >
        <StatTile
          v-for="tile in tiles"
          :key="tile.props.label"
          v-bind="tile.props"
          @click="
            tile.drill && emit('drill', { ...tile.drill, tile: tile.props })
          "
        />
      </div>

      <!-- the department score: the average of its parts, each shown -->
      <section
        class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
        :aria-labelledby="scoreId"
      >
        <h3
          :id="scoreId"
          class="text-[11px] font-bold uppercase tracking-[0.06em] text-ink-gray-7"
        >
          {{ __("Department performance score") }}
        </h3>
        <p class="flex items-baseline gap-1">
          <span
            class="font-mono text-4xl font-bold tabular-nums"
            :class="
              department.score == null
                ? 'text-ink-gray-5'
                : INK[scoreTone(department.score)]
            "
            >{{ department.score ?? "—" }}</span
          >
          <span class="text-sm text-ink-gray-6">/ 100</span>
        </p>
        <p class="text-xs text-ink-gray-6">
          {{ scoreChange }}
        </p>
        <ul class="flex flex-col gap-2.5">
          <li
            v-for="part in department.score_parts"
            :key="part.key"
            class="flex flex-col gap-1"
          >
            <span class="flex justify-between gap-2 text-sm">
              <span class="text-ink-gray-7">{{ part.label }}</span>
              <span class="font-medium tabular-nums text-ink-gray-9">{{
                pctText(part.value)
              }}</span>
            </span>
            <span
              class="block h-1.5 overflow-hidden rounded-full bg-surface-gray-2"
              aria-hidden="true"
            >
              <span
                class="block h-full rounded-full"
                :class="part.value == null ? '' : FILL[scoreTone(part.value)]"
                :style="{ width: `${part.value ?? 0}%` }"
              />
            </span>
          </li>
        </ul>
        <p class="mt-auto text-xs text-ink-gray-5">
          {{
            __(
              "The average of the parts that have numbers in this period. The delivery score counts a post on time as 100, late as 60, missed as 0, less 10 for each change the client asked for."
            )
          }}
        </p>
      </section>
    </div>
  </section>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import { FILL, INK } from "@/components/tone";
import { __ } from "@/translation";
import { computed, useId } from "vue";
import LucideBuilding2 from "~icons/lucide/building-2";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideClapperboard from "~icons/lucide/clapperboard";
import LucideClipboardList from "~icons/lucide/clipboard-list";
import LucideClock from "~icons/lucide/clock";
import LucideGauge from "~icons/lucide/gauge";
import LucideHourglass from "~icons/lucide/hourglass";
import LucideImage from "~icons/lucide/image";
import LucideMegaphone from "~icons/lucide/megaphone";
import LucideReceipt from "~icons/lucide/receipt";
import LucideUserPlus from "~icons/lucide/user-plus";
import LucideVideo from "~icons/lucide/video";
import LucideWallet from "~icons/lucide/wallet";
import { pctText, scoreTone } from "../../../performance/performanceMeta";
import {
  beforeText,
  countText,
  customPeriod,
  moneyText,
  type DepartmentNumbers,
  type DmReport,
  type DrillSpec,
  type Kind,
} from "../../dmReport";

const props = defineProps<{
  department: DmReport["department"];
  unavailable: DmReport["unavailable"];
  /** the client picked on the page; this section stays department-wide */
  customer?: string;
}>();
const emit = defineEmits<{ drill: [spec: DrillSpec] }>();

const headingId = useId();
const scoreId = useId();

const pct = (part: number, whole: number) =>
  whole ? Math.round((part * 100) / whole) : null;

/** "12 last month" (or "in the previous period"), with the arrow StatTile draws from
 * the sign. */
function change(
  key: keyof DepartmentNumbers | ((d: DepartmentNumbers) => number)
) {
  const read = (d: DepartmentNumbers) =>
    typeof key === "function" ? key(d) : (d[key] as number);
  const before = read(props.department.previous);
  return {
    delta: read(props.department) - before,
    deltaText: beforeText(countText(before)),
  };
}

function kindTile(kind: Kind, label: string, icon: unknown) {
  const { planned, delivered } = props.department.kinds[kind];
  return {
    label,
    value: countText(delivered),
    sub: __("Planned: {0}", countText(planned)),
    icon,
    iconTone: "success",
    meter: pct(delivered, planned),
    tone: "success",
    ...change((d) => d.kinds[kind].delivered),
    drill: { what: "posts", kind, title: label } as DrillSpec,
  };
}

const tiles = computed(() => {
  const d = props.department;
  const t = d.tasks;
  const list: ({ drill?: DrillSpec; label: string } & Record<
    string,
    unknown
  >)[] = [
    {
      label: __("Active clients"),
      drill: {
        what: "clients",
        by: "all",
        title: __("Active clients"),
      } as DrillSpec,
      value: countText(d.clients),
      sub: __("with work, ads, leads or Meta"),
      icon: LucideBuilding2,
      ...change("clients"),
    },
    {
      label: __("Active campaigns"),
      drill: { what: "campaigns", title: __("Active campaigns") } as DrillSpec,
      value: countText(d.campaigns),
      sub: __("named on posts or planned"),
      icon: LucideMegaphone,
      ...change("campaigns"),
    },
    {
      label: __("Tasks assigned"),
      drill: { what: "tasks", title: __("Tasks assigned") } as DrillSpec,
      value: countText(t.assigned),
      sub: __("due in this period"),
      icon: LucideClipboardList,
      ...change((x) => x.tasks.assigned),
    },
    {
      label: __("Tasks completed"),
      drill: {
        what: "tasks",
        state: "completed",
        title: __("Tasks completed"),
      } as DrillSpec,
      value: countText(t.completed),
      sub: __("{0} on time", countText(t.on_time)),
      icon: LucideCircleCheck,
      iconTone: "success",
      meter: t.completion_pct,
      tone: "success",
      ...change((x) => x.tasks.completed),
    },
    {
      label: __("Delayed tasks"),
      drill: {
        what: "tasks",
        state: "delayed",
        title: __("Delayed tasks"),
      } as DrillSpec,
      value: countText(t.delayed),
      sub: __("completed after their due date"),
      icon: LucideClock,
      iconTone: t.delayed ? "warning" : "neutral",
      ...change((x) => x.tasks.delayed),
    },
    {
      label: __("Pending tasks"),
      drill: {
        what: "tasks",
        state: "pending",
        title: __("Pending tasks"),
      } as DrillSpec,
      value: countText(t.pending),
      sub: __("not completed as the period ended"),
      icon: LucideHourglass,
      iconTone: "info",
      ...change((x) => x.tasks.pending),
    },
    {
      label: __("Overdue tasks"),
      drill: {
        what: "tasks",
        state: "overdue",
        title: __("Overdue tasks"),
      } as DrillSpec,
      value: countText(t.overdue),
      sub: __("past their due date"),
      icon: LucideCircleAlert,
      iconTone: t.overdue ? "danger" : "neutral",
      valueTone: t.overdue ? "danger" : "neutral",
      ...change((x) => x.tasks.overdue),
    },
    {
      label: __("Team productivity"),
      drill: { what: "tasks", title: __("Tasks assigned") } as DrillSpec,
      value: pctText(d.productivity_pct),
      sub: __("of the period's tasks completed"),
      icon: LucideGauge,
      meter: d.productivity_pct,
      tone:
        d.productivity_pct == null ? "neutral" : scoreTone(d.productivity_pct),
      delta:
        d.productivity_pct != null && d.previous.productivity_pct != null
          ? d.productivity_pct - d.previous.productivity_pct
          : null,
      deltaText: beforeText(pctText(d.previous.productivity_pct)),
    },
    kindTile("poster", __("Posters delivered"), LucideImage),
    kindTile("reel", __("Reels delivered"), LucideClapperboard),
    kindTile("video", __("Videos delivered"), LucideVideo),
    {
      label: __("Monthly ad spend"),
      drill: {
        what: "boosts",
        title: __("Boosts in this period"),
      } as DrillSpec,
      value: moneyText(d.ad_spend),
      sub: __("Meta boosts"),
      icon: LucideWallet,
      deltaText: beforeText(moneyText(d.previous.ad_spend)),
    },
    {
      label: __("Department expenses"),
      value: __("N/A"),
      sub: props.unavailable.expenses,
      icon: LucideReceipt,
    },
    {
      label: __("Leads generated"),
      drill: {
        what: "clients",
        by: "leads",
        title: __("Leads by client"),
      } as DrillSpec,
      value: countText(d.leads),
      sub: __("from Meta lead ads"),
      icon: LucideUserPlus,
      ...change("leads"),
    },
  ];
  return list.map(({ drill, ...rest }) => ({
    props: { ...rest, action: !!drill },
    drill,
  }));
});

const scoreChange = computed(() => {
  const now = props.department.score;
  const before = props.department.previous.score;
  const custom = customPeriod.value;
  if (before == null)
    return custom
      ? __("No score for the previous period")
      : __("No score last month");
  if (now == null) return beforeText(String(before));
  const diff = now - before;
  if (!diff)
    return custom
      ? __("Same as the previous period ({0})", String(before))
      : __("Same as last month ({0})", String(before));
  if (custom)
    return diff > 0
      ? __("Up {0} on the previous period ({1})", String(diff), String(before))
      : __(
          "Down {0} on the previous period ({1})",
          String(-diff),
          String(before)
        );
  return diff > 0
    ? __("Up {0} on last month ({1})", String(diff), String(before))
    : __("Down {0} on last month ({1})", String(-diff), String(before));
});
</script>
