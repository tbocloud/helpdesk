<template>
  <!-- HR → Leave → Leave calendar (docs/hr-dashboard.md): who is on leave each day of a
       month, and a leave's details beside it. HrLeaveCalendar is the Leave dashboard's
       small one, which counts people only -->
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Leave calendar')"
      :subtitle="__('See who is on leave on each day of the month.')"
    >
      <template #right-header>
        <Button
          size="md"
          :aria-label="__('Refresh')"
          :tooltip="__('Refresh')"
          :loading="month.loading"
          @click="refresh"
        >
          <template #icon
            ><LucideRefreshCw class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
        <Button
          size="md"
          variant="solid"
          :label="__('New leave application')"
          :route="recordRoute('Leave Application', 'new')"
        >
          <template #prefix
            ><LucidePlus class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
      </template>
    </LayoutHeader>

    <div class="min-h-0 flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <HrHero
          class="hero-soft"
          :date-line="dayjs(today).format('dddd, D MMMM YYYY')"
          :title="__('Leave calendar')"
          :description="
            __(
              'Select a name for the leave details, or a date for everyone on leave that day.'
            )
          "
        >
          <template #actions>
            <template v-if="thisMonth">
              <h3 class="text-sm font-semibold">{{ __("On leave today") }}</h3>
              <p v-if="!awayToday.length" class="text-sm text-hero-muted">
                {{ noneToday }}
              </p>
              <button
                v-for="l in awayToday.slice(0, AWAY_SHOWN)"
                :key="l.name"
                type="button"
                class="flex items-center gap-2 rounded-full border border-brand-soft-border bg-surface-base py-1 pl-1 pr-3.5 text-left transition hover:brightness-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                @click="openToday({ leave: l.name })"
              >
                <PersonAvatar :name="l.employee_name" size="lg" />
                <span class="flex flex-col">
                  <span class="text-sm font-semibold text-ink-gray-9">{{
                    l.employee_name
                  }}</span>
                  <span class="text-xs text-ink-gray-6">{{
                    l.returns_on
                      ? __("Returns {0}", dayText(l.returns_on))
                      : __("Half day")
                  }}</span>
                </span>
              </button>
              <button
                v-if="awayToday.length > AWAY_SHOWN"
                type="button"
                class="rounded px-1 text-sm font-semibold text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                @click="openToday({ day: today })"
              >
                {{ __("+{0} more", String(awayToday.length - AWAY_SHOWN)) }}
              </button>
            </template>
          </template>
          <template v-if="waiting" #aside>
            <RouterLink
              :to="{ name: hrStepRoute('leave'), query: { show: 'requests' } }"
              class="flex items-center gap-2 self-start rounded-lg bg-warning-soft px-3.5 py-2.5 text-sm font-semibold text-warning transition hover:brightness-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
            >
              <LucideClock class="size-4" aria-hidden="true" />
              {{
                waiting === 1
                  ? __("1 leave request to approve")
                  : __("{0} leave requests to approve", String(waiting))
              }}
            </RouterLink>
          </template>
        </HrHero>

        <p
          v-if="board && !board.erp.available"
          class="flex items-start gap-2 rounded-xl bg-info-soft px-4 py-3 text-p-sm text-info"
          role="status"
        >
          <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {{
            __(
              "Leave couldn't be read from the ERP site. This shows only the approved leave saved in the hub (about 30 days back and 60 days ahead), without requests waiting for approval. Reason: {0}",
              board.erp.reason ?? ""
            )
          }}
        </p>

        <div class="flex flex-col items-start gap-4 xl:flex-row">
          <section
            class="w-full min-w-0 flex-1 overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base"
            :style="{ '--accent': 'var(--brand)' }"
            :aria-label="__('Calendar')"
            :aria-busy="month.loading"
          >
            <div class="flex flex-wrap items-center gap-2 px-4 pb-3 pt-4">
              <Button
                size="md"
                :aria-label="__('Previous month')"
                @click="move(-1)"
              >
                <template #icon
                  ><LucideChevronLeft class="size-4" aria-hidden="true"
                /></template>
              </Button>
              <Button
                size="md"
                :label="__('Today')"
                @click="show(thisMonthKey)"
              />
              <Button size="md" :aria-label="__('Next month')" @click="move(1)">
                <template #icon
                  ><LucideChevronRight class="size-4" aria-hidden="true"
                /></template>
              </Button>
              <p
                class="ml-1 mr-auto whitespace-nowrap text-2xl font-bold text-ink-gray-9"
                aria-live="polite"
              >
                {{ dayjs(`${at}-01`).format("MMMM YYYY") }}
              </p>
              <FormControl
                v-model="search"
                class="w-full sm:w-48"
                size="md"
                type="text"
                :placeholder="__('Search employees')"
                :aria-label="__('Search employees')"
              >
                <template #prefix
                  ><LucideSearch
                    class="size-4 text-ink-gray-5"
                    aria-hidden="true"
                /></template>
              </FormControl>
              <FormControl
                v-model="department"
                class="w-full sm:w-48"
                size="md"
                type="select"
                :options="departments"
                :aria-label="__('Department')"
              />
            </div>

            <div
              v-if="board?.leaves.length"
              class="flex flex-wrap items-center gap-2 px-4 pb-4"
              role="group"
              :aria-label="__('Leave types to show')"
            >
              <button
                v-for="t in types"
                :key="t.name"
                type="button"
                class="flex h-8 items-center gap-2 rounded-full pl-3 pr-1.5 text-xs font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                :class="
                  t.on ? '' : 'bg-surface-gray-2 text-ink-gray-6 line-through'
                "
                :style="
                  t.on ? { background: t.tone.soft, color: t.tone.ink } : {}
                "
                :aria-pressed="t.on"
                :title="t.on ? __('Hide {0}', t.name) : __('Show {0}', t.name)"
                @click="toggleType(t.name)"
              >
                {{ t.name }}
                <span
                  class="min-w-5 rounded-full px-1.5 py-0.5 text-center text-ink-base tabular-nums"
                  :style="{
                    background: t.on ? t.tone.ink : 'var(--ink-gray-6)',
                  }"
                  >{{ t.count }}</span
                >
              </button>
              <span
                class="ml-1 flex items-center gap-2 text-xs text-ink-gray-6"
              >
                <span
                  class="h-3.5 w-6 rounded border-2 border-dashed border-outline-gray-5"
                  aria-hidden="true"
                />
                {{ __("Waiting for approval") }}
              </span>
              <span
                class="ml-1 flex items-center gap-1.5 text-xs text-ink-gray-6"
              >
                <span class="font-semibold text-ink-gray-9" aria-hidden="true"
                  >½</span
                >
                {{ __("Half day") }}
              </span>
            </div>

            <TaskyState
              v-if="!board && month.error"
              class="border-t border-outline-gray-2 py-10"
              error
              :icon="LucideCircleAlert"
              :title="__('Couldn\'t load the leave')"
              :message="
                errorText(
                  month.error,
                  __('Check your connection and try again.')
                )
              "
            >
              <Button :label="__('Try again')" @click="load" />
            </TaskyState>
            <div
              v-else-if="!board"
              class="h-[720px] animate-pulse border-t border-outline-gray-2 bg-surface-gray-3"
              role="status"
              :aria-label="__('Loading')"
            />
            <template v-else>
              <p
                v-if="!shown.length"
                class="border-t border-outline-gray-2 px-4 py-3 text-p-sm text-ink-gray-6"
                role="status"
              >
                {{ emptyText }}
              </p>
              <!-- a phone: the days with someone away -->
              <ul
                v-if="isMobileView"
                class="divide-y divide-outline-gray-1 border-t border-outline-gray-2"
                role="list"
              >
                <li
                  v-for="d in agenda"
                  :key="d.date"
                  class="flex gap-3 px-4 py-3"
                >
                  <span
                    class="w-12 shrink-0 pt-1.5 text-xs font-semibold"
                    :class="
                      d.date === today ? 'text-brand-ink' : 'text-ink-gray-7'
                    "
                    >{{ dayjs(d.date).format("ddd D") }}</span
                  >
                  <span
                    v-if="d.off && !d.people.length"
                    class="pt-1.5 text-xs font-semibold text-ink-gray-7"
                    >{{ d.holiday ?? __("Holiday") }}</span
                  >
                  <span v-else class="flex min-w-0 flex-1 flex-col gap-1.5">
                    <button
                      v-for="l in d.people"
                      :key="l.name"
                      type="button"
                      class="flex min-h-9 items-center gap-2 rounded-lg px-2 text-left text-sm font-medium text-ink-gray-9 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                      :style="{ background: tone(l.leave_type).soft }"
                      :aria-label="leaveLabel(l)"
                      @click="open({ leave: l.name })"
                    >
                      <PersonAvatar
                        :name="l.employee_name"
                        size="xs"
                        :fill="tone(l.leave_type).ink"
                      />
                      <span class="min-w-0 flex-1 truncate">{{
                        l.employee_name
                      }}</span>
                      <span v-if="l.waiting" class="shrink-0 text-xs">{{
                        __("Waiting")
                      }}</span>
                    </button>
                  </span>
                </li>
              </ul>
              <HrLeaveMonth
                v-else
                :days="board.days"
                :leaves="shown"
                :today="today"
                :selected="leave?.name ?? null"
                :selected-day="day?.date ?? null"
                :tone="tone"
                :leave-label="leaveLabel"
                @leave="(name) => open({ leave: name })"
                @day="(date) => open({ day: date })"
              />
            </template>
          </section>

          <HrLeaveDetails
            v-if="board && (leave || day)"
            :leave="leave"
            :day="day"
            :shown="shown"
            :balances="balances.data ?? null"
            :linked="board.erp.available"
            :tone="tone"
            :describe="describe"
            @close="close"
            @leave="(name) => open({ leave: name })"
            @changed="changed"
          />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import PersonAvatar from "@/components/PersonAvatar.vue";
import TaskyState from "@/components/TaskyState.vue";
import { useScreenSize } from "@/composables/screen";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, dayjs, FormControl } from "frappe-ui";
import { computed, nextTick, ref } from "vue";
import LucideChevronLeft from "~icons/lucide/chevron-left";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideClock from "~icons/lucide/clock";
import LucideInfo from "~icons/lucide/info";
import LucidePlus from "~icons/lucide/plus";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import LucideSearch from "~icons/lucide/search";
import { dayText, rangeText } from "./hrDashboard";
import HrHero from "./HrHero.vue";
import HrLeaveDetails from "./HrLeaveDetails.vue";
import HrLeaveMonth from "./HrLeaveMonth.vue";
import { recordRoute } from "./hrRecord";
import { hrStepRoute } from "./hrStepRoutes";
import {
  awayOn,
  halfDayOnly,
  leaveTones,
  type CalendarLeave,
  type LeaveCalendar,
} from "./leaveCalendar";
import { useHrData } from "./useHrData";

/** People named in the hero before "+N more". */
const AWAY_SHOWN = 5;
const { isMobileView } = useScreenSize();

// each month read is kept, so going back is instant and a late answer lands in its own month
const boards = ref<Record<string, LeaveCalendar>>({});
const thisMonthKey = dayjs().format("YYYY-MM");
const at = ref(thisMonthKey);
const month = createResource({
  url: "helpdesk.api.hr_leave.get_leave_calendar",
  onSuccess: (answer: LeaveCalendar) => {
    boards.value[answer.month] = answer;
  },
});
const balances = createResource({
  url: "helpdesk.api.hr_leave.get_leave_balances",
  auto: true,
});
const { state, refresh: refreshParts } = useHrData(["leave_requests"], false);
const waiting = computed(
  () => state.value.leave_requests.data?.rows?.length ?? 0
);

const board = computed(() => boards.value[at.value] ?? null);
const thisMonth = computed(() => boards.value[thisMonthKey] ?? null);
const today = computed(
  () => thisMonth.value?.today ?? dayjs().format("YYYY-MM-DD")
);

function load() {
  return month.fetch({ month: at.value });
}
load();

function show(key: string) {
  if (key === at.value) return;
  at.value = key;
  selection.value = {};
  if (!board.value) load();
}
function move(by: number) {
  show(dayjs(`${at.value}-01`).add(by, "month").format("YYYY-MM"));
}

async function refresh() {
  // every month is read again when next shown; the one on screen stays until its answer
  boards.value = board.value ? { [at.value]: board.value } : {};
  await Promise.allSettled([load(), refreshParts(), balances.reload()]);
  // the hero needs this month's, when another one is on screen
  if (!thisMonth.value) month.fetch({ month: thisMonthKey });
}
function changed() {
  close();
  refresh();
}

// what the panel shows: a leave, or a day
type Selection = { leave?: string; day?: string };
const selection = ref<Selection>({});
let opener: HTMLElement | null = null;
const leave = computed(
  () =>
    board.value?.leaves.find((l) => l.name === selection.value.leave) ?? null
);
const day = computed(
  () => board.value?.days.find((d) => d.date === selection.value.day) ?? null
);
function open(what: Selection) {
  if (!leave.value && !day.value)
    opener = document.activeElement as HTMLElement | null;
  selection.value = what;
}
function openToday(what: Selection) {
  show(thisMonthKey);
  open(what);
}
async function close() {
  selection.value = {};
  await nextTick();
  if (opener?.isConnected) opener.focus();
  opener = null;
}

const todayCell = computed(() =>
  thisMonth.value?.days.find((d) => d.date === today.value)
);
const awayToday = computed(() =>
  todayCell.value
    ? awayOn(thisMonth.value?.leaves ?? [], todayCell.value).filter(
        (l) => !l.waiting
      )
    : []
);
const noneToday = computed(() => {
  const cell = todayCell.value;
  if (cell?.off === "holiday")
    return __("No one, it is a holiday: {0}", cell.holiday ?? "");
  return cell?.off ? __("No one, it is a weekly off") : __("No one");
});

const search = ref("");
const department = ref("");
const hidden = ref<string[]>([]);
const typeOf = (l: CalendarLeave) => l.leave_type ?? __("Leave");

const departments = computed(() => [
  { label: __("All departments"), value: "" },
  ...[
    ...new Set(
      Object.values(boards.value).flatMap((b) =>
        b.leaves.map((l) => l.department)
      )
    ),
  ]
    .filter((d): d is string => !!d)
    .sort()
    .map((d) => ({ label: d, value: d })),
]);

const shown = computed(() => {
  const words = search.value.trim().toLowerCase();
  return (board.value?.leaves ?? []).filter(
    (l) =>
      !hidden.value.includes(typeOf(l)) &&
      (!department.value || l.department === department.value) &&
      l.employee_name.toLowerCase().includes(words)
  );
});

// from every month read, in the order met, so a type keeps its colour between months
const tones = computed(() =>
  leaveTones([
    ...new Set(
      Object.values(boards.value).flatMap((b) => b.leaves.map(typeOf))
    ),
  ])
);
const FALLBACK = { ink: "var(--ink-gray-6)", soft: "var(--surface-gray-3)" };
const tone = (leaveType: string | null) =>
  tones.value[leaveType ?? __("Leave")] ?? FALLBACK;

const types = computed(() => {
  const leaves = board.value?.leaves ?? [];
  return [...new Set(leaves.map(typeOf))].sort().map((name) => ({
    name,
    count: leaves.filter((l) => typeOf(l) === name).length,
    tone: tone(name),
    on: !hidden.value.includes(name),
  }));
});
function toggleType(name: string) {
  hidden.value = hidden.value.includes(name)
    ? hidden.value.filter((t) => t !== name)
    : [...hidden.value, name];
}

const emptyText = computed(() => {
  if (board.value?.leaves.length)
    return __("No leave matches your search or filters.");
  // without the ERP site an empty month may only be one the hub doesn't keep
  return board.value?.erp.available
    ? __("No one is on leave this month.")
    : __("The hub has no saved leave for this month.");
});

const agenda = computed(() =>
  (board.value?.days ?? [])
    .map((d) => ({ ...d, people: awayOn(shown.value, d) }))
    .filter((d) => d.people.length || d.off === "holiday")
);

function describe(l: CalendarLeave) {
  return [
    typeOf(l),
    halfDayOnly(l)
      ? __("half day")
      : l.half_day_on
      ? __("half day on {0}", dayText(l.half_day_on))
      : null,
    l.waiting ? __("waiting for approval") : null,
  ]
    .filter(Boolean)
    .join(", ");
}
const leaveLabel = (l: CalendarLeave) =>
  `${l.employee_name}: ${describe(l)}, ${rangeText(l.from_date, l.to_date)}`;
</script>
