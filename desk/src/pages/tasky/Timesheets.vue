<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Timesheets')"
      :subtitle="
        section !== 'sheets'
          ? SECTIONS.find((s) => s.value === section)?.about
          : scope === 'team'
          ? __(
              'Hours your team logged on the projects you lead or manage, as a record of the work. Pick dates to see a period.'
            )
          : __(
              'Hours you logged against projects and tasks, as a record of your work. Pick dates to see a period.'
            )
      "
    >
      <template #right-header>
        <Button
          v-if="section === 'overtime'"
          variant="solid"
          size="md"
          :label="__('Overtime sheet')"
          @click="askingOvertime = true"
        >
          <template #prefix>
            <LucidePlus class="size-[18px]" aria-hidden="true" />
          </template>
        </Button>
        <Button
          v-if="section === 'sheets'"
          size="md"
          :aria-label="__('Refresh')"
          :loading="(timesheets.loading && !!timesheets.data) || days.loading"
          @click="reload"
        >
          <template #icon>
            <LucideRefreshCw class="size-[18px]" aria-hidden="true" />
          </template>
        </Button>
        <Dropdown
          v-if="section === 'sheets'"
          :options="exportOptions"
          align="end"
        >
          <Button
            size="md"
            :label="__('Export')"
            :tooltip="
              __(
                'A report with the filters below, person by person with totals'
              )
            "
          >
            <template #prefix>
              <LucideDownload class="size-[18px]" aria-hidden="true" />
            </template>
            <template #suffix>
              <LucideChevronDown class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </Dropdown>
        <Button
          v-if="section === 'sheets'"
          variant="solid"
          size="md"
          :label="__('Log time')"
          @click="openForm"
        >
          <template #prefix>
            <LucidePlus class="size-[18px]" aria-hidden="true" />
          </template>
        </Button>
      </template>
    </LayoutHeader>

    <div class="relative flex-1 overflow-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <TabButtons
          v-model="section"
          class="self-start"
          size="md"
          :aria-label="__('Timesheets, overtime or task time')"
          :options="SECTIONS.map(({ label, value }) => ({ label, value }))"
        />
        <OvertimePanel
          v-if="section === 'overtime'"
          ref="overtimePanel"
          @ask="askingOvertime = true"
        />
        <TimePerformance v-else-if="section === 'time'" />

        <TaskyState
          v-else-if="timesheets.error && !timesheets.data"
          class="rounded-xl border border-outline-gray-2 bg-surface-base py-14"
          error
          :icon="LucideCircleAlert"
          :title="__('Couldn\'t load the timesheets')"
          :message="
            errorText(
              timesheets.error,
              __('Check your connection and try again.')
            )
          "
        >
          <Button :label="__('Retry')" @click="reload" />
        </TaskyState>

        <template v-else>
          <!-- Whose and when -->
          <div
            class="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between"
          >
            <div
              v-if="canSeeTeam"
              class="max-w-full self-start overflow-x-auto"
            >
              <ViewTabs
                v-model="scope"
                :aria-label="__('Whose timesheets')"
                :options="SCOPES.map((o) => ({ label: o.label, value: o.key }))"
              />
            </div>

            <div
              class="flex flex-wrap items-end gap-3"
              role="group"
              :aria-label="__('Filter timesheets')"
            >
              <div v-if="scope === 'team'" class="w-full sm:w-56">
                <FormControl
                  v-model="filters.agent"
                  type="select"
                  size="md"
                  :label="__('Agent')"
                  :options="agentOptions"
                />
              </div>
              <div class="w-full sm:w-56">
                <FormControl
                  v-model="filters.project"
                  type="select"
                  size="md"
                  :label="__('Project')"
                  :options="projectFilterOptions"
                />
              </div>
              <div class="w-[calc(50%-0.375rem)] sm:w-40">
                <FormControl
                  v-model="filters.from_date"
                  type="date"
                  size="md"
                  :label="__('From')"
                />
              </div>
              <div class="w-[calc(50%-0.375rem)] sm:w-40">
                <FormControl
                  v-model="filters.to_date"
                  type="date"
                  size="md"
                  :label="__('To')"
                />
              </div>
              <Button
                v-if="hasFilters"
                variant="ghost"
                size="md"
                :label="__('Clear filters')"
                @click="clearFilters"
              >
                <template #prefix>
                  <LucideX class="size-4" aria-hidden="true" />
                </template>
              </Button>
            </div>
          </div>

          <!-- Summary of the period -->
          <div
            class="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-4"
          >
            <StatTile
              :label="__('Hours logged')"
              :value="summary.data ? formatHours(summary.data.hours) : '—'"
              :sub="periodLabel"
              :icon="LucideTimer"
              icon-tone="info"
              :loading="summaryLoading"
            />
            <StatTile
              :label="__('Timesheets')"
              :value="sheetCount"
              :icon="LucideFileClock"
              icon-tone="brand"
              :loading="listLoading"
            />
            <StatTile
              :label="__('Drafts')"
              :value="draftCount"
              :sub="drafts ? __('Not submitted yet') : undefined"
              :icon="LucideCircleDashed"
              icon-tone="brand"
              :loading="listLoading"
            />
          </div>

          <div
            class="grid grid-cols-1 gap-5"
            :class="scope === 'team' ? 'lg:grid-cols-2' : ''"
          >
            <SectionCard
              v-for="breakdown in breakdowns"
              :key="breakdown.key"
              :title="breakdown.title"
              :description="breakdown.description"
            >
              <div
                v-if="summaryLoading"
                class="flex flex-col gap-3 p-5"
                :aria-label="__('Loading')"
              >
                <div
                  v-for="i in 3"
                  :key="i"
                  class="h-4 animate-pulse rounded bg-surface-gray-3"
                />
              </div>
              <div
                v-else-if="summary.error"
                class="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-p-sm text-ink-gray-6"
                role="alert"
              >
                {{ errorText(summary.error, __("Couldn't add up the hours.")) }}
                <Button
                  size="sm"
                  :label="__('Retry')"
                  @click="summary.reload()"
                />
              </div>
              <p
                v-else-if="!breakdown.rows.length"
                class="px-4 py-3 text-p-sm text-ink-gray-6"
              >
                {{ __("No time logged in these dates.") }}
              </p>
              <ul v-else role="list" class="divide-y divide-outline-gray-1">
                <li
                  v-for="row in breakdown.rows.slice(0, BREAKDOWN_ROWS)"
                  :key="row.key"
                  class="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 px-5 py-3.5"
                >
                  <span
                    class="truncate text-[13px] font-medium text-ink-gray-9"
                  >
                    {{ row.label }}
                  </span>
                  <span
                    class="text-right font-mono text-[13px] font-semibold tabular-nums text-ink-gray-9"
                  >
                    {{ formatHours(row.hours) }}
                  </span>
                  <span
                    class="col-span-2 block h-2 overflow-hidden rounded-full bg-surface-gray-3"
                    aria-hidden="true"
                  >
                    <span
                      class="block h-full rounded-full bg-brand"
                      :style="{ width: `${share(row.hours)}%` }"
                    />
                  </span>
                </li>
                <li
                  v-if="breakdown.rows.length > BREAKDOWN_ROWS"
                  class="px-5 py-3 text-p-sm tabular-nums text-ink-gray-6"
                >
                  {{ moreLabel(breakdown.rows) }}
                </li>
              </ul>
            </SectionCard>
          </div>

          <!-- The timesheets, as a list or day by day -->
          <div
            class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2"
          >
            <TabButtons
              v-model="view"
              size="md"
              :aria-label="__('Show the timesheets')"
              :options="VIEWS.map((o) => ({ label: o.label, value: o.key }))"
            />
            <p v-if="view === 'day'" class="text-p-sm text-ink-gray-6">
              {{
                __("Each day's hours by task or project, with the work notes.")
              }}
            </p>
          </div>

          <div
            v-if="view === 'day'"
            class="-mt-2 flex flex-col gap-5"
            :aria-busy="dayLoading"
          >
            <TaskyState
              v-if="rangeError"
              class="rounded-xl border border-outline-gray-2 bg-surface-base py-14"
              :icon="LucideCalendarRange"
              :title="__('Pick a shorter period')"
              :message="rangeError"
            />
            <SectionCard
              v-else-if="dayLoading"
              :title="__('Loading the days')"
              class="overflow-hidden"
            >
              <div class="flex flex-col gap-3 p-5" :aria-label="__('Loading')">
                <div
                  v-for="i in 4"
                  :key="i"
                  class="h-4 animate-pulse rounded bg-surface-gray-3"
                />
              </div>
            </SectionCard>
            <TaskyState
              v-else-if="days.error"
              class="rounded-xl border border-outline-gray-2 bg-surface-base py-14"
              error
              :icon="LucideCircleAlert"
              :title="__('Couldn\'t load the days')"
              :message="
                errorText(
                  days.error,
                  __('Check your connection and try again.')
                )
              "
            >
              <Button :label="__('Retry')" @click="days.reload()" />
            </TaskyState>
            <TaskyState
              v-else-if="dayData?.too_many"
              class="rounded-xl border border-outline-gray-2 bg-surface-base py-14"
              :icon="LucideCalendarRange"
              :title="__('Too many time logs to show day by day')"
              :message="
                __(
                  'Pick fewer days or one person, or download the Excel report for all of them.'
                )
              "
            >
              <Button
                :label="__('Download Excel')"
                @click="exportReport('xlsx')"
              >
                <template #prefix>
                  <LucideFileSpreadsheet class="size-4" aria-hidden="true" />
                </template>
              </Button>
            </TaskyState>
            <TaskyState
              v-else-if="!dayPeople.length"
              class="rounded-xl border border-outline-gray-2 bg-surface-base py-14"
              :icon="LucideSearchX"
              :title="__('No time logged in these dates')"
              :message="
                hasFilters
                  ? __('Try other dates, or clear the filters.')
                  : __('Pick other dates, or log time for this week.')
              "
            >
              <Button
                v-if="hasFilters"
                :label="__('Clear filters')"
                @click="clearFilters"
              />
              <Button
                v-else
                variant="solid"
                :label="__('Log time')"
                @click="openForm"
              >
                <template #prefix>
                  <LucidePlus class="size-4" aria-hidden="true" />
                </template>
              </Button>
            </TaskyState>

            <SectionCard
              v-for="person in dayPeople"
              v-else
              :key="person.user"
              :title="person.full_name"
              :description="personLine(person)"
              class="overflow-hidden"
            >
              <section
                v-for="day in person.days"
                :key="day.date"
                :aria-label="dayLabel(person, day)"
                class="border-b border-outline-gray-2 last:border-b-0"
              >
                <h3
                  class="flex items-baseline justify-between gap-4 bg-surface-gray-1 px-5 py-2.5 text-[12px] font-semibold text-ink-gray-8"
                >
                  <span class="tabular-nums">{{ formatDay(day.date) }}</span>
                  <span class="font-mono tabular-nums">
                    <span class="sr-only">{{ __("Total") }}</span>
                    {{ formatHours(day.hours) }}
                  </span>
                </h3>
                <ul role="list">
                  <li
                    v-for="entry in day.entries"
                    :key="`${entry.project}-${entry.task}`"
                    class="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 border-t border-outline-gray-1 px-5 py-3.5"
                  >
                    <div class="min-w-0">
                      <div
                        class="break-words text-[13px] font-medium text-ink-gray-9"
                      >
                        {{ entryTitle(entry) }}
                      </div>
                      <div
                        v-if="entry.task && entry.project"
                        class="mt-0.5 truncate text-xs text-ink-gray-6"
                        :title="entry.project_name || entry.project"
                      >
                        {{ entry.project_name || entry.project }}
                      </div>
                      <p
                        v-for="(note, i) in entry.notes"
                        :key="i"
                        class="mt-1 whitespace-pre-line break-words text-p-sm text-ink-gray-7"
                      >
                        {{ note }}
                      </p>
                    </div>
                    <span
                      class="text-right font-mono text-sm tabular-nums text-ink-gray-8"
                    >
                      {{ formatHours(entry.hours) }}
                    </span>
                  </li>
                </ul>
              </section>
            </SectionCard>
          </div>

          <SectionCard
            v-else
            :title="__('Timesheets')"
            :count="listLoading ? undefined : sheets.length"
            :description="
              sheets.length >= LIST_LIMIT
                ? __(
                    'Showing the {0} most recently updated. Narrow the dates, or export the report for all of them.',
                    String(LIST_LIMIT)
                  )
                : undefined
            "
            class="-mt-2 overflow-hidden"
          >
            <div
              v-if="sheets.length"
              class="hidden h-11 items-center gap-4 border-b border-outline-gray-2 bg-surface-gray-1 px-4 text-left text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6 md:grid md:px-4"
              :class="GRID"
              aria-hidden="true"
            >
              <span>{{ __("Timesheet") }}</span>
              <span v-if="scope === 'team'">{{ __("Person") }}</span>
              <span>{{ __("Status") }}</span>
              <span class="text-right">{{ __("Hours") }}</span>
              <span class="text-right">{{ __("Updated") }}</span>
            </div>

            <!-- Loading -->
            <div v-if="listLoading" :aria-label="__('Loading')">
              <div
                v-for="i in 5"
                :key="i"
                class="flex h-14 items-center gap-3 border-b border-outline-gray-1 px-4 last:border-b-0 md:px-4"
              >
                <div class="flex flex-1 flex-col gap-2">
                  <div
                    class="h-3.5 w-2/5 animate-pulse rounded bg-surface-gray-3"
                  />
                  <div
                    class="h-3 w-1/4 animate-pulse rounded bg-surface-gray-3"
                  />
                </div>
                <div class="h-3 w-10 animate-pulse rounded bg-surface-gray-3" />
              </div>
            </div>

            <!-- Empty: filtered to nothing, or nothing logged yet -->
            <TaskyState
              v-else-if="!sheets.length && hasFilters"
              class="py-10"
              :icon="LucideSearchX"
              :title="__('No time logged in these dates')"
              :message="__('Try other dates, or clear the filters.')"
            >
              <Button :label="__('Clear filters')" @click="clearFilters" />
            </TaskyState>
            <TaskyState
              v-else-if="!sheets.length"
              class="py-10"
              :icon="LucideClock"
              :title="
                scope === 'team'
                  ? __('No timesheets on your projects yet')
                  : __('No timesheets yet')
              "
              :message="
                __(
                  'Log time against a project or task, or complete a task on the board to record hours.'
                )
              "
            >
              <Button variant="solid" :label="__('Log time')" @click="openForm">
                <template #prefix>
                  <LucidePlus class="size-4" aria-hidden="true" />
                </template>
              </Button>
            </TaskyState>

            <ul v-else role="list">
              <li
                v-for="ts in sheets"
                :key="ts.name"
                class="grid min-h-16 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 border-b border-outline-gray-1 px-4 py-3 last:border-b-0 hover:bg-surface-gray-1 md:px-4"
                :class="GRID"
              >
                <div class="min-w-0">
                  <div class="truncate text-[13px] font-medium text-ink-gray-9">
                    {{ ts.title || ts.name }}
                  </div>
                  <div
                    class="mt-0.5 flex min-w-0 flex-wrap items-center gap-x-1.5 text-xs text-ink-gray-6"
                  >
                    <span class="font-mono">{{ ts.name }}</span>
                    <template v-if="ts.project_name || ts.projects?.length">
                      <span aria-hidden="true">·</span>
                      <span class="truncate">{{
                        ts.project_name || ts.projects[0]
                      }}</span>
                    </template>
                    <!-- on small screens the columns fold into this line -->
                    <template v-if="scope === 'team'">
                      <span class="md:hidden" aria-hidden="true">·</span>
                      <span class="text-ink-gray-7 md:hidden">{{
                        ts.owner_name || ts.owner
                      }}</span>
                    </template>
                    <span class="md:hidden" aria-hidden="true">·</span>
                    <span class="md:hidden">{{ __(ts.status) }}</span>
                    <span class="md:hidden" aria-hidden="true">·</span>
                    <span class="tabular-nums md:hidden">{{
                      formatDate(ts.modified)
                    }}</span>
                  </div>
                </div>
                <span
                  v-if="scope === 'team'"
                  class="hidden min-w-0 items-center gap-2 text-[13px] text-ink-gray-8 md:flex"
                >
                  <PersonAvatar :name="ts.owner_name || ts.owner" size="md" />
                  <span class="truncate">{{ ts.owner_name || ts.owner }}</span>
                </span>
                <span class="hidden md:block">
                  <TaskyBadge
                    :tone="ts.status === 'Submitted' ? 'success' : 'neutral'"
                    :icon="
                      ts.status === 'Submitted'
                        ? LucideCircleCheck
                        : LucideCircleDashed
                    "
                    :label="__(ts.status)"
                  />
                </span>
                <span
                  class="text-right font-mono text-[13px] font-semibold tabular-nums text-ink-gray-9"
                >
                  {{ formatHours(ts.total_hours) }}
                </span>
                <span
                  class="hidden text-right text-[12px] tabular-nums text-ink-gray-6 md:block"
                >
                  {{ formatDate(ts.modified) }}
                </span>
              </li>
            </ul>
          </SectionCard>
        </template>
      </div>
    </div>

    <OvertimeDialog
      v-model:open="askingOvertime"
      @asked="overtimePanel?.reload()"
    />
    <Dialog v-model:open="showForm" :title="__('Log time')" size="md">
      <form
        id="tasky-new-timesheet"
        class="flex flex-col gap-4"
        novalidate
        @submit.prevent="onCreate"
      >
        <TextInput
          v-model="form.title"
          :label="__('Title')"
          :placeholder="__('e.g. Weekly meeting, Bug fix…')"
          required
        />
        <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <FormControl
            v-model="form.project"
            type="select"
            :label="__('Project')"
            :options="projectOptions"
          />
          <FormControl
            v-model="form.task"
            type="select"
            :label="__('Task (optional)')"
            :options="taskOptions"
            :disabled="!form.project || taskResource.loading"
          />
          <TextInput
            v-model="form.date"
            type="date"
            :label="__('Date worked')"
            :min="logDays.data?.oldest"
            :max="logDays.data?.today"
            :description="hoursLeftLabel"
            required
          />
          <TextInput
            v-model.number="form.hours"
            type="number"
            step="0.25"
            min="0.25"
            :label="__('Hours')"
            required
          />
          <TextInput
            v-model="form.notes"
            class="sm:col-span-2"
            :label="__('Notes')"
          />
        </div>
        <FormControl
          v-model="form.billable"
          type="checkbox"
          :label="__('Billable')"
          :description="
            __(
              'Counts against the customer\'s support hours. Turn off for internal work.'
            )
          "
        />
        <div
          v-if="createTs.error"
          role="alert"
          class="flex items-start gap-2 rounded-md bg-danger-soft px-3 py-2 text-p-sm text-danger"
        >
          <LucideCircleAlert
            class="mt-0.5 size-4 shrink-0"
            aria-hidden="true"
          />
          {{ errorText(createTs.error, __("Couldn't create the timesheet.")) }}
        </div>
      </form>
      <template #actions="{ close }">
        <div class="flex justify-end gap-2">
          <Button :label="__('Cancel')" @click="close" />
          <Button
            variant="solid"
            type="submit"
            form="tasky-new-timesheet"
            :label="__('Create timesheet')"
            :loading="createTs.loading"
            :disabled="!canCreate"
          />
        </div>
      </template>
    </Dialog>
  </div>
</template>

<script setup lang="ts">
import { useCopilotChanges } from "@/composables/copilotChanges";
import LayoutHeader from "@/components/LayoutHeader.vue";
import SectionCard from "@/components/SectionCard.vue";
import PersonAvatar from "@/components/PersonAvatar.vue";
import StatTile from "@/components/StatTile.vue";
import ViewTabs from "@/components/ViewTabs.vue";
import TaskyBadge from "@/components/TaskyBadge.vue";
import TaskyState from "@/components/TaskyState.vue";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  Dialog,
  Dropdown,
  FormControl,
  TabButtons,
  TextInput,
  createResource,
  dayjs,
  toast,
} from "frappe-ui";
import { computed, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideCalendarRange from "~icons/lucide/calendar-range";
import LucideChevronDown from "~icons/lucide/chevron-down";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideCircleDashed from "~icons/lucide/circle-dashed";
import LucideClock from "~icons/lucide/clock";
import LucideDownload from "~icons/lucide/download";
import LucideEye from "~icons/lucide/eye";
import LucideFileDown from "~icons/lucide/file-down";
import LucideFileSpreadsheet from "~icons/lucide/file-spreadsheet";
import LucideFileClock from "~icons/lucide/file-clock";
import LucidePlus from "~icons/lucide/plus";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import LucideSearchX from "~icons/lucide/search-x";
import LucideTimer from "~icons/lucide/timer";
import LucideX from "~icons/lucide/x";

import OvertimeDialog from "./components/OvertimeDialog.vue";
import OvertimePanel from "./components/OvertimePanel.vue";
import TimePerformance from "./components/TimePerformance.vue";

interface TimesheetRow {
  name: string;
  title?: string;
  status: string;
  total_hours: number;
  modified: string;
  owner: string;
  owner_name?: string;
  projects?: string[];
  project_name?: string;
}

interface Summary {
  hours: number;
  people: { user: string; full_name: string; hours: number }[];
  projects: {
    project: string | null;
    project_name: string | null;
    hours: number;
  }[];
}

interface DayEntry {
  project: string | null;
  project_name: string | null;
  task: string | null;
  task_subject: string | null;
  hours: number;
  notes: string[];
}

interface Day {
  date: string;
  hours: number;
  entries: DayEntry[];
}

interface PersonDays {
  user: string;
  full_name: string;
  hours: number;
  days: Day[];
}

interface TimesheetDays {
  from_date: string;
  to_date: string;
  too_many: boolean;
  hours: number | null;
  people: PersonDays[];
}

interface LogDays {
  today: string;
  oldest: string;
  left: Record<string, number>;
}

const LIST_LIMIT = 500;
// the most days the By day view shows at once; get_timesheet_days refuses more
const MAX_DAYS = 62;
const BREAKDOWN_ROWS = 6;

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();
const canSeeTeam = computed(() => authStore.canSeeOverview);

function queryValue(key: string) {
  const value = route.query[key];
  return typeof value === "string" ? value : "";
}

type Section = "sheets" | "overtime" | "time";
const SECTIONS: { value: Section; label: string; about?: string }[] = [
  { value: "sheets", label: __("Timesheets") },
  {
    value: "overtime",
    label: __("Overtime"),
    about: __(
      "Time worked outside the work day. It counts once a lead or manager approves it."
    ),
  },
  {
    value: "time",
    label: __("Task time"),
    about: __("How long finished tasks took against what was expected."),
  },
];
const section = ref<Section>(
  SECTIONS.find((s) => s.value === queryValue("section"))?.value ?? "sheets"
);
watch(section, (value) =>
  router.replace({
    query: {
      ...route.query,
      section: value === "sheets" ? undefined : value,
      sheet: undefined,
    },
  })
);
// a notice opened while this page is shown
watch(
  () => queryValue("section"),
  (value) => {
    section.value = SECTIONS.find((s) => s.value === value)?.value ?? "sheets";
  }
);
const askingOvertime = ref(false);
const overtimePanel = ref<InstanceType<typeof OvertimePanel> | null>(null);

const SCOPES = [
  { key: "mine", label: __("Mine") },
  { key: "team", label: __("Team") },
] as const;
const scope = ref<"mine" | "team">(
  canSeeTeam.value && queryValue("scope") === "team" ? "team" : "mine"
);

const VIEWS = [
  { key: "list", label: __("List") },
  { key: "day", label: __("By day") },
] as const;
const view = ref<"list" | "day">(queryValue("view") === "day" ? "day" : "list");

// whose, which project and when live in the URL, so a period can be shared
const filters = reactive({
  agent: queryValue("agent"),
  project: queryValue("project"),
  from_date: queryValue("from"),
  to_date: queryValue("to"),
});

const DATE = "YYYY-MM-DD";
function thisWeek() {
  const today = dayjs();
  const monday = today.subtract((today.day() + 6) % 7, "day");
  return { from: monday.format(DATE), to: monday.add(6, "day").format(DATE) };
}

// By day always shows a period: this week unless dates are picked; true if it set one
function ensureDayRange() {
  if (view.value !== "day" || (filters.from_date && filters.to_date))
    return false;
  if (filters.from_date) {
    filters.to_date = dayjs(filters.from_date).add(6, "day").format(DATE);
  } else if (filters.to_date) {
    filters.from_date = dayjs(filters.to_date).subtract(6, "day").format(DATE);
  } else {
    const week = thisWeek();
    filters.from_date = week.from;
    filters.to_date = week.to;
  }
  return true;
}
ensureDayRange();

const hasFilters = computed(() => {
  const week = thisWeek();
  // in By day, this week is the default, not a filter
  const datesPicked =
    view.value === "day"
      ? filters.from_date !== week.from || filters.to_date !== week.to
      : !!(filters.from_date || filters.to_date);
  return !!(
    (scope.value === "team" && filters.agent) ||
    filters.project ||
    datesPicked
  );
});

const rangeError = computed(() => {
  if (view.value !== "day" || !filters.from_date || !filters.to_date) return "";
  const days = dayjs(filters.to_date).diff(dayjs(filters.from_date), "day") + 1;
  if (days < 1) return __("The From date must be on or before the To date.");
  if (days > MAX_DAYS)
    return __("Pick up to {0} days at a time.", String(MAX_DAYS));
  return "";
});

const GRID = computed(() =>
  scope.value === "team"
    ? "md:grid-cols-[minmax(0,1fr)_minmax(0,10rem)_7rem_5rem_5rem]"
    : "md:grid-cols-[minmax(0,1fr)_7rem_5rem_5rem]"
);

function filterParams() {
  const team = scope.value === "team";
  return {
    team: team ? 1 : 0,
    ...(team && filters.agent ? { agent: filters.agent } : {}),
    ...(filters.project ? { project: filters.project } : {}),
    ...(filters.from_date ? { from_date: filters.from_date } : {}),
    ...(filters.to_date ? { to_date: filters.to_date } : {}),
  };
}

const timesheets = createResource({
  url: "helpdesk.tasky.api.get_my_timesheets",
  makeParams: () => ({ ...filterParams(), limit: LIST_LIMIT }),
  auto: true,
  transform: (d: TimesheetRow[]) => d ?? [],
  onError() {},
});

const summary = createResource({
  url: "helpdesk.tasky.api.get_timesheet_summary",
  makeParams: () => filterParams(),
  auto: true,
  onError() {},
});

const days = createResource({
  url: "helpdesk.tasky.api.get_timesheet_days",
  makeParams: () => filterParams(),
  auto: view.value === "day" && !rangeError.value,
  onError() {},
});

function reload() {
  timesheets.reload();
  summary.reload();
  if (view.value === "day" && !rangeError.value) days.reload();
}

watch([scope, filters, view], () => {
  // filling in this week's dates runs this again with them
  if (ensureDayRange()) return;
  router.replace({
    query: {
      ...route.query,
      scope: scope.value === "team" ? "team" : undefined,
      view: view.value === "day" ? "day" : undefined,
      agent: (scope.value === "team" && filters.agent) || undefined,
      project: filters.project || undefined,
      from: filters.from_date || undefined,
      to: filters.to_date || undefined,
    },
  });
  reload();
});

const dayData = computed(() => days.data as TimesheetDays | undefined);
const dayPeople = computed(() => dayData.value?.people ?? []);
const dayLoading = computed(() => days.loading && !days.data);

function formatDay(date: string) {
  return dayjs(date).format("ddd D MMM");
}

function personLine(person: PersonDays) {
  return person.days.length === 1
    ? __("{0} on 1 day", formatHours(person.hours))
    : __(
        "{0} over {1} days",
        formatHours(person.hours),
        String(person.days.length)
      );
}

function dayLabel(person: PersonDays, day: Day) {
  return scope.value === "team"
    ? `${person.full_name}, ${formatDay(day.date)}`
    : formatDay(day.date);
}

function entryTitle(entry: DayEntry) {
  if (entry.task) return entry.task_subject || entry.task;
  if (entry.project) return entry.project_name || entry.project;
  return __("No project");
}

const sheets = computed<TimesheetRow[]>(() => timesheets.data ?? []);
const listLoading = computed(() => timesheets.loading && !timesheets.data);
const summaryLoading = computed(() => summary.loading && !summary.data);

const sheetCount = computed(() =>
  sheets.value.length >= LIST_LIMIT ? `${LIST_LIMIT}+` : sheets.value.length
);
// counted from the capped list, so it gets the same "+" as the timesheet count
const drafts = computed(
  () => sheets.value.filter((ts) => ts.status === "Draft").length
);
// counted from the capped list, so it gets the same "+" as the timesheet count
const draftCount = computed(() =>
  sheets.value.length >= LIST_LIMIT ? `${drafts.value}+` : drafts.value
);

const periodLabel = computed(() => {
  const fmt = (d: string) => dayjs(d).format("D MMM YYYY");
  const { from_date: from, to_date: to } = filters;
  if (from && to) return `${fmt(from)} – ${fmt(to)}`;
  if (from) return __("Since {0}", fmt(from));
  if (to) return __("Up to {0}", fmt(to));
  return __("All time");
});

interface BreakdownRow {
  key: string;
  label: string;
  hours: number;
}

const breakdowns = computed(() => {
  const data = summary.data as Summary | undefined;
  const projects: BreakdownRow[] = (data?.projects ?? []).map((p) => ({
    key: p.project || "",
    label: p.project ? p.project_name || p.project : __("No project"),
    hours: p.hours,
  }));
  const byProject = {
    key: "project",
    title: __("By project"),
    description: __("Hours from the time logs in these dates."),
    rows: projects,
  };
  if (scope.value !== "team") return [byProject];
  const people: BreakdownRow[] = (data?.people ?? []).map((p) => ({
    key: p.user,
    label: p.full_name,
    hours: p.hours,
  }));
  return [
    {
      key: "person",
      title: __("By person"),
      description: __("Who logged the hours."),
      rows: people,
    },
    byProject,
  ];
});

// bars show each row's share of the period's hours
function share(hours: number) {
  const total = (summary.data as Summary | undefined)?.hours || 0;
  return total ? Math.max((hours / total) * 100, 1) : 0;
}

function moreLabel(rows: BreakdownRow[]) {
  const rest = rows.slice(BREAKDOWN_ROWS);
  const hours = rest.reduce((sum, r) => sum + r.hours, 0);
  return __("{0} more · {1}", String(rest.length), formatHours(hours));
}

const agents = createResource({
  url: "helpdesk.tasky.api.get_timesheet_agents",
  transform: (d: { user: string; full_name: string }[]) => d ?? [],
  onError() {},
});
watch(
  scope,
  (value) => {
    if (value === "team" && !agents.data) agents.reload();
  },
  { immediate: true }
);
const agentOptions = computed(() => [
  { label: __("All agents"), value: "" },
  ...(agents.data ?? []).map((a: { user: string; full_name: string }) => ({
    label: a.full_name,
    value: a.user,
  })),
]);

function clearFilters() {
  Object.assign(filters, {
    agent: "",
    project: "",
    from_date: "",
    to_date: "",
  });
}

// the report of the time logs under the filters: Excel, or a PDF to download or view
function exportReport(fileFormat: "xlsx" | "pdf", view = false) {
  const params = new URLSearchParams({
    ...Object.fromEntries(
      Object.entries(filterParams()).map(([k, v]) => [k, String(v)])
    ),
    file_format: fileFormat,
    ...(view ? { view: "1" } : {}),
  });
  window.open(
    `/api/method/helpdesk.tasky.api.export_timesheets?${params}`,
    "_blank"
  );
}

const exportOptions = [
  {
    label: __("View PDF"),
    icon: LucideEye,
    onClick: () => exportReport("pdf", true),
  },
  {
    label: __("Download PDF"),
    icon: LucideFileDown,
    onClick: () => exportReport("pdf"),
  },
  {
    label: __("Download Excel"),
    icon: LucideFileSpreadsheet,
    onClick: () => exportReport("xlsx"),
  },
];

// --- log time ---

const showForm = ref(false);

const form = reactive({
  title: "",
  project: "",
  task: "",
  date: "",
  hours: 1,
  notes: "",
  billable: true,
});

// the days time can be logged on and the hours left on each, by the server's clock and rules
const logDays = createResource({
  url: "helpdesk.tasky.api.get_manual_log_days",
  onSuccess(data: LogDays) {
    if (!form.date) form.date = data.today;
  },
  // the server checks the day again on save, so the dialog works without the hint
  onError() {},
});

const hoursLeftLabel = computed(() => {
  const days: LogDays | null = logDays.data;
  if (!days || !form.date) return "";
  if (form.date < days.oldest || form.date > days.today) {
    return __("Pick a day from {0} to today.", formatDate(days.oldest));
  }
  const left = days.left[form.date];
  return left === undefined
    ? __("Not a working day")
    : __("{0} left this day", formatHours(left));
});

const canCreate = computed(
  () => !!form.title.trim() && !!form.date && Number(form.hours) > 0
);

const projectList = createResource({
  url: "helpdesk.tasky.api.get_projects",
  auto: true,
  transform: (d: any[]) => d ?? [],
});

const taskResource = createResource({
  url: "helpdesk.tasky.api.get_project_tasks",
  auto: false,
  transform: (d: any[]) => d ?? [],
});

const taskList = computed(() => taskResource.data ?? []);

const projectChoices = computed(() =>
  (projectList.data ?? []).map((p: any) => ({
    label: p.project_name || p.name,
    value: p.name,
  }))
);
const projectFilterOptions = computed(() => [
  { label: __("All projects"), value: "" },
  ...projectChoices.value,
]);
const projectOptions = computed(() => [
  { label: __("None"), value: "" },
  ...projectChoices.value,
]);

const taskOptions = computed(() => [
  {
    label: taskResource.loading ? __("Loading tasks…") : __("None"),
    value: "",
  },
  ...taskList.value.map((t: any) => ({ label: t.subject, value: t.name })),
]);

watch(
  () => form.project,
  (val) => {
    form.task = "";
    if (val) {
      taskResource.submit({ project: val });
    }
  }
);

const createTs = createResource({
  url: "helpdesk.tasky.api.create_timesheet",
  onSuccess() {
    toast.success(__("Timesheet created"));
    resetForm();
    showForm.value = false;
    reload();
  },
  // shown inline in the dialog
  onError() {},
});

function resetForm() {
  form.title = "";
  form.project = "";
  form.task = "";
  form.date = "";
  form.hours = 1;
  form.notes = "";
  form.billable = true;
}

function openForm() {
  createTs.reset();
  logDays.fetch();
  showForm.value = true;
}

function onCreate() {
  if (!canCreate.value || createTs.loading) return;
  createTs.submit({
    title: form.title.trim(),
    project: form.project || null,
    task: form.task || null,
    date: form.date,
    hours: form.hours,
    notes: form.notes,
    billable: form.billable ? 1 : 0,
  });
}

function formatHours(h: number | string | null | undefined) {
  const n = Number(h) || 0;
  return `${Math.round(n * 100) / 100}h`;
}

function formatDate(d: string) {
  return d ? dayjs(d).format("D MMM") : "—";
}

// a Yes in the Copilot panel made or changed something
useCopilotChanges(reload);
</script>
