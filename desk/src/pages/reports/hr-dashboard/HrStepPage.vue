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
        <!-- HR's work for this step, created on the ERP site as the signed-in person -->
        <Dropdown
          v-if="creates.length > 1"
          :options="newOptions"
          placement="right"
        >
          <Button size="md" variant="solid" :label="__('New')">
            <template #prefix
              ><LucidePlus class="size-[18px]" aria-hidden="true"
            /></template>
            <template #suffix
              ><LucideChevronDown class="size-4" aria-hidden="true"
            /></template>
          </Button>
        </Dropdown>
        <Button
          v-else-if="creates.length"
          size="md"
          variant="solid"
          :label="__('New {0}', creates[0])"
          @click="creating = creates[0]"
        >
          <template #prefix
            ><LucidePlus class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
      </template>
    </LayoutHeader>
    <HrRecordDialog
      v-if="creating"
      v-model:open="dialogOpen"
      :doctype="creating"
      @created="refresh"
    />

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
            :to="{ name: hrStepRoute(step), query: { show: figure.show } }"
            :style="{ '--accent': `var(--cc-${phase.accent})` }"
            @click="reveal(figure.show)"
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
          id="hr-show-chart"
          class="rounded-xl border border-outline-gray-2 bg-surface-base p-4"
          :style="{ '--accent': `var(--cc-${phase.accent})` }"
          :aria-label="chart.title"
        >
          <HrMiniChart :chart="chart" tall />
        </section>

        <template v-if="step === 'recruitment'">
          <HrRecruitmentCard
            id="hr-show-card"
            :part="part"
            @retry="reloadPart"
          />
        </template>
        <template v-else-if="step === 'attendance' && dash">
          <HrTodayCard
            id="hr-show-card"
            :status="dash.today_status"
            :today="dash.today"
            :working-day="dash.working_day"
          />
        </template>
        <template v-else-if="step === 'leave' && dash">
          <HrLeaveCard
            id="hr-show-card"
            :leave="dash.leave"
            :requests="part"
            :show="tab ?? undefined"
            @retry="reloadPart"
            @changed="refresh"
          />
        </template>
        <template v-else-if="step === 'timesheets' && dash">
          <HrDepartmentsCard
            id="hr-show-card"
            :departments="dash.departments"
          />
        </template>
        <template v-else-if="step === 'performance' && dash">
          <HrPerformanceCard
            id="hr-show-card"
            :performance="dash.performance"
            :appraisals="part"
            @retry="reloadPart"
          />
        </template>
        <template v-else-if="step === 'payroll'">
          <HrPayrollCard id="hr-show-card" :part="part" @retry="reloadPart" />
        </template>
        <template v-else-if="step === 'employees' && answered?.anniversaries">
          <HrAnniversariesCard
            id="hr-show-card"
            :anniversaries="answered.anniversaries"
            :hr-people="answered.hr_people ?? 0"
          />
        </template>

        <template v-if="answered">
          <HrRecordsTable
            v-for="table in def.tables ?? []"
            :id="`hr-show-${table.key}`"
            :key="table.key"
            :table="table"
            :rows="answered.rows?.[table.key] ?? []"
            :accent="phase.accent"
            :erp-url="answered.erp_url"
            @changed="refresh"
          />
        </template>

        <p class="text-xs leading-relaxed text-ink-gray-6">
          <span class="font-bold uppercase tracking-[0.08em] text-ink-gray-7">{{
            def.module
          }}</span>
          · {{ def.doctypes.join(", ") }}.
          <template v-if="def.part">{{
            __(
              "Records live on the ERP site, where each opens; what you create, approve or submit here is done there as you."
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
import { Button, Dropdown } from "frappe-ui";
import { computed, nextTick, ref, watch } from "vue";
import { useRoute } from "vue-router";
import LucideChevronDown from "~icons/lucide/chevron-down";
import LucideLayoutDashboard from "~icons/lucide/layout-dashboard";
import LucidePlus from "~icons/lucide/plus";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import HrAnniversariesCard from "./HrAnniversariesCard.vue";
import HrDepartmentsCard from "./HrDepartmentsCard.vue";
import HrLeaveCard from "./HrLeaveCard.vue";
import HrMiniChart from "./HrMiniChart.vue";
import HrPartState from "./HrPartState.vue";
import HrPayrollCard from "./HrPayrollCard.vue";
import HrPerformanceCard from "./HrPerformanceCard.vue";
import HrRecordDialog from "./HrRecordDialog.vue";
import HrRecordsTable from "./HrRecordsTable.vue";
import HrRecruitmentCard from "./HrRecruitmentCard.vue";
import HrTodayCard from "./HrTodayCard.vue";
import type { StepPart } from "./hrDashboard";
import { HR_STAGES, hrStepRoute, type HrStepKey } from "./hrStepRoutes";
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

// A figure opens what it counts: a table, the chart, or the detail card (on a tab). Its
// link carries ?show=, so one from the dashboard opens it too, once the data is in.
const route = useRoute();
const tab = ref<string | null>(null);
const pending = ref((route.query.show as string) || null);
watch(
  () => route.query.show,
  (show) => (pending.value = (show as string) || null)
);
watch(
  [pending, loading],
  async () => {
    if (!pending.value || loading.value) return;
    await nextTick();
    if (await reveal(pending.value)) pending.value = null;
  },
  { immediate: true }
);

const FLASH = ["ring-2", "ring-highlight", "ring-offset-2"];

async function reveal(show: string) {
  const [target, wanted] = show.split(":");
  // through null, so asking for the tab already chosen opens it again
  tab.value = null;
  await nextTick();
  tab.value = wanted ?? null;
  const el = document.getElementById(`hr-show-${target}`);
  if (!el) return false;
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  el.setAttribute("tabindex", "-1");
  el.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "start" });
  el.focus({ preventScroll: true });
  el.classList.add(...FLASH);
  setTimeout(() => el.classList.remove(...FLASH), 1600);
  return true;
}

// the "New" menu: one form for every doctype, built from its fields on the ERP site
const creates = HR_STAGES[props.step];
const creating = ref<string | null>(null);
const dialogOpen = computed({
  get: () => !!creating.value,
  set: (open) => {
    if (!open) creating.value = null;
  },
});
const newOptions = creates.map((doctype) => ({
  label: doctype,
  onClick: () => (creating.value = doctype),
}));

function reloadPart() {
  if (def.part) resources[def.part].reload();
}
</script>
