<template>
  <!-- kept open on outside clicks so a half-filled meeting isn't lost -->
  <Dialog
    v-model:open="open"
    :title="editing ? __('Edit meeting') : __('Schedule a meeting')"
    size="xl"
    :dismissible="false"
  >
    <form
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="submit"
    >
      <div class="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <TextInput
          v-model="form.subject"
          class="sm:col-span-2"
          :label="__('Purpose')"
          :placeholder="__('e.g. Weekly sales review')"
          maxlength="255"
          required
        />
        <FormControl
          v-model="form.meetingType"
          type="select"
          :label="__('Meeting type')"
          :options="typeOptions"
          :placeholder="__('Pick a type')"
          required
        />
      </div>
      <!-- a type with branches (e.g. Internal: DM department, ERP department) asks
           which; its approver approves the meeting before it can start -->
      <div
        v-if="branchOptions.length || approverName"
        class="grid grid-cols-1 gap-4 sm:grid-cols-3"
      >
        <FormControl
          v-if="branchOptions.length"
          v-model="form.branch"
          type="select"
          :label="__('Branch')"
          :options="branchOptions"
          :placeholder="__('Pick a branch')"
          required
        />
        <p
          v-if="approverName"
          class="flex items-center gap-2 self-end text-p-sm text-ink-gray-7"
          :class="branchOptions.length ? 'sm:col-span-2' : 'sm:col-span-3'"
        >
          <LucideShieldCheck
            class="size-4 shrink-0 text-ink-gray-5"
            aria-hidden="true"
          />
          {{
            __(
              "{0} is asked to approve it. It can start once they approve.",
              approverName
            )
          }}
        </p>
      </div>
      <p
        v-if="meetingTypes.data && !activeTypes.length"
        role="alert"
        class="-mt-2 text-p-xs text-ink-gray-6"
      >
        {{
          __(
            "There are no meeting types yet. Ask an Agent Manager to add them under Meetings → Meeting types."
          )
        }}
      </p>

      <div class="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <TextInput
          v-model="form.date"
          type="date"
          :label="__('Date')"
          :min="dayjs().tz(zone).format('YYYY-MM-DD')"
          required
        />
        <TextInput
          v-model="form.start"
          type="time"
          :label="__('Start time')"
          step="300"
          required
        />
        <TextInput
          v-model="form.end"
          type="time"
          :label="__('End time')"
          step="300"
          required
        />
      </div>
      <!-- whose clock the times above are read off; everyone is told theirs -->
      <Combobox
        v-model="form.zone"
        :label="__('Country time')"
        :options="countryOptions"
        :loading="countryTimes.loading"
        :placeholder="countryName(myZone)"
        :empty-text="__('No matching country')"
      />
      <p v-if="timeError" role="alert" class="-mt-2 text-xs text-danger">
        {{ timeError }}
      </p>
      <p
        v-else-if="form.start && form.end === form.start"
        class="-mt-2 text-xs text-ink-gray-5"
      >
        {{ __("Set the start and end times: both start at now.") }}
      </p>
      <p
        v-else-if="timeIsValid && !sameClock(startsOn, zone, myZone)"
        class="-mt-2 text-xs tabular-nums text-ink-gray-7"
        role="status"
      >
        {{
          __(
            "Your time: {0} ({1})",
            zoneRange(startsOn, endsOn, myZone, form.date),
            countryName(myZone)
          )
        }}
      </p>

      <!-- every team meeting is for a project: its timesheets and the tasks from
           its minutes go there, instead of reading as "No project" -->
      <div class="flex flex-col gap-1">
        <Combobox
          v-model="form.project"
          :label="__('Project')"
          :options="projectOptions"
          :placeholder="__('Pick a project')"
          :loading="projects.loading"
          :empty-text="__('No matching project')"
          required
        />
        <p
          v-if="projects.error && !projects.data"
          role="alert"
          class="text-xs text-danger"
        >
          {{ __("Couldn't load the projects.") }}
        </p>
        <p v-else class="text-xs text-ink-gray-5">
          {{
            __(
              "The meeting's timesheets and its MOM's tasks go to this project."
            )
          }}
        </p>
      </div>

      <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div class="flex flex-col gap-1.5">
          <span :id="`${formId}-client`" class="text-xs text-ink-gray-5">
            {{ __("Client") }}
          </span>
          <!-- a customer, a lead, or a name typed in -->
          <Autocomplete
            v-model="form.client"
            :options="clientOptions"
            :filterable="false"
            :labelledby="`${formId}-client`"
            :placeholder="__('Customer or lead (optional)')"
            @update:query="(q: string) => (clientQuery = q)"
          >
            <!-- a client neither a customer nor a lead: added by name, and offered
                 under Other clients from then on -->
            <template #footer="{ close }">
              <div>
                <Button
                  v-if="canAddClient"
                  variant="ghost"
                  class="mb-1 w-full justify-start"
                  :icon-left="LucidePlus"
                  :label="__('Add “{0}” as a new client', clientQuery.trim())"
                  @click="useTypedClient(close)"
                />
                <p
                  v-else-if="!clientQuery.trim()"
                  class="flex items-center gap-1.5 px-2 py-1.5 text-p-sm text-ink-gray-6"
                >
                  <LucidePlus class="size-4 shrink-0" aria-hidden="true" />
                  {{ __("Add new client: type its name above") }}
                </p>
              </div>
            </template>
          </Autocomplete>
        </div>
        <div class="flex flex-col gap-1.5">
          <span :id="`${formId}-parent`" class="text-xs text-ink-gray-5">
            {{ __("Follows meeting") }}
          </span>
          <!-- a follow-up starts with the earlier meeting's action items as its agenda -->
          <Autocomplete
            v-model="form.parent"
            :options="parentOptions"
            :filterable="false"
            :labelledby="`${formId}-parent`"
            :placeholder="__('None: a new topic')"
            @update:query="(q: string) => (parentQuery = q)"
          />
        </div>
      </div>

      <fieldset class="flex flex-col gap-2">
        <legend
          class="mb-1.5 flex w-full items-center justify-between text-xs text-ink-gray-5"
        >
          <span>{{ __("People") }}</span>
          <span class="font-mono tabular-nums">
            {{ __("{0} added", String(form.people.length)) }}
          </span>
        </legend>
        <TextInput
          v-model="search"
          type="search"
          :placeholder="__('Search active employees')"
          :aria-label="__('Search people')"
        />
        <p
          v-if="busySelected.length"
          role="alert"
          class="flex items-start gap-2 rounded-md bg-warning-soft px-3 py-2 text-p-xs text-ink-gray-8"
        >
          <LucideCircleAlert
            class="mt-0.5 size-3.5 shrink-0 text-warning"
            aria-hidden="true"
          />
          {{
            __(
              "{0} has another meeting at this time or within 10 minutes of it. Pick another time or remove them.",
              busySelected.map((p) => p.full_name).join(", ")
            )
          }}
        </p>
        <div
          class="max-h-64 overflow-y-auto rounded-md border border-outline-gray-2"
          :aria-busy="people.loading"
        >
          <p
            v-if="!timeIsValid"
            class="px-3 py-4 text-center text-p-xs text-ink-gray-5"
          >
            {{ __("Pick the date and time to see who is free.") }}
          </p>
          <p
            v-else-if="people.loading && !people.data"
            role="status"
            class="px-3 py-4 text-center text-p-xs text-ink-gray-5"
          >
            {{ __("Checking who is free…") }}
          </p>
          <p
            v-else-if="!visiblePeople.length"
            class="px-3 py-4 text-center text-p-xs text-ink-gray-5"
          >
            {{ __("No active employee matches.") }}
          </p>
          <ul v-else role="list">
            <li
              v-for="person in visiblePeople"
              :key="person.user"
              class="flex items-center gap-2 border-b border-outline-gray-1 pr-3 last:border-b-0"
            >
              <label
                class="flex min-w-0 flex-1 items-center gap-3 py-2 pl-3"
                :class="
                  person.busy && !isPicked(person)
                    ? 'cursor-not-allowed opacity-60'
                    : 'cursor-pointer hover:bg-surface-gray-1'
                "
              >
                <input
                  type="checkbox"
                  class="rounded border-outline-gray-3 text-ink-gray-9 focus-visible:ring-2 focus-visible:ring-outline-gray-4"
                  :checked="isPicked(person)"
                  :disabled="!!person.busy && !isPicked(person)"
                  @change="toggle(person)"
                />
                <Avatar
                  size="sm"
                  :label="person.full_name"
                  :image="person.image"
                />
                <span class="flex min-w-0 flex-1 flex-col">
                  <span class="truncate text-sm text-ink-gray-8">
                    {{ person.full_name }}
                  </span>
                  <span
                    v-if="person.busy"
                    class="truncate text-p-xs text-ink-gray-5"
                  >
                    {{
                      __(
                        "In a meeting {0}: {1}",
                        busyTime(person.busy),
                        person.busy.subject
                      )
                    }}
                  </span>
                  <span v-else class="truncate text-p-xs text-ink-gray-5">
                    {{ person.email }}
                  </span>
                </span>
                <span
                  v-if="person.busy"
                  class="shrink-0 rounded px-1.5 text-2xs text-ink-gray-6 ring-1 ring-inset ring-outline-gray-3"
                >
                  {{ __("Busy") }}
                </span>
              </label>
              <!-- assigned people are in; requested people accept or decline -->
              <div
                v-if="isPicked(person)"
                role="group"
                :aria-label="__('How {0} is added', person.full_name)"
                class="flex shrink-0 overflow-hidden rounded-md text-xs ring-1 ring-inset ring-outline-gray-2"
              >
                <button
                  v-for="choice in ROLE_CHOICES"
                  :key="choice.requested ? 'request' : 'assign'"
                  type="button"
                  class="px-2 py-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-highlight"
                  :class="
                    isRequested(person) === choice.requested
                      ? 'bg-brand text-brand-on'
                      : 'text-ink-gray-7 hover:bg-surface-gray-2'
                  "
                  :aria-pressed="isRequested(person) === choice.requested"
                  @click="setRequested(person, choice.requested)"
                >
                  {{ choice.label }}
                </button>
              </div>
            </li>
          </ul>
        </div>
        <!-- each is told the time in their own country: their profile's, or the one
             picked here for this meeting -->
        <div v-if="pickedPeople.length" class="flex flex-col gap-1.5">
          <span class="text-xs text-ink-gray-5">
            {{
              __("Each person's country and time (used in their notifications)")
            }}
          </span>
          <ul
            role="list"
            class="divide-y divide-outline-gray-1 rounded-md border border-outline-gray-2"
          >
            <li
              v-for="person in pickedPeople"
              :key="person.user"
              class="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2"
            >
              <span class="min-w-0 flex-1 truncate text-sm text-ink-gray-8">
                {{ person.full_name }}
              </span>
              <span class="shrink-0 text-xs tabular-nums text-ink-gray-7">
                {{
                  timeIsValid
                    ? zoneRange(startsOn, endsOn, zoneOf(person), form.date)
                    : ""
                }}
              </span>
              <Combobox
                class="w-full sm:w-52"
                :model-value="zoneOf(person)"
                :options="countryOptions"
                :aria-label="__('Country of {0}', person.full_name)"
                :empty-text="__('No matching country')"
                @update:model-value="setZone(person, $event)"
              />
            </li>
          </ul>
        </div>
      </fieldset>

      <div class="flex flex-col gap-1">
        <Textarea
          v-model="form.agenda"
          :label="__('Agenda')"
          :placeholder="__('What will you go through?')"
          :rows="4"
          required
        />
        <p v-if="agendaNote" class="text-p-xs text-ink-gray-5" role="status">
          {{ agendaNote }}
        </p>
      </div>

      <!-- a meeting keeps the Teams link (or none) it was made with -->
      <label
        v-if="meetingsEnabled.data && !editing"
        class="flex items-center gap-2 text-sm text-ink-gray-8"
      >
        <input
          v-model="form.teamsLink"
          type="checkbox"
          class="rounded border-outline-gray-3 text-ink-gray-9 focus-visible:ring-2 focus-visible:ring-outline-gray-4"
        />
        {{ __("Add a Teams link and send Outlook invitations") }}
      </label>

      <!-- a Google Meet or Zoom link; a Teams meeting has Teams' own -->
      <div v-if="showMeetingLink" class="flex flex-col gap-1">
        <TextInput
          v-model="form.meetingLink"
          type="url"
          inputmode="url"
          :label="__('Meeting link')"
          :placeholder="__('https://meet.google.com/… (optional)')"
          maxlength="1000"
        />
        <p v-if="linkError" class="text-p-xs text-danger" role="alert">
          {{ linkError }}
        </p>
        <p v-else class="text-p-xs text-ink-gray-5">
          {{ __("Sent in the invitation and reminder emails.") }}
        </p>
      </div>

      <div
        v-if="errorMessage"
        role="alert"
        class="flex items-start gap-2 rounded-md bg-danger-soft px-3 py-2 text-p-sm text-danger"
      >
        <LucideCircleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <span>{{ errorMessage }}</span>
      </div>
    </form>

    <template #actions="{ close }">
      <div class="flex justify-end gap-2">
        <Button :label="__('Cancel')" @click="close" />
        <Button
          variant="solid"
          type="submit"
          :form="formId"
          :label="editing ? __('Save changes') : __('Schedule meeting')"
          :loading="saving"
          :disabled="!canSubmit"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import Autocomplete from "@/components/Autocomplete.vue";
import { errorText } from "@/utils";
import { __ } from "@/translation";
import { watchDebounced } from "@vueuse/core";
import {
  Avatar,
  Button,
  Combobox,
  Dialog,
  FormControl,
  TextInput,
  Textarea,
  call,
  createResource,
  dayjs,
  toast,
} from "frappe-ui";
import { computed, nextTick, reactive, ref, useId, watch } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucidePlus from "~icons/lucide/plus";
import LucideShieldCheck from "~icons/lucide/shield-check";
import {
  countryName,
  countryOptions,
  countryTimes,
  inZone,
  myZone,
  sameClock,
  toSite,
  zoneRange,
} from "./countryTime";
import { timeRange, type MeetingDetail } from "./meetingBoard";
import { meetingsEnabled } from "./meetingsBus";

interface BusyWith {
  name: string;
  subject: string;
  starts_on: string;
  ends_on: string;
}

interface Person {
  user: string;
  full_name: string;
  email: string;
  image: string | null;
  /** their profile's */
  time_zone: string;
  busy: BusyWith | null;
}

interface Option {
  label: string;
  /** customer:<name>, lead:<name>, text:<name> for a client; a meeting's name */
  value: string;
}

const props = defineProps<{
  /** the meeting this one follows up (Schedule follow-up), with its client and project */
  parent?: {
    name: string;
    subject: string;
    client?: string | null;
    project?: string | null;
    project_name?: string | null;
  } | null;
  /** a meeting to change instead of a new one */
  meeting?: MeetingDetail | null;
}>();

const editing = computed(() => !!props.meeting);
// true while the form is filled from a meeting, so the watchers that fill in the
// end time or the agenda leave what the meeting has alone
let filling = false;
// true while a new meeting's times are set to now, so the end stays at the start
let endAtStart = false;
// the meeting's people, by email, until the list of employees arrives
let pendingPeople: { email: string; role: string; zone: string }[] = [];

const emit = defineEmits<{ scheduled: [name: string] }>();

const open = defineModel<boolean>("open", { default: false });

const formId = `team-meeting-${useId()}`;
const today = dayjs().format("YYYY-MM-DD");
const DEFAULT_MINUTES = 30;

const form = reactive({
  subject: "",
  meetingType: "",
  /** the type's branch, when it has branches */
  branch: "",
  date: today,
  start: "",
  end: "",
  /** the country (its time zone) the times are picked in; empty: mine */
  zone: "",
  /** {user: time zone}, for the people whose country isn't their profile's */
  zones: {} as Record<string, string>,
  agenda: "",
  teamsLink: false,
  /** the link to join, when it isn't a Teams meeting */
  meetingLink: "",
  people: [] as string[],
  /** the people asked rather than assigned */
  requested: [] as string[],
  client: null as Option | null,
  parent: null as Option | null,
  /** the project the meeting is for (required) */
  project: null as string | null,
});
const search = ref("");

const ROLE_CHOICES = [
  { requested: false, label: __("Assign") },
  { requested: true, label: __("Request") },
];

// --- the project: the projects the organizer can see; the server checks it again ---

interface ProjectRow {
  name: string;
  project_name?: string;
  customer?: string;
  status?: string;
}

const projects = createResource({
  url: "helpdesk.api.meetings.get_meeting_projects",
  onError() {},
});

/** the meeting's own project (to show it while the list loads, or once it closed) */
const ownProject = ref<{ value: string; label: string } | null>(null);

/** Open projects, and the meeting's own even when it has closed since. */
const projectOptions = computed(() => {
  const rows = (projects.data ?? []) as ProjectRow[];
  const options = rows
    .filter(
      (p) =>
        (p.status || "Open") === "Open" || p.name === ownProject.value?.value
    )
    .map((p) => ({
      label: p.project_name || p.name,
      value: p.name,
      description: p.customer || p.name,
    }));
  const own = ownProject.value;
  if (own && !options.some((o) => o.value === own.value))
    options.unshift({ ...own, description: own.value });
  return options;
});

// --- the client: a customer, a lead, or a name typed in ---

const clientQuery = ref("");
const clients = createResource({
  url: "helpdesk.api.meetings.search_clients",
  makeParams: () => ({ txt: clientQuery.value }),
  onError() {},
});
watchDebounced(clientQuery, () => open.value && clients.fetch(), {
  debounce: 250,
});

const clientOptions = computed(() => {
  const found = clients.data ?? { customers: [], leads: [], others: [] };
  return [
    {
      group: __("Customers"),
      items: found.customers.map((name: string) => ({
        label: name,
        value: `customer:${name}`,
      })),
    },
    {
      group: __("Leads"),
      items: found.leads.map(
        (lead: { name: string; label: string; contact: string | null }) => ({
          label: lead.contact ? `${lead.label} (${lead.contact})` : lead.label,
          value: `lead:${lead.name}`,
        })
      ),
    },
    {
      group: __("Other clients"),
      items: (found.others ?? []).map((name: string) => ({
        label: name,
        value: `text:${name}`,
      })),
    },
  ].filter((group) => group.items.length);
});

/** a name typed that no customer, lead or other client has already */
const canAddClient = computed(() => {
  const name = clientQuery.value.trim().toLowerCase();
  if (!name) return false;
  return !clientOptions.value.some((group) =>
    group.items.some((item) => item.label.toLowerCase() === name)
  );
});

function useTypedClient(close: () => void) {
  const name = clientQuery.value.trim();
  form.client = { label: name, value: `text:${name}` };
  close();
}

function clientParams() {
  const [kind, ...rest] = (form.client?.value || "").split(":");
  const value = rest.join(":");
  return {
    customer: kind === "customer" ? value : null,
    lead: kind === "lead" ? value : null,
    client: kind === "text" ? value : null,
  };
}

// --- the meeting this one follows up, whose action items become the agenda ---

const parentQuery = ref("");
const parents = createResource({
  url: "helpdesk.api.meetings.search_meetings",
  makeParams: () => ({ txt: parentQuery.value }),
  onError() {},
});
watchDebounced(parentQuery, () => open.value && parents.fetch(), {
  debounce: 250,
});

const parentOptions = computed<Option[]>(() =>
  (parents.data ?? []).map(
    (m: {
      name: string;
      subject: string;
      client: string | null;
      starts_on: string;
      has_minutes: boolean;
    }) => ({
      label: [
        m.subject,
        dayjs(m.starts_on).format("D MMM"),
        m.client,
        m.has_minutes ? __("has minutes") : null,
      ]
        .filter(Boolean)
        .join(" · "),
      value: m.name,
    })
  )
);

// the agenda filled from the earlier meeting, so picking another one replaces
// it, but never what was typed
const filledAgenda = ref("");
const agendaNote = ref("");

watch(
  () => form.parent?.value,
  async (parent) => {
    if (filling) return;
    agendaNote.value = "";
    const untouched = !form.agenda.trim() || form.agenda === filledAgenda.value;
    if (!parent) {
      if (untouched) form.agenda = filledAgenda.value = "";
      return;
    }
    try {
      const agenda: string = await call(
        "helpdesk.api.meetings.get_parent_agenda",
        { meeting: parent }
      );
      if (form.parent?.value !== parent) return;
      if (!agenda) {
        agendaNote.value = __(
          "No action items to fill in from that meeting, so write the agenda."
        );
      } else if (untouched) {
        form.agenda = filledAgenda.value = agenda;
        agendaNote.value = __(
          "Filled from the action items of the earlier meeting. Edit it as you need."
        );
      }
    } catch (err) {
      agendaNote.value = errorText(err, __("Couldn't read that meeting."));
    }
  }
);

interface MeetingTypeBranch {
  branch: string;
  approver: string;
  approver_name: string;
}
interface MeetingType {
  name: string;
  default_duration: number;
  disabled: 0 | 1;
  approver: string | null;
  approver_name: string | null;
  branches: MeetingTypeBranch[];
}

const meetingTypes = createResource({
  url: "helpdesk.api.meetings.get_meeting_types",
  transform: (data: { types: MeetingType[] }) => data.types,
  auto: true,
});

const activeTypes = computed<MeetingType[]>(() =>
  (meetingTypes.data ?? []).filter((t: MeetingType) => !t.disabled)
);

const typeOptions = computed(() =>
  activeTypes.value.map((t) => ({ label: t.name, value: t.name }))
);

const selectedType = computed(() =>
  activeTypes.value.find((t) => t.name === form.meetingType)
);

const branchOptions = computed(() =>
  (selectedType.value?.branches ?? []).map((b) => ({
    label: `${b.branch} · ${b.approver_name}`,
    value: b.branch,
  }))
);

/** who will be asked to approve it: the branch's approver, else the type's */
const approverName = computed(() => {
  const type = selectedType.value;
  if (!type) return "";
  if (type.branches.length)
    return (
      type.branches.find((b) => b.branch === form.branch)?.approver_name ?? ""
    );
  return type.approver_name ?? "";
});

function lengthOf(type: string) {
  return (
    activeTypes.value.find((t) => t.name === type)?.default_duration ||
    DEFAULT_MINUTES
  );
}

function addMinutes(time: string, minutes: number) {
  return dayjs(`${today} ${time}`).add(minutes, "minute").format("HH:mm");
}

// the meeting's length: a type sets it to its usual one, moving the end changes
// it, and moving the start keeps it (the end moves along)
const length = ref(DEFAULT_MINUTES);
watch(
  () => form.meetingType,
  (type) => {
    if (filling) return;
    length.value = lengthOf(type);
    if (form.start) form.end = addMinutes(form.start, length.value);
    // a branch belongs to its type
    if (!branchOptions.value.some((b) => b.value === form.branch))
      form.branch = "";
  }
);
watch(
  () => form.start,
  (start) => {
    if (start && !filling && !endAtStart)
      form.end = addMinutes(start, length.value);
  }
);
watch(
  () => form.end,
  (end) => {
    const minutes = dayjs(`${today} ${end}`).diff(
      dayjs(`${today} ${form.start}`),
      "minute"
    );
    if (minutes > 0) length.value = minutes;
  }
);

const zone = computed(() => form.zone || myZone.value);
// sent as the site's time, whatever country they are picked in
const startsOn = computed(() =>
  form.date && form.start
    ? toSite(`${form.date} ${form.start}:00`, zone.value)
    : ""
);
const endsOn = computed(() =>
  form.date && form.end ? toSite(`${form.date} ${form.end}:00`, zone.value) : ""
);

// as the server's PAST_GRACE: the form opens on the minute, and takes a moment to fill
const PAST_GRACE = 15;

/** a start already gone; a meeting being changed may keep its own start */
const inPast = computed(() => {
  if (!startsOn.value) return false;
  const start = inZone(startsOn.value, zone.value);
  if (
    props.meeting &&
    start.isSame(inZone(props.meeting.starts_on, zone.value), "minute")
  )
    return false;
  return start.isBefore(dayjs().subtract(PAST_GRACE, "minute"));
});

// the end starts at the start's time (both now): no error until it is moved before it
const timeError = computed(() => {
  if (!form.date || !form.start || !form.end) return "";
  if (inPast.value)
    return __(
      "A meeting can't be scheduled in the past. Pick a time from now on, today or a later date."
    );
  if (form.end < form.start) return __("The meeting must end after it starts.");
  return "";
});
const timeIsValid = computed(
  () => !!form.date && !!form.start && !!form.end && form.end > form.start
);

const people = createResource({
  url: "helpdesk.api.meetings.get_meeting_people",
  // the meeting being changed keeps no one busy
  makeParams: () => ({
    starts_on: startsOn.value,
    ends_on: endsOn.value,
    meeting: props.meeting?.name || null,
  }),
  onSuccess(list: Person[]) {
    if (!pendingPeople.length) return;
    const roles = new Map(pendingPeople.map((p) => [p.email, p.role]));
    const zones = new Map(pendingPeople.map((p) => [p.email, p.zone]));
    const found = list.filter((p) => roles.has((p.email || "").toLowerCase()));
    form.people = found.map((p) => p.user);
    form.requested = found
      .filter((p) => roles.get((p.email || "").toLowerCase()) === "Requested")
      .map((p) => p.user);
    for (const p of found)
      setZone(p, zones.get((p.email || "").toLowerCase()) ?? null);
    pendingPeople = [];
  },
  onError() {},
});

// who is free changes with the time; ask once the typing settles
watchDebounced(
  () => [startsOn.value, endsOn.value, open.value],
  () => open.value && timeIsValid.value && people.fetch(),
  { debounce: 300 }
);

const allPeople = computed<Person[]>(() => people.data ?? []);

const visiblePeople = computed(() => {
  const term = search.value.trim().toLowerCase();
  const list = term
    ? allPeople.value.filter(
        (p) =>
          p.full_name.toLowerCase().includes(term) ||
          (p.email || "").toLowerCase().includes(term)
      )
    : allPeople.value;
  // the people added first, then who is free, then who is busy
  const rank = (p: Person) => (isPicked(p) ? 0 : p.busy ? 2 : 1);
  return [...list].sort((a, b) => rank(a) - rank(b));
});

const busySelected = computed(() =>
  allPeople.value.filter((p) => p.busy && isPicked(p))
);

const pickedPeople = computed(() => allPeople.value.filter(isPicked));

/** whose time a person is told: the country picked for them, else their profile's */
function zoneOf(person: Person) {
  return form.zones[person.user] || person.time_zone;
}

function setZone(person: Person, picked: string | null) {
  if (picked && picked !== person.time_zone) form.zones[person.user] = picked;
  else delete form.zones[person.user];
}

function isPicked(person: Person) {
  return form.people.includes(person.user);
}

function toggle(person: Person) {
  form.people = isPicked(person)
    ? form.people.filter((u) => u !== person.user)
    : [...form.people, person.user];
  setRequested(person, false);
}

function isRequested(person: Person) {
  return form.requested.includes(person.user);
}

function setRequested(person: Person, requested: boolean) {
  form.requested = requested
    ? [...new Set([...form.requested, person.user])]
    : form.requested.filter((u) => u !== person.user);
}

function busyTime(busy: BusyWith) {
  return timeRange(busy);
}

const schedule = createResource({
  url: "helpdesk.api.meetings.schedule_team_meeting",
  onSuccess(data: { name: string }) {
    toast.success(__("Meeting scheduled. Everyone invited has been told."));
    emit("scheduled", data.name);
    open.value = false;
  },
  onError() {},
});

const update = createResource({
  url: "helpdesk.api.meetings.update_team_meeting",
  onSuccess(data: { name: string }) {
    toast.success(__("Meeting changed. The people in it have been told."));
    emit("scheduled", data.name);
    open.value = false;
  },
  onError() {},
});

const saving = computed(() => schedule.loading || update.loading);

const errorMessage = computed(() =>
  editing.value
    ? errorText(update.error, __("Couldn't change the meeting."))
    : errorText(schedule.error, __("Couldn't schedule the meeting."))
);

const showMeetingLink = computed(() =>
  editing.value ? !props.meeting?.is_teams : !form.teamsLink
);

const linkError = computed(() => {
  const link = form.meetingLink.trim();
  if (!showMeetingLink.value || !link) return "";
  return /^https?:\/\/[^\s/]+\.[^\s]+$/i.test(link)
    ? ""
    : __("Paste the full link, starting with https://");
});

const canSubmit = computed(
  () =>
    !linkError.value &&
    !!form.subject.trim() &&
    !!form.meetingType &&
    (!branchOptions.value.length || !!form.branch) &&
    !!form.project &&
    !!form.agenda.trim() &&
    timeIsValid.value &&
    !inPast.value &&
    form.people.length > 0 &&
    !busySelected.value.length &&
    !saving.value
);

function reset() {
  form.subject = "";
  form.meetingType = "";
  form.branch = "";
  // a new meeting starts and ends now: the organizer sets the times by hand
  form.zone = "";
  form.zones = {};
  const now = dayjs().tz(zone.value);
  endAtStart = true;
  form.date = now.format("YYYY-MM-DD");
  length.value = DEFAULT_MINUTES;
  form.start = form.end = now.format("HH:mm");
  form.agenda = filledAgenda.value = agendaNote.value = "";
  form.teamsLink = false;
  form.meetingLink = "";
  form.people = [];
  form.requested = [];
  form.client = props.parent?.client
    ? { label: props.parent.client, value: `text:${props.parent.client}` }
    : null;
  form.parent = props.parent
    ? { label: props.parent.subject, value: props.parent.name }
    : null;
  // a follow-up is for the same project as the meeting it follows
  form.project = props.parent?.project || null;
  ownProject.value = props.parent?.project
    ? {
        value: props.parent.project,
        label: props.parent.project_name || props.parent.project,
      }
    : null;
  clientQuery.value = parentQuery.value = "";
  search.value = "";
  pendingPeople = [];
  schedule.reset();
  update.reset();
  nextTick(() => (endAtStart = false));
  if (props.meeting) fillFrom(props.meeting);
  clients.fetch();
  parents.fetch();
  projects.fetch();
  countryTimes.fetch();
  // a type's branches or approver may have changed since the page opened
  meetingTypes.fetch();
}

/** the form as the meeting has it, to change it */
function fillFrom(m: MeetingDetail) {
  filling = true;
  form.zone = m.time_zone;
  const start = inZone(m.starts_on, m.time_zone);
  const end = inZone(m.ends_on, m.time_zone);
  form.subject = m.subject;
  form.meetingType = m.meeting_type || "";
  form.branch = m.branch || "";
  form.date = start.format("YYYY-MM-DD");
  form.start = start.format("HH:mm");
  form.end = end.format("HH:mm");
  length.value = end.diff(start, "minute");
  form.agenda = m.agenda || "";
  form.meetingLink = m.is_teams ? "" : m.join_url || "";
  form.client = m.client
    ? {
        label: m.client,
        value: m.customer
          ? `customer:${m.customer}`
          : m.lead
          ? `lead:${m.lead}`
          : `text:${m.client}`,
      }
    : null;
  form.parent = m.parent
    ? { label: m.parent.subject, value: m.parent.name }
    : null;
  form.project = m.project || null;
  ownProject.value = m.project
    ? { value: m.project, label: m.project_name || m.project }
    : null;
  pendingPeople = m.attendees.map((a) => ({
    email: a.email.toLowerCase(),
    role: a.role,
    zone: a.time_zone,
  }));
  // the watchers run before the next tick, while this is still set
  nextTick(() => (filling = false));
}

// after the resources exist: reset() clears their last error
watch(open, (isOpen) => isOpen && reset(), { immediate: true });

function submit() {
  if (!canSubmit.value) return;
  const requested = form.people.filter((u) => form.requested.includes(u));
  const values = {
    subject: form.subject.trim(),
    meeting_type: form.meetingType || null,
    branch: form.branch || null,
    starts_on: startsOn.value,
    ends_on: endsOn.value,
    time_zone: zone.value,
    attendee_time_zones: JSON.stringify(
      Object.fromEntries(form.people.map((u) => [u, form.zones[u] || null]))
    ),
    attendees: JSON.stringify(
      form.people.filter((u) => !requested.includes(u))
    ),
    requested: JSON.stringify(requested),
    agenda: form.agenda.trim(),
    parent_meeting: form.parent?.value || null,
    project: form.project,
    meeting_link: showMeetingLink.value ? form.meetingLink.trim() : "",
    ...clientParams(),
  };
  if (props.meeting) update.submit({ meeting: props.meeting.name, ...values });
  else schedule.submit({ ...values, teams_link: form.teamsLink ? 1 : 0 });
}
</script>
