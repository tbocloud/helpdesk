<template>
  <ReportSection
    :title="__('Project overview')"
    :note="
      __(
        'Status, due dates and payments as of today; tasks and hours as the range ended. The status cards add up to the total, the others can overlap. Click a card for the projects behind it.'
      )
    "
  >
    <div class="grid grid-cols-1 gap-3 lg:grid-cols-2">
      <section
        class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
        :aria-label="__('Projects by status')"
      >
        <h3 class="text-sm font-semibold text-ink-gray-9">
          {{ __("Projects by status") }}
        </h3>
        <div class="flex flex-wrap items-center gap-6">
          <svg
            viewBox="0 0 120 120"
            class="size-36 shrink-0"
            role="img"
            :aria-label="__('{0} projects', String(report.summary.total))"
          >
            <!-- a ring of pathLength 100, so a share is its own dash -->
            <circle
              v-for="slice in slices"
              :key="slice.state"
              cx="60"
              cy="60"
              r="44"
              fill="none"
              stroke-width="22"
              pathLength="100"
              :stroke="slice.color"
              :stroke-dasharray="`${slice.share} ${100 - slice.share}`"
              :stroke-dashoffset="-slice.from"
              transform="rotate(-90 60 60)"
            />
            <text
              x="60"
              y="67"
              text-anchor="middle"
              class="fill-current font-mono text-xl font-bold text-ink-gray-9"
            >
              {{ report.summary.total }}
            </text>
          </svg>
          <ul class="min-w-48 flex-1 divide-y divide-outline-gray-1 text-sm">
            <li v-for="slice in slices" :key="slice.state">
              <button
                type="button"
                aria-haspopup="dialog"
                class="flex w-full items-center gap-2 rounded py-2 text-left hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                @click="emit('drill', slice.state)"
              >
                <span
                  class="size-2.5 rounded-full"
                  :style="{ background: slice.color }"
                  aria-hidden="true"
                />
                <span class="flex-1 text-ink-gray-8">{{ slice.label }}</span>
                <span
                  class="font-mono font-semibold tabular-nums text-ink-gray-9"
                  >{{ slice.count }}</span
                >
                <span
                  class="w-10 text-right font-mono tabular-nums text-ink-gray-6"
                  >{{ Math.round(slice.share) }}%</span
                >
              </button>
            </li>
          </ul>
        </div>
      </section>
      <DelayedGrowth
        :points="report.delayed_growth"
        :count="report.summary.delayed"
      />
    </div>

    <div v-for="group in groups" :key="group.title" class="flex flex-col gap-2">
      <h3 class="text-sm font-semibold text-ink-gray-8">{{ group.title }}</h3>
      <div class="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
        <StatTile
          v-for="card in group.cards"
          :key="card.label"
          :label="card.label"
          :value="card.value"
          :sub="card.sub"
          :value-tone="card.tone ?? 'neutral'"
          :action="!!card.drill"
          class="[&>span:last-child]:justify-end"
          @click="card.drill && emit('drill', card.drill)"
        />
      </div>
    </div>
  </ReportSection>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import type { Tone } from "@/components/tone";
import { __ } from "@/translation";
import { computed } from "vue";
import DelayedGrowth from "./DelayedGrowth.vue";
import {
  hoursText,
  pctText,
  STATE,
  STATES,
  type ProjectReport,
  type State,
} from "./projectReport";
import { COLORS } from "./ReportBars.vue";
import ReportSection from "./ReportSection.vue";
import { STATE_COLORS } from "./projectCharts";

/** Which projects a card opens (ProjectReport.vue's DRILLS). */
export type SummaryDrill =
  | State
  | "total"
  | "due_7"
  | "due_30"
  | "late_30"
  | "late_over_30"
  | "no_end_date"
  | "done_still_open"
  | "attention"
  | "with_overdue_tasks"
  | "over_estimate"
  | "no_lead"
  | "under_amc"
  | "overdue_payments"
  | "with_tasks"
  | "with_pending_tasks"
  | "estimated"
  | "with_hours";

interface Card {
  label: string;
  value: string | number;
  sub?: string;
  tone?: Tone;
  drill?: SummaryDrill;
}

const props = defineProps<{ report: ProjectReport }>();
const emit = defineEmits<{ drill: [what: SummaryDrill] }>();

const slices = computed(() => {
  const s = props.report.summary;
  let from = 0;
  return STATES.filter((state) => s[state]).map((state) => {
    const share = (s[state] / s.total) * 100;
    from += share;
    return {
      state,
      label: STATE[state].label,
      count: s[state],
      share,
      from: from - share,
      color: STATE_COLORS[state] ?? COLORS.gray,
    };
  });
});

const groups = computed<{ title: string; cards: Card[] }[]>(() => {
  const s = props.report.summary;
  const paid = props.report.payments;
  const share = (n: number) =>
    s.total ? `${Math.round((n / s.total) * 100)}%` : "";
  // a colour only once there is something to act on
  const when = (n: number, tone: Tone): Tone => (n ? tone : "neutral");
  return [
    {
      title: __("Project status"),
      cards: [
        {
          label: __("Total projects"),
          value: s.total,
          sub: __("in the report period"),
          drill: "total",
        },
        {
          label: __("In progress"),
          value: s.active,
          sub: __("{0} · not past end date", share(s.active)),
          tone: when(s.active, "info"),
          drill: "active",
        },
        {
          label: __("Delayed"),
          value: s.delayed,
          sub: __("{0} · past the end date", share(s.delayed)),
          tone: when(s.delayed, "danger"),
          drill: "delayed",
        },
        {
          label: __("Not started"),
          value: s.pending,
          sub: __("{0} · no work logged yet", share(s.pending)),
          drill: "pending",
        },
        {
          label: __("On hold"),
          value: s.on_hold,
          sub: s.on_hold ? share(s.on_hold) : __("none at present"),
          tone: when(s.on_hold, "warning"),
          drill: "on_hold",
        },
        {
          label: __("Completed"),
          value: s.completed,
          sub: __("{0} · closed", share(s.completed)),
          tone: when(s.completed, "success"),
          drill: "completed",
        },
        ...(s.cancelled
          ? [
              {
                label: __("Cancelled"),
                value: s.cancelled,
                sub: share(s.cancelled),
                drill: "cancelled" as const,
              },
            ]
          : []),
      ],
    },
    {
      title: __("Due and delivery"),
      cards: [
        {
          label: __("Due in 7 days"),
          value: s.due_7,
          sub: __("open, end date is near"),
          tone: when(s.due_7, "warning"),
          drill: "due_7",
        },
        {
          label: __("Due in 8–30 days"),
          value: s.due_30,
          sub: __("open, end date coming up"),
          tone: when(s.due_30, "warning"),
          drill: "due_30",
        },
        {
          label: __("Late by 1–30 days"),
          value: s.late_30,
          sub: __("part of delayed"),
          tone: when(s.late_30, "danger"),
          drill: "late_30",
        },
        {
          label: __("Late by over 30 days"),
          value: s.late_over_30,
          sub: __("part of delayed"),
          tone: when(s.late_over_30, "danger"),
          drill: "late_over_30",
        },
        {
          label: __("No end date"),
          value: s.no_end_date,
          sub: __("date to be added"),
          drill: "no_end_date",
        },
        {
          label: __("Tasks done, still open"),
          value: s.done_still_open,
          sub: __("review and close"),
          tone: when(s.done_still_open, "success"),
          drill: "done_still_open",
        },
      ],
    },
    {
      title: __("Needs action"),
      cards: [
        {
          label: __("Need attention"),
          value: s.attention,
          sub: __("late, or well over hours"),
          tone: when(s.attention, "danger"),
          drill: "attention",
        },
        {
          label: __("With overdue tasks"),
          value: s.with_overdue_tasks,
          sub: __("projects"),
          tone: when(s.with_overdue_tasks, "danger"),
          drill: "with_overdue_tasks",
        },
        {
          label: __("Over estimated hours"),
          value: s.over_estimate,
          sub: __("of {0} with an estimate", String(s.estimated)),
          tone: when(s.over_estimate, "warning"),
          drill: "over_estimate",
        },
        {
          label: __("No project lead"),
          value: s.no_lead,
          sub: __("projects"),
          tone: when(s.no_lead, "warning"),
          drill: "no_lead",
        },
        {
          label: __("Under AMC"),
          value: s.under_amc,
          sub: s.active_amc
            ? __("{0} with a running contract", String(s.active_amc))
            : __("no contract running"),
          drill: "under_amc",
        },
        {
          label: __("Payment overdue"),
          value: paid.linked ? paid.overdue_projects : __("No data"),
          sub: paid.linked ? __("projects") : __("no amounts linked yet"),
          tone: when(paid.overdue_projects, "danger"),
          drill: paid.linked ? "overdue_payments" : undefined,
        },
      ],
    },
    {
      title: __("Tasks and hours"),
      cards: [
        {
          label: __("Total tasks"),
          value: s.tasks.total.toLocaleString(),
          sub: __("across all projects"),
          drill: "with_tasks",
        },
        {
          label: __("Completed tasks"),
          value: s.tasks.completed.toLocaleString(),
          sub: __(
            "{0} of all tasks",
            pctText(
              s.tasks.total
                ? Math.floor((s.tasks.completed / s.tasks.total) * 100)
                : null
            )
          ),
          tone: when(s.tasks.completed, "success"),
          drill: "with_tasks",
        },
        {
          label: __("Pending tasks"),
          value: s.tasks.pending.toLocaleString(),
          sub: __("overdue tasks included"),
          tone: when(s.tasks.pending, "warning"),
          drill: "with_pending_tasks",
        },
        {
          label: __("Overdue tasks"),
          value: s.tasks.overdue.toLocaleString(),
          sub: __("past the due date"),
          tone: when(s.tasks.overdue, "danger"),
          drill: "with_overdue_tasks",
        },
        {
          label: __("Estimated hours"),
          value: hoursText(s.estimated_hours),
          sub: __("on {0} projects", String(s.estimated)),
          drill: "estimated",
        },
        {
          label: __("Actual hours"),
          value: hoursText(s.actual_hours),
          sub: __("on all projects"),
          drill: "with_hours",
        },
      ],
    },
  ];
});
</script>
