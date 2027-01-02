<template>
  <!-- the Leave step's dashboard (docs/hr-dashboard.md, "Leave dashboard"): who is out
       today, leave taken, balances and what waits for approval, read from the ERP site as
       the signed-in person -->
  <div class="flex h-full flex-col">
    <LayoutHeader :title="def.label" :subtitle="subtitle">
      <template #right-header>
        <Button
          size="md"
          :label="__('HR dashboard')"
          :route="{ name: 'HrDashboard' }"
        >
          <template #prefix
            ><LucideLayoutDashboard class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
        <Dropdown :options="newOptions" placement="right">
          <Button size="md" variant="solid" :label="__('New')">
            <template #prefix
              ><LucidePlus class="size-[18px]" aria-hidden="true"
            /></template>
            <template #suffix
              ><LucideChevronDown class="size-4" aria-hidden="true"
            /></template>
          </Button>
        </Dropdown>
      </template>
    </LayoutHeader>

    <div class="min-h-0 flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <div
          v-if="board.error"
          class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-[13px] text-danger"
          role="alert"
        >
          {{ errorText(board.error, __("Couldn't load the leave.")) }}
          <Button size="sm" :label="__('Retry')" @click="board.reload()" />
        </div>

        <HrHero
          v-if="data"
          :date-line="dateLine"
          :title="__('Leave dashboard')"
          :description="
            __(
              'Who is out today, leave taken, balances and what is waiting for your approval.'
            )
          "
        >
          <template #actions>
            <button
              v-if="waiting"
              type="button"
              class="flex h-9 items-center gap-2 rounded-lg bg-white px-3.5 text-sm font-semibold text-hero transition-colors hover:bg-white/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
              @click="reveal('requests')"
            >
              <LucideInbox class="size-4" aria-hidden="true" />
              {{
                waiting === 1
                  ? __("Review 1 request")
                  : __("Review {0} requests", String(waiting))
              }}
            </button>
            <button
              type="button"
              class="flex h-9 items-center gap-2 rounded-lg border border-white/20 bg-white/5 px-3.5 text-sm text-hero-ink transition-colors hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight disabled:opacity-60"
              :disabled="refreshing"
              @click="refresh"
            >
              <LucideRefreshCw
                class="size-4"
                :class="
                  refreshing ? 'animate-spin motion-reduce:animate-none' : ''
                "
                aria-hidden="true"
              />
              {{ __("Refresh") }}
            </button>
            <button
              type="button"
              class="flex h-9 items-center gap-2 rounded-lg border border-white/20 bg-white/5 px-3.5 text-sm text-hero-ink transition-colors hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
              aria-haspopup="dialog"
              @click="reportOpen = true"
            >
              <LucideDownload class="size-4" aria-hidden="true" />
              {{ __("Download leave report") }}
            </button>
          </template>
          <template #aside>
            <!-- who is out today: opens today on the Attendance step -->
            <RouterLink
              :to="{ name: hrStepRoute('attendance'), query: { show: 'card' } }"
              class="group block w-full shrink-0 rounded-xl border border-white/15 bg-white/5 p-4 transition-colors hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight lg:w-80"
            >
              <h3
                class="flex items-center justify-between text-xs font-bold uppercase tracking-[0.08em] text-hero-muted"
              >
                {{ __("Out today") }}
                <LucideArrowRight
                  class="size-4 transition-transform group-hover:translate-x-0.5 motion-reduce:transition-none"
                  aria-hidden="true"
                />
              </h3>
              <p class="mt-1 flex items-baseline gap-2">
                <span class="text-3xl font-bold tabular-nums">{{
                  data.out_today.length
                }}</span>
                <span
                  v-if="data.headcount != null"
                  class="text-sm text-hero-muted"
                  >{{
                    __(
                      "of {0} people · {1} at work",
                      String(data.headcount),
                      String(Math.max(0, data.headcount - fullDaysOut))
                    )
                  }}</span
                >
              </p>
              <ul
                v-if="data.out_today.length"
                class="mt-3 flex flex-col gap-2.5"
                role="list"
              >
                <li
                  v-for="p in data.out_today.slice(0, 4)"
                  :key="p.user"
                  class="flex items-center gap-2.5"
                >
                  <PersonAvatar :name="p.name" size="sm" />
                  <span class="flex min-w-0 flex-col">
                    <span class="truncate text-sm font-semibold">{{
                      p.name
                    }}</span>
                    <span class="truncate text-xs text-hero-muted">{{
                      [
                        p.leave_type,
                        p.half_day
                          ? __("half day")
                          : __(
                              "back {0}",
                              dayjs(p.back_on).format("ddd D MMM")
                            ),
                      ]
                        .filter(Boolean)
                        .join(" · ")
                    }}</span>
                  </span>
                </li>
                <li
                  v-if="data.out_today.length > 4"
                  class="text-xs text-hero-muted"
                >
                  {{ __("and {0} more", String(data.out_today.length - 4)) }}
                </li>
              </ul>
              <p v-else class="mt-2 text-sm text-hero-muted">
                {{ __("Everyone is in today.") }}
              </p>
            </RouterLink>
          </template>
        </HrHero>
        <div
          v-else-if="!board.error"
          class="h-56 animate-pulse rounded-xl bg-surface-gray-5"
          aria-busy="true"
          :aria-label="__('Loading')"
        />

        <p
          v-if="data && !data.erp.available"
          class="flex items-start gap-2 rounded-lg bg-surface-gray-1 px-3 py-2.5 text-p-sm text-ink-gray-7"
        >
          <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {{ data.erp.reason }}
          {{ __("Leave below is the hub's mirror of approved leave.") }}
        </p>

        <div class="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <StatTile
            v-for="tile in tiles"
            :key="tile.label"
            :label="tile.label"
            :value="tile.value"
            :sub="tile.sub"
            :hint="tile.hint"
            :loading="!data"
            :style="{ '--accent': `var(--cc-${tile.accent})` }"
            :action="!!data"
            @click="openPanel(tile.panel)"
          />
        </div>

        <div v-if="data" class="grid grid-cols-1 gap-4 xl:grid-cols-2">
          <HrCard
            accent="amber"
            :icon="LucideChartColumn"
            :title="__('Leave taken by month')"
            :subtitle="
              __(
                'Days of approved leave, {0} · {1} so far',
                year,
                daysText(yearDays)
              )
            "
          >
            <HrMiniChart :chart="monthsChart" tall />
          </HrCard>
          <HrCard
            accent="violet"
            :icon="LucideChartPie"
            :title="__('Leave by type')"
            :subtitle="
              __('Share of {0} taken in {1}', daysText(yearDays), year)
            "
          >
            <p
              v-if="!data.by_type.length"
              class="py-6 text-center text-p-sm text-ink-gray-6"
            >
              {{ __("No leave taken this year yet.") }}
            </p>
            <div
              v-else
              class="flex flex-col items-center gap-6 sm:flex-row sm:items-center"
            >
              <DonutChart
                :parts="donut"
                :value="String(yearDays)"
                :caption="__('days')"
                :label="__('Leave by type this year')"
              />
              <ul class="flex w-full flex-col gap-2.5" role="list">
                <li
                  v-for="row in data.by_type"
                  :key="row.label"
                  class="grid grid-cols-[auto_1fr_auto_3rem] items-center gap-2.5 text-sm"
                >
                  <span
                    class="size-2.5 rounded-sm"
                    :style="{ background: colour(row.label) }"
                    aria-hidden="true"
                  />
                  <span class="truncate text-ink-gray-8">{{ row.label }}</span>
                  <span
                    class="font-mono font-semibold tabular-nums text-ink-gray-9"
                    >{{ row.days }}</span
                  >
                  <span class="text-right tabular-nums text-ink-gray-6"
                    >{{ percent(row.days, yearDays) }}%</span
                  >
                </li>
              </ul>
            </div>
          </HrCard>
        </div>

        <div v-if="data" class="grid grid-cols-1 gap-4 xl:grid-cols-3">
          <HrLeaveCalendar
            id="leave-calendar"
            :days="data.calendar"
            :today="data.today"
          />

          <HrCard
            id="leave-month"
            accent="orange"
            :icon="LucideBuilding2"
            :title="__('Leave by department')"
            :subtitle="
              __(
                'Days taken this month · {0}, {1}',
                daysText(data.month.days),
                peopleText(data.month.people)
              )
            "
          >
            <p
              v-if="!data.month.by_department.length"
              class="py-6 text-center text-p-sm text-ink-gray-6"
            >
              {{ __("No leave this month.") }}
            </p>
            <template v-else>
              <ul class="flex flex-col gap-3.5" role="list">
                <li
                  v-for="row in data.month.by_department"
                  :key="row.label"
                  class="flex flex-col gap-1.5"
                >
                  <span
                    class="flex items-baseline justify-between gap-2 text-sm"
                  >
                    <span class="truncate font-semibold text-ink-gray-9">{{
                      row.label
                    }}</span>
                    <span class="shrink-0 tabular-nums text-ink-gray-7">
                      <span class="font-semibold text-ink-gray-9">{{
                        daysText(row.days)
                      }}</span>
                      · {{ peopleText(row.people) }}
                    </span>
                  </span>
                  <span
                    class="block h-2 overflow-hidden rounded-full bg-surface-gray-2"
                    aria-hidden="true"
                  >
                    <span
                      class="block h-full rounded-full"
                      :style="{
                        width: `${barWidth(row.days, mostDepartment)}%`,
                        background: 'var(--cc-orange)',
                      }"
                    />
                  </span>
                </li>
              </ul>
              <p
                class="mt-4 rounded-lg bg-surface-gray-1 px-3 py-2.5 text-p-sm text-ink-gray-8"
              >
                {{
                  __(
                    "{0} took the most leave this month: {1} across {2}.",
                    data.month.by_department[0].label,
                    daysText(data.month.by_department[0].days),
                    peopleText(data.month.by_department[0].people)
                  )
                }}
              </p>
            </template>
          </HrCard>

          <HrCard
            id="leave-balances"
            accent="green"
            :icon="LucideWalletCards"
            :title="__('Average balance left')"
            :subtitle="
              hasAllocations
                ? __('Days per employee, left of allocated')
                : __('Days per employee')
            "
          >
            <p
              v-if="!data.balances.types.length"
              class="py-6 text-center text-p-sm text-ink-gray-6"
            >
              {{ __("The ERP site sent no balances.") }}
            </p>
            <template v-else>
              <ul class="flex flex-col gap-3.5" role="list">
                <li
                  v-for="row in data.balances.types"
                  :key="row.leave_type"
                  class="flex flex-col gap-1.5"
                >
                  <span
                    class="flex items-baseline justify-between gap-2 text-sm"
                  >
                    <span
                      class="flex min-w-0 items-center gap-2 font-semibold text-ink-gray-9"
                    >
                      <span
                        class="size-2.5 shrink-0 rounded-sm"
                        :style="{ background: colour(row.leave_type) }"
                        aria-hidden="true"
                      />
                      <span class="truncate">{{ row.leave_type }}</span>
                    </span>
                    <span class="shrink-0 tabular-nums text-ink-gray-7">
                      <span class="font-semibold text-ink-gray-9">{{
                        row.left
                      }}</span>
                      {{
                        row.allocated
                          ? __("left of {0}", String(row.allocated))
                          : __("left")
                      }}
                    </span>
                  </span>
                  <span
                    class="block h-2 overflow-hidden rounded-full bg-surface-gray-2"
                    aria-hidden="true"
                  >
                    <span
                      class="block h-full rounded-full"
                      :style="{
                        width: `${barWidth(
                          row.left,
                          row.allocated || mostLeft
                        )}%`,
                        background: colour(row.leave_type),
                      }"
                    />
                  </span>
                </li>
              </ul>
              <p
                class="mt-auto flex items-baseline justify-between border-t border-outline-gray-1 pt-3 text-sm text-ink-gray-7"
              >
                {{ __("Total left, all types") }}
                <span>
                  <span
                    class="text-2xl font-bold tabular-nums text-ink-gray-9"
                    >{{ data.balances.total ?? "—" }}</span
                  >
                  {{ __("days") }}
                </span>
              </p>
            </template>
          </HrCard>
        </div>

        <HrLeaveApprovals
          v-if="data"
          id="leave-requests"
          :requests="requests"
          :balances="data.employee_balances"
          :colour="colour"
          @retry="reloadRequests"
          @changed="refresh"
        />

        <HrLeaveTimeline
          v-if="data"
          :leaves="data.upcoming"
          :today="data.today"
          :days="data.calendar"
          :colour="colour"
        />

        <p class="text-xs leading-relaxed text-ink-gray-6">
          <span class="font-bold uppercase tracking-[0.08em] text-ink-gray-7">{{
            def.module
          }}</span>
          ·
          {{
            __(
              "Leave, balances and allocations come from the ERP site, showing only the employees it lets you see; what you approve or create here is done there as you."
            )
          }}
        </p>
      </div>
    </div>

    <SlideOver
      v-model:open="panelOpen"
      :title="panelTile.label"
      :subtitle="panelTile.subtitle"
    >
      <template v-if="data">
        <HrOutTodayList v-if="panel === 'today'" :people="data.out_today" />
        <HrLeavePeopleList
          v-else-if="panel === 'month'"
          :people="monthPeople"
          :empty="__('No leave this month.')"
          :colour="colour"
        />
        <HrPartState
          v-else
          :loading="requests.loading"
          :error="requests.error"
          :data="requests.data"
          @retry="reloadRequests"
        >
          <HrLeavePeopleList
            :people="waitingPeople"
            :empty="__('No leave is waiting for approval.')"
            :colour="colour"
          />
        </HrPartState>
      </template>
      <template v-if="panel === 'requests' && waiting" #footer>
        <Button
          size="md"
          :label="__('Approve or reject')"
          @click="reviewRequests"
        />
      </template>
    </SlideOver>

    <HrLeaveReportDialog v-model:open="reportOpen" />
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import PersonAvatar from "@/components/PersonAvatar.vue";
import SlideOver from "@/components/SlideOver.vue";
import StatTile from "@/components/StatTile.vue";
import DonutChart from "@/pages/sales-dashboard/DonutChart.vue";
import { percent } from "@/pages/sales-dashboard/salesDashboard";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, dayjs, Dropdown } from "frappe-ui";
import { computed, nextTick, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideArrowRight from "~icons/lucide/arrow-right";
import LucideBuilding2 from "~icons/lucide/building-2";
import LucideChartColumn from "~icons/lucide/chart-column";
import LucideChartPie from "~icons/lucide/chart-pie";
import LucideChevronDown from "~icons/lucide/chevron-down";
import LucideDownload from "~icons/lucide/download";
import LucideInbox from "~icons/lucide/inbox";
import LucideInfo from "~icons/lucide/info";
import LucideLayoutDashboard from "~icons/lucide/layout-dashboard";
import LucidePlus from "~icons/lucide/plus";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import LucideWalletCards from "~icons/lucide/wallet-cards";
import HrCard from "./HrCard.vue";
import HrHero from "./HrHero.vue";
import HrLeaveApprovals from "./HrLeaveApprovals.vue";
import HrLeaveCalendar from "./HrLeaveCalendar.vue";
import HrLeaveReportDialog from "./HrLeaveReportDialog.vue";
import HrLeaveTimeline from "./HrLeaveTimeline.vue";
import HrLeavePeopleList from "./HrLeavePeopleList.vue";
import HrMiniChart from "./HrMiniChart.vue";
import HrOutTodayList from "./HrOutTodayList.vue";
import HrPartState from "./HrPartState.vue";
import { recordRoute } from "./hrRecord";
import {
  barWidth,
  daysText,
  LEAVE_COLOURS,
  type LeaveDashboard,
  type LeaveRequests,
} from "./hrDashboard";
import { hrStepRoute } from "./hrStepRoutes";
import { phaseOf, stepNumber, stepOf, type Chart } from "./hrSteps";
import { useHrData } from "./useHrData";

const def = stepOf("leave");
const phase = phaseOf(def.phase);
const subtitle = `${stepNumber(def)} · ${phase.label}: ${phase.description}`;
const auth = useAuthStore();

const board = createResource({
  url: "helpdesk.api.hr_leave.get_leave_dashboard",
  auto: true,
});
const data = computed(() => (board.data ?? null) as LeaveDashboard | null);

// what waits for approval: the HR pages' leave_requests part, with its decisions
const {
  state,
  resources,
  refresh: refreshParts,
  refreshing,
} = useHrData(["leave_requests"], false);
const requests = computed(
  () =>
    state.value.leave_requests as {
      loading: boolean;
      error: unknown;
      data: LeaveRequests | null;
    }
);
const waiting = computed(() => requests.value.data?.rows?.length ?? null);
function reloadRequests() {
  resources.leave_requests.reload();
}
async function refresh() {
  await Promise.allSettled([refreshParts(), board.reload()]);
}

const dateLine = computed(() => {
  const day = dayjs(data.value?.today).format("dddd, D MMMM YYYY");
  if (!auth.divisions.length) return day;
  const division = auth.divisions.find((d) => d.name === auth.activeDivision);
  return `${day} · ${division?.division_name ?? __("All companies")}`;
});
const year = computed(() => (data.value?.today ?? "").slice(0, 4));

// one colour per leave type everywhere on the page, in the order of the year's most taken
const order = computed(() => {
  const d = data.value;
  if (!d) return [] as string[];
  return [
    ...new Set([
      ...d.by_type.map((t) => t.label),
      ...d.balances.types.map((t) => t.leave_type),
      ...d.upcoming.map((l) => l.leave_type ?? __("Leave")),
    ]),
  ];
});
function colourName(leaveType: string | null) {
  const i = Math.max(0, order.value.indexOf(leaveType ?? __("Leave")));
  return `--cc-${LEAVE_COLOURS[i % LEAVE_COLOURS.length]}`;
}
function colour(leaveType: string | null) {
  return `var(${colourName(leaveType)})`;
}

const yearDays = computed(
  () =>
    Math.round(
      (data.value?.by_type ?? []).reduce((sum, t) => sum + t.days, 0) * 10
    ) / 10
);
const donut = computed(() =>
  (data.value?.by_type ?? []).map((t) => ({
    label: t.label,
    value: t.days,
    color: colourName(t.label),
  }))
);
const monthsChart = computed<Chart>(() => ({
  title: __("Days a month"),
  kind: "months",
  empty: __("No leave taken this year yet."),
  items: (data.value?.by_month ?? []).map((m) => ({
    label: dayjs(`${m.month}-01`).format("MMM"),
    value: m.days,
  })),
}));

const reportOpen = ref(false);

// a tile's panel: the people its figure counts
type Panel = "today" | "month" | "requests";
const panel = ref<Panel>("today");
const panelOpen = ref(false);
function openPanel(name: Panel) {
  if (!data.value) return;
  panel.value = name;
  panelOpen.value = true;
}
const panelTile = computed(
  () => tiles.value.find((t) => t.panel === panel.value)!
);
const monthPeople = computed(() =>
  (data.value?.month.per_person ?? []).map((p) => ({
    ...p,
    detail: p.department,
  }))
);
const waitingPeople = computed(() =>
  (requests.value.data?.rows ?? []).map((r) => ({
    key: r.name,
    name: r.employee_name ?? r.employee,
    detail: [
      r.department,
      r.posting_date
        ? __("applied {0}", dayjs(r.posting_date).format("D MMM"))
        : null,
    ]
      .filter(Boolean)
      .join(" · "),
    days: r.days,
    leaves: [r],
    to: recordRoute("Leave Application", r.name),
  }))
);
async function reviewRequests() {
  panelOpen.value = false;
  // once the panel has slid out and given the focus back to its tile
  await new Promise((done) => setTimeout(done, 250));
  reveal("requests");
}
const fullDaysOut = computed(
  () => (data.value?.out_today ?? []).filter((p) => !p.half_day).length
);
const mostDepartment = computed(() =>
  Math.max(0, ...(data.value?.month.by_department ?? []).map((r) => r.days))
);
const mostLeft = computed(() =>
  Math.max(0, ...(data.value?.balances.types ?? []).map((r) => r.left))
);
const hasAllocations = computed(() =>
  (data.value?.balances.types ?? []).some((r) => r.allocated != null)
);

function peopleText(n: number) {
  return n === 1 ? __("1 person") : __("{0} people", String(n));
}

const tiles = computed(() => {
  const d = data.value;
  const out = d?.out_today.length ?? 0;
  const oldest = Math.max(
    -1,
    ...(requests.value.data?.rows ?? []).map((r) => r.waiting_days ?? -1)
  );
  const last = d?.month.last_month_days;
  return [
    {
      panel: "today" as Panel,
      subtitle: dateLine.value,
      label: __("On leave today"),
      accent: "amber",
      value: d?.headcount != null ? `${out} / ${d.headcount}` : String(out),
      sub: d?.headcount
        ? __("{0}% of headcount", String(percent(out, d.headcount)))
        : undefined,
      hint: __("People on approved leave today, half days included"),
    },
    {
      panel: "month" as Panel,
      subtitle: d
        ? `${dayjs(d.today).format("MMMM YYYY")} · ${daysText(
            d.month.days
          )} · ${peopleText(d.month.people)}`
        : "",
      label: __("Taken this month"),
      accent: "blue",
      value: d ? daysText(d.month.days) : "—",
      sub: d
        ? last != null
          ? __(
              "{0} · {1} last month",
              peopleText(d.month.people),
              daysText(last)
            )
          : peopleText(d.month.people)
        : undefined,
      hint: __("Approved leave days this month so far"),
    },
    {
      panel: "requests" as Panel,
      subtitle: __("Leave applications still open on the ERP site"),
      label: __("Waiting approval"),
      accent: "red",
      value: waiting.value ?? "—",
      sub:
        oldest > 0
          ? __("Oldest applied {0} ago", daysText(oldest))
          : oldest === 0
          ? __("All applied today")
          : undefined,
      hint: __("Leave applications still open on the ERP site"),
    },
  ];
});

// New: the leave records HR creates, each on the ERP site as the signed-in person
const CREATES = [
  "Leave Application",
  "Leave Allocation",
  "Compensatory Leave Request",
  "Leave Encashment",
];
const router = useRouter();
const newOptions = CREATES.map((doctype) => ({
  label: __(doctype),
  onClick: () => router.push(recordRoute(doctype, "new")),
}));

// a figure on the HR dashboard's Leave card opens here with ?show=<section>, once it is in
const route = useRoute();
watch(
  data,
  async (d) => {
    const show = route.query.show as string | undefined;
    if (!d || !show) return;
    await nextTick();
    reveal(show);
  },
  { immediate: true }
);

/**
 * Scroll to and focus a section: calendar, month, balances, requests or upcoming.
 */
function reveal(section: string) {
  const el = document.getElementById(`leave-${section}`);
  if (!el) return;
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  el.setAttribute("tabindex", "-1");
  el.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "start" });
  el.focus({ preventScroll: true });
}
</script>
