<template>
  <Dialog
    :open="!!meeting"
    :title="detail.data?.subject || __('Meeting')"
    size="2xl"
    @update:open="(isOpen: boolean) => !isOpen && (meeting = null)"
  >
    <TaskyState
      v-if="detail.error"
      error
      :icon="LucideCircleAlert"
      :title="__('Couldn\'t open the meeting')"
      :message="
        errorText(detail.error, __('Check your connection and try again.'))
      "
    >
      <Button :label="__('Retry')" @click="detail.reload()" />
    </TaskyState>
    <p
      v-else-if="!m"
      role="status"
      class="py-10 text-center text-p-sm text-ink-gray-5"
    >
      {{ __("Loading the meeting…") }}
    </p>
    <div v-else class="flex flex-col gap-5">
      <div class="flex flex-wrap items-center gap-2">
        <span
          class="rounded px-1.5 py-0.5 text-xs font-medium"
          :class="[
            BADGE_CLASSES[statusBadge(m.status).tone],
            m.status === 'Cancelled' ? 'line-through' : '',
          ]"
        >
          {{ statusBadge(m.status).label }}
        </span>
        <span
          v-if="needsMyReply(m) || m.needs_my_approval"
          class="rounded px-1.5 py-0.5 text-xs font-medium"
          :class="BADGE_CLASSES.warning"
        >
          {{ __("Waiting for your approval") }}
        </span>
        <MeetingTimeTaken :meeting="m" />
        <span
          v-if="m.needs_minutes"
          class="rounded px-1.5 py-0.5 text-xs font-medium"
          :class="BADGE_CLASSES.danger"
        >
          {{ __("No MOM yet") }}
        </span>
        <span
          v-if="m.ai_minutes_ready && m.can_write_minutes"
          class="rounded px-1.5 py-0.5 text-xs font-medium"
          :class="BADGE_CLASSES.info"
        >
          {{ __("AI MOM ready to review") }}
        </span>
      </div>

      <!-- why the AI MOM didn't come, or when it was drafted (docs/meeting-ai-minutes.md) -->
      <p
        v-if="m.ai_minutes_note && !m.has_minutes"
        class="rounded-md bg-surface-gray-1 px-3 py-2 text-p-sm text-ink-gray-7"
      >
        {{ m.ai_minutes_note }}
      </p>

      <!-- a request not yet answered holds the start back (docs/meetings.md) -->
      <p
        v-if="m.waiting_for.length"
        role="status"
        class="flex items-start gap-2 rounded-md bg-warning-soft px-3 py-2 text-p-sm text-ink-gray-8"
      >
        <LucideHourglass
          class="mt-0.5 size-4 shrink-0 text-warning"
          aria-hidden="true"
        />
        <span>
          {{
            m.can_answer_for_others
              ? __(
                  "Waiting for {0} to approve or reject. You can answer for them as admin; the meeting can start once everyone has answered.",
                  m.waiting_for.join(", ")
                )
              : __(
                  "Waiting for {0} to approve or reject. The meeting can start once everyone has answered.",
                  m.waiting_for.join(", ")
                )
          }}
        </span>
      </p>

      <!-- its type's (or branch's) approver holds the start back until they approve;
           a rejection cancels it (docs/meetings.md) -->
      <div
        v-if="m.approval_status === 'Pending' && m.status === 'Scheduled'"
        role="status"
        class="flex flex-col gap-2 rounded-md bg-warning-soft px-3 py-2 text-p-sm text-ink-gray-8"
      >
        <p class="flex items-start gap-2">
          <LucideShieldCheck
            class="mt-0.5 size-4 shrink-0 text-warning"
            aria-hidden="true"
          />
          <span>
            {{
              m.needs_my_approval
                ? __(
                    "You approve this meeting. It can start once you approve it; rejecting it cancels it."
                  )
                : m.can_approve
                ? __(
                    "Waiting for {0} to approve. You can answer for them as admin.",
                    m.approver_name
                  )
                : __(
                    "Waiting for {0} to approve. The meeting can start once they do.",
                    m.approver_name
                  )
            }}
          </span>
        </p>
        <template v-if="m.can_approve">
          <Textarea
            v-if="rejecting"
            v-model="rejectReason"
            :label="__('Why is it rejected?')"
            :placeholder="__('Everyone invited reads this')"
            :rows="2"
          />
          <div class="flex flex-wrap justify-end gap-2">
            <template v-if="rejecting">
              <Button :label="__('Back')" @click="rejecting = false" />
              <Button
                theme="red"
                variant="solid"
                :label="__('Reject meeting')"
                :loading="busy === 'reject'"
                :disabled="!rejectReason.trim() || !!busy"
                @click="answerApproval('Rejected')"
              />
            </template>
            <template v-else>
              <Button
                theme="red"
                :label="__('Reject')"
                :disabled="!!busy"
                @click="rejecting = true"
              />
              <Button
                variant="solid"
                :label="
                  m.needs_my_approval ? __('Approve') : __('Approve as admin')
                "
                :loading="busy === 'approve'"
                :disabled="!!busy"
                @click="answerApproval('Approved')"
              />
            </template>
          </div>
        </template>
      </div>

      <dl class="grid grid-cols-1 gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
        <div>
          <dt class="text-xs text-ink-gray-5">{{ __("When") }}</dt>
          <dd class="tabular-nums text-ink-gray-9">
            {{ whenLabel(m) }}
            <span v-if="acrossCountries" class="block text-ink-gray-5">
              {{ __("Your time") }}
              <template v-if="!sameClock(m.starts_on, m.time_zone, myZone)">
                ·
                {{
                  __(
                    "scheduled for {0} in {1}",
                    zoneRange(m.starts_on, m.ends_on, m.time_zone, myDay),
                    m.country
                  )
                }}
              </template>
            </span>
          </dd>
        </div>
        <div>
          <dt class="text-xs text-ink-gray-5">{{ __("Type") }}</dt>
          <dd class="text-ink-gray-9">
            {{ m.meeting_type || __("None") }}
            <template v-if="m.branch"> · {{ m.branch }}</template>
          </dd>
        </div>
        <div v-if="m.project">
          <dt class="text-xs text-ink-gray-5">{{ __("Project") }}</dt>
          <dd class="text-ink-gray-9">
            {{ m.project_name || m.project }}
          </dd>
        </div>
        <div v-if="m.approver">
          <dt class="text-xs text-ink-gray-5">{{ __("Approver") }}</dt>
          <dd class="text-ink-gray-9">
            {{ m.approver_name }} ·
            <span :class="APPROVAL_INK[m.approval_status || 'Pending']">
              {{ approvalLabel(m) }}
            </span>
          </dd>
        </div>
        <div>
          <dt class="text-xs text-ink-gray-5">{{ __("Client") }}</dt>
          <dd class="text-ink-gray-9">{{ m.client || __("None") }}</dd>
        </div>
        <div>
          <dt class="text-xs text-ink-gray-5">{{ __("Organizer") }}</dt>
          <dd class="text-ink-gray-9">{{ m.organizer_name || "—" }}</dd>
        </div>
        <div v-if="m.started_at">
          <dt class="text-xs text-ink-gray-5">{{ __("Held") }}</dt>
          <dd class="tabular-nums text-ink-gray-9">
            {{ dayjsLocal(m.started_at).format(TIME) }} –
            {{
              m.completed_at
                ? dayjsLocal(m.completed_at).format(TIME)
                : __("still running")
            }}
            <span class="text-ink-gray-5">
              · {{ __("planned {0}", durationLabel(m.planned_minutes)) }}
            </span>
          </dd>
        </div>
        <div v-if="m.parent">
          <dt class="text-xs text-ink-gray-5">{{ __("Follows") }}</dt>
          <dd>
            <button
              type="button"
              class="text-left text-brand-ink underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
              @click="meeting = m.parent.name"
            >
              {{ m.parent.subject }} ·
              {{ dayjsLocal(m.parent.starts_on).format("D MMM YYYY") }}
            </button>
          </dd>
        </div>
      </dl>

      <p
        v-if="m.status === 'Cancelled' && m.cancel_reason"
        class="rounded-md bg-surface-gray-1 px-3 py-2 text-p-sm text-ink-gray-7"
      >
        {{ __("Cancelled: {0}", m.cancel_reason) }}
      </p>

      <section :aria-labelledby="`${uid}-agenda`">
        <h3 :id="`${uid}-agenda`" class="mb-1 text-xs text-ink-gray-5">
          {{ __("Agenda") }}
        </h3>
        <p class="whitespace-pre-line text-p-sm text-ink-gray-8">
          {{ m.agenda || __("No agenda written.") }}
        </p>
      </section>

      <section :aria-labelledby="`${uid}-people`">
        <h3
          :id="`${uid}-people`"
          class="mb-1 flex items-center justify-between text-xs text-ink-gray-5"
        >
          <span>{{ __("People") }}</span>
          <span class="font-mono tabular-nums">{{ m.attendees.length }}</span>
        </h3>
        <!-- the people in the meeting see the minutes; whoever writes them says who
             else may, before or after -->
        <p v-if="m.can_write_minutes" class="mb-1.5 text-p-xs text-ink-gray-5">
          {{
            __(
              "Everyone in the meeting sees the minutes of meeting (MOM). Tick who else may view them."
            )
          }}
        </p>
        <ul
          role="list"
          class="divide-y divide-outline-gray-1 rounded-md border border-outline-gray-2"
        >
          <li
            v-for="person in m.attendees"
            :key="person.email"
            class="flex items-center gap-3 px-3 py-2"
          >
            <PersonAvatar :name="person.full_name" size="sm" />
            <div class="flex min-w-0 flex-1 flex-col">
              <span class="truncate text-sm text-ink-gray-8">
                {{ person.full_name }}
              </span>
              <span class="truncate text-p-xs text-ink-gray-5">
                {{ person.email }}
              </span>
              <span
                v-if="acrossCountries"
                class="truncate text-p-xs tabular-nums text-ink-gray-7"
              >
                {{ zoneRange(m.starts_on, m.ends_on, person.time_zone, myDay) }}
                · {{ person.country }}
              </span>
              <template v-if="m.can_write_minutes">
                <span
                  v-if="isAttending(person)"
                  class="mt-1 text-p-xs text-ink-gray-5"
                >
                  {{ __("Sees the MOM") }}
                </span>
                <Checkbox
                  v-else
                  class="mt-1"
                  size="sm"
                  :label="__('Can view MOM')"
                  :model-value="person.can_view_minutes"
                  :disabled="busy === 'access'"
                  @update:model-value="setMinutesAccess(person.email, !!$event)"
                />
              </template>
              <!-- a Meetings Admin answers for someone who hasn't -->
              <div
                v-if="m.can_answer_for_others && isUnanswered(person)"
                class="mt-1.5 flex flex-wrap gap-2"
              >
                <Button
                  size="sm"
                  theme="red"
                  :label="__('Reject as admin')"
                  :loading="busy === `admin:Declined:${person.email}`"
                  :disabled="!!busy"
                  @click="answerFor(person, 'Declined')"
                />
                <Button
                  size="sm"
                  variant="subtle"
                  :label="__('Approve as admin')"
                  :loading="busy === `admin:Accepted:${person.email}`"
                  :disabled="!!busy"
                  @click="answerFor(person, 'Accepted')"
                />
              </div>
            </div>
            <span
              v-if="responseLabel(person)"
              class="shrink-0 text-p-xs"
              :class="TONE_INK[personTone(person)]"
            >
              {{ responseLabel(person) }}
            </span>
            <!-- green: coming (assigned, or a request approved); yellow: waiting; red: rejected -->
            <span
              class="shrink-0 rounded px-1.5 text-2xs font-medium"
              :class="BADGE_CLASSES[personTone(person)]"
            >
              {{
                person.role === "Requested" ? __("Requested") : __("Assigned")
              }}
            </span>
          </li>
        </ul>
      </section>

      <section v-if="m.follow_ups.length" :aria-labelledby="`${uid}-next`">
        <h3 :id="`${uid}-next`" class="mb-1 text-xs text-ink-gray-5">
          {{ __("Follow-up meetings") }}
        </h3>
        <ul role="list" class="flex flex-col gap-1">
          <li v-for="next in m.follow_ups" :key="next.name">
            <button
              type="button"
              class="text-left text-p-sm text-brand-ink underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
              @click="meeting = next.name"
            >
              {{ next.subject }} ·
              {{ dayjsLocal(next.starts_on).format(`D MMM YYYY, ${TIME}`) }} ·
              {{ statusBadge(next.status).label }}
            </button>
          </li>
        </ul>
      </section>
    </div>

    <template #actions>
      <div
        v-if="m"
        class="flex flex-col-reverse gap-2 sm:flex-row sm:items-center sm:justify-between"
      >
        <div class="flex flex-wrap gap-2">
          <!-- before it starts: delete or cancel; while it runs: cancel; a Meetings Admin deletes any -->
          <Button
            v-if="m.can_delete"
            variant="ghost"
            theme="red"
            :label="__('Delete')"
            :icon-left="LucideTrash2"
            @click="emit('delete', m)"
          />
          <Button
            v-if="m.can_cancel"
            variant="ghost"
            theme="red"
            :label="__('Cancel meeting')"
            @click="emit('cancel', m)"
          />
          <Button
            v-if="canEdit(m)"
            variant="ghost"
            :label="__('Edit')"
            :icon-left="LucidePencil"
            @click="emit('edit', m)"
          />
          <Button
            v-if="m.status !== 'Cancelled'"
            variant="ghost"
            :label="__('Schedule follow-up')"
            :icon-left="LucideCornerDownRight"
            @click="emit('follow-up', m)"
          />
        </div>
        <div class="flex flex-wrap justify-end gap-2">
          <template v-if="needsMyReply(m)">
            <Button
              :label="__('Reject')"
              :loading="busy === 'Declined'"
              @click="respond('Declined')"
            />
            <Button
              variant="solid"
              :label="__('Approve')"
              :loading="busy === 'Accepted'"
              @click="respond('Accepted')"
            />
          </template>
          <Button
            v-if="m.join_url && ['Scheduled', 'In Progress'].includes(m.status)"
            :label="__('Join')"
            :icon-left="LucideVideo"
            :link="m.join_url"
          />
          <!-- a meeting with a lead: its discovery checklists (docs/lead-checklists.md) -->
          <Button
            v-if="canFillChecklist(m)"
            :label="__('Checklist')"
            :icon-left="LucideClipboardList"
            @click="emit('checklist', m)"
          />
          <template v-if="m.has_minutes && m.can_see_minutes">
            <Button
              :label="__('View MOM')"
              :icon-left="LucideFileText"
              :link="minutesUrl(m.name, true)"
            />
            <Button
              :label="__('Download')"
              :icon-left="LucideDownload"
              @click="download(m.name)"
            />
          </template>
          <Button
            v-if="
              m.can_write_minutes &&
              ['In Progress', 'Completed'].includes(m.status)
            "
            :variant="m.status === 'In Progress' ? 'solid' : 'subtle'"
            :label="
              m.has_minutes
                ? __('Edit MOM')
                : m.ai_minutes_ready
                ? __('Review AI MOM')
                : __('Create MOM')
            "
            :icon-left="m.ai_minutes_ready ? LucideSparkles : LucideNotebookPen"
            @click="emit('minutes', m)"
          />
          <Button
            v-if="m.status === 'In Progress' && m.can_manage"
            :label="__('Stop')"
            :icon-left="LucideSquare"
            :loading="busy === 'stop'"
            @click="act('stop')"
          />
          <Button
            v-if="m.can_start"
            variant="solid"
            :label="__('Start')"
            :icon-left="LucidePlay"
            :loading="busy === 'start'"
            @click="act('start')"
          />
        </div>
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import TaskyState from "@/components/TaskyState.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  Checkbox,
  Dialog,
  Textarea,
  createResource,
  dayjsLocal,
  toast,
} from "frappe-ui";
import { computed, ref, useId, watch } from "vue";
import { useAuthStore } from "@/stores/auth";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideClipboardList from "~icons/lucide/clipboard-list";
import LucideCornerDownRight from "~icons/lucide/corner-down-right";
import LucideDownload from "~icons/lucide/download";
import LucideFileText from "~icons/lucide/file-text";
import LucideHourglass from "~icons/lucide/hourglass";
import LucideNotebookPen from "~icons/lucide/notebook-pen";
import LucidePencil from "~icons/lucide/pencil";
import LucidePlay from "~icons/lucide/play";
import LucideSparkles from "~icons/lucide/sparkles";
import LucideShieldCheck from "~icons/lucide/shield-check";
import LucideSquare from "~icons/lucide/square";
import LucideTrash2 from "~icons/lucide/trash-2";
import LucideVideo from "~icons/lucide/video";
import MeetingTimeTaken from "./MeetingTimeTaken.vue";
import { myZone, sameClock, zoneRange } from "./countryTime";
import {
  BADGE_CLASSES,
  TIME,
  canEdit,
  download,
  durationLabel,
  isAttending,
  isUnanswered,
  meetingAction,
  minutesUrl,
  needsMyReply,
  personTone,
  responseLabel,
  statusBadge,
  whenLabel,
  type MeetingDetail,
  type MeetingPerson,
} from "./meetingBoard";

// the approval's words in its colour, always beside the words
const APPROVAL_INK = {
  Pending: "text-warning",
  Approved: "text-success",
  Rejected: "text-danger",
};

function approvalLabel(meeting: MeetingDetail) {
  const by = meeting.approval_by_name;
  const on = meeting.approval_on
    ? dayjsLocal(meeting.approval_on).format(`D MMM YYYY, ${TIME}`)
    : "";
  if (meeting.approval_status === "Approved")
    return by ? __("Approved by {0}, {1}", by, on) : __("Approved");
  if (meeting.approval_status === "Rejected")
    return by ? __("Rejected by {0}, {1}", by, on) : __("Rejected");
  return __("Waiting for approval");
}

// a reply's words in the colour of the person's badge
const TONE_INK = {
  success: "text-success",
  warning: "text-warning",
  danger: "text-danger",
};

/** the meeting shown; null keeps the dialog closed */
const meeting = defineModel<string | null>("meeting", { default: null });

const emit = defineEmits<{
  /** started, stopped or answered: the list behind it is out of date */
  changed: [];
  minutes: [meeting: MeetingDetail];
  cancel: [meeting: MeetingDetail];
  delete: [meeting: MeetingDetail];
  edit: [meeting: MeetingDetail];
  "follow-up": [meeting: MeetingDetail];
  checklist: [meeting: MeetingDetail];
}>();

const auth = useAuthStore();

/** The organizer of a meeting with a lead, who may open leads. */
function canFillChecklist(meeting: MeetingDetail) {
  return !!meeting.lead && meeting.can_write_minutes && auth.canUseLeads;
}

const uid = useId();

const detail = createResource({
  url: "helpdesk.api.meetings.get_meeting",
  makeParams: () => ({ meeting: meeting.value }),
  onError() {},
});
const m = computed<MeetingDetail | null>(() =>
  detail.data?.name === meeting.value ? detail.data : null
);

/** someone in it, or its own country, reads another clock than I do */
const acrossCountries = computed(
  () =>
    !!m.value &&
    [m.value, ...m.value.attendees].some(
      (who) => !sameClock(m.value!.starts_on, who.time_zone, myZone.value)
    )
);
/** the day it is on for me: a time on another day says its day */
const myDay = computed(() =>
  m.value ? dayjsLocal(m.value.starts_on).format("YYYY-MM-DD") : ""
);

watch(meeting, (name) => name && detail.fetch(), { immediate: true });

defineExpose({ reload: () => meeting.value && detail.fetch() });

const busy = ref<string | null>(null);

async function run(key: string, method: string, params: object, done: string) {
  busy.value = key;
  try {
    const result = await meetingAction(method, params);
    detail.setData(result);
    toast.success(done);
    emit("changed");
    // a meeting with the lead has started: its checklist is filled in as it goes, while
    // something on it is left
    if (
      key === "start" &&
      canFillChecklist(result) &&
      !result.lead_checklist_complete
    )
      emit("checklist", result);
  } catch (err) {
    toast.error(errorText(err, __("Something went wrong. Try again.")));
  } finally {
    busy.value = null;
  }
}

function act(what: "start" | "stop") {
  if (!m.value) return;
  run(
    what,
    what === "start" ? "start_meeting" : "stop_meeting",
    { meeting: m.value.name },
    what === "start"
      ? __("Meeting started. Write the minutes as you go.")
      : __("Meeting completed.")
  );
}

/** Lets `email` view the minutes, or no longer; the others stay as they are. */
function setMinutesAccess(email: string, allowed: boolean) {
  if (!m.value) return;
  const emails = m.value.attendees
    .filter((p) => (p.email === email ? allowed : p.can_view_minutes))
    .map((p) => p.email);
  run(
    "access",
    "set_minutes_access",
    { meeting: m.value.name, emails },
    allowed
      ? __("They can view the minutes now.")
      : __("They can no longer view the minutes.")
  );
}

function respond(response: "Accepted" | "Declined") {
  if (!m.value) return;
  run(
    response,
    "respond_to_meeting",
    { meeting: m.value.name, response },
    response === "Accepted" ? __("You've approved.") : __("You've rejected.")
  );
}

const rejecting = ref(false);
const rejectReason = ref("");
watch(meeting, () => {
  rejecting.value = false;
  rejectReason.value = "";
});

/** Its approver (or a Meetings Admin for them) approves it, or rejects it with a reason. */
function answerApproval(response: "Approved" | "Rejected") {
  if (!m.value) return;
  run(
    response === "Approved" ? "approve" : "reject",
    "answer_approval",
    { meeting: m.value.name, response, reason: rejectReason.value.trim() },
    response === "Approved"
      ? __("Meeting approved. The organizer has been told.")
      : __("Meeting rejected and cancelled. Everyone invited has been told.")
  );
}

/** A Meetings Admin approves or rejects for a requested person who hasn't answered. */
function answerFor(person: MeetingPerson, response: "Accepted" | "Declined") {
  if (!m.value) return;
  run(
    `admin:${response}:${person.email}`,
    "respond_as_admin",
    { meeting: m.value.name, email: person.email, response },
    response === "Accepted"
      ? __("Approved for {0} as admin.", person.full_name)
      : __("Rejected for {0} as admin.", person.full_name)
  );
}
</script>
