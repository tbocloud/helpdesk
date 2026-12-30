<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Meetings')"
      :subtitle="
        __(
          'Your meetings: start them, write the minutes, and keep track of what follows.'
        )
      "
    >
      <template #right-header>
        <Button
          size="md"
          :loading="board.loading && !!board.data"
          :aria-label="__('Refresh')"
          @click="reload"
        >
          <template #icon>
            <LucideRefreshCw class="size-[18px]" aria-hidden="true" />
          </template>
        </Button>
        <Button
          variant="solid"
          size="md"
          :label="__('Schedule meeting')"
          @click="scheduleNew(null)"
        >
          <template #prefix>
            <LucidePlus class="size-[18px]" aria-hidden="true" />
          </template>
          <span class="hidden sm:inline">{{ __("Schedule meeting") }}</span>
        </Button>
      </template>
    </LayoutHeader>

    <div class="flex-1 overflow-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <!-- the cards: a count each, and pressing one narrows the list to it -->
        <div
          class="grid grid-cols-3 gap-2 sm:gap-4"
          :class="cards.length > 6 ? 'lg:grid-cols-7' : 'lg:grid-cols-6'"
          role="group"
          :aria-label="__('Meeting summary')"
        >
          <!-- side by side on a phone too, smaller, so the list starts on screen -->
          <StatTile
            v-for="card in cards"
            :key="card.view"
            :label="card.label"
            :value="counts[card.view] ?? 0"
            :sub="isMobileView ? undefined : card.sub"
            :compact="isMobileView"
            :icon="card.icon"
            :icon-tone="card.tone"
            :tint="
              card.view === 'no_mom' && counts.no_mom
                ? 'danger'
                : card.view === 'approvals' && counts.approvals
                ? 'warning'
                : undefined
            "
            :value-tone="
              card.view === 'no_mom' && counts.no_mom
                ? 'danger'
                : card.view === 'approvals' && counts.approvals
                ? 'warning'
                : 'neutral'
            "
            :loading="!board.data"
            :pressed="view === card.view"
            :aria-controls="listId"
            @click="selectView(card.view)"
          />
        </div>

        <!-- a small card per type: its meetings in the card above that is on, with the
             other filters; pressing one narrows the list to that type -->
        <div
          v-if="typeCounts.length"
          class="flex flex-col gap-2"
          role="group"
          :aria-label="__('Meetings by type')"
        >
          <h2 class="text-p-sm text-ink-gray-6">
            {{ __("By type · {0}", viewLabel) }}
          </h2>
          <div
            class="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5 xl:grid-cols-6"
          >
            <StatTile
              v-for="t in typeCounts"
              :key="t.type"
              compact
              :label="t.type"
              :value="t.count"
              :icon="LucideShapes"
              :loading="!board.data"
              :pressed="filters.type === t.type"
              :aria-controls="listId"
              @click="toggleType(t.type)"
            />
          </div>
        </div>

        <section
          :id="listId"
          class="flex flex-col rounded-xl border border-outline-gray-2 bg-surface-base"
          :aria-label="listLabel"
          :aria-busy="board.loading"
        >
          <!-- filters and order; on a phone the search, and the rest behind Filters -->
          <div
            class="flex flex-wrap items-end gap-3 border-b border-outline-gray-1 p-4"
          >
            <div class="flex w-full items-center gap-2 sm:w-56">
              <TextInput
                v-model="filters.search"
                class="flex-1"
                type="search"
                :placeholder="__('Search meetings or clients')"
                :aria-label="__('Search meetings')"
              >
                <template #prefix>
                  <LucideSearch
                    class="size-4 text-ink-gray-5"
                    aria-hidden="true"
                  />
                </template>
              </TextInput>
              <Button
                v-if="isMobileView"
                :label="
                  activeFilters
                    ? __('Filters ({0})', String(activeFilters))
                    : __('Filters')
                "
                :icon-left="LucideSlidersHorizontal"
                :aria-expanded="showFilters"
                :aria-controls="`${listId}-filters`"
                @click="showFilters = !showFilters"
              />
            </div>
            <div
              v-show="!isMobileView || showFilters"
              :id="`${listId}-filters`"
              :class="isMobileView ? 'flex w-full flex-col gap-3' : 'contents'"
            >
              <FormControl
                v-model="filters.client"
                class="w-full sm:w-44"
                type="select"
                :label="__('Client')"
                :options="clientOptions"
              />
              <FormControl
                v-model="filters.type"
                class="w-full sm:w-40"
                type="select"
                :label="__('Type')"
                :options="typeOptions"
              />
              <TextInput
                v-model="filters.from"
                class="w-full sm:w-36"
                type="date"
                :label="__('From')"
              />
              <TextInput
                v-model="filters.to"
                class="w-full sm:w-36"
                type="date"
                :label="__('To')"
                :min="filters.from || undefined"
              />
              <FormControl
                v-model="filters.sort"
                class="w-full sm:w-44"
                type="select"
                :label="__('Sort by')"
                :options="sortOptions"
              />
              <TabButtons
                v-if="board.data?.can_see_team"
                v-model="scope"
                :buttons="[
                  { label: __('Mine'), value: 'mine' },
                  { label: __('Team'), value: 'team' },
                ]"
              />
              <Button
                v-if="hasFilters"
                variant="ghost"
                :label="__('Clear filters')"
                @click="clearFilters"
              />
              <!-- a Meetings Admin takes every MOM listed here, as filtered, in one PDF -->
              <Button
                v-if="auth.isMeetingsAdmin"
                class="sm:ml-auto"
                :label="__('Download all MOMs')"
                :icon-left="LucideDownload"
                :loading="downloadingAll"
                @click="downloadAll"
              />
            </div>
          </div>

          <TaskyState
            v-if="board.error && !board.data"
            class="py-14"
            error
            :icon="LucideCircleAlert"
            :title="__('Couldn\'t load meetings')"
            :message="
              errorText(board.error, __('Check your connection and try again.'))
            "
          >
            <Button :label="__('Retry')" @click="reload" />
          </TaskyState>

          <!-- skeleton rows while the first page loads -->
          <ul v-else-if="!board.data" aria-hidden="true">
            <li
              v-for="i in 4"
              :key="i"
              class="flex items-center gap-4 border-b border-outline-gray-1 px-4 py-4 last:border-b-0"
            >
              <span class="h-4 w-20 animate-pulse rounded bg-surface-gray-2" />
              <span
                class="h-4 flex-1 animate-pulse rounded bg-surface-gray-2"
              />
              <span class="h-7 w-16 animate-pulse rounded bg-surface-gray-2" />
            </li>
          </ul>

          <TaskyState
            v-else-if="!rows.length"
            class="py-14"
            :icon="LucideCalendarCheck"
            :title="emptyTitle"
            :message="hasFilters ? __('Try other filters.') : emptyMessage"
          >
            <Button
              v-if="hasFilters"
              :label="__('Clear filters')"
              @click="clearFilters"
            />
            <Button
              v-else
              :label="__('Schedule meeting')"
              :icon-left="LucidePlus"
              @click="scheduleNew(null)"
            />
          </TaskyState>

          <template v-else>
            <section
              v-for="group in groups"
              :key="group.key"
              :aria-labelledby="`${listId}-${group.key}`"
            >
              <h3
                :id="`${listId}-${group.key}`"
                class="sticky top-0 z-10 flex items-center gap-2 border-b border-outline-gray-1 bg-surface-gray-1 px-4 py-1.5 text-xs text-ink-gray-6"
              >
                {{ group.label }}
                <span
                  v-if="group.isToday"
                  class="rounded px-1.5 text-2xs text-ink-gray-8 ring-1 ring-inset ring-highlight"
                >
                  {{ __("Today") }}
                </span>
                <span class="ml-auto font-mono tabular-nums">
                  {{ group.meetings.length }}
                </span>
              </h3>
              <!-- each meeting a card of its own; the stripe is its status, named beside it -->
              <ul role="list" class="flex flex-col gap-2 p-3">
                <template v-for="(m, i) in group.meetings" :key="m.name">
                  <!-- a line in the brand teal between one meeting and the next -->
                  <li
                    v-if="i"
                    role="presentation"
                    aria-hidden="true"
                    class="mx-2 h-px bg-brand"
                  />
                  <li
                    class="relative flex flex-col gap-3 rounded-lg border border-l-[3px] border-outline-gray-2 bg-surface-base px-4 py-3.5 transition-colors hover:bg-surface-gray-1 md:flex-row md:items-center"
                    :class="STATUS_EDGE[m.status]"
                  >
                    <div
                      class="flex min-w-0 flex-1 flex-col gap-1 md:flex-row md:items-start md:gap-4"
                    >
                      <!-- every meeting says its date, not only its time -->
                      <p
                        class="shrink-0 pt-1 font-mono text-sm tabular-nums text-ink-gray-7 md:w-44"
                      >
                        <span class="block text-ink-gray-5">
                          {{
                            dayjsLocal(m.starts_on).format("ddd, D MMM YYYY")
                          }}
                        </span>
                        {{ timeRange(m) }}
                      </p>
                      <div class="flex min-w-0 flex-1 flex-col gap-1">
                        <!-- the whole row opens the meeting; its buttons sit above this -->
                        <button
                          type="button"
                          class="truncate text-left text-lg font-semibold text-ink-gray-9 after:absolute after:inset-0 after:rounded-lg focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-highlight"
                          :class="
                            m.status === 'Cancelled' ? 'line-through' : ''
                          "
                          @click="openMeeting(m.name)"
                        >
                          {{ m.subject }}
                        </button>
                        <p
                          class="flex flex-wrap items-center gap-x-2 gap-y-1 text-p-xs text-ink-gray-6"
                        >
                          <span
                            v-if="m.meeting_type"
                            class="rounded px-1.5 text-2xs text-ink-gray-7 ring-1 ring-inset ring-outline-gray-3"
                          >
                            {{ m.meeting_type
                            }}<template v-if="m.branch">
                              · {{ m.branch }}</template
                            >
                          </span>
                          <span v-if="m.client" class="flex items-center gap-1">
                            <LucideBuilding2
                              class="size-3.5"
                              aria-hidden="true"
                            />
                            {{ m.client }}
                          </span>
                          <span v-if="m.organizer_name">
                            {{ __("by {0}", m.organizer_name) }}
                          </span>
                        </p>
                      </div>
                    </div>

                    <div
                      class="relative z-[1] flex flex-wrap items-center gap-3"
                    >
                      <span
                        class="flex gap-0.5"
                        :title="m.attendees.map((a) => a.full_name).join(', ')"
                      >
                        <PersonAvatar
                          v-for="person in m.attendees.slice(0, MAX_FACES)"
                          :key="person.email"
                          :name="person.full_name"
                          size="xs"
                        />
                        <span
                          v-if="m.attendees.length > MAX_FACES"
                          class="inline-flex size-[22px] items-center justify-center rounded-full bg-surface-gray-2 text-[10px] text-ink-gray-7"
                        >
                          +{{ m.attendees.length - MAX_FACES }}
                        </span>
                        <span class="sr-only">
                          {{ __("{0} people", String(m.attendees.length)) }}
                        </span>
                      </span>
                      <MeetingTimeTaken :meeting="m" />
                      <span
                        v-if="
                          m.approval_status === 'Pending' &&
                          !m.needs_my_approval &&
                          m.status === 'Scheduled'
                        "
                        class="rounded px-1.5 py-0.5 text-2xs font-medium"
                        :class="BADGE_CLASSES.warning"
                        :title="
                          __('Waiting for {0} to approve it', m.approver_name)
                        "
                      >
                        {{ __("Awaiting approval · {0}", m.approver_name) }}
                      </span>
                      <span
                        v-if="m.needs_minutes"
                        class="rounded px-1.5 py-0.5 text-2xs font-medium"
                        :class="BADGE_CLASSES.danger"
                      >
                        {{ __("No MOM") }}
                      </span>
                      <span
                        v-else-if="m.waiting_for.length && !needsMyReply(m)"
                        class="rounded px-1.5 py-0.5 text-2xs font-medium"
                        :class="BADGE_CLASSES.warning"
                        :title="__('Waiting for {0}', m.waiting_for.join(', '))"
                      >
                        {{
                          __(
                            "Awaiting approval ({0})",
                            String(m.waiting_for.length)
                          )
                        }}
                      </span>
                      <span
                        class="rounded px-1.5 py-0.5 text-2xs font-medium"
                        :class="
                          needsMyAnswer(m)
                            ? BADGE_CLASSES.warning
                            : BADGE_CLASSES[statusBadge(m.status).tone]
                        "
                      >
                        {{
                          needsMyAnswer(m)
                            ? __("Approval needed")
                            : statusBadge(m.status).label
                        }}
                      </span>
                      <Button
                        v-if="canEdit(m)"
                        size="sm"
                        variant="ghost"
                        :aria-label="__('Edit {0}', m.subject)"
                        :loading="opening === m.name"
                        @click="editMeeting(m)"
                      >
                        <template #icon>
                          <LucidePencil class="size-4" aria-hidden="true" />
                        </template>
                      </Button>
                      <!-- the one next step for this meeting -->
                      <Button
                        v-if="m.can_start"
                        size="sm"
                        variant="solid"
                        :label="__('Start')"
                        :icon-left="LucidePlay"
                        :loading="starting === m.name"
                        @click="start(m)"
                      />
                      <Button
                        v-else-if="
                          m.status === 'In Progress' && m.can_write_minutes
                        "
                        size="sm"
                        variant="solid"
                        :label="
                          m.has_minutes ? __('Edit MOM') : __('Create MOM')
                        "
                        :icon-left="LucideNotebookPen"
                        @click="writeMinutes(m)"
                      />
                      <!-- the AI's MOM from the meeting's recording waits for its writer -->
                      <Button
                        v-else-if="m.ai_minutes_ready && m.can_write_minutes"
                        size="sm"
                        variant="solid"
                        :label="__('Review AI MOM')"
                        :icon-left="LucideSparkles"
                        @click="writeMinutes(m)"
                      />
                      <template v-else-if="m.has_minutes && m.can_see_minutes">
                        <Button
                          size="sm"
                          :label="__('View MOM')"
                          :icon-left="LucideFileText"
                          :link="minutesUrl(m.name, true)"
                        />
                        <Button
                          size="sm"
                          :aria-label="
                            __('Download the minutes of {0}', m.subject)
                          "
                          @click="download(m.name)"
                        >
                          <template #icon>
                            <LucideDownload class="size-4" aria-hidden="true" />
                          </template>
                        </Button>
                      </template>
                      <Button
                        v-else-if="needsMyAnswer(m)"
                        size="sm"
                        :label="__('Approve or reject')"
                        @click="openMeeting(m.name)"
                      />
                      <Button
                        v-else-if="
                          m.join_url &&
                          ['Scheduled', 'In Progress'].includes(m.status)
                        "
                        size="sm"
                        :label="__('Join')"
                        :icon-left="LucideVideo"
                        :link="m.join_url"
                      />
                    </div>
                  </li>
                </template>
              </ul>
            </section>
            <div v-if="board.data.has_more" class="flex justify-center p-4">
              <Button
                :label="__('Show more')"
                :loading="loadingMore"
                @click="loadMore"
              />
            </div>
          </template>
        </section>
      </div>
    </div>

    <MeetingDetailDialog
      ref="detailDialog"
      v-model:meeting="openName"
      @changed="reload"
      @minutes="writeMinutes"
      @cancel="(m) => (cancelling = m)"
      @delete="(m) => (deleting = m)"
      @edit="openEdit"
      @follow-up="scheduleNew"
      @checklist="(m) => (checklistFor = m)"
    />
    <LeadChecklistDialog
      v-if="checklistFor?.lead"
      :open="!!checklistFor"
      :lead="checklistFor.lead"
      :meeting="checklistFor.name"
      :meeting-number="checklistFor.lead_meeting_no"
      @update:open="(isOpen) => !isOpen && (checklistFor = null)"
      @saved="detailDialog?.reload()"
    />
    <MinutesDialog
      v-if="minutesFor"
      v-model:open="showMinutes"
      :meeting="minutesFor.name"
      :subject="minutesFor.subject"
      :in-progress="minutesFor.status === 'In Progress'"
      @saved="onMinutesSaved"
    />
    <TeamMeetingDialog
      v-model:open="showSchedule"
      :parent="followUpOf"
      :meeting="editing"
      @scheduled="onScheduled"
    />
    <CancelMeetingDialog
      v-model:meeting="cancelling"
      @cancelled="onCancelled"
    />
    <DeleteMeetingDialog v-model:meeting="deleting" @deleted="onDeleted" />
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import PersonAvatar from "@/components/PersonAvatar.vue";
import StatTile from "@/components/StatTile.vue";
import TaskyState from "@/components/TaskyState.vue";
import { useScreenSize } from "@/composables/screen";
import CancelMeetingDialog from "@/components/meetings/CancelMeetingDialog.vue";
import DeleteMeetingDialog from "@/components/meetings/DeleteMeetingDialog.vue";
import { routeOpen, routeTicked } from "@/components/layouts/companyFeatures";
import { useAuthStore } from "@/stores/auth";
import MeetingDetailDialog from "@/components/meetings/MeetingDetailDialog.vue";
import MeetingTimeTaken from "@/components/meetings/MeetingTimeTaken.vue";
import MinutesDialog from "@/components/meetings/MinutesDialog.vue";
import LeadChecklistDialog from "@/pages/leads/LeadChecklistDialog.vue";
import TeamMeetingDialog from "@/components/meetings/TeamMeetingDialog.vue";
import {
  BADGE_CLASSES,
  canEdit,
  dayLabel,
  download,
  meetingAction,
  minutesUrl,
  needsMyAnswer,
  needsMyReply,
  statusBadge,
  timeRange,
  type MeetingDetail,
  type MeetingRow,
} from "@/components/meetings/meetingBoard";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { watchDebounced } from "@vueuse/core";
import {
  Button,
  FormControl,
  TabButtons,
  TextInput,
  call,
  createListResource,
  createResource,
  dayjsLocal,
  toast,
} from "frappe-ui";
import { computed, reactive, ref, useId, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideBuilding2 from "~icons/lucide/building-2";
import LucideCalendarCheck from "~icons/lucide/calendar-check";
import LucideCalendarDays from "~icons/lucide/calendar-days";
import LucideCalendarClock from "~icons/lucide/calendar-clock";
import LucideCalendarRange from "~icons/lucide/calendar-range";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideDownload from "~icons/lucide/download";
import LucideFileText from "~icons/lucide/file-text";
import LucideFileWarning from "~icons/lucide/file-warning";
import LucideHistory from "~icons/lucide/history";
import LucideNotebookPen from "~icons/lucide/notebook-pen";
import LucideShapes from "~icons/lucide/shapes";
import LucideSparkles from "~icons/lucide/sparkles";
import LucidePencil from "~icons/lucide/pencil";
import LucidePlay from "~icons/lucide/play";
import LucidePlus from "~icons/lucide/plus";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import LucideSearch from "~icons/lucide/search";
import LucideSlidersHorizontal from "~icons/lucide/sliders-horizontal";
import LucideVideo from "~icons/lucide/video";
import LucideShieldCheck from "~icons/lucide/shield-check";

type View =
  | "all"
  | "today"
  | "upcoming"
  | "previous"
  | "completed"
  | "no_mom"
  | "approvals";
type Sort = "date_asc" | "date_desc" | "client" | "type";

const MAX_FACES = 4;
// the card's left stripe: the status's colour, always next to its name
const STATUS_EDGE: Record<MeetingRow["status"], string> = {
  Scheduled: "border-l-brand",
  "In Progress": "border-l-info",
  Completed: "border-l-success",
  Cancelled: "border-l-outline-gray-4",
};
const listId = `meetings-${useId()}`;
const route = useRoute();
const router = useRouter();

// waiting for my approval: first, while there are any (the sidebar's Approvals opens it)
const approvalsCard = {
  view: "approvals" as View,
  label: __("Approvals"),
  sub: __("Waiting for your approval"),
  icon: LucideShieldCheck,
  tone: "warning" as const,
};
const baseCards = [
  // every meeting, whatever its date or status
  {
    view: "all" as View,
    label: __("All meetings"),
    sub: __("Every meeting"),
    icon: LucideCalendarDays,
    tone: "neutral" as const,
  },
  // held, or past their start, with no minutes yet: red while there are any
  {
    view: "no_mom" as View,
    label: __("No MOM"),
    sub: __("Minutes not written yet"),
    icon: LucideFileWarning,
    tone: "danger" as const,
  },
  {
    view: "today" as View,
    label: __("Today"),
    sub: dayjsLocal().format("dddd D MMM"),
    icon: LucideCalendarClock,
    tone: "info" as const,
  },
  {
    view: "upcoming" as View,
    label: __("Upcoming"),
    sub: __("From tomorrow"),
    icon: LucideCalendarRange,
    tone: "brand" as const,
  },
  {
    view: "previous" as View,
    label: __("Previous"),
    sub: __("Before today"),
    icon: LucideHistory,
    tone: "neutral" as const,
  },
  {
    view: "completed" as View,
    label: __("Completed"),
    sub: __("Held, with their minutes"),
    icon: LucideCircleCheck,
    tone: "success" as const,
  },
];

const VIEWS: View[] = [...baseCards.map((c) => c.view), "approvals"];
const viewFromRoute = (): View | null => {
  const asked = route.query.view as View | undefined;
  return asked && VIEWS.includes(asked) ? asked : null;
};
const auth = useAuthStore();
// an approver whose role doesn't open Meetings (or the Content team, whose wall leaves it
// out) reaches the page only by the sidebar's Approvals: they get that card alone
const onlyApprovals = computed(() => {
  const permissions = auth.companyPermissions;
  return (
    !routeOpen(permissions, "Meetings") ||
    (auth.isContentTeam && !routeTicked(permissions, "Meetings"))
  );
});
const view = ref<View>(
  onlyApprovals.value ? "approvals" : viewFromRoute() || "today"
);
// ?view= picks the card (the sidebar's Approvals, a shared link)
watch(
  () => route.query.view,
  () => {
    const asked = onlyApprovals.value ? "approvals" : viewFromRoute();
    if (asked && asked !== view.value) view.value = asked;
  }
);
// a Meetings Admin sees every meeting: the page opens on the team's
const scope = ref<"mine" | "team">(auth.isMeetingsAdmin ? "team" : "mine");
const filters = reactive({
  search: "",
  client: "",
  type: "",
  from: "",
  to: "",
  // the latest meetings first, on every card (Sort by changes it)
  sort: "date_desc" as Sort,
});

/** pressing a card shows its meetings; pressing the one that is on keeps it on (it
 * used to fall back to every meeting, which read as Today showing the wrong ones).
 * The card goes in the address, so the sidebar shows where you are. */
function selectView(next: View) {
  if (onlyApprovals.value) next = "approvals";
  view.value = next;
  if (route.query.view !== next)
    router.replace({ query: { ...route.query, view: next } });
}

const { isMobileView } = useScreenSize();
const showFilters = ref(false);
const activeFilters = computed(
  () =>
    [filters.client, filters.type, filters.from, filters.to].filter(Boolean)
      .length
);
const hasFilters = computed(
  () => !!filters.search.trim() || activeFilters.value > 0
);

function clearFilters() {
  Object.assign(filters, {
    search: "",
    client: "",
    type: "",
    from: "",
    to: "",
  });
}

// --- loading: a page at a time, the newest request wins ---

const extra = ref<MeetingRow[]>([]);
const loadingMore = ref(false);

function params(start = 0) {
  return {
    view: view.value,
    sort: filters.sort,
    client: filters.client || null,
    meeting_type: filters.type || null,
    search: filters.search.trim() || null,
    from_date: filters.from || null,
    to_date: filters.to || null,
    team: scope.value === "team" ? 1 : 0,
    start,
  };
}

const board = createResource({
  url: "helpdesk.api.meetings.get_meeting_board",
  makeParams: () => params(),
  auto: true,
  onSuccess() {
    extra.value = [];
  },
  onError() {},
});

// an older answer must not land over a newer one (a quick card or filter change)
function reload() {
  board.abort();
  board.reload();
}

watch(
  [view, scope, () => filters.sort, () => filters.client, () => filters.type],
  reload
);
watchDebounced(() => [filters.search, filters.from, filters.to], reload, {
  debounce: 300,
});

async function loadMore() {
  loadingMore.value = true;
  try {
    const next = await call(
      "helpdesk.api.meetings.get_meeting_board",
      params(rows.value.length)
    );
    extra.value = [...extra.value, ...next.meetings];
    board.data.has_more = next.has_more;
  } catch (err) {
    toast.error(errorText(err, __("Couldn't load more meetings.")));
  } finally {
    loadingMore.value = false;
  }
}

const counts = computed<Record<string, number>>(() => board.data?.counts ?? {});
const cards = computed(() =>
  onlyApprovals.value
    ? [approvalsCard]
    : counts.value.approvals || view.value === "approvals"
    ? [approvalsCard, ...baseCards]
    : baseCards
);
const typeCounts = computed<{ type: string; count: number }[]>(
  () => board.data?.type_counts ?? []
);
const viewLabel = computed(
  () =>
    cards.value.find((c) => c.view === view.value)?.label ??
    (view.value === "cancelled" ? __("Cancelled") : __("All meetings"))
);

// --- every MOM listed, as filtered, in one PDF (Meetings Admin) ---

const downloadingAll = ref(false);

async function downloadAll() {
  downloadingAll.value = true;
  try {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(params()))
      if (key !== "start" && value !== null) query.set(key, String(value));
    const res = await fetch(
      `/api/method/helpdesk.api.meetings.download_all_minutes?${query}`
    );
    if (!res.ok)
      throw new Error(serverMessage(await res.json().catch(() => null)));
    const file = /filename="?([^";]+)"?/.exec(
      res.headers.get("Content-Disposition") || ""
    )?.[1];
    const url = URL.createObjectURL(await res.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = file || "MOMs.pdf";
    link.click();
    URL.revokeObjectURL(url);
  } catch (err) {
    toast.error(errorText(err, __("Couldn't download the MOMs.")));
  } finally {
    downloadingAll.value = false;
  }
}

/** the message Frappe sent with a refused request */
function serverMessage(body: { _server_messages?: string } | null) {
  try {
    const messages: string[] = JSON.parse(body?._server_messages || "[]");
    return messages
      .map((m) => JSON.parse(m).message as string)
      .join(" ")
      .replace(/<[^>]+>/g, "");
  } catch {
    return "";
  }
}

/** pressing the type that is on shows every type again */
function toggleType(type: string) {
  filters.type = filters.type === type ? "" : type;
}

const rows = computed<MeetingRow[]>(() => [
  ...(board.data?.meetings ?? []),
  ...extra.value,
]);

const meetingTypes = createListResource({
  doctype: "HD Meeting Type",
  fields: ["name"],
  orderBy: "name asc",
  pageLength: 100,
  auto: true,
});

const clientOptions = computed(() => [
  { label: __("All clients"), value: "" },
  ...(board.data?.clients ?? []).map((c: string) => ({ label: c, value: c })),
]);
const typeOptions = computed(() => [
  { label: __("All types"), value: "" },
  ...(meetingTypes.data ?? []).map((t: { name: string }) => ({
    label: t.name,
    value: t.name,
  })),
]);
const sortOptions = [
  { label: __("Date: soonest first"), value: "date_asc" },
  { label: __("Date: latest first"), value: "date_desc" },
  { label: __("Client"), value: "client" },
  { label: __("Type"), value: "type" },
];

// --- the list: by day, or by client or type when sorted that way ---

const byDay = computed(() => filters.sort.startsWith("date"));

const groups = computed(() => {
  const today = dayjsLocal().format("YYYY-MM-DD");
  const out: {
    key: string;
    label: string;
    isToday: boolean;
    meetings: MeetingRow[];
  }[] = [];
  for (const m of rows.value) {
    const date = dayjsLocal(m.starts_on).format("YYYY-MM-DD");
    const key = byDay.value
      ? date
      : (filters.sort === "client" ? m.client : m.meeting_type) || "";
    let group = out[out.length - 1];
    if (!group || group.key !== (key || "none")) {
      group = {
        key: key || "none",
        label: byDay.value
          ? dayLabel(m.starts_on)
          : key ||
            (filters.sort === "client" ? __("No client") : __("No type")),
        isToday: byDay.value && date === today,
        meetings: [],
      };
      out.push(group);
    }
    group.meetings.push(m);
  }
  return out;
});

const listLabel = computed(
  () =>
    ({
      all: __("All meetings"),
      today: __("Today's meetings"),
      upcoming: __("Upcoming meetings"),
      previous: __("Previous meetings"),
      completed: __("Completed meetings"),
      no_mom: __("Meetings without minutes"),
      approvals: __("Waiting for your approval"),
    }[view.value])
);
const emptyTitle = computed(
  () =>
    ({
      all: __("No meetings yet"),
      today: __("No meetings today"),
      upcoming: __("No upcoming meetings"),
      previous: __("No previous meetings"),
      completed: __("No completed meetings yet"),
      no_mom: __("Every meeting held has its minutes"),
      approvals: __("Nothing waits for your approval"),
    }[view.value])
);
const emptyMessage = computed(() =>
  view.value === "approvals"
    ? __(
        "A meeting of a type or branch you approve shows here until you approve or reject it."
      )
    : view.value === "completed"
    ? __("A meeting shows here once it is started and stopped.")
    : view.value === "no_mom"
    ? __(
        "A meeting shows here, in red, from its start until its minutes are written."
      )
    : __("Schedule one, and the people in it are told straight away.")
);

// --- one meeting: its details, starting it, its minutes ---

const detailDialog = ref<InstanceType<typeof MeetingDetailDialog> | null>(null);
// ?meeting= opens it, so a reminder or a shared link lands on the meeting
const openName = computed<string | null>({
  get: () => (route.query.meeting as string) || null,
  set: (name) =>
    router.replace({
      query: { ...route.query, meeting: name || undefined },
    }),
});

function openMeeting(name: string) {
  openName.value = name;
}

const starting = ref<string | null>(null);

async function start(m: MeetingRow) {
  starting.value = m.name;
  try {
    await meetingAction("start_meeting", { meeting: m.name });
    toast.success(__("Meeting started. Write the minutes as you go."));
    reload();
    openMeeting(m.name);
  } catch (err) {
    toast.error(errorText(err, __("Couldn't start the meeting.")));
  } finally {
    starting.value = null;
  }
}

const minutesFor = ref<Pick<MeetingRow, "name" | "subject" | "status"> | null>(
  null
);
const showMinutes = ref(false);

function writeMinutes(m: Pick<MeetingRow, "name" | "subject" | "status">) {
  minutesFor.value = m;
  showMinutes.value = true;
}

function onMinutesSaved() {
  reload();
  detailDialog.value?.reload();
}

const cancelling = ref<MeetingRow | null>(null);
// the meeting whose lead's checklist is open (docs/lead-checklists.md)
const checklistFor = ref<MeetingDetail | null>(null);

function onCancelled() {
  reload();
  detailDialog.value?.reload();
}

const deleting = ref<MeetingRow | null>(null);

function onDeleted() {
  openName.value = null;
  reload();
}

// --- scheduling, and following up a meeting ---

const showSchedule = ref(false);
const followUpOf = ref<{
  name: string;
  subject: string;
  client: string | null;
  project?: string | null;
  project_name?: string | null;
} | null>(null);

const editing = ref<MeetingDetail | null>(null);

function scheduleNew(parent: MeetingRow | MeetingDetail | null) {
  editing.value = null;
  // from a meeting's details: the follow-up takes its project too
  const detail = parent && "project" in parent ? parent : null;
  followUpOf.value = parent
    ? {
        name: parent.name,
        subject: parent.subject,
        client: parent.client,
        project: detail?.project ?? null,
        project_name: detail?.project_name ?? null,
      }
    : null;
  showSchedule.value = true;
}

function openEdit(m: MeetingDetail) {
  followUpOf.value = null;
  editing.value = m;
  showSchedule.value = true;
}

// a row has no agenda or people's details: the meeting's own first
const opening = ref<string | null>(null);

async function editMeeting(m: MeetingRow) {
  opening.value = m.name;
  try {
    openEdit(
      await call("helpdesk.api.meetings.get_meeting", { meeting: m.name })
    );
  } catch (err) {
    toast.error(errorText(err, __("Couldn't open the meeting.")));
  } finally {
    opening.value = null;
  }
}

function onScheduled(name: string) {
  reload();
  detailDialog.value?.reload();
  if (followUpOf.value) openMeeting(name);
}
</script>
