<template>
  <Dialog
    :open="!!task"
    :title="title"
    :message="task?.subject"
    size="md"
    @update:open="onOpenChange"
  >
    <form
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="submit"
    >
      <!-- one row per day worked, filled in from the timer's sessions, so each day's
           hours land on that day in the timesheet -->
      <div
        v-if="nothingLeft && !partial"
        class="flex flex-col gap-2 rounded-md border border-outline-gray-2 px-3 py-3"
      >
        <p class="flex items-start gap-2 text-p-sm text-ink-gray-7">
          <LucideHourglass
            class="mt-0.5 size-4 shrink-0 text-warning"
            aria-hidden="true"
          />
          <span>
            {{
              __(
                "Today's timesheet takes no more hours. You can still complete the task; time past the work day goes on an overtime sheet, in Timesheets."
              )
            }}
          </span>
        </p>
        <Checkbox
          v-model="withoutHours"
          :label="__('Complete without adding hours')"
        />
      </div>
      <fieldset
        v-if="!skipsHours"
        class="flex flex-col gap-2"
        :aria-describedby="shownHoursError ? hoursErrorId : undefined"
        :aria-invalid="shownHoursError ? true : undefined"
      >
        <legend class="mb-1.5 text-xs text-ink-gray-5">
          {{ __("Time worked") }} <span class="text-danger">*</span>
        </legend>
        <div
          v-if="daysLoading && !rows.length"
          class="h-8 animate-pulse rounded bg-surface-gray-2"
          aria-hidden="true"
        />
        <div
          v-for="(row, index) in rows"
          :key="row.key"
          class="flex flex-col gap-1"
        >
          <div class="flex flex-wrap items-start gap-2">
            <TextInput
              v-model="row.date"
              type="date"
              class="min-w-32 flex-1"
              :max="today"
              :min="earliest"
              :aria-label="__('Day {0}', String(index + 1))"
            />
            <EstimateInput
              v-model="row.hours"
              class="w-44 shrink-0"
              :label="__('Time worked on day {0}', String(index + 1))"
              hide-label
            />
            <Button
              v-if="rows.length > 1"
              variant="ghost"
              :label="__('Remove this day')"
              :tooltip="__('Remove this day')"
              @click="rows.splice(index, 1)"
            >
              <template #icon>
                <LucideX class="size-4" aria-hidden="true" />
              </template>
            </Button>
          </div>
          <p class="text-p-xs tabular-nums text-ink-gray-5">
            <template v-if="timerOn(row.date)">
              {{ __("From the timer: {0}", timeLabel(timerOn(row.date))) }} ·
            </template>
            {{ leftLabel(row) }}
          </p>
        </div>
        <div class="flex items-center justify-between gap-2">
          <Button
            variant="ghost"
            :label="__('Add another day')"
            @click="addRow()"
          >
            <template #prefix>
              <LucidePlus class="size-4" aria-hidden="true" />
            </template>
          </Button>
          <span
            v-if="rows.length > 1"
            class="text-sm tabular-nums text-ink-gray-7"
          >
            {{ __("Total {0}", timeLabel(totalHours)) }}
          </span>
        </div>
        <p
          v-if="shownHoursError"
          :id="hoursErrorId"
          class="text-p-xs text-danger"
          role="alert"
        >
          {{ shownHoursError }}
        </p>
      </fieldset>
      <Textarea
        v-model="notes"
        required
        :label="__('Notes')"
        :placeholder="
          partial ? __('What was done so far?') : __('What was done?')
        "
        :rows="3"
        :error="shownNotesError"
        @blur="notesTouched = true"
      />

      <!-- uploads straight to the task, as in its details: a screenshot of the finished work -->
      <TaskAttachments
        v-if="task"
        :task="task.name"
        @changed="emit('attachments-changed')"
      />

      <!-- over the estimate: the extra hours wait for the project manager (docs/extra-hours.md);
           only completing asks for them, so logging work so far stays within it -->
      <div
        v-if="overBy > 0 && !partial"
        class="flex flex-col gap-3 rounded-md border border-outline-gray-2 px-3 py-3"
      >
        <p class="flex items-start gap-2 text-p-sm text-ink-gray-7">
          <LucideHourglass
            class="mt-0.5 size-4 shrink-0 text-warning"
            aria-hidden="true"
          />
          <span>
            {{
              __(
                "{0} over the {1} estimate. The hours within it are logged now; the extra {0} go to the project manager with your explanation, and the task goes to review.",
                timeLabel(overBy),
                timeLabel(estimate)
              )
            }}
          </span>
        </p>
        <Textarea
          v-model="extraReason"
          required
          :label="__('Why the extra hours?')"
          :placeholder="__('e.g. The client added 300 ledgers to the import')"
          :rows="2"
          maxlength="1000"
          :error="shownExtraError"
          @blur="extraTouched = true"
        />
      </div>

      <p
        v-if="!skipsHours"
        class="flex items-start gap-2 text-p-sm text-ink-gray-6"
      >
        <LucideTimer
          class="mt-0.5 size-4 shrink-0 text-ink-gray-5"
          aria-hidden="true"
        />
        {{
          partial
            ? __(
                "The hours and notes are saved to your timesheet, one timesheet per day. The timer stops and the task stays where it is."
              )
            : __(
                "The hours and notes are saved to your timesheet, one timesheet per day."
              )
        }}
      </p>

      <div
        v-if="serverError"
        role="alert"
        class="flex items-start gap-2 rounded-md bg-danger-soft px-3 py-2 text-p-sm text-danger"
      >
        <LucideCircleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <span>{{ serverError }}</span>
      </div>
    </form>

    <template #actions="{ close }">
      <div class="flex justify-end gap-2">
        <Button :label="__('Cancel')" @click="close" />
        <Button
          variant="solid"
          type="submit"
          :form="formId"
          :label="partial ? __('Log hours') : title"
          :loading="saving"
        >
          <template #prefix>
            <LucideCircleCheck class="size-4" aria-hidden="true" />
          </template>
        </Button>
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { errorText } from "@/utils";
import { __ } from "@/translation";
import {
  Button,
  Checkbox,
  Dialog,
  TextInput,
  Textarea,
  call,
  createResource,
  dayjs,
  dayjsLocal,
  toast,
} from "frappe-ui";
import { computed, ref, useId, watch } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideHourglass from "~icons/lucide/hourglass";
import LucidePlus from "~icons/lucide/plus";
import LucideTimer from "~icons/lucide/timer";
import LucideX from "~icons/lucide/x";
import { PENDING_REVIEW, formatEstimate } from "../taskMeta";
import EstimateInput from "./EstimateInput.vue";
import TaskAttachments from "./TaskAttachments.vue";

/** A day's cap: MAX_HOURS_PER_COMPLETION in helpdesk/tasky/api.py. */
const MAX_HOURS = 24;

interface CompletableTask {
  name: string;
  subject?: string;
  creation?: string;
  custom_timer_start?: string | null;
  custom_timer_elapsed?: number | null;
}

interface CompleteResult {
  status: string;
  /** one per day worked */
  timesheets?: string[];
  /** none when it was completed without hours */
  timesheet: string | null;
  timesheet_status: "Submitted" | "Draft";
  /** the ones that couldn't be submitted and were kept as drafts */
  draft_timesheets?: string[];
  hours_logged: number;
  /** hours over the estimate waiting for the project manager */
  extra_hours?: number;
}

const props = defineProps<{
  /** The task to complete; the dialog is open while this is set. */
  task: CompletableTask | null;
  /**
   * Hours the page's own timer shows for the task. Without it, the tracked
   * time is worked out from the task's timer fields.
   */
  trackedHours?: number | null;
  /** Send it to the lead for review even on a project that doesn't ask for one. */
  forReview?: boolean;
  /**
   * Log the work done so far on a task that isn't finished: the same hours and notes,
   * saved to the timesheet, and the task keeps its status (log_partial_work).
   */
  partial?: boolean;
}>();

const emit = defineEmits<{
  "update:task": [value: null];
  completed: [result: CompleteResult];
  /** Hours of an unfinished task were logged (`partial`). */
  logged: [result: CompleteResult];
  /** An image or video was added or removed, even if the task isn't completed after all. */
  "attachments-changed": [];
}>();

interface DayRow {
  key: number;
  date: string;
  /** typed as hours and minutes, kept in hours; 0 while empty */
  hours: number;
}

interface CompletionDay {
  date: string;
  hours: number;
}

const formId = `tasky-complete-task-${useId()}`;
const rows = ref<DayRow[]>([]);
const notes = ref("");
const hoursTouched = ref(false);
const notesTouched = ref(false);
const hoursErrorId = `${formId}-hours-error`;
// the site's today, from the server when the days load (the browser's clock and time zone
// can differ from the site's); the browser's until then
const today = ref(dayjs().format("YYYY-MM-DD"));
// hours still free on each day (a day holds at most the work day, counting what the person
// already has on it), and the oldest day hours can be typed in for: both from the server
const left = ref<Record<string, number>>({});
// the earliest day hours may be typed in for (HD Work Settings' hand_entry_days)
const oldest = ref("");
// what the timer recorded on each day: kept by date, not by row, so a row moved to another
// day shows (and is checked against) that day's timer hours, as the server checks them
const timerByDay = ref<Record<string, number>>({});
// the day is full, so there are no hours to ask for: the task can be completed without any
const nothingLeft = ref(false);
const withoutHours = ref(false);
const skipsHours = computed(
  () => nothingLeft.value && withoutHours.value && !props.partial
);
const earliest = computed(() =>
  props.task?.creation
    ? dayjsLocal(props.task.creation).format("YYYY-MM-DD")
    : undefined
);
let nextKey = 0;

function addRow(date = "", hours = 0) {
  rows.value.push({ key: nextKey++, date, hours });
}

// the days the task's timer ran, from its saved sessions; only the latest request's answer
// counts, so a slow reply for a task closed a moment ago never fills another task's rows
const daysLoading = ref(false);
let daysRequest = 0;

async function loadDays(task: string) {
  const request = ++daysRequest;
  daysLoading.value = true;
  try {
    const data: {
      today: string;
      yesterday: string;
      oldest?: string;
      days: CompletionDay[];
      left: Record<string, number>;
      estimate?: number;
      logged?: number;
      waiting?: number;
      waiting_reason?: string | null;
      nothing_left?: boolean;
    } = await call("helpdesk.tasky.api.get_completion_days", { task });
    if (request !== daysRequest || props.task?.name !== task) return;
    today.value = data.today || today.value;
    estimate.value = data.estimate || 0;
    loggedBefore.value = data.logged || 0;
    waiting.value = data.waiting || 0;
    extraReason.value = data.waiting_reason || "";
    // an older server sends only yesterday, the earliest day it used to allow
    oldest.value = data.oldest || data.yesterday || "";
    left.value = data.left || {};
    nothingLeft.value = withoutHours.value = !!data.nothing_left;
    fillRows(data.days || []);
  } catch {
    // without the days, the timer's total goes on today, as before
    if (request === daysRequest && props.task?.name === task) fallbackRow();
  } finally {
    if (request === daysRequest) daysLoading.value = false;
  }
}

// each day to the nearest quarter hour; a few minutes on a day round to nothing and are
// left out, unless that leaves no time at all
function fillRows(data: CompletionDay[]) {
  rows.value = [];
  timerByDay.value = Object.fromEntries(
    data.map((d) => [d.date, Math.round(d.hours * 100) / 100])
  );
  for (const d of data) {
    const hours = Math.min(
      Math.round(d.hours * 4) / 4,
      leftFor(d.date) ?? MAX_HOURS
    );
    if (hours > 0) addRow(d.date, hours);
  }
  const tracked = data.reduce((n, d) => n + d.hours, 0);
  if (!rows.value.length && tracked > 0) {
    const last = data[data.length - 1];
    addRow(last.date, roundToQuarter(tracked));
  }
  if (!rows.value.length) fallbackRow();
}

function fallbackRow() {
  if (!props.task) return;
  rows.value = [];
  const tracked = roundToQuarter(props.trackedHours ?? timerHours(props.task));
  timerByDay.value = tracked ? { [today.value]: tracked } : {};
  addRow(today.value, tracked);
}

const completeTask = createResource({
  url: "helpdesk.tasky.api.complete_task",
  onSuccess(data: CompleteResult) {
    announce(data);
    emit("completed", data);
    emit("update:task", null);
  },
  // shown inline so the hours and notes aren't lost
  onError() {},
});

const logPartialWork = createResource({
  url: "helpdesk.tasky.api.log_partial_work",
  onSuccess(data: CompleteResult) {
    const logged = String(data.hours_logged);
    if (data.timesheet_status === "Draft")
      toast.warning(
        __(
          "{0}h saved to {1}; kept as a draft, as it couldn't be submitted.",
          logged,
          sheetsLabel(data)
        )
      );
    else
      toast.success(
        __(
          "{0}h logged to {1} · the task stays open",
          logged,
          sheetsLabel(data)
        )
      );
    emit("logged", data);
    emit("update:task", null);
  },
  onError() {},
});

const title = computed(() => {
  if (props.partial) return __("Log work so far");
  return props.forReview ? __("Send for review") : __("Complete task");
});
const saving = computed(() => completeTask.loading || logPartialWork.loading);

function timerOn(date: string): number {
  return timerByDay.value[date] ?? 0;
}

// what may be logged for an older day: the timer's hours as the dialog rounds them (to the
// quarter hour, never under 0.25), as the server allows (time_sessions.timer_allowance)
function timerAllowance(tracked: number) {
  if (!(tracked > 0)) return 0;
  return Math.max(tracked, Math.round(tracked * 4) / 4, 0.25);
}

function leftFor(date: string): number | undefined {
  return date in left.value ? left.value[date] : undefined;
}

// "1 h 30 min", as the time is typed; "0 h" for none
function timeLabel(hours: number) {
  return hours >= 0.01 ? formatEstimate(hours) : __("{0} h", "0");
}

function leftLabel(row: DayRow) {
  const free = leftFor(row.date);
  if (free === undefined) return "";
  return row.date === today.value
    ? __("{0} left today", timeLabel(free))
    : __("{0} left this day", timeLabel(free));
}

const totalHours = computed(() =>
  skipsHours.value
    ? 0
    : Math.round(rows.value.reduce((n, r) => n + r.hours, 0) * 100) / 100
);

const hoursError = computed(() => {
  if (skipsHours.value) return "";
  if (!rows.value.length) return __("Enter the hours you worked on this task.");
  const seen = new Set<string>();
  for (const row of rows.value) {
    if (!row.date) return __("Pick the date for each day's hours.");
    if (row.date > today.value)
      return __(
        "{0} hasn't come yet; log hours only for days you worked.",
        row.date
      );
    if (earliest.value && row.date < earliest.value)
      return __("{0} is before this task was created.", row.date);
    if (seen.has(row.date))
      return __(
        "{0} is listed twice. Put that day's hours in one row.",
        row.date
      );
    seen.add(row.date);
    const h = row.hours;
    if (!(h > 0))
      return rows.value.length > 1
        ? __("Enter the hours or minutes for each day, or remove the day.")
        : __("Enter the hours or minutes you worked.");
    if (h > MAX_HOURS)
      return __("A day has at most {0} hours.", String(MAX_HOURS));
    // typed-in hours are for today and the last few working days; older days only take
    // what the timer recorded on them
    if (
      oldest.value &&
      row.date < oldest.value &&
      h > timerAllowance(timerOn(row.date)) + 0.01
    )
      return timerOn(row.date)
        ? __(
            "{0} is too long ago to enter more hours by hand: the timer recorded {1} on it, so you can log at most {2}. Hours can be typed in from {3} to today.",
            row.date,
            timeLabel(timerOn(row.date)),
            timeLabel(timerAllowance(timerOn(row.date))),
            oldest.value
          )
        : __(
            "{0} is too long ago to enter hours by hand: the timer recorded nothing on it. Hours can be typed in from {1} to today; ask a System Manager for an older day.",
            row.date,
            oldest.value
          );
    const free = leftFor(row.date);
    if (free !== undefined && h > free + 0.01)
      return __(
        "{0}: you can log at most {1} more; a working day has a limit. Time past it goes on an overtime sheet, in Timesheets.",
        row.date,
        timeLabel(free)
      );
  }
  return "";
});
const notesError = computed(() =>
  notes.value.trim() ? "" : __("Add a note on what was done.")
);

// hours over the task's estimate (with any still waiting from a completion that was
// sent back) need an explanation; the server splits and holds them (tasky.extra_hours)
const estimate = ref(0);
const loggedBefore = ref(0);
const waiting = ref(0);
const extraReason = ref("");
const extraTouched = ref(false);
const overBy = computed(() => {
  if (!(estimate.value > 0)) return 0;
  // held hours are asked for again only by completing (log_partial_work leaves them)
  const held = props.partial ? 0 : waiting.value;
  if (!(totalHours.value + held > 0)) return 0;
  const over = loggedBefore.value + totalHours.value + held - estimate.value;
  return over > 0.01 ? Math.round(over * 100) / 100 : 0;
});
const extraError = computed(() => {
  if (!(overBy.value > 0)) return "";
  if (props.partial)
    return __(
      "That goes {0} over the {1} estimate. Log the hours within it, or complete the task to send the extra hours to the project manager.",
      timeLabel(overBy.value),
      timeLabel(estimate.value)
    );
  return extraReason.value.trim()
    ? ""
    : __("Explain the extra hours for the project manager.");
});
const shownExtraError = computed(() =>
  extraTouched.value ? extraError.value || undefined : undefined
);

const isValid = computed(
  () => !hoursError.value && !notesError.value && !extraError.value
);

// the days' problems show once Complete is pressed, then follow the edits; so Complete is
// never disabled (a disabled button can't be pressed, which hid why it was greyed out), and
// submit() refuses what isn't valid
const shownHoursError = computed(() => {
  if (!hoursTouched.value) return undefined;
  // logging work so far can't go over the estimate: said under the hours
  return (
    hoursError.value || (props.partial ? extraError.value : "") || undefined
  );
});
const shownNotesError = computed(() =>
  notesTouched.value ? notesError.value || undefined : undefined
);

const serverError = computed(() => {
  if (completeTask.error)
    return errorText(completeTask.error, __("Couldn't complete the task."));
  if (logPartialWork.error)
    return errorText(logPartialWork.error, __("Couldn't log the hours."));
  return "";
});

watch(
  () => props.task?.name,
  (name) => {
    if (!name || !props.task) return;
    rows.value = [];
    timerByDay.value = {};
    estimate.value = 0;
    loggedBefore.value = 0;
    waiting.value = 0;
    extraReason.value = "";
    nothingLeft.value = withoutHours.value = false;
    loadDays(name);
    notes.value = "";
    hoursTouched.value = false;
    notesTouched.value = false;
    extraTouched.value = false;
    completeTask.reset();
    logPartialWork.reset();
  },
  { immediate: true }
);

/** Paused time plus the running stretch, in hours. */
function timerHours(task: CompletableTask) {
  let tracked = Number(task.custom_timer_elapsed) || 0;
  if (task.custom_timer_start) {
    // the start is stored in the server's time zone
    const running = dayjs().diff(dayjsLocal(task.custom_timer_start), "second");
    if (running > 0) tracked += running / 3600;
  }
  return tracked;
}

// nearest quarter hour, never 0 for time that was tracked, and within the cap
function roundToQuarter(value: number) {
  if (!(value > 0)) return 0;
  return Math.min(Math.max(Math.round(value * 4) / 4, 0.25), MAX_HOURS);
}

function announce(data: CompleteResult) {
  const logged = String(data.hours_logged);
  if (data.extra_hours) {
    toast.info(
      __(
        "Sent to the project manager · {0}h logged, {1}h over the estimate waiting for approval",
        logged,
        String(data.extra_hours)
      )
    );
    return;
  }
  if (!data.timesheet) {
    toast.success(
      data.status === PENDING_REVIEW
        ? __("Sent to the project lead for review · no hours logged")
        : __("Completed · no hours logged")
    );
    return;
  }
  const sheets = sheetList(data);
  const where = sheetsLabel(data);
  if (data.timesheet_status === "Draft") {
    const drafts = data.draft_timesheets?.length
      ? data.draft_timesheets
      : sheets;
    toast.warning(
      drafts.length === sheets.length
        ? __(
            "Task done · {0}h saved to {1} as a draft, as it couldn't be submitted.",
            logged,
            where
          )
        : __(
            "Task done · {0}h saved to {1}; {2} kept as a draft, as it couldn't be submitted.",
            logged,
            where,
            drafts.join(", ")
          )
    );
  } else if (data.status === PENDING_REVIEW) {
    toast.info(
      __(
        "Sent to the project lead for review · {0}h logged to {1}",
        logged,
        where
      )
    );
  } else {
    toast.success(__("Completed · {0}h logged to {1}", logged, where));
  }
}

function sheetList(data: CompleteResult) {
  return data.timesheets?.length ? data.timesheets : [data.timesheet];
}

// one timesheet per day worked
function sheetsLabel(data: CompleteResult) {
  const sheets = sheetList(data);
  return sheets.length > 1
    ? __("{0} timesheets ({1})", String(sheets.length), sheets.join(", "))
    : __("timesheet {0}", sheets[0]);
}

function onOpenChange(open: boolean) {
  if (!open) emit("update:task", null);
}

function submit() {
  hoursTouched.value = true;
  notesTouched.value = true;
  extraTouched.value = true;
  if (!props.task || !isValid.value || saving.value) return;
  const days = skipsHours.value
    ? []
    : rows.value.map((r) => ({ date: r.date, hours: r.hours }));
  if (props.partial) {
    logPartialWork.submit({
      task: props.task.name,
      days,
      notes: notes.value.trim(),
    });
    return;
  }
  completeTask.submit({
    task: props.task.name,
    days,
    notes: notes.value.trim(),
    for_review: props.forReview,
    without_hours: skipsHours.value,
    extra_hours_reason: overBy.value > 0 ? extraReason.value.trim() : null,
  });
}
</script>
