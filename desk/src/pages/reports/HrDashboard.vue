<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('HR dashboard')"
      :subtitle="
        __(
          'Who is in today, leave, hiring, payroll, timesheets and reviews, in one place.'
        )
      "
    >
      <template #right-header>
        <Button
          size="md"
          variant="ghost"
          :label="__('Refresh')"
          :tooltip="__('Read everything again, from the hub and the ERP site')"
          :loading="refreshing"
          @click="refreshAll"
        >
          <template #icon
            ><LucideRefreshCw class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
        <!-- on a phone the link is its icon, so the title keeps its room -->
        <Button
          v-if="isMobileView"
          size="md"
          :label="__('Monthly HR report')"
          :tooltip="__('Monthly HR report')"
          :route="{ name: 'HrReport' }"
        >
          <template #icon
            ><LucideFileUser class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
        <Button
          v-else
          size="md"
          :label="__('Monthly HR report')"
          :route="{ name: 'HrReport' }"
        >
          <template #prefix
            ><LucideFileUser class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
      </template>
    </LayoutHeader>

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

        <template v-else-if="dashboard.loading && !data">
          <div
            class="grid grid-cols-[repeat(auto-fit,minmax(160px,1fr))] gap-4"
            aria-busy="true"
            :aria-label="__('Loading')"
          >
            <div
              v-for="i in 6"
              :key="i"
              class="h-28 animate-pulse rounded-xl bg-surface-gray-3"
            />
          </div>
          <div class="grid grid-cols-1 gap-4 xl:grid-cols-3">
            <div class="h-96 animate-pulse rounded-xl bg-surface-gray-3" />
            <div
              class="h-96 animate-pulse rounded-xl bg-surface-gray-3 xl:col-span-2"
            />
          </div>
        </template>

        <div
          v-else-if="data"
          class="flex flex-col gap-4 transition-opacity"
          :class="dashboard.loading ? 'opacity-60' : ''"
          :aria-busy="dashboard.loading"
        >
          <p
            v-if="!data.erp.available"
            class="flex items-start gap-2 rounded-xl bg-info-soft px-4 py-3 text-p-sm text-info"
            role="status"
          >
            <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            {{
              __(
                "Leave, timesheets and scores are the hub's. Employees, departments, joining dates and leave balances come from the ERP site, which didn't answer: {0}",
                data.erp.reason ?? ""
              )
            }}
          </p>

          <div
            class="grid grid-cols-[repeat(auto-fit,minmax(160px,1fr))] gap-4"
          >
            <StatTile v-for="tile in tiles" :key="tile.label" v-bind="tile" />
          </div>

          <div class="grid grid-cols-1 gap-4 xl:grid-cols-3">
            <HrTodayCard
              :status="data.today_status"
              :today="data.today"
              :working-day="data.working_day"
            />
            <HrLeaveCard
              class="xl:col-span-2"
              :leave="data.leave"
              :requests="part(leaveRequests)"
              @retry="leaveRequests.reload()"
            />
          </div>

          <div class="grid grid-cols-1 gap-4 xl:grid-cols-3">
            <HrRecruitmentCard
              class="xl:col-span-2"
              :part="part(recruitment)"
              @retry="recruitment.reload()"
            />
            <HrAnniversariesCard
              :anniversaries="data.anniversaries"
              :hr-people="data.hr_people"
            />
          </div>

          <HrDepartmentsCard :departments="data.departments" />

          <div class="grid grid-cols-1 gap-4 xl:grid-cols-3">
            <HrPerformanceCard
              class="xl:col-span-2"
              :performance="data.performance"
              :appraisals="part(appraisals)"
              @retry="appraisals.reload()"
            />
            <HrPayrollCard :part="part(payroll)" @retry="payroll.reload()" />
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import StatTile from "@/components/StatTile.vue";
import { useScreenSize } from "@/composables/screen";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, call, createResource } from "frappe-ui";
import { computed, ref } from "vue";
import LucideBriefcaseBusiness from "~icons/lucide/briefcase-business";
import LucideCake from "~icons/lucide/cake";
import LucideCalendarClock from "~icons/lucide/calendar-clock";
import LucideFileUser from "~icons/lucide/file-user";
import LucideInfo from "~icons/lucide/info";
import LucidePlane from "~icons/lucide/plane";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import LucideUsers from "~icons/lucide/users";
import LucideWallet from "~icons/lucide/wallet";
import HrAnniversariesCard from "./hr-dashboard/HrAnniversariesCard.vue";
import HrDepartmentsCard from "./hr-dashboard/HrDepartmentsCard.vue";
import HrLeaveCard from "./hr-dashboard/HrLeaveCard.vue";
import HrPayrollCard from "./hr-dashboard/HrPayrollCard.vue";
import HrPerformanceCard from "./hr-dashboard/HrPerformanceCard.vue";
import HrRecruitmentCard from "./hr-dashboard/HrRecruitmentCard.vue";
import HrTodayCard from "./hr-dashboard/HrTodayCard.vue";
import {
  moneyText,
  type Appraisals,
  type Dashboard,
  type LeaveRequests,
  type Payroll,
  type Recruitment,
} from "./hr-dashboard/hrDashboard";

const { isMobileView } = useScreenSize();

const dashboard = createResource({
  url: "helpdesk.api.hr_dashboard.get_dashboard",
  auto: true,
  onSuccess: () => {
    // the dashboard call settles who may see salaries; payroll asks after it
    if (!payroll.data && !payroll.loading) payroll.fetch();
  },
});
const data = computed(() => dashboard.data as Dashboard | undefined);

/** One ERP part, read on its own so a slow or refused one holds nothing else up. */
function erpPart(name: string, auto = true) {
  return createResource({
    url: "helpdesk.api.hr_dashboard.get_part",
    params: { part: name },
    auto,
  });
}
const recruitment = erpPart("recruitment");
const leaveRequests = erpPart("leave_requests");
const appraisals = erpPart("appraisals");
const payroll = erpPart("payroll", false);

// what a card needs of a part: plain values, so the card stays a dumb view
function part<T>(r: ReturnType<typeof erpPart>) {
  return {
    loading: r.loading as boolean,
    error: r.error as unknown,
    data: (r.data ?? null) as T | null,
  };
}

const recruitmentData = computed(() => {
  const d = recruitment.data as Recruitment | undefined;
  return d && !d.error && !d.missing ? d : null;
});
const payrollData = computed(() => {
  const d = payroll.data as Payroll | undefined;
  return d && !d.error && !d.missing && !d.restricted ? d : null;
});

const tiles = computed(() => {
  const d = data.value;
  if (!d) return [];
  const t = d.today_status;
  const r = recruitmentData.value?.totals;
  const pay = payrollData.value;
  const anniversaries = d.anniversaries.rows;
  const todays = anniversaries.filter((a) => a.in_days === 0).length;
  return [
    {
      label: __("Employees"),
      value: d.headcount,
      sub:
        d.erp.employees_from === "erp"
          ? __("Active, on the ERP site")
          : __("Active agents"),
      icon: LucideUsers,
      hint: __(
        "Active Employee records on the ERP site, else the hub's active agents."
      ),
    },
    {
      label: __("On leave today"),
      value: t.on_leave + t.half_day,
      sub: t.half_day
        ? __("{0} on a half day", String(t.half_day))
        : d.working_day
        ? __("{0} at work", String(d.headcount - t.on_leave))
        : __("A day off"),
      icon: LucidePlane,
      hint: __(
        "Approved leave covering today (synced from the ERP site every hour)."
      ),
    },
    {
      label: __("Open roles"),
      value: r ? r.openings : recruitment.loading ? "…" : "—",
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
    },
    {
      label: __("Interviews this week"),
      value: r ? r.interviews_this_week : recruitment.loading ? "…" : "—",
      sub: r
        ? __("{0} scheduled in all", String(r.interviews_upcoming))
        : __("From HRMS"),
      icon: LucideCalendarClock,
      iconTone: "info" as const,
      hint: __(
        "Interviews from today to a week ahead that haven't happened yet."
      ),
    },
    {
      label: __("Net pay"),
      value: pay?.period
        ? moneyText(pay.period.net, pay.currency)
        : payroll.loading
        ? "…"
        : (payroll.data as Payroll | undefined)?.restricted
        ? __("HR only")
        : "—",
      sub: pay?.period
        ? __("{0} slips", String(pay.period.slips))
        : __("Latest pay period"),
      icon: LucideWallet,
      iconTone: "success" as const,
      hint: __(
        "The net pay of the latest pay period's salary slips on the ERP site."
      ),
    },
    {
      label: __("Anniversaries"),
      value: anniversaries.length,
      sub: todays ? __("{0} today", String(todays)) : __("In the next 30 days"),
      icon: LucideCake,
      hint: __(
        "Work anniversaries from today to 30 days ahead, from the joining dates."
      ),
    },
  ];
});

const refreshing = ref(false);
async function refreshAll() {
  refreshing.value = true;
  try {
    await call("helpdesk.api.hr_dashboard.refresh");
    await Promise.allSettled([
      dashboard.reload(),
      recruitment.reload(),
      leaveRequests.reload(),
      appraisals.reload(),
      payroll.reload(),
    ]);
  } finally {
    refreshing.value = false;
  }
}
</script>
