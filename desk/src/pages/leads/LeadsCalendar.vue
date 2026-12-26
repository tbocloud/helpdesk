<template>
  <!-- the lead calendar: each day's follow-ups and meetings, a month at a time; a day lists
       them on the side, and each opens its lead (docs/leads.md) -->
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Lead calendar')"
      :subtitle="__('Follow-ups and meetings, day by day.')"
    >
      <template #right-header>
        <Button
          size="md"
          :aria-label="__('Refresh')"
          :loading="calendar.loading && !!calendar.data"
          @click="calendar.reload({ ...params(), fresh: 1 })"
        >
          <template #icon>
            <LucideRefreshCw class="size-[18px]" aria-hidden="true" />
          </template>
        </Button>
        <Button size="md" :label="__('Leads list')" :route="{ name: 'Leads' }">
          <template #prefix>
            <LucideList class="size-[18px]" aria-hidden="true" />
          </template>
        </Button>
      </template>
    </LayoutHeader>

    <div class="flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <div
          class="flex flex-wrap items-center gap-2 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3"
        >
          <Button :aria-label="__('Previous month')" @click="moveMonth(-1)">
            <template #icon>
              <LucideChevronLeft class="size-4" aria-hidden="true" />
            </template>
          </Button>
          <h2
            class="min-w-[10rem] text-center text-lg font-semibold text-ink-gray-9"
            aria-live="polite"
          >
            {{ monthStart.format("MMMM YYYY") }}
          </h2>
          <Button :aria-label="__('Next month')" @click="moveMonth(1)">
            <template #icon>
              <LucideChevronRight class="size-4" aria-hidden="true" />
            </template>
          </Button>
          <Button :label="__('Today')" @click="goToday" />
          <TabButtons
            v-if="seesTeam"
            v-model="scope"
            class="ml-auto"
            :options="[
              { label: __('Mine'), value: 'mine' },
              { label: __('Everyone I see'), value: 'all' },
            ]"
          />
          <span
            class="flex items-center gap-3 text-sm text-ink-gray-7"
            :class="seesTeam ? '' : 'ml-auto'"
          >
            <span class="flex items-center gap-1.5">
              <span
                class="size-2.5 rounded-sm bg-[#ea580c]"
                aria-hidden="true"
              />{{ __("Follow-up") }}
            </span>
            <span class="flex items-center gap-1.5">
              <span
                class="size-2.5 rounded-sm bg-[#7c3aed]"
                aria-hidden="true"
              />{{ __("Meeting") }}
            </span>
          </span>
        </div>

        <TaskyState
          v-if="calendar.error && !calendar.data"
          class="rounded-xl border border-outline-gray-2 bg-surface-base py-14"
          error
          :icon="LucideCircleAlert"
          :title="__('Couldn\'t load the calendar')"
          :message="
            errorText(
              calendar.error,
              __('Check your connection and try again.')
            )
          "
        >
          <Button :label="__('Try again')" @click="calendar.reload()" />
        </TaskyState>
        <p
          v-else-if="calendar.data && !calendar.data.available"
          class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-6 text-center text-sm text-ink-gray-7"
        >
          {{
            __(
              "The ERP site can't show a lead calendar yet. It needs the latest TBO Smart."
            )
          }}
        </p>

        <div v-else class="flex flex-wrap items-start gap-4">
          <!-- the month -->
          <div
            class="min-w-0 flex-[999_1_640px] overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base"
            :aria-busy="calendar.loading"
          >
            <div
              class="grid grid-cols-7 border-b border-outline-gray-2 bg-surface-gray-1"
              aria-hidden="true"
            >
              <span
                v-for="day in WEEKDAYS"
                :key="day"
                class="px-2 py-2 text-xs font-semibold text-ink-gray-6"
                >{{ day }}</span
              >
            </div>
            <div class="grid grid-cols-7">
              <button
                v-for="cell in cells"
                :key="cell.date"
                type="button"
                class="flex min-h-[6.5rem] flex-col gap-1 border-b border-r border-outline-gray-1 p-1.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-highlight"
                :class="[
                  cell.inMonth ? 'bg-surface-base' : 'bg-surface-gray-1',
                  cell.date === picked
                    ? 'ring-2 ring-inset ring-outline-gray-5'
                    : '',
                ]"
                :aria-label="cell.label"
                :aria-pressed="cell.date === picked"
                @click="picked = cell.date"
              >
                <span
                  class="flex size-7 items-center justify-center rounded-full text-sm tabular-nums"
                  :class="
                    cell.isToday
                      ? 'bg-surface-gray-7 font-semibold text-ink-white'
                      : cell.inMonth
                      ? 'text-ink-gray-9'
                      : 'text-ink-gray-5'
                  "
                  aria-hidden="true"
                  >{{ cell.day }}</span
                >
                <span
                  v-for="item in cell.items.slice(0, 2)"
                  :key="item.key"
                  class="block truncate rounded px-1.5 py-0.5 text-xs font-medium"
                  :class="item.chip"
                  aria-hidden="true"
                  >{{ item.short }}</span
                >
                <span
                  v-if="cell.items.length > 2"
                  class="px-1 text-xs text-ink-gray-6"
                  aria-hidden="true"
                  >{{ __("+{0} more", String(cell.items.length - 2)) }}</span
                >
              </button>
            </div>
          </div>

          <!-- the picked day -->
          <section
            class="flex min-w-0 flex-[1_1_300px] flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
            :aria-labelledby="dayHeading"
          >
            <h2
              :id="dayHeading"
              class="text-base font-semibold text-ink-gray-9"
            >
              {{ dayjs(picked).format("dddd, D MMMM") }}
              <span v-if="picked === today" class="text-ink-gray-6">{{
                __("(today)")
              }}</span>
            </h2>
            <p class="text-sm text-ink-gray-6">
              {{
                __(
                  "{0} follow-ups · {1} meetings",
                  String(
                    pickedItems.filter((i) => i.kind === "follow_up").length
                  ),
                  String(pickedItems.filter((i) => i.kind === "meeting").length)
                )
              }}
            </p>
            <ul v-if="pickedItems.length" class="flex flex-col gap-2">
              <li v-for="item in pickedItems" :key="item.key">
                <RouterLink
                  :to="{ name: 'Lead', params: { leadId: item.lead } }"
                  class="flex gap-3 rounded-lg border border-outline-gray-2 p-3 hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                >
                  <span
                    class="w-1 shrink-0 rounded"
                    :class="item.bar"
                    aria-hidden="true"
                  />
                  <span class="flex min-w-0 flex-1 flex-col gap-0.5">
                    <span class="text-xs font-semibold" :class="item.ink">{{
                      item.kindLabel
                    }}</span>
                    <span
                      class="truncate text-sm font-semibold text-ink-gray-9"
                      >{{ item.title }}</span
                    >
                    <span class="truncate text-xs text-ink-gray-6">{{
                      item.detail
                    }}</span>
                  </span>
                  <LucideChevronRight
                    class="size-4 shrink-0 self-center text-ink-gray-5"
                    aria-hidden="true"
                  />
                </RouterLink>
              </li>
            </ul>
            <p v-else class="py-6 text-center text-sm text-ink-gray-6">
              {{ __("Nothing on this day.") }}
            </p>
          </section>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import TaskyState from "@/components/TaskyState.vue";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, TabButtons, createResource, dayjs } from "frappe-ui";
import { computed, ref, useId, watch } from "vue";
import LucideChevronLeft from "~icons/lucide/chevron-left";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideList from "~icons/lucide/list";
import LucideRefreshCw from "~icons/lucide/refresh-cw";

interface CalendarFollowUp {
  lead: string;
  lead_name?: string | null;
  company_name?: string | null;
  date: string;
  owner_name?: string | null;
  tbo_stage?: string | null;
}
interface CalendarMeeting {
  name: string;
  lead: string;
  lead_name?: string | null;
  company_name?: string | null;
  scheduled_at: string;
  stage_label?: string | null;
  meeting_type?: string | null;
  bde_name?: string | null;
}
interface LeadCalendar {
  available: boolean;
  follow_ups: CalendarFollowUp[];
  meetings: CalendarMeeting[];
}
interface CalendarItem {
  key: string;
  kind: "follow_up" | "meeting";
  kindLabel: string;
  lead: string;
  title: string;
  short: string;
  detail: string;
  at: string;
  chip: string;
  bar: string;
  ink: string;
}

const auth = useAuthStore();
const seesTeam = computed(() => !auth.isSalesBd && !auth.isDivisionSalesUser);
const dayHeading = useId();
const WEEKDAYS = [
  __("Mon"),
  __("Tue"),
  __("Wed"),
  __("Thu"),
  __("Fri"),
  __("Sat"),
  __("Sun"),
];
const today = dayjs().format("YYYY-MM-DD");
const monthStart = ref(dayjs().startOf("month"));
const picked = ref(today);
const scope = ref<"mine" | "all">("mine");

// the grid: Monday of the month's first week to Sunday of its last (at most 42 days)
const gridStart = computed(() => {
  const first = monthStart.value;
  return first.subtract((first.day() + 6) % 7, "day");
});
const gridEnd = computed(() => {
  const last = monthStart.value.endOf("month");
  return last.add((7 - last.day()) % 7, "day");
});

function params() {
  return {
    from_date: gridStart.value.format("YYYY-MM-DD"),
    to_date: gridEnd.value.format("YYYY-MM-DD"),
    mine: scope.value === "mine" ? 1 : 0,
  };
}
const calendar = createResource<LeadCalendar>({
  url: "helpdesk.api.leads.get_lead_calendar",
  makeParams: params,
  auto: true,
});
watch([monthStart, scope], () => calendar.reload());

function moveMonth(step: number) {
  monthStart.value = monthStart.value.add(step, "month");
  picked.value = monthStart.value.format("YYYY-MM-DD");
}
function goToday() {
  monthStart.value = dayjs().startOf("month");
  picked.value = today;
}

const itemsByDay = computed(() => {
  const days: Record<string, CalendarItem[]> = {};
  const add = (day: string, item: CalendarItem) =>
    (days[day] ??= []).push(item);
  for (const f of calendar.data?.follow_ups ?? []) {
    const name = f.company_name || f.lead_name || f.lead;
    add(dayjs(f.date).format("YYYY-MM-DD"), {
      key: `f-${f.lead}`,
      kind: "follow_up",
      kindLabel: __("Follow-up"),
      lead: f.lead,
      title: name,
      short: name,
      detail: [f.owner_name, f.tbo_stage].filter(Boolean).join(" · "),
      at: "",
      chip: "bg-[#ffedd5] text-[#9a3412]",
      bar: "bg-[#ea580c]",
      ink: "text-[#9a3412]",
    });
  }
  for (const m of calendar.data?.meetings ?? []) {
    const when = dayjs(m.scheduled_at);
    const name = m.company_name || m.lead_name || m.lead;
    add(when.format("YYYY-MM-DD"), {
      key: `m-${m.name}`,
      kind: "meeting",
      kindLabel: __("Meeting"),
      lead: m.lead,
      title: name,
      short: `${when.format("HH:mm")} ${name}`,
      detail: [when.format("h:mm a"), m.stage_label, m.meeting_type, m.bde_name]
        .filter(Boolean)
        .join(" · "),
      at: when.format("HH:mm"),
      chip: "bg-[#ede9fe] text-[#5b21b6]",
      bar: "bg-[#7c3aed]",
      ink: "text-[#5b21b6]",
    });
  }
  // meetings by time first, then the follow-ups
  for (const list of Object.values(days))
    list.sort((a, b) =>
      a.kind === b.kind
        ? a.at.localeCompare(b.at)
        : a.kind === "meeting"
        ? -1
        : 1
    );
  return days;
});

const cells = computed(() => {
  const list = [];
  for (
    let day = gridStart.value;
    !day.isAfter(gridEnd.value, "day");
    day = day.add(1, "day")
  ) {
    const date = day.format("YYYY-MM-DD");
    const items = itemsByDay.value[date] ?? [];
    list.push({
      date,
      day: day.date(),
      inMonth: day.month() === monthStart.value.month(),
      isToday: date === today,
      items,
      label: __(
        "{0}: {1} follow-ups, {2} meetings",
        day.format("D MMMM"),
        String(items.filter((i) => i.kind === "follow_up").length),
        String(items.filter((i) => i.kind === "meeting").length)
      ),
    });
  }
  return list;
});
const pickedItems = computed(() => itemsByDay.value[picked.value] ?? []);
</script>
