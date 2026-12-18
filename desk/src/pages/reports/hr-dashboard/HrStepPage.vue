<template>
  <!-- one step of the employee journey (docs/hr-dashboard.md): its figures and chart, its
       detail card where the dashboard had one, and the ERP records behind it -->
  <div class="flex h-full flex-col">
    <LayoutHeader :title="def.label" :subtitle="subtitle">
      <template #right-header>
        <Button
          size="md"
          variant="ghost"
          :label="__('Refresh')"
          :tooltip="__('Read this step again, from the hub and the ERP site')"
          :loading="refreshing"
          @click="refresh"
        >
          <template #icon
            ><LucideRefreshCw class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
        <Button
          size="md"
          :label="__('HR dashboard')"
          :route="{ name: 'HrDashboard' }"
        >
          <template #prefix
            ><LucideLayoutDashboard class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
      </template>
    </LayoutHeader>

    <div class="relative min-h-0 flex-1 overflow-y-auto">
      <div
        class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8"
        :style="{ '--accent': `var(--cc-${phase.accent})` }"
      >
        <div
          v-if="dashboard.error"
          class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-[13px] text-danger"
          role="alert"
        >
          {{ errorText(dashboard.error, __("Couldn't load today's HR.")) }}
          <Button size="sm" :label="__('Retry')" @click="dashboard.reload()" />
        </div>

        <div class="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-4">
          <StatTile
            v-for="figure in figures"
            :key="figure.label"
            :label="figure.label"
            :value="figure.value ?? '—'"
            :loading="loading"
            :style="{ '--accent': `var(--cc-${phase.accent})` }"
          />
        </div>

        <!-- the step's ERP part can't be read: why, once, for the whole page -->
        <HrPartState
          v-if="partState && !answered && def.tables"
          :loading="partState.loading"
          :error="partState.error"
          :data="partState.data"
          @retry="reloadPart"
        />

        <section
          class="rounded-xl border border-outline-gray-2 bg-surface-base p-4"
          :style="{ '--accent': `var(--cc-${phase.accent})` }"
          :aria-label="chart.title"
        >
          <HrMiniChart :chart="chart" tall />
        </section>

        <template v-if="step === 'recruitment'">
          <HrRecruitmentCard :part="part" @retry="reloadPart" />
        </template>
        <template v-else-if="step === 'attendance' && dash">
          <HrTodayCard
            :status="dash.today_status"
            :today="dash.today"
            :working-day="dash.working_day"
          />
        </template>
        <template v-else-if="step === 'leave' && dash">
          <HrLeaveCard
            :leave="dash.leave"
            :requests="part"
            @retry="reloadPart"
          />
        </template>
        <template v-else-if="step === 'timesheets' && dash">
          <HrDepartmentsCard :departments="dash.departments" />
        </template>
        <template v-else-if="step === 'performance' && dash">
          <HrPerformanceCard
            :performance="dash.performance"
            :appraisals="part"
            @retry="reloadPart"
          />
        </template>
        <template v-else-if="step === 'payroll'">
          <HrPayrollCard :part="part" @retry="reloadPart" />
        </template>
        <template v-else-if="step === 'employees' && answered?.anniversaries">
          <HrAnniversariesCard
            :anniversaries="answered.anniversaries"
            :hr-people="answered.hr_people ?? 0"
          />
        </template>

        <template v-if="answered">
          <HrRecordsTable
            v-for="table in def.tables ?? []"
            :key="table.key"
            :table="table"
            :rows="answered.rows?.[table.key] ?? []"
            :accent="phase.accent"
            :erp-url="answered.erp_url"
          />
        </template>

        <p class="text-xs leading-relaxed text-ink-gray-6">
          <span class="font-bold uppercase tracking-[0.08em] text-ink-gray-7">{{
            def.module
          }}</span>
          · {{ def.doctypes.join(", ") }}.
          <template v-if="def.part">{{
            __(
              "Read only: records are created and approved on the ERP site, where each opens."
            )
          }}</template>
        </p>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import StatTile from "@/components/StatTile.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button } from "frappe-ui";
import { computed } from "vue";
import LucideLayoutDashboard from "~icons/lucide/layout-dashboard";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import HrAnniversariesCard from "./HrAnniversariesCard.vue";
import HrDepartmentsCard from "./HrDepartmentsCard.vue";
import HrLeaveCard from "./HrLeaveCard.vue";
import HrMiniChart from "./HrMiniChart.vue";
import HrPartState from "./HrPartState.vue";
import HrPayrollCard from "./HrPayrollCard.vue";
import HrPerformanceCard from "./HrPerformanceCard.vue";
import HrRecordsTable from "./HrRecordsTable.vue";
import HrRecruitmentCard from "./HrRecruitmentCard.vue";
import HrTodayCard from "./HrTodayCard.vue";
import type { StepPart } from "./hrDashboard";
import type { HrStepKey } from "./hrStepRoutes";
import { phaseOf, stepNumber, stepOf, type StepContext } from "./hrSteps";
import { useHrData } from "./useHrData";

const props = defineProps<{ step: HrStepKey }>();

// HrStep.vue keys this page by its step, so the step never changes under it
const def = stepOf(props.step);
const phase = phaseOf(def.phase);
const subtitle = `${stepNumber(def)} · ${phase.label}: ${phase.description}`;

const { dashboard, dash, resources, state, refresh, refreshing } = useHrData(
  def.part ? [def.part] : [],
  !!def.hub
);
const ctx = computed<StepContext>(() => ({
  dash: dash.value,
  parts: state.value,
}));

const partState = computed(() => (def.part ? state.value[def.part] : null));
// what the existing cards take: the part as it stands, typed by the card
const part = computed(
  () => partState.value ?? { loading: false, error: null, data: null }
) as any;
const answered = computed(() => {
  const d = partState.value?.data as StepPart | null;
  return d && !d.error && !d.missing && !d.restricted ? d : null;
});
const loading = computed(
  () =>
    (!!partState.value?.loading && !partState.value.data) ||
    (!!def.hub && !dash.value)
);
const figures = computed(() => def.figures(ctx.value));
const chart = computed(() => def.chart(ctx.value));

function reloadPart() {
  if (def.part) resources[def.part].reload();
}
</script>
