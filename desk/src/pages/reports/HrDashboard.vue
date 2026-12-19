<template>
  <div class="flex h-full flex-col">
    <LayoutHeader :title="__('HR dashboard')" />

    <div class="relative min-h-0 flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <div
          v-if="dashboard.error"
          class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-[13px] text-danger"
          role="alert"
        >
          {{
            errorText(dashboard.error, __("Couldn't load the HR dashboard."))
          }}
          <Button size="sm" :label="__('Retry')" @click="dashboard.reload()" />
        </div>

        <HrHero
          v-if="dash"
          :date-line="dateLine"
          :chips="chips"
          :refreshing="refreshing"
          @refresh="refresh"
        />
        <div
          v-else-if="!dashboard.error"
          class="h-56 animate-pulse rounded-xl bg-surface-gray-3"
          aria-busy="true"
          :aria-label="__('Loading')"
        />

        <p
          v-if="dash && !dash.erp.available"
          class="flex items-start gap-2 rounded-xl bg-info-soft px-4 py-3 text-p-sm text-info"
          role="status"
        >
          <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {{
            __(
              "Leave, timesheets and scores are the hub's. Employees, departments, joining dates and leave balances come from the ERP site, which didn't answer: {0}",
              dash.erp.reason ?? ""
            )
          }}
        </p>

        <div class="grid grid-cols-[repeat(auto-fit,minmax(160px,1fr))] gap-4">
          <StatTile v-for="tile in tiles" :key="tile.label" v-bind="tile" />
        </div>

        <HrJourney />

        <section
          v-for="phase in PHASES"
          :key="phase.key"
          class="flex flex-col gap-3"
          :aria-labelledby="`hr-phase-${phase.key}`"
        >
          <div
            class="mt-2 flex flex-wrap items-center gap-3"
            :style="{ '--accent': `var(--cc-${phase.accent})` }"
          >
            <h2
              :id="`hr-phase-${phase.key}`"
              class="cc-fill rounded-full px-3 py-1 text-xs font-bold uppercase tracking-[0.08em] text-[color:var(--cc-card)]"
            >
              {{ phase.label }}
            </h2>
            <p class="text-sm text-ink-gray-6">{{ phase.description }}</p>
          </div>
          <div class="grid grid-cols-1 gap-4" :class="GRID[phase.key]">
            <HrStepCard
              v-for="step in STEPS.filter((s) => s.phase === phase.key)"
              :key="step.key"
              :step="step"
              :ctx="ctx"
              :wide="phase.key === 'hire'"
              @retry="step.part && resources[step.part].reload()"
            />
          </div>
        </section>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import StatTile from "@/components/StatTile.vue";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, dayjs } from "frappe-ui";
import { computed } from "vue";
import LucideBriefcaseBusiness from "~icons/lucide/briefcase-business";
import LucideCalendarCheck from "~icons/lucide/calendar-check";
import LucideCheck from "~icons/lucide/check";
import LucideClock from "~icons/lucide/clock";
import LucideInfo from "~icons/lucide/info";
import LucidePlane from "~icons/lucide/plane";
import LucideUsers from "~icons/lucide/users";
import HrHero from "./hr-dashboard/HrHero.vue";
import HrJourney from "./hr-dashboard/HrJourney.vue";
import HrStepCard from "./hr-dashboard/HrStepCard.vue";
import type {
  HeroChip,
  LeaveRequests,
  Recruitment,
} from "./hr-dashboard/hrDashboard";
import { hrStepRoute } from "./hr-dashboard/hrStepRoutes";
import {
  atWork,
  PHASES,
  STEP_PARTS,
  STEPS,
  type PhaseKey,
  type StepContext,
} from "./hr-dashboard/hrSteps";
import { useHrData } from "./hr-dashboard/useHrData";

// the phases' cards side by side, as many as fit
const GRID: Record<PhaseKey, string> = {
  hire: "lg:grid-cols-2",
  work: "md:grid-cols-2 2xl:grid-cols-4",
  grow: "md:grid-cols-2 xl:grid-cols-3",
  exit: "md:grid-cols-2 xl:grid-cols-3",
};

const auth = useAuthStore();
const { dashboard, dash, resources, state, refresh, refreshing } =
  useHrData(STEP_PARTS);
const ctx = computed<StepContext>(() => ({
  dash: dash.value,
  parts: state.value,
}));

/** A part's data once it answered (not an error, not missing). */
function answered<T>(part: string) {
  const d = state.value[part]?.data;
  return d && !d.error && !d.missing ? (d as T) : null;
}

const dateLine = computed(() => {
  const day = dayjs(dash.value?.today).format("dddd, D MMMM YYYY");
  if (!auth.divisions.length) return day;
  const division = auth.divisions.find((d) => d.name === auth.activeDivision);
  return `${day} · ${division?.division_name ?? __("All divisions")}`;
});

const waiting = computed(
  () => answered<LeaveRequests>("leave_requests")?.rows.length ?? null
);

const chips = computed<HeroChip[]>(() => {
  const d = dash.value;
  if (!d) return [];
  const t = d.today_status;
  const anniversaries = d.anniversaries.rows.length;
  const out: HeroChip[] = [
    {
      count: atWork(d) ?? 0,
      text: __("people at work today"),
      to: { name: hrStepRoute("attendance") },
    },
  ];
  if (waiting.value)
    out.push({
      count: waiting.value,
      text:
        waiting.value === 1
          ? __("leave request to approve")
          : __("leave requests to approve"),
      to: { name: hrStepRoute("leave") },
      attention: true,
    });
  if (d.working_day && t.not_logged)
    out.push({
      count: t.not_logged,
      text: __("timesheets not logged"),
      to: { name: hrStepRoute("timesheets") },
    });
  if (anniversaries)
    out.push({
      count: anniversaries,
      text:
        anniversaries === 1
          ? __("work anniversary coming up")
          : __("work anniversaries coming up"),
      to: { name: hrStepRoute("employees") },
    });
  return out;
});

const pct = (part: number, whole: number) =>
  whole ? Math.round((part * 100) / whole) : 0;

const tiles = computed(() => {
  const d = dash.value;
  const t = d?.today_status;
  const listed = t ? t.logged + t.not_logged + t.half_day + t.on_leave : 0;
  const present = atWork(d) ?? 0;
  const sheets = t ? t.logged + t.not_logged : 0;
  const r = answered<Recruitment>("recruitment")?.totals;
  const loading = !d;
  return [
    {
      label: __("Open roles"),
      value: r ? r.openings : "—",
      loading: !r && !!state.value.recruitment?.loading,
      sub: r
        ? __(
            "{0} vacancies, {1} applicants",
            String(r.vacancies),
            String(r.applicants)
          )
        : __("From HRMS"),
      icon: LucideBriefcaseBusiness,
      hint: __(
        "Job Openings that are open on the ERP site, with their planned vacancies."
      ),
      to: { name: hrStepRoute("recruitment") },
    },
    {
      label: __("Employees"),
      value: d?.headcount ?? "—",
      loading,
      sub:
        d?.erp.employees_from === "erp"
          ? __("Active, on the ERP site")
          : __("Active agents"),
      icon: LucideUsers,
      hint: __(
        "Active Employee records on the ERP site, else the hub's active agents."
      ),
      to: { name: hrStepRoute("employees") },
    },
    {
      label: __("Present today"),
      value: `${present} / ${listed}`,
      loading,
      meter: pct(present, listed),
      tone: "success" as const,
      sub: d?.working_day
        ? __("{0}% of headcount", String(pct(present, listed)))
        : __("A day off"),
      icon: LucideCheck,
      iconTone: "success" as const,
      hint: __(
        "Everyone listed who signed in to the hub today and isn't on leave all day."
      ),
      // the Today card, with who is present and who isn't
      to: { name: hrStepRoute("attendance"), query: { show: "card:presence" } },
    },
    {
      label: __("On leave today"),
      value: t ? t.on_leave + t.half_day : "—",
      loading,
      sub: t?.half_day
        ? __("{0} on a half day", String(t.half_day))
        : t?.on_leave
        ? __("Back on the next working day")
        : __("Everyone is in today"),
      icon: LucidePlane,
      iconTone: "info" as const,
      hint: __(
        "Approved leave covering today (synced from the ERP site every hour)."
      ),
      to: { name: hrStepRoute("leave") },
    },
    {
      label: __("Leave to approve"),
      value: waiting.value ?? "—",
      loading: waiting.value == null && !!state.value.leave_requests?.loading,
      sub: __("Waiting for approval on the ERP site"),
      icon: LucideClock,
      iconTone: (waiting.value ? "warning" : "neutral") as
        | "warning"
        | "neutral",
      hint: __("Leave Applications still open on the ERP site."),
      to: { name: hrStepRoute("leave") },
    },
    {
      label: __("Timesheets logged"),
      value: t ? `${t.logged} / ${sheets}` : "—",
      loading,
      meter: pct(t?.logged ?? 0, sheets),
      tone: "info" as const,
      sub: __("{0}% logged so far today", String(pct(t?.logged ?? 0, sheets))),
      icon: LucideCalendarCheck,
      iconTone: "info" as const,
      hint: __("People at work today who have logged time today."),
      to: { name: hrStepRoute("timesheets") },
    },
  ];
});
</script>
