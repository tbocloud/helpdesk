<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("At a glance") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "Leads by stage {0}; follow-ups overdue now; meetings, proposals, wins and losses in {1}. Point at a card to see what it counts, click it for the details.",
            stagesWhen(report),
            monthLabel(report.month)
          )
        }}
      </p>
      <p
        v-if="report.stages_asked && !report.stages_on"
        class="flex items-start gap-1.5 text-p-sm text-ink-gray-7"
      >
        <LucideInfo
          class="mt-0.5 size-4 shrink-0 text-info"
          aria-hidden="true"
        />
        {{
          __(
            "The ERP site can't count a past month's stages yet, so the stage figures are today's. Update TBO Smart there."
          )
        }}
      </p>
    </div>
    <div class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <StatTile
        v-for="{ details, ...tile } in tiles"
        :key="tile.label"
        v-bind="tile"
        action
        @click="opened = details"
      />
    </div>
    <SalesCardPanel :details="opened" @close="opened = null" />
  </section>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import { __ } from "@/translation";
import { computed, ref, useId } from "vue";
import LucideAlarmClock from "~icons/lucide/alarm-clock";
import LucideCalendarCheck from "~icons/lucide/calendar-check";
import LucideFileText from "~icons/lucide/file-text";
import LucideHeart from "~icons/lucide/heart";
import LucideInfo from "~icons/lucide/info";
import LucideTrendingUp from "~icons/lucide/trending-up";
import LucideTrophy from "~icons/lucide/trophy";
import LucideUsers from "~icons/lucide/users";
import LucideXCircle from "~icons/lucide/circle-x";
import SalesCardPanel from "./SalesCardPanel.vue";
import {
  leadsQuery,
  moneyText,
  monthLabel,
  stagesWhen,
  type CardDetails,
  type Previous,
  type SalesMoney,
  type SalesReport,
  type StageRow,
} from "./salesReport";

const props = defineProps<{
  report: SalesReport;
  /** one salesperson's leads; everyone's in the scope when not given */
  owner?: string;
}>();
const headingId = useId();
const opened = ref<CardDetails | null>(null);

const INTERESTED = "Positive / Interested";
const NO_LEADS = __("No leads.");

/** The leads a card counts, listed when it opens. */
function leadsNow(
  title: string,
  count: number,
  note: string,
  only: { metric?: string; stage?: string } = {}
): CardDetails {
  return {
    title,
    note,
    total: count.toLocaleString(),
    leads: leadsQuery(props.report, props.owner, only),
    empty: NO_LEADS,
  };
}

/** A past month's leads can't be listed (the Leads list is today's): their stages then. */
function stagesThen(
  title: string,
  count: number,
  keep: (row: StageRow) => boolean
): CardDetails {
  return {
    title,
    note: __(
      "The leads by stage {0}. The leads themselves can only be listed as they stand today.",
      stagesWhen(props.report)
    ),
    total: count.toLocaleString(),
    rows: props.report.pipeline.filter(keep).map((row) => ({
      key: row.stage,
      title: row.stage,
      value: row.count.toLocaleString(),
    })),
    empty: NO_LEADS,
  };
}

const ofAll = (count: number) => {
  const total = props.report.summary.total;
  return total
    ? __("{0}% of all leads", String(Math.round((count * 100) / total)))
    : __("no leads yet");
};

/** "₹1,47,000 invoiced · ₹50,000 paid"; an older ERP site sends no invoiced figure. */
function wonMoney(money: SalesMoney, currency: string) {
  const paid = __("{0} paid", moneyText(money.advances, currency));
  return money.invoiced == null
    ? paid
    : `${__("{0} invoiced", moneyText(money.invoiced, currency))} · ${paid}`;
}

/** "5 last month", with the arrow StatTile draws from the sign. */
function change(key: keyof Previous) {
  const before = props.report.previous?.[key];
  if (before == null) return { deltaText: __("this month") };
  return {
    delta: props.report.summary[key] - before,
    deltaText: __("{0} last month", String(before)),
  };
}

const tiles = computed(() => {
  const r = props.report;
  const s = r.summary;
  const when = stagesWhen(r);
  const month = monthLabel(r.month);
  // the Leads list is today's, so a past month's stage figures open their stages instead
  const now = !r.stages_on;
  return [
    {
      label: __("Total leads"),
      value: s.total.toLocaleString(),
      sub:
        r.kind === "employee" && r.employee
          ? __("assigned to {0}", r.employee_name)
          : __("in the lead database"),
      hint: __("Every lead owned {0}, in any stage.", when),
      icon: LucideUsers,
      details: now
        ? leadsNow(
            __("Total leads"),
            s.total,
            __("Every lead, in any stage, as it stands today.")
          )
        : stagesThen(__("Total leads"), s.total, () => true),
    },
    {
      label: __("Active pipeline"),
      value: s.active.toLocaleString(),
      sub: ofAll(s.active),
      hint: __(
        "Leads in a stage still being worked (Open or Ongoing) {0}. On Hold, won and lost leads are not counted.",
        when
      ),
      icon: LucideTrendingUp,
      details: now
        ? leadsNow(
            __("Active pipeline"),
            s.active,
            __("The leads still being worked, today."),
            { metric: "open" }
          )
        : stagesThen(__("Active pipeline"), s.active, (row) =>
            ["Open", "Ongoing"].includes(row.type)
          ),
    },
    {
      label: __("Interested"),
      value: s.interested.toLocaleString(),
      sub: ofAll(s.interested),
      hint: __(
        "Leads in Positive / Interested {0}, not everyone who became interested in the month.",
        when
      ),
      icon: LucideHeart,
      details: now
        ? leadsNow(
            __("Interested"),
            s.interested,
            __("The leads in Positive / Interested today."),
            { stage: INTERESTED }
          )
        : stagesThen(
            __("Interested"),
            s.interested,
            (row) => row.stage === INTERESTED
          ),
    },
    {
      label: __("Follow-ups overdue"),
      value: s.overdue.toLocaleString(),
      sub: s.overdue ? __("past their day, now") : __("all caught up"),
      hint: __(
        "Leads whose next follow-up day has passed, as of now, whichever month is picked."
      ),
      icon: LucideAlarmClock,
      iconTone: s.overdue ? ("danger" as const) : ("success" as const),
      details: leadsNow(
        __("Follow-ups overdue"),
        s.overdue,
        __("The leads past their follow-up day, now."),
        { metric: "overdue" }
      ),
    },
    {
      label: __("Meetings completed"),
      value: s.meetings.toLocaleString(),
      hint: __(
        "Meetings held in the month: a minutes of meeting submitted, or a lead moved to First, Second or Third Meeting Completed."
      ),
      icon: LucideCalendarCheck,
      details: leadsNow(
        __("Meetings completed"),
        s.meetings,
        __("The leads met in {0}, as they stand today.", month),
        { metric: "meetings" }
      ),
      ...change("meetings"),
    },
    {
      label: __("Proposals sent"),
      value: s.proposals.toLocaleString(),
      sub: __("of {0} meetings", String(s.meetings)),
      hint: __("Leads sent a proposal in the month, each counted once."),
      icon: LucideFileText,
      details: leadsNow(
        __("Proposals sent"),
        s.proposals,
        __("The leads sent a proposal in {0}, as they stand today.", month),
        { metric: "quotations" }
      ),
      ...change("proposals"),
    },
    {
      label: __("Won"),
      value: s.won.toLocaleString(),
      sub: r.money ? wonMoney(r.money, r.currency) : undefined,
      hint: __(
        "Leads that reached Closed – Won in the month. Below: what was invoiced and what was paid this month, never the won value typed at Closed – Won."
      ),
      icon: LucideTrophy,
      iconTone: "success" as const,
      details: leadsNow(__("Won"), s.won, __("The leads won in {0}.", month), {
        metric: "won",
      }),
      ...change("won"),
    },
    {
      label: __("Closed / lost"),
      value: s.lost_month.toLocaleString(),
      sub: __("{0} in a lost stage {1}", s.lost.toLocaleString(), when),
      hint: __(
        "Leads lost in the month, the ones the card opens. Below it, every lead in a lost stage {0}, such as Not Interested or Closed – Lost, whenever it was lost.",
        when
      ),
      icon: LucideXCircle,
      iconTone: "danger" as const,
      details: leadsNow(
        __("Closed / lost"),
        s.lost_month,
        __("The leads lost in {0}.", month),
        { metric: "lost" }
      ),
      ...change("lost_month"),
    },
  ];
});
</script>
