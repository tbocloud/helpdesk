<template>
  <!-- Log a follow-up: what was done on the lead, how it went, and the next follow-up date.
       The activity goes to the lead's Timeline as a note; the date moves the lead's
       next_follow_up, which the Follow-up cards, the overdue tag and the reminders go by. -->
  <div v-if="!open" class="mt-3">
    <Button
      v-if="canWrite"
      size="sm"
      variant="subtle"
      :label="__('Log follow-up')"
      @click="start"
    >
      <template #prefix>
        <LucideCalendarClock class="size-3.5" aria-hidden="true" />
      </template>
    </Button>
  </div>

  <form
    v-else
    class="mt-3 flex flex-col gap-3 border-t border-outline-gray-1 pt-3"
    @submit.prevent="save"
  >
    <!-- 1. what was done -->
    <fieldset class="flex flex-col gap-1.5">
      <legend class="mb-1.5 text-xs font-medium text-ink-gray-7">
        {{ __("What did you do?") }}
      </legend>
      <div class="flex flex-wrap gap-1.5">
        <Button
          v-for="choice in ACTIVITIES"
          :key="choice.value"
          size="sm"
          :label="choice.label"
          :variant="activity === choice.value ? 'solid' : 'outline'"
          :aria-pressed="activity === choice.value"
          @click="activity = choice.value"
        />
      </div>
    </fieldset>

    <!-- 2. how it went -->
    <fieldset class="flex flex-col gap-1.5">
      <legend class="mb-1.5 text-xs font-medium text-ink-gray-7">
        {{ __("How did it go?") }}
      </legend>
      <div class="flex flex-wrap gap-1.5">
        <Button
          v-for="choice in RESULTS"
          :key="choice"
          size="sm"
          :label="choice"
          :variant="result === choice ? 'solid' : 'outline'"
          :aria-pressed="result === choice"
          @click="result = choice"
        />
      </div>
    </fieldset>

    <!-- 3. the details -->
    <FormControl
      v-model="notes"
      type="textarea"
      :rows="3"
      :label="__('Notes')"
      :placeholder="
        __('What was discussed, what they asked for, what comes next…')
      "
    />

    <!-- 4. the next follow-up, or none: the lead needs no more follow-ups -->
    <div class="flex flex-col gap-1.5">
      <FormControl
        v-if="!noFollowUp"
        v-model="nextDate"
        type="date"
        :label="__('Next follow-up')"
        :min="today"
      />
      <p v-else class="text-p-sm text-ink-gray-7">
        {{
          __("No next follow-up: the date is cleared and its reminders stop.")
        }}
      </p>
      <div class="flex flex-wrap gap-1.5">
        <Button
          v-for="quick in QUICK"
          :key="quick.days"
          size="sm"
          :label="quick.label"
          :variant="
            !noFollowUp && nextDate === quickDate(quick.days)
              ? 'solid'
              : 'outline'
          "
          @click="pickDate(quickDate(quick.days))"
        />
        <Button
          size="sm"
          :label="__('No follow-up')"
          :variant="noFollowUp ? 'solid' : 'outline'"
          :aria-pressed="noFollowUp"
          @click="clearDate"
        />
      </div>
    </div>

    <p v-if="errorMessage" class="text-p-xs text-danger">{{ errorMessage }}</p>

    <div class="flex gap-2">
      <Button
        type="submit"
        size="sm"
        variant="solid"
        :label="__('Save')"
        :loading="saving"
        :disabled="!canSave"
      />
      <Button
        size="sm"
        :label="__('Cancel')"
        :disabled="saving"
        @click="open = false"
      />
    </div>
  </form>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, call, dayjs, FormControl, toast } from "frappe-ui";
import { computed, ref } from "vue";
import LucideCalendarClock from "~icons/lucide/calendar-clock";

const props = defineProps<{
  leadId: string;
  /** the lead's next_follow_up (YYYY-MM-DD), empty when none is set */
  date?: string | null;
  canWrite?: boolean;
}>();
const emit = defineEmits<{ saved: [date: string] }>();

const ACTIVITIES = [
  { value: "Call", label: __("Call") },
  { value: "WhatsApp", label: __("WhatsApp") },
  { value: "Email", label: __("Email") },
  { value: "Meeting", label: __("Meeting") },
  { value: "Site visit", label: __("Site visit") },
  { value: "Other", label: __("Other") },
];
const RESULTS = [
  __("Spoke / replied"),
  __("No response"),
  __("Asked to call later"),
  __("Interested"),
  __("Not interested"),
];
const QUICK = [
  { label: __("Tomorrow"), days: 1 },
  { label: __("In 3 days"), days: 3 },
  { label: __("Next week"), days: 7 },
  { label: __("In 2 weeks"), days: 14 },
];

const open = ref(false);
const saving = ref(false);
const activity = ref("");
const result = ref("");
const notes = ref("");
const nextDate = ref("");
// "No follow-up": the lead's date is cleared instead of moved
const noFollowUp = ref(false);
const errorMessage = ref("");
const today = dayjs().format("YYYY-MM-DD");

const quickDate = (days: number) =>
  dayjs().add(days, "day").format("YYYY-MM-DD");

function pickDate(day: string) {
  noFollowUp.value = false;
  nextDate.value = day;
}

function clearDate() {
  noFollowUp.value = true;
  nextDate.value = "";
}

// what Save changes on the lead's date: a new one, cleared, or nothing
const dateChange = computed<"set" | "clear" | null>(() => {
  if (noFollowUp.value) return props.date ? "clear" : null;
  return nextDate.value && nextDate.value !== props.date ? "set" : null;
});

// something to record, or a date change (on its own it just moves or clears the follow-up)
const canSave = computed(
  () =>
    !saving.value &&
    (!!activity.value || !!notes.value.trim() || !!dateChange.value)
);

function start() {
  activity.value = "";
  result.value = "";
  notes.value = "";
  noFollowUp.value = false;
  // an overdue date starts at today, so it isn't saved in the past again by mistake
  const current = props.date ? dayjs(props.date) : null;
  nextDate.value =
    current && !current.isBefore(dayjs(), "day")
      ? current.format("YYYY-MM-DD")
      : "";
  errorMessage.value = "";
  open.value = true;
}

// the Timeline note: "Follow-up · Call · Interested — notes (next follow-up: 10 Dec 2026)"
function activityNote() {
  const head = [__("Follow-up"), activity.value, result.value]
    .filter(Boolean)
    .join(" · ");
  const parts = [head];
  if (notes.value.trim()) parts.push(`— ${notes.value.trim()}`);
  if (dateChange.value === "set")
    parts.push(
      `(${__(
        "next follow-up: {0}",
        dayjs(nextDate.value).format("D MMM YYYY")
      )})`
    );
  else if (noFollowUp.value) parts.push(`(${__("no further follow-up")})`);
  return parts.join(" ");
}

async function save() {
  if (!canSave.value) return;
  if (
    (activity.value || notes.value.trim()) &&
    !nextDate.value &&
    !noFollowUp.value
  ) {
    errorMessage.value = __(
      "Pick the next follow-up date, or No follow-up if the lead needs none."
    );
    return;
  }
  saving.value = true;
  errorMessage.value = "";
  const change = dateChange.value;
  const hasActivity = !!activity.value || !!notes.value.trim();
  try {
    // 1. the activity, on the lead's Timeline
    if (hasActivity)
      await call("helpdesk.api.leads.add_note", {
        name: props.leadId,
        note: activityNote(),
      });
    // 2. the next follow-up date, or none (the same call the Edit form makes; the server
    //    closes the follow-up ToDos the change leaves behind)
    if (change)
      await call("helpdesk.api.leads.update_lead", {
        name: props.leadId,
        data: { next_follow_up: change === "set" ? nextDate.value : null },
      });
    toast.success(
      change === "set"
        ? __(
            "Follow-up logged. Next one on {0}.",
            dayjs(nextDate.value).format("D MMM YYYY")
          )
        : change === "clear"
        ? __("Follow-up logged. No next follow-up.")
        : __("Follow-up logged.")
    );
    open.value = false;
    emit("saved", change === "clear" ? "" : nextDate.value);
  } catch (e) {
    errorMessage.value = errorText(
      e,
      __("Couldn't save the follow-up. Try again.")
    );
  } finally {
    saving.value = false;
  }
}
</script>
