<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("1. Overall project summary") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "Every project's status as of today; its tasks and hours as the range ended. Delayed: open and past its expected end date. Not started: open with no task done and no time logged yet."
          )
        }}
      </p>
    </div>
    <div
      class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 2xl:grid-cols-6"
    >
      <StatTile
        v-for="tile in tiles"
        :key="tile.key"
        v-bind="tile.props"
        action
        @click="emit('drill', tile.key)"
      />
    </div>
  </section>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import { __ } from "@/translation";
import { computed, useId } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideCirclePause from "~icons/lucide/circle-pause";
import LucideCircleSlash from "~icons/lucide/circle-slash";
import LucideClock from "~icons/lucide/clock";
import LucideFolderKanban from "~icons/lucide/folder-kanban";
import LucideHourglass from "~icons/lucide/hourglass";
import LucidePlay from "~icons/lucide/play";
import LucideReceipt from "~icons/lucide/receipt";
import LucideShieldCheck from "~icons/lucide/shield-check";
import LucideShieldX from "~icons/lucide/shield-x";
import LucideTimer from "~icons/lucide/timer";
import { STATE, type ProjectReport, type State } from "./projectReport";

export type SummaryDrill =
  | State
  | "total"
  | "attention"
  | "over_estimate"
  | "overdue_payments"
  | "under_amc"
  | "amc_expired";

const props = defineProps<{ report: ProjectReport }>();
const emit = defineEmits<{ drill: [what: SummaryDrill] }>();
const headingId = useId();

const tiles = computed(() => {
  const s = props.report.summary;
  const tile = (
    key: SummaryDrill,
    label: string,
    value: number,
    icon: unknown,
    extra: Record<string, unknown> = {}
  ) => ({ key, props: { label, value, icon, ...extra } });
  return [
    tile("total", __("Total projects"), s.total, LucideFolderKanban),
    tile("active", STATE.active.label, s.active, LucidePlay),
    tile("pending", STATE.pending.label, s.pending, LucideHourglass),
    tile("delayed", STATE.delayed.label, s.delayed, LucideClock, {
      iconTone: s.delayed ? "danger" : "neutral",
      valueTone: s.delayed ? "danger" : "neutral",
    }),
    tile("on_hold", STATE.on_hold.label, s.on_hold, LucideCirclePause),
    tile("completed", STATE.completed.label, s.completed, LucideCircleCheck, {
      iconTone: "success",
    }),
    tile("cancelled", STATE.cancelled.label, s.cancelled, LucideCircleSlash),
    tile("attention", __("Need attention"), s.attention, LucideCircleAlert, {
      iconTone: s.attention ? "danger" : "neutral",
      valueTone: s.attention ? "danger" : "neutral",
      sub: __("open projects with a risk"),
    }),
    tile("over_estimate", __("Over estimate"), s.over_estimate, LucideTimer, {
      iconTone: "info",
      sub: __("more hours than estimated"),
    }),
    tile(
      "overdue_payments",
      __("Overdue payments"),
      s.overdue_payments,
      LucideReceipt,
      {
        iconTone: s.overdue_payments ? "danger" : "neutral",
        sub: props.report.erp.available
          ? __("projects with an overdue invoice")
          : __("needs the ERP site"),
      }
    ),
    tile("under_amc", __("Under AMC"), s.under_amc, LucideShieldCheck, {
      sub: __("with an AMC running"),
    }),
    tile("amc_expired", __("AMC expired"), s.amc_expired, LucideShieldX, {
      iconTone: s.amc_expired ? "danger" : "neutral",
      valueTone: s.amc_expired ? "danger" : "neutral",
      sub: __("to renew with the client"),
    }),
  ];
});
</script>
