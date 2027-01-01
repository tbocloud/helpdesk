<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Monthly leave report')"
      :subtitle="
        __(
          'Leave each employee took in the month, and the balance they have left.'
        )
      "
    >
      <template #right-header>
        <Button
          size="md"
          variant="solid"
          :label="__('Download PDF')"
          :tooltip="__('Choose the sections and download them as a PDF')"
          :disabled="!data || !shown.length"
          aria-haspopup="dialog"
          @click="choosing = true"
        >
          <template #prefix
            ><LucideFileText class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
      </template>
    </LayoutHeader>

    <div class="min-h-0 flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <div class="flex flex-wrap items-center gap-x-3 gap-y-2">
          <FormControl
            v-model="month"
            class="w-full sm:w-48"
            size="md"
            type="select"
            :options="monthOptions"
            :aria-label="__('Month')"
          />
          <FormControl
            v-model="employee"
            class="w-full sm:w-64"
            size="md"
            type="select"
            :options="employeeOptions"
            :aria-label="__('Employee')"
          />
          <div class="max-w-full overflow-x-auto">
            <ViewTabs
              v-model="section"
              :aria-label="__('Sections')"
              :options="sectionOptions"
            />
          </div>
          <p v-if="data?.erp.available" class="text-sm text-ink-gray-6">
            {{
              __("Balances as of {0}", dayjs(data.as_of).format("D MMM YYYY"))
            }}
          </p>
        </div>

        <TaskyState
          v-if="report.error && !data"
          class="rounded-xl border border-outline-gray-2 bg-surface-base"
          error
          :icon="LucideCircleAlert"
          :title="__('Couldn\'t load the leave report')"
          :message="
            errorText(report.error, __('Check your connection and try again.'))
          "
        >
          <Button :label="__('Try again')" @click="report.reload()" />
        </TaskyState>

        <div
          v-else-if="!data || report.loading"
          class="h-96 animate-pulse rounded-xl bg-surface-gray-5"
          aria-busy="true"
          :aria-label="__('Loading')"
        />

        <template v-else>
          <p
            v-if="!data.erp.available"
            class="flex items-start gap-2 rounded-xl bg-info-soft px-4 py-3 text-p-sm text-info"
            role="status"
          >
            <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            {{
              __(
                "Leave and balances come from the ERP site, which didn't answer: {0}",
                data.erp.reason ?? ""
              )
            }}
          </p>

          <div
            v-if="shows('summary')"
            class="grid grid-cols-1 gap-3 sm:grid-cols-3"
          >
            <StatTile v-for="tile in tiles" :key="tile.label" v-bind="tile" />
          </div>

          <section
            v-if="shows('taken') || shows('balances')"
            class="overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base"
            :aria-label="__('Leave by employee')"
          >
            <p
              v-if="!shown.length"
              class="px-4 py-10 text-center text-p-sm text-ink-gray-6"
            >
              {{ __("No employees to show yet.") }}
            </p>

            <!-- a phone: one block per employee -->
            <ul
              v-else-if="isMobileView"
              class="divide-y divide-outline-gray-1"
              role="list"
            >
              <li
                v-for="p in shown"
                :key="p.key"
                class="flex flex-col gap-2 px-4 py-3"
                :class="p.employee ? ROW_CLASS : ''"
                @click="openRow($event, employeeRoute(p))"
              >
                <span class="flex items-center gap-3">
                  <PersonAvatar :name="p.name" size="md" />
                  <span class="flex min-w-0 flex-1 flex-col">
                    <component
                      :is="p.employee ? RouterLink : 'span'"
                      :to="employeeRoute(p)"
                      class="truncate text-sm rounded font-medium text-ink-gray-9 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                      >{{ p.name }}</component
                    >
                    <span class="truncate text-xs text-ink-gray-6">{{
                      p.department || __("No department")
                    }}</span>
                  </span>
                  <span
                    v-if="shows('taken')"
                    class="shrink-0 font-mono text-sm tabular-nums text-ink-gray-9"
                    >{{ numberText(p.taken) }}</span
                  >
                </span>
                <MonthLeaveLines v-if="shows('taken')" :leaves="p.leaves" />
                <span
                  v-if="shows('balances')"
                  class="flex flex-wrap gap-1.5 text-xs text-ink-gray-7"
                >
                  <span
                    v-for="(left, type) in p.balance"
                    :key="type"
                    class="rounded-full border border-outline-gray-2 px-2 py-0.5"
                    >{{ __("{0} left", String(type)) }}:
                    <span class="font-mono font-semibold tabular-nums">{{
                      numberText(left)
                    }}</span></span
                  >
                </span>
              </li>
            </ul>

            <div v-else class="overflow-x-auto">
              <table class="w-full text-sm">
                <thead>
                  <tr
                    class="h-11 bg-surface-gray-1 text-left text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
                  >
                    <th scope="col" class="pl-4 pr-3">{{ __("Employee") }}</th>
                    <template v-if="shows('taken')">
                      <th scope="col" class="px-3">
                        {{ __("Leave in {0}", monthLabel(data.month)) }}
                      </th>
                      <th scope="col" class="px-3 text-right">
                        {{ __("Days") }}
                      </th>
                      <th scope="col" class="px-3 text-right">
                        {{ __("Taken in {0}", data.month.slice(0, 4)) }}
                      </th>
                    </template>
                    <template v-if="shows('balances')">
                      <th
                        v-for="type in data.leave_types"
                        :key="type"
                        scope="col"
                        class="min-w-[6rem] px-3 text-right"
                      >
                        {{ __("{0} left", type) }}
                      </th>
                      <th scope="col" class="pl-3 pr-4 text-right">
                        {{ __("Total left") }}
                      </th>
                    </template>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="p in shown"
                    :key="p.key"
                    class="border-b border-outline-gray-1 align-top"
                    :class="p.employee ? ROW_CLASS : ''"
                    @click="openRow($event, employeeRoute(p))"
                  >
                    <th
                      scope="row"
                      class="py-3 pl-4 pr-3 text-left font-normal"
                    >
                      <span class="flex items-center gap-2.5">
                        <PersonAvatar :name="p.name" size="md" />
                        <span class="flex flex-col whitespace-nowrap">
                          <component
                            :is="p.employee ? RouterLink : 'span'"
                            :to="employeeRoute(p)"
                            class="rounded font-medium text-ink-gray-9 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                            >{{ p.name }}</component
                          >
                          <span class="text-xs text-ink-gray-6">{{
                            p.department || __("No department")
                          }}</span>
                        </span>
                      </span>
                    </th>
                    <template v-if="shows('taken')">
                      <td class="px-3 py-3">
                        <MonthLeaveLines :leaves="p.leaves" />
                      </td>
                      <td
                        class="px-3 py-3 text-right font-mono font-semibold tabular-nums"
                        :class="p.taken ? 'text-ink-gray-9' : 'text-ink-gray-6'"
                      >
                        {{ numberText(p.taken) }}
                      </td>
                      <td
                        class="px-3 py-3 text-right font-mono tabular-nums text-ink-gray-7"
                      >
                        {{ numberText(p.taken_year) }}
                      </td>
                    </template>
                    <template v-if="shows('balances')">
                      <td
                        v-for="type in data.leave_types"
                        :key="type"
                        class="px-3 py-3 text-right font-mono tabular-nums"
                        :class="
                          p.balance[type] < 0
                            ? 'text-danger'
                            : p.balance[type]
                            ? 'text-ink-gray-9'
                            : 'text-ink-gray-6'
                        "
                      >
                        {{ numberText(p.balance[type]) }}
                      </td>
                      <td
                        class="py-3 pl-3 pr-4 text-right font-mono font-semibold tabular-nums text-ink-gray-9"
                      >
                        {{ numberText(p.total_left) }}
                      </td>
                    </template>
                  </tr>
                </tbody>
              </table>
            </div>

            <p
              v-if="shown.length"
              class="border-t border-outline-gray-2 px-4 py-3.5 text-xs text-ink-gray-6"
            >
              {{
                __(
                  "{0} employees. Days as the ERP site counts them, without holidays; — means no allocation.",
                  String(shown.length)
                )
              }}
            </p>
          </section>
        </template>
      </div>
    </div>

    <ChooseSectionsDialog
      v-model:open="choosing"
      kind="pdf"
      :sections="SECTIONS"
      :shown="shownSections"
      @show="showSections"
      @download="downloadPdf"
    />
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import PersonAvatar from "@/components/PersonAvatar.vue";
import StatTile from "@/components/StatTile.vue";
import TaskyState from "@/components/TaskyState.vue";
import ViewTabs from "@/components/ViewTabs.vue";
import { useScreenSize } from "@/composables/screen";
import { monthLabel } from "@/pages/content/dmReport";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, dayjs, FormControl } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideFileText from "~icons/lucide/file-text";
import LucideInfo from "~icons/lucide/info";
import ChooseSectionsDialog from "./ChooseSectionsDialog.vue";
import { numberText, type LeaveReport } from "./hr-dashboard/hrDashboard";
import { recordRoute } from "./hr-dashboard/hrRecord";
import MonthLeaveLines from "./hr-dashboard/MonthLeaveLines.vue";
import { ROW_CLASS, useOpenRow } from "./hr-dashboard/rowClick";
import {
  sectionParams,
  useReportSections,
  type ReportSection,
} from "./reportSections";

type SectionKey = "summary" | "taken" | "balances";
/** The sections, as helpdesk.api.hr_leave.REPORT_SECTIONS. */
const SECTIONS: ReportSection<SectionKey>[] = [
  {
    key: "summary",
    label: __("Summary"),
    about: __("Employees, who took leave, and the days"),
  },
  {
    key: "taken",
    label: __("Leave taken"),
    about: __("Each person's leave in the month and the year"),
  },
  {
    key: "balances",
    label: __("Balances"),
    about: __("The days each person has left"),
  },
];

const route = useRoute();
const router = useRouter();
const { isMobileView } = useScreenSize();

const openRow = useOpenRow();
const employeeRoute = (p: LeaveReport["people"][number]) =>
  p.employee ? recordRoute("Employee", p.employee) : undefined;

const month = ref(
  /^\d{4}-\d{2}$/.test(String(route.query.month))
    ? String(route.query.month)
    : dayjs().format("YYYY-MM")
);
const employee = ref(String(route.query.employee ?? ""));

const report = createResource({
  url: "helpdesk.api.hr_leave.get_leave_report",
  makeParams: () => ({ month: month.value }),
  auto: true,
});
const data = computed(() => report.data as LeaveReport | undefined);
const {
  section,
  shown: shownSections,
  shows,
  showSections,
  tabs: sectionOptions,
  sectionQuery,
} = useReportSections(SECTIONS);
const choosing = ref(false);

watch([month, employee, sectionQuery], () => {
  router.replace({
    query: {
      month: month.value,
      employee: employee.value || undefined,
      ...sectionQuery.value,
    },
  });
});
watch(month, () => report.reload());

const monthOptions = computed(() =>
  (data.value?.months ?? [month.value]).map((m) => ({
    label: monthLabel(m),
    value: m,
  }))
);
const employeeOptions = computed(() => [
  { label: __("All employees"), value: "" },
  ...(data.value?.employees ?? []),
]);

const shown = computed(() =>
  (data.value?.people ?? []).filter(
    (p) => !employee.value || p.key === employee.value
  )
);

const tiles = computed(() => {
  const known = !!data.value?.erp.available;
  const took = shown.value.filter((p) => p.taken).length;
  const days = shown.value.reduce((sum, p) => sum + (p.taken ?? 0), 0);
  const label = monthLabel(month.value);
  return [
    { label: __("Employees"), value: shown.value.length, compact: true },
    {
      label: __("Took leave in {0}", label),
      value: known ? took : "—",
      compact: true,
    },
    {
      label: __("Days taken in {0}", label),
      value: known ? Math.round(days * 10) / 10 : "—",
      compact: true,
    },
  ];
});

function downloadPdf(keys: SectionKey[]) {
  const params = new URLSearchParams({
    month: month.value,
    ...sectionParams(keys, SECTIONS),
  });
  if (employee.value) params.set("employee", employee.value);
  window.open(
    `/api/method/helpdesk.api.hr_leave.export_leave_report?${params}`,
    "_blank"
  );
}
</script>
