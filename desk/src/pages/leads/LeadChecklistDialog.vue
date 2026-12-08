<template>
  <Dialog
    v-model:open="open"
    :title="
      data ? __('Checklist · {0}', data.lead_name) : __('Discovery checklist')
    "
    size="4xl"
  >
    <div class="flex flex-col gap-4">
      <p v-if="loading" class="py-10 text-center text-p-sm text-ink-gray-6">
        {{ __("Loading the checklist…") }}
      </p>
      <TaskyState
        v-else-if="loadError"
        error
        :icon="LucideCircleAlert"
        :title="__('Couldn\'t load the checklist')"
        :message="loadError"
      >
        <Button :label="__('Retry')" @click="load()" />
      </TaskyState>

      <template v-else-if="current">
        <!-- which meeting this is: the checklist is carried from one to the next -->
        <div class="flex flex-col gap-2">
          <div class="flex flex-wrap items-center gap-2">
            <span class="text-sm-medium text-ink-gray-8">{{
              __("Meeting")
            }}</span>
            <TabButtons
              :model-value="meetingNo"
              :buttons="meetingTabs"
              @update:model-value="pickMeeting"
            />
            <span v-if="dirty.length" class="text-p-xs text-ink-gray-6">
              {{ __("Save to switch meetings") }}
            </span>
          </div>
          <div
            class="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between"
          >
            <TabButtons
              v-if="checklists.length > 1"
              v-model="active"
              :buttons="tabs"
            />
            <p class="text-p-sm text-ink-gray-6">
              <template v-if="data?.lead_type">
                {{ __("Lead type: {0}", data.lead_type) }} ·
              </template>
              <template v-else>
                {{ __("No lead type yet: both checklists are offered.") }} ·
              </template>
              <span v-if="current.ready" class="font-mono tabular-nums">
                {{
                  __(
                    "{0} of {1} answered, {2} at this meeting",
                    counts.ticked,
                    counts.total,
                    counts.atMeeting
                  )
                }}
              </span>
            </p>
          </div>
        </div>

        <p
          v-if="restored.has(current.name)"
          role="status"
          class="flex flex-wrap items-center gap-2 rounded-lg border border-outline-gray-2 p-2.5 text-p-sm text-ink-gray-7"
        >
          {{ __("Your unsaved answers from last time are back.") }}
          <Button
            variant="ghost"
            size="sm"
            :label="__('Discard them')"
            @click="discardDraft(current)"
          />
        </p>

        <TaskyState
          v-if="!current.ready"
          :icon="LucideClipboardList"
          :title="__('{0} checklist not added yet', current.name)"
          :message="__('It shows here once the team has shared it.')"
        />
        <template v-else>
          <!-- this meeting's notes, and the earlier meetings' to read -->
          <div class="flex flex-col gap-2">
            <FormControl
              v-model="notes[current.name]"
              type="textarea"
              :rows="3"
              :label="__('Notes from the {0}', meetingLabel(meetingNo))"
              :placeholder="
                __('What was discussed, what the client asked, what comes next')
              "
            />
            <details
              v-if="earlierMeetings.length"
              class="rounded-lg border border-outline-gray-2 p-2.5"
            >
              <summary
                class="cursor-pointer rounded text-sm-medium text-ink-gray-8 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
              >
                {{
                  __(
                    "Notes from earlier meetings ({0})",
                    earlierMeetings.length
                  )
                }}
              </summary>
              <dl class="mt-2 flex flex-col gap-2">
                <div v-for="m in earlierMeetings" :key="m.no">
                  <dt class="text-xs text-ink-gray-6">
                    {{ m.label }} · {{ m.saved_by_name }} ·
                    {{ dayjs(m.saved_on).format("D MMM YYYY") }}
                  </dt>
                  <dd class="whitespace-pre-line text-p-sm text-ink-gray-8">
                    {{ m.notes || __("No notes were written.") }}
                  </dd>
                </div>
              </dl>
            </details>
          </div>

          <p v-if="current.purpose" class="text-p-sm text-ink-gray-7">
            {{ current.purpose }}
          </p>
          <ChecklistSection
            v-for="(section, index) in current.sections"
            :key="`${current.name}-${meetingNo}-${section.id}`"
            v-model:answers="forms[current.name]"
            :section="section"
            :number="index + 1"
            :meeting-no="meetingNo"
            :rounds="rounds[current.name] ?? {}"
          />
          <p
            v-if="current.reminder"
            class="rounded-lg bg-surface-gray-1 p-2.5 text-p-sm text-ink-gray-7"
          >
            {{ current.reminder }}
          </p>
        </template>
      </template>

      <p v-if="saveError" role="alert" class="text-p-sm text-danger">
        {{ saveError }}
      </p>
    </div>

    <template #actions="{ close }">
      <div
        class="flex flex-col-reverse gap-2 sm:flex-row sm:items-center sm:justify-between"
      >
        <!-- what was saved: a change not saved yet isn't in it -->
        <Dropdown v-if="current?.ready" :options="downloads">
          <Button :label="__('Download PDF')">
            <template #prefix>
              <LucideDownload class="size-4" aria-hidden="true" />
            </template>
            <template #suffix>
              <LucideChevronDown class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </Dropdown>
        <div class="flex items-center justify-end gap-2">
          <span
            v-if="savedMeeting && !dirty.length"
            class="text-p-xs text-ink-gray-6"
          >
            {{
              __(
                "Saved {0} by {1}",
                dayjs(savedMeeting.saved_on).format("D MMM, HH:mm"),
                savedMeeting.saved_by_name
              )
            }}
          </span>
          <Button :label="__('Close')" @click="close" />
          <Button
            variant="solid"
            :label="__('Save {0}', meetingLabel(meetingNo))"
            :disabled="!dirty.length"
            :loading="saving"
            @click="save()"
          />
        </div>
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import TaskyState from "@/components/TaskyState.vue";
import { CHECKLIST_DRAFTS_PREFIX, useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { useLocalStorage } from "@vueuse/core";
import {
  Button,
  call,
  dayjs,
  Dialog,
  Dropdown,
  FormControl,
  TabButtons,
  toast,
} from "frappe-ui";
import { computed, reactive, ref, watch } from "vue";
import LucideChevronDown from "~icons/lucide/chevron-down";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideClipboardList from "~icons/lucide/clipboard-list";
import LucideDownload from "~icons/lucide/download";
import ChecklistSection from "./ChecklistSection.vue";
import {
  checklistPdfUrl,
  formAnswers,
  MAX_MEETINGS,
  meetingLabel,
  savedRounds,
  tickCount,
  type ChecklistAnswers,
  type LeadChecklist,
  type LeadChecklists,
} from "./leadChecklists";

const props = defineProps<{
  lead: string;
  /** the HD Meeting it is filled in at, when opened from one */
  meeting?: string | null;
  /** which meeting with the lead this is (1 for the first), when the opener knows */
  meetingNumber?: number | null;
}>();

const open = defineModel<boolean>("open", { default: false });

const emit = defineEmits<{ saved: [] }>();

interface Draft {
  answers: ChecklistAnswers;
  notes: string;
  no: number;
}

const data = ref<LeadChecklists | null>(null);
const loading = ref(false);
const loadError = ref("");
const active = ref("");
const meetingNo = ref(1);
// by checklist: the answers and this meeting's notes being edited, and as they were saved
const forms = reactive<Record<string, ChecklistAnswers>>({});
const notes = reactive<Record<string, string>>({});
const savedAs = reactive<Record<string, string>>({});
// by checklist: the meeting each item was saved as covered in, fixed while it is edited so
// an item doesn't move as it is ticked
const rounds = reactive<Record<string, Record<string, number>>>({});
// unsaved answers survive closing the dialog or the tab, per lead and checklist; kept per
// person and division (whose ERP site numbers its own leads) and cleared at log out
const auth = useAuthStore();
const drafts = useLocalStorage<Record<string, Draft>>(
  `${CHECKLIST_DRAFTS_PREFIX}${auth.userId}:${auth.activeDivision || ""}`,
  {}
);
const restored = reactive(new Set<string>());
const saving = ref(false);
const saveError = ref("");

const checklists = computed(() => data.value?.checklists ?? []);
const current = computed(
  () => checklists.value.find((c) => c.name === active.value) ?? null
);
const counts = computed(() =>
  current.value
    ? tickCount(current.value, forms[current.value.name] ?? {}, meetingNo.value)
    : { ticked: 0, total: 0, atMeeting: 0 }
);
const tabs = computed(() =>
  checklists.value.map((c) => ({ label: c.name, value: c.name }))
);
// the meetings recorded on any checklist, and the next one
const lastMeeting = computed(() =>
  Math.max(0, ...checklists.value.flatMap((c) => c.meetings.map((m) => m.no)))
);
const meetingTabs = computed(() => {
  const count = Math.min(
    Math.max(lastMeeting.value + 1, meetingNo.value),
    MAX_MEETINGS
  );
  return Array.from({ length: count }, (_, i) => ({
    label: meetingLabel(i + 1),
    value: i + 1,
  }));
});
const savedMeeting = computed(() => meetingOf(current.value, meetingNo.value));
const earlierMeetings = computed(() =>
  (current.value?.meetings ?? []).filter((m) => m.no < meetingNo.value)
);
const dirty = computed(() =>
  checklists.value.filter((c) => c.ready && snapshot(c) !== savedAs[c.name])
);
const downloads = computed(() => {
  const checklist = current.value;
  if (!checklist) return [];
  const go = (url: string) => () => (window.location.href = url);
  return [
    ...checklist.meetings.map((m) => ({
      label: __("{0} summary", m.label),
      onClick: go(checklistPdfUrl(checklist.name, props.lead, m.no)),
    })),
    ...(checklist.saved_on
      ? [
          {
            label: __("Full checklist"),
            onClick: go(checklistPdfUrl(checklist.name, props.lead)),
          },
        ]
      : []),
    {
      label: __("Blank form"),
      onClick: go(checklistPdfUrl(checklist.name)),
    },
  ];
});

watch(
  open,
  (isOpen) => {
    if (isOpen) load();
  },
  { immediate: true }
);

function meetingOf(checklist: LeadChecklist | null, no: number) {
  return checklist?.meetings.find((m) => m.no === no) ?? null;
}

function snapshot(checklist: LeadChecklist) {
  return JSON.stringify([forms[checklist.name], notes[checklist.name] ?? ""]);
}

function draftKey(checklist: LeadChecklist) {
  return `${props.lead}:${checklist.name}`;
}

/** The meeting to open at: the one it was opened from, else the latest recorded. */
function startingMeeting(result: LeadChecklists) {
  const fromMeeting = result.checklists
    .flatMap((c) => c.meetings)
    .find((m) => props.meeting && m.meeting === props.meeting);
  if (fromMeeting) return fromMeeting.no;
  if (props.meetingNumber)
    return Math.min(Math.max(props.meetingNumber, 1), MAX_MEETINGS);
  return Math.max(
    1,
    ...result.checklists.flatMap((c) => c.meetings.map((m) => m.no))
  );
}

/** The form for one checklist at the current meeting, as saved (`savedAs` too). */
function fillFromSaved(checklist: LeadChecklist) {
  forms[checklist.name] = formAnswers(checklist, checklist.answers);
  notes[checklist.name] = meetingOf(checklist, meetingNo.value)?.notes ?? "";
  rounds[checklist.name] = savedRounds(checklist.answers);
  savedAs[checklist.name] = snapshot(checklist);
}

async function load() {
  loading.value = true;
  loadError.value = "";
  saveError.value = "";
  try {
    const result = (await call(
      "helpdesk.api.lead_checklists.get_lead_checklists",
      { lead: props.lead }
    )) as LeadChecklists;
    meetingNo.value = startingMeeting(result);
    restored.clear();
    for (const checklist of result.checklists) {
      const draft = drafts.value[draftKey(checklist)];
      // a draft from another meeting would put its ticks in this one: it opens there
      if (draft?.no) meetingNo.value = draft.no;
    }
    for (const checklist of result.checklists) {
      fillFromSaved(checklist);
      const draft = drafts.value[draftKey(checklist)];
      if (draft?.no === meetingNo.value) {
        restored.add(checklist.name);
        forms[checklist.name] = formAnswers(checklist, draft.answers);
        notes[checklist.name] = draft.notes ?? "";
      }
    }
    data.value = result;
    if (!result.checklists.some((c) => c.name === active.value))
      active.value = result.checklists[0]?.name ?? "";
  } catch (error) {
    loadError.value = errorText(
      error,
      __("Check your connection and try again.")
    );
  } finally {
    loading.value = false;
  }
}

function pickMeeting(no: number) {
  if (dirty.value.length || no === meetingNo.value) return;
  meetingNo.value = no;
  for (const checklist of checklists.value) fillFromSaved(checklist);
}

// keep what changed as a draft until it is saved
watch(
  [forms, notes],
  () => {
    for (const checklist of checklists.value) {
      const key = draftKey(checklist);
      if (dirty.value.includes(checklist))
        drafts.value[key] = {
          answers: forms[checklist.name],
          notes: notes[checklist.name] ?? "",
          no: meetingNo.value,
        };
      else if (drafts.value[key]) delete drafts.value[key];
    }
  },
  { deep: true }
);

function discardDraft(checklist: LeadChecklist) {
  fillFromSaved(checklist);
  restored.delete(checklist.name);
}

async function save() {
  if (saving.value || !dirty.value.length) return;
  saving.value = true;
  saveError.value = "";
  try {
    for (const checklist of dirty.value) {
      const result = (await call(
        "helpdesk.api.lead_checklists.save_lead_checklist",
        {
          lead: props.lead,
          checklist: checklist.name,
          answers: forms[checklist.name],
          meeting_no: meetingNo.value,
          notes: notes[checklist.name] ?? "",
          meeting: props.meeting || undefined,
        }
      )) as Partial<LeadChecklist>;
      Object.assign(checklist, result);
      // the server set the meeting of each item newly written in: the form takes it
      fillFromSaved(checklist);
      delete drafts.value[draftKey(checklist)];
      restored.delete(checklist.name);
    }
    toast.success(__("{0} saved", meetingLabel(meetingNo.value)));
    emit("saved");
  } catch (error) {
    saveError.value = errorText(
      error,
      __("Couldn't save the checklist. Your answers are kept here; try again.")
    );
  } finally {
    saving.value = false;
  }
}
</script>
