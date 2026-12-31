<template>
  <!-- kept open on outside clicks so half-written minutes aren't lost -->
  <Dialog
    v-model:open="open"
    :title="__('Minutes of meeting')"
    size="4xl"
    :dismissible="false"
  >
    <TaskyState
      v-if="load.error"
      error
      :icon="LucideCircleAlert"
      :title="__('Couldn\'t open the minutes')"
      :message="
        errorText(load.error, __('Check your connection and try again.'))
      "
    >
      <Button :label="__('Retry')" @click="load.reload()" />
    </TaskyState>
    <p
      v-else-if="load.loading || !ready"
      role="status"
      class="py-10 text-center text-p-sm text-ink-gray-5"
    >
      {{ __("Loading the minutes…") }}
    </p>
    <form
      v-else
      :id="formId"
      class="flex flex-col gap-6"
      novalidate
      @submit.prevent="submit"
    >
      <p class="-mt-2 text-p-sm text-ink-gray-6">{{ subject }}</p>

      <!-- drafted by AI from what was said in the meeting: checked here before it is saved -->
      <p
        v-if="aiDraft"
        role="note"
        class="flex items-start gap-2 rounded-md bg-info-soft px-3 py-2 text-p-sm text-ink-gray-8"
      >
        <LucideSparkles
          class="mt-0.5 size-4 shrink-0 text-info"
          aria-hidden="true"
        />
        <span>
          {{
            __(
              "Drafted by AI from the meeting's recording, translated into English. Check every point and name (anything marked “to confirm” especially), pick the project of each action item, then save: nothing is final until you do."
            )
          }}
        </span>
      </p>

      <!-- what the AI was given, kept a day while trying it out, to check the draft against -->
      <details
        v-if="heard"
        class="rounded-md border border-outline-gray-2 px-3 py-2 text-p-sm"
      >
        <summary class="cursor-pointer font-medium text-ink-gray-8">
          {{ __("What was heard in the meeting") }}
        </summary>
        <p class="mt-1 text-p-xs text-ink-gray-5">
          {{
            __(
              "Azure's text of the recording, as the AI got it, to check the MOM against. Kept for a day after the meeting, then deleted."
            )
          }}
        </p>
        <pre
          class="mt-2 max-h-80 overflow-y-auto whitespace-pre-wrap break-words font-sans text-p-sm text-ink-gray-8"
          >{{ heard }}</pre
        >
      </details>

      <Textarea
        v-model="form.agenda"
        :label="__('Agenda')"
        :placeholder="__('What the meeting was for')"
        :rows="3"
        required
      />

      <!-- 1. who was there: our people from the meeting, and the client's added by hand -->
      <fieldset class="flex flex-col gap-2">
        <legend class="mb-1 text-base-medium text-ink-gray-9">
          {{ __("Attendees") }}
        </legend>
        <div
          v-for="(person, i) in form.attendees"
          :key="person.key"
          class="grid grid-cols-1 items-end gap-2 sm:grid-cols-[1fr_1fr_1fr_auto]"
        >
          <TextInput
            v-model="person.full_name"
            :label="i === 0 ? __('Name') : undefined"
            :aria-label="__('Name')"
            :placeholder="__('Name')"
          />
          <TextInput
            v-model="person.designation"
            :label="i === 0 ? __('Designation') : undefined"
            :aria-label="__('Designation')"
            :placeholder="__('e.g. General Manager')"
          />
          <TextInput
            v-model="person.organisation"
            :label="i === 0 ? __('Organisation') : undefined"
            :aria-label="__('Organisation')"
            :placeholder="__('e.g. the client\'s company')"
          />
          <Button
            variant="ghost"
            :aria-label="__('Remove {0}', person.full_name || __('attendee'))"
            @click="form.attendees.splice(i, 1)"
          >
            <template #icon>
              <LucideX class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </div>
        <div>
          <Button
            size="sm"
            :label="__('Add attendee')"
            :icon-left="LucidePlus"
            @click="addAttendee"
          />
        </div>
      </fieldset>

      <fieldset class="flex flex-col gap-2">
        <legend class="mb-1 text-base-medium text-ink-gray-9">
          {{ __("Discussion points") }}
        </legend>
        <div
          v-for="(point, i) in form.discussion_points"
          :key="point.key"
          class="grid grid-cols-1 items-start gap-2 sm:grid-cols-[3fr_2fr_auto]"
        >
          <Textarea
            v-model="point.discussion"
            :label="i === 0 ? __('Discussion') : undefined"
            :aria-label="__('Discussion')"
            :placeholder="__('What was discussed')"
            :rows="2"
          />
          <Textarea
            v-model="point.outcome"
            :label="i === 0 ? __('Outcome') : undefined"
            :aria-label="__('Outcome')"
            :placeholder="__('What was decided')"
            :rows="2"
          />
          <Button
            variant="ghost"
            :class="i === 0 ? 'sm:mt-5' : ''"
            :aria-label="__('Remove discussion point {0}', String(i + 1))"
            @click="form.discussion_points.splice(i, 1)"
          >
            <template #icon>
              <LucideX class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </div>
        <div>
          <Button
            size="sm"
            :label="__('Add discussion point')"
            :icon-left="LucidePlus"
            @click="addPoint"
          />
        </div>
      </fieldset>

      <!-- a follow-up meeting starts with these as its agenda -->
      <fieldset class="flex flex-col gap-2">
        <legend class="mb-1 text-base-medium text-ink-gray-9">
          {{ __("Action items") }}
        </legend>
        <datalist :id="`${formId}-people`">
          <option v-for="who in responsibleOptions" :key="who" :value="who" />
        </datalist>
        <p
          v-if="projects.error && !projects.data"
          role="alert"
          class="flex items-center gap-2 text-p-sm text-danger"
        >
          <span class="flex-1">{{ __("Couldn't load the projects.") }}</span>
          <Button size="sm" :label="__('Retry')" @click="projects.reload()" />
        </p>
        <!-- each item is a task in its project (meeting_tasks) -->
        <div
          v-for="(item, i) in form.action_items"
          :key="item.key"
          class="grid grid-cols-1 items-start gap-2 rounded-lg border border-outline-gray-2 p-3 sm:grid-cols-[3fr_2fr_10rem_auto]"
        >
          <Textarea
            v-model="item.action"
            :label="__('Action')"
            :placeholder="__('What needs doing')"
            :rows="2"
          />
          <div class="flex flex-col gap-1">
            <TextInput
              v-model="item.responsible"
              :label="__('Responsible')"
              :placeholder="__('Who does it')"
              :list="`${formId}-people`"
            />
            <!-- a TBO person named here is given a task when the minutes are saved -->
            <p v-if="item.task" class="text-p-xs text-ink-gray-5">
              {{ __("Task {0}", item.task) }}
            </p>
          </div>
          <TextInput
            v-model="item.deadline"
            type="date"
            :label="__('Deadline')"
          />
          <Button
            variant="ghost"
            class="sm:mt-5"
            :aria-label="__('Remove action item {0}', String(i + 1))"
            @click="form.action_items.splice(i, 1)"
          >
            <template #icon>
              <LucideX class="size-4" aria-hidden="true" />
            </template>
          </Button>
          <Combobox
            v-model="item.project"
            :label="__('Project')"
            :options="projectOptions(item)"
            :placeholder="__('Pick a project')"
            :loading="projects.loading"
            :empty-text="__('No matching project')"
            required
          />
          <EstimateInput
            v-model="item.estimated_hours"
            :label="__('Estimate (optional)')"
          />
        </div>
        <div>
          <Button
            size="sm"
            :label="__('Add action item')"
            :icon-left="LucidePlus"
            @click="addAction"
          />
        </div>
      </fieldset>

      <TextInput
        v-model="form.next_meeting"
        :label="__('Next meeting')"
        :placeholder="__('Date and time to be confirmed')"
        maxlength="140"
      />

      <p v-if="formError" role="alert" class="text-p-sm text-danger">
        {{ formError }}
      </p>
      <div
        v-if="saveError"
        role="alert"
        class="flex items-start gap-2 rounded-md bg-danger-soft px-3 py-2 text-p-sm text-danger"
      >
        <LucideCircleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <span>{{ saveError }}</span>
      </div>
    </form>

    <template #actions="{ close }">
      <div class="flex justify-end gap-2">
        <Button :label="__('Cancel')" @click="close" />
        <Button
          variant="solid"
          type="submit"
          :form="formId"
          :label="__('Save minutes')"
          :loading="save.loading"
          :disabled="!ready || save.loading"
        />
      </div>
    </template>
  </Dialog>

  <!-- saved while the meeting is still running: is it over? -->
  <Dialog
    v-model:open="askComplete"
    :title="__('Is the meeting completed?')"
    size="sm"
  >
    <p class="text-p-sm text-ink-gray-7">
      {{
        __(
          "The minutes are saved. Completing the meeting stops it and frees everyone in it for other meetings."
        )
      }}
    </p>
    <template #actions>
      <div class="flex justify-end gap-2">
        <Button :label="__('Not yet')" @click="finish(false)" />
        <Button
          variant="solid"
          :label="__('Yes, complete it')"
          :loading="stop.loading"
          @click="stop.submit({ meeting })"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import TaskyState from "@/components/TaskyState.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import EstimateInput from "@/pages/tasky/components/EstimateInput.vue";
import {
  Button,
  Combobox,
  Dialog,
  TextInput,
  Textarea,
  createResource,
  toast,
} from "frappe-ui";
import { computed, reactive, ref, useId, watch } from "vue";
import LucideSparkles from "~icons/lucide/sparkles";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucidePlus from "~icons/lucide/plus";
import LucideX from "~icons/lucide/x";

const props = defineProps<{
  meeting: string;
  subject: string;
  /** still running: saving asks whether it is over */
  inProgress: boolean;
}>();

const emit = defineEmits<{ saved: [completed: boolean] }>();

const open = defineModel<boolean>("open", { default: false });

const formId = `minutes-${useId()}`;
let nextKey = 0;
const key = () => ++nextKey;

interface Attendee {
  key: number;
  full_name: string;
  designation: string;
  organisation: string;
}
interface Point {
  key: number;
  discussion: string;
  outcome: string;
}
interface Action {
  key: number;
  action: string;
  responsible: string;
  deadline: string;
  /** required: the action item's task goes in this project */
  project: string | null;
  /** the project's own name, for one the list no longer offers (closed since) */
  project_name?: string | null;
  /** optional, in hours: the task's estimate */
  estimated_hours: number;
  /** the task in TBO Support this action item became (meeting_tasks) */
  task?: string | null;
}

interface ProjectRow {
  name: string;
  project_name?: string;
  customer?: string;
  status?: string;
}

const form = reactive({
  agenda: "",
  next_meeting: "",
  attendees: [] as Attendee[],
  discussion_points: [] as Point[],
  action_items: [] as Action[],
});
const ready = ref(false);
const formError = ref("");
/** the project of the task the meeting is about: where new action items start */
const defaultProject = ref<string | null>(null);
/** the minutes come from the AI's draft of the meeting, not yet saved */
const aiDraft = ref(false);
/** what was heard in the meeting (Azure's text), while it is kept: a day at most */
const heard = ref("");
const askComplete = ref(false);

const load = createResource({
  url: "helpdesk.api.meetings.get_minutes",
  makeParams: () => ({ meeting: props.meeting }),
  onSuccess(data: {
    minutes: any;
    default_project?: string | null;
    ai_draft?: boolean;
    heard?: string | null;
  }) {
    const m = data.minutes;
    aiDraft.value = !!data.ai_draft;
    heard.value = data.heard || "";
    defaultProject.value = data.default_project || null;
    form.agenda = m.agenda || "";
    form.next_meeting = m.next_meeting || "";
    form.attendees = (m.attendees || []).map((a: any) => ({
      key: key(),
      full_name: a.full_name || "",
      designation: a.designation || "",
      organisation: a.organisation || "",
    }));
    form.discussion_points = (m.discussion_points || []).map((p: any) => ({
      key: key(),
      discussion: p.discussion || "",
      outcome: p.outcome || "",
    }));
    form.action_items = (m.action_items || []).map((a: any) => ({
      key: key(),
      action: a.action || "",
      responsible: a.responsible || "",
      deadline: a.deadline || "",
      // minutes written before projects were asked for get the meeting's own
      project: a.project || defaultProject.value,
      project_name: a.project_name || null,
      estimated_hours: Number(a.estimated_hours) || 0,
      task: a.task || null,
    }));
    if (!form.discussion_points.length) addPoint();
    if (!form.action_items.length) addAction();
    ready.value = true;
  },
  onError() {},
});

function addAttendee() {
  form.attendees.push({
    key: key(),
    full_name: "",
    designation: "",
    organisation: "",
  });
}
function addPoint() {
  form.discussion_points.push({ key: key(), discussion: "", outcome: "" });
}
function addAction() {
  form.action_items.push({
    key: key(),
    action: "",
    responsible: "",
    deadline: "",
    project: defaultProject.value,
    estimated_hours: 0,
  });
}

// the projects the writer can see or is in; the server checks each picked one again
const projects = createResource({
  url: "helpdesk.api.meetings.get_meeting_projects",
  // shown inline in the form
  onError() {},
});

/** Open projects, and the item's own even when it has closed since. */
function projectOptions(item: Action) {
  const rows = (projects.data ?? []) as ProjectRow[];
  const options = rows
    .filter((p) => (p.status || "Open") === "Open" || p.name === item.project)
    .map((p) => ({
      label: p.project_name || p.name,
      value: p.name,
      description: p.customer || p.name,
    }));
  if (item.project && !options.some((o) => o.value === item.project))
    options.unshift({
      label: item.project_name || item.project,
      value: item.project,
      description: item.project,
    });
  return options;
}

/** "Name, Designation" for each attendee, as the minutes print who is responsible */
const responsibleOptions = computed(() =>
  form.attendees
    .filter((a) => a.full_name.trim())
    .map((a) =>
      [a.full_name.trim(), a.designation.trim()].filter(Boolean).join(", ")
    )
);

function problem(): string {
  if (!form.agenda.trim()) return __("Write the agenda.");
  if (!form.attendees.some((a) => a.full_name.trim()))
    return __("List at least one attendee.");
  const unfinished = form.action_items.find(
    (a) => a.action.trim() && (!a.responsible.trim() || !a.deadline)
  );
  if (unfinished)
    return __("Each action item needs who is responsible and a deadline.");
  if (form.action_items.some((a) => a.action.trim() && !a.project))
    return __("Pick the project of each action item.");
  return "";
}

const save = createResource({
  url: "helpdesk.api.meetings.save_minutes",
  onSuccess(data: {
    tasks?: { task: string }[];
    not_given?: { action: string; reason: string }[];
  }) {
    const given = data?.tasks?.length || 0;
    toast.success(
      given
        ? __("Minutes saved. {0} action items given as tasks.", String(given))
        : __("Minutes saved.")
    );
    // saved in the minutes, but ERPNext refused the task (a deadline after its
    // project's end, say); the next save tries again
    for (const item of data?.not_given || [])
      toast.warning(
        __("No task for “{0}”: {1} Change it and save again.", [
          item.action,
          item.reason,
        ])
      );
    if (props.inProgress) askComplete.value = true;
    else finish(false);
  },
  onError() {},
});

const stop = createResource({
  url: "helpdesk.api.meetings.stop_meeting",
  onSuccess() {
    toast.success(__("Meeting completed."));
    finish(true);
  },
  onError(err: unknown) {
    toast.error(errorText(err, __("Couldn't complete the meeting.")));
  },
});

const saveError = computed(() =>
  errorText(save.error, __("Couldn't save the minutes."))
);

// after the resources: it runs at once when the dialog mounts already open
watch(
  open,
  (isOpen) => {
    if (!isOpen) return;
    ready.value = false;
    formError.value = "";
    save.reset();
    load.fetch();
    if (!projects.data) projects.fetch();
  },
  { immediate: true }
);

function finish(completed: boolean) {
  askComplete.value = false;
  open.value = false;
  emit("saved", completed);
}

function submit() {
  formError.value = problem();
  if (formError.value || save.loading) return;
  const strip = <T extends { key: number }>(rows: T[]) =>
    rows.map(({ key: _key, ...row }) => row);
  save.submit({
    meeting: props.meeting,
    minutes: JSON.stringify({
      agenda: form.agenda,
      next_meeting: form.next_meeting,
      attendees: strip(form.attendees),
      discussion_points: strip(form.discussion_points),
      action_items: strip(form.action_items).map(
        ({ project_name: _name, ...row }) => row
      ),
    }),
  });
}
</script>
