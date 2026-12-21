<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("3. Team performance") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "Tasks due in this period in the Digital department and on the content calendar. Performance is the average of the completion and on-time rates; the productivity score is the person's Scoreboard score for the period."
          )
        }}
      </p>
    </div>

    <p
      v-if="!team.length"
      class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-14 text-center text-p-sm text-ink-gray-6"
    >
      {{ __("Nobody had Digital tasks or content posts in this period.") }}
    </p>

    <template v-else>
      <!-- wide screens: one row per person, the name kept in view while scrolling -->
      <div
        class="hidden overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base md:block"
      >
        <table class="w-full min-w-[1500px] text-left text-sm">
          <thead
            class="border-b border-outline-gray-2 bg-surface-gray-1 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
          >
            <tr>
              <th
                scope="col"
                class="sticky left-0 z-10 h-11 bg-surface-gray-1 px-3 pl-4"
              >
                {{ __("Employee") }}
              </th>
              <th
                v-for="col in COLUMNS"
                :key="col.key"
                scope="col"
                class="h-11 px-3 text-right last:pr-4"
                :title="col.hint"
              >
                {{ col.label }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="person in team"
              :key="person.user"
              class="border-b border-outline-gray-1 last:border-0"
            >
              <th
                scope="row"
                class="sticky left-0 z-10 bg-surface-base px-3 py-2.5 pl-4 font-normal"
              >
                <span class="flex items-center gap-2.5">
                  <PersonAvatar :name="person.name" size="md" />
                  <span class="flex min-w-0 flex-col">
                    <button
                      type="button"
                      aria-haspopup="dialog"
                      class="truncate rounded text-left font-medium text-ink-gray-9 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                      @click="openPerson(person)"
                    >
                      {{ person.name }}
                    </button>
                    <span class="truncate text-xs text-ink-gray-6">{{
                      person.designation || "—"
                    }}</span>
                  </span>
                </span>
              </th>
              <td
                v-for="col in COLUMNS"
                :key="col.key"
                class="px-3 text-right tabular-nums last:pr-4"
                :class="col.cls?.(person)"
              >
                <button
                  v-if="col.tasks"
                  type="button"
                  aria-haspopup="dialog"
                  :aria-label="`${person.name}: ${col.label} ${col.value(
                    person
                  )}`"
                  class="rounded px-1 tabular-nums hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                  @click="openCell(col, person)"
                >
                  {{ col.value(person) }}
                </button>
                <template v-else>{{ col.value(person) }}</template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- phones: a card per person with what matters most -->
      <ul class="flex flex-col gap-3 md:hidden">
        <li
          v-for="person in team"
          :key="person.user"
          class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
        >
          <div class="flex items-center gap-2.5">
            <PersonAvatar :name="person.name" size="md" />
            <div class="flex min-w-0 flex-1 flex-col">
              <button
                type="button"
                aria-haspopup="dialog"
                class="truncate rounded text-left font-medium text-ink-gray-9 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                @click="openPerson(person)"
              >
                {{ person.name }}
              </button>
              <span class="truncate text-xs text-ink-gray-6">{{
                person.designation || "—"
              }}</span>
            </div>
            <span
              v-if="person.rating"
              class="text-sm font-medium"
              :class="INK[ratingTone(person.rating)]"
              >{{ ratingLabel(person.rating) }}</span
            >
          </div>
          <dl class="grid grid-cols-3 gap-x-3 gap-y-2">
            <div v-for="col in MOBILE_COLUMNS" :key="col.key">
              <dt class="text-[11px] text-ink-gray-6">{{ col.label }}</dt>
              <dd
                class="font-mono text-sm font-semibold tabular-nums text-ink-gray-9"
                :class="col.cls?.(person)"
              >
                <button
                  v-if="col.tasks"
                  type="button"
                  aria-haspopup="dialog"
                  :aria-label="`${col.label} ${col.value(person)}`"
                  class="rounded hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                  @click="openCell(col, person)"
                >
                  {{ col.value(person) }}
                </button>
                <template v-else>{{ col.value(person) }}</template>
              </dd>
            </div>
          </dl>
        </li>
      </ul>
    </template>
  </section>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { INK, type Tone } from "@/components/tone";
import { __ } from "@/translation";
import { useId } from "vue";
import { onTimeClass, pctText } from "../../../performance/performanceMeta";
import { countText, type DrillSpec, type TeamRow } from "../../dmReport";

defineProps<{ team: TeamRow[] }>();
const emit = defineEmits<{ drill: [spec: DrillSpec] }>();

function openPerson(person: TeamRow) {
  emit("drill", {
    what: "tasks",
    user: person.user,
    title: __("{0}'s tasks", person.name),
  });
}

/** A figure in a person's row: their tasks behind it, with what it counts. */
function openCell(col: Column, person: TeamRow) {
  emit("drill", {
    what: "tasks",
    user: person.user,
    ...col.tasks,
    title: __("{0}: {1}", person.name, col.label),
    metric: { value: col.value(person), rule: col.rule },
  });
}

const headingId = useId();

// the server's ratings (helpdesk.api.dm_report.RATINGS), best first
const RATINGS: Record<string, { label: string; tone: Tone }> = {
  Excellent: { label: __("Excellent"), tone: "success" },
  Good: { label: __("Good"), tone: "success" },
  Average: { label: __("Average"), tone: "warning" },
  "Needs improvement": { label: __("Needs improvement"), tone: "danger" },
};
const ratingTone = (rating: string) => RATINGS[rating]?.tone ?? "neutral";
const ratingLabel = (rating: string) => RATINGS[rating]?.label ?? rating;

function changeText(p: TeamRow) {
  if (p.performance == null || p.previous_performance == null) return "—";
  const diff = p.performance - p.previous_performance;
  const arrow = diff > 0 ? "▲" : diff < 0 ? "▼" : "";
  return `${pctText(p.previous_performance)} → ${pctText(
    p.performance
  )} ${arrow}`.trim();
}

interface Column {
  key: string;
  label: string;
  hint?: string;
  value: (p: TeamRow) => string;
  cls?: (p: TeamRow) => string;
  /** the person's tasks a click opens; none where there are no tasks to show */
  tasks?: Pick<Extract<DrillSpec, { what: "tasks" }>, "state" | "kind">;
  /** what the figure counts, in one plain sentence, for the panel */
  rule?: string;
}

const COLUMNS: Column[] = [
  {
    key: "clients",
    tasks: {},
    rule: __(
      "The clients of the tasks they had due in this period. Their tasks:"
    ),
    label: __("Clients"),
    value: (p) => countText(p.clients),
  },
  {
    key: "assigned",
    tasks: {},
    rule: __("Tasks due in this period that they were given."),
    label: __("Assigned"),
    value: (p) => countText(p.tasks.assigned),
  },
  {
    key: "completed",
    tasks: { state: "completed" },
    rule: __("Their tasks due in this period that are marked done."),
    label: __("Completed"),
    value: (p) => countText(p.tasks.completed),
  },
  {
    key: "on_time",
    tasks: { state: "on_time" },
    rule: __("Their tasks done by the due date."),
    label: __("On time"),
    value: (p) => countText(p.tasks.on_time),
  },
  {
    key: "delayed",
    tasks: { state: "delayed" },
    rule: __("Their tasks done, but after the due date."),
    label: __("Delayed"),
    hint: __("Completed after the due date"),
    value: (p) => countText(p.tasks.delayed),
  },
  {
    key: "pending",
    tasks: { state: "pending" },
    rule: __("Their tasks not done as the period ended (today while it runs)."),
    label: __("Pending"),
    value: (p) => countText(p.tasks.pending),
  },
  {
    key: "overdue",
    tasks: { state: "overdue" },
    rule: __("Their tasks that are not done and past the due date."),
    label: __("Overdue"),
    value: (p) => countText(p.tasks.overdue),
    cls: (p) => (p.tasks.overdue ? "text-danger" : ""),
  },
  {
    key: "completion",
    tasks: { state: "completed" },
    rule: __(
      "Of their tasks due in this period, how many are done. The done ones:"
    ),
    label: __("Completion"),
    value: (p) => pctText(p.tasks.completion_pct),
  },
  {
    key: "on_time_pct",
    tasks: { state: "on_time" },
    rule: __(
      "Of their finished tasks, how many were done by the due date. The on-time ones:"
    ),
    label: __("On-time %"),
    value: (p) => pctText(p.tasks.on_time_pct),
    cls: (p) => onTimeClass(p.tasks.on_time_pct),
  },
  {
    key: "posters",
    tasks: { kind: "poster" },
    rule: __(
      "Posters they designed: their finished designer tasks on posters."
    ),
    label: __("Posters"),
    hint: __("Designed: completed designer tasks on posters"),
    value: (p) => countText(p.posters),
  },
  {
    key: "reels",
    tasks: { kind: "reel" },
    rule: __("Reels they edited: their finished video editor tasks on reels."),
    label: __("Reels"),
    hint: __("Edited: completed video editor tasks on reels"),
    value: (p) => countText(p.reels),
  },
  {
    key: "videos",
    tasks: { kind: "video" },
    rule: __(
      "Videos they edited: their finished video editor tasks on videos."
    ),
    label: __("Videos"),
    hint: __("Edited: completed video editor tasks on videos"),
    value: (p) => countText(p.videos),
  },
  {
    key: "written",
    tasks: { kind: "written" },
    rule: __("Content they wrote: their finished writer tasks."),
    label: __("Content"),
    hint: __("Written: completed writer tasks"),
    value: (p) => countText(p.written),
  },
  {
    key: "campaigns",
    label: __("Campaigns"),
    hint: __("Managed: campaigns on posts where they are the marketer"),
    value: (p) => countText(p.campaigns),
  },
  {
    key: "revisions",
    tasks: { state: "reworked" },
    rule: __(
      "Times their tasks were sent back on review or reopened. The tasks sent back:"
    ),
    label: __("Rework"),
    hint: __("Times their tasks were sent back on review or reopened"),
    value: (p) => countText(p.revisions),
  },
  {
    key: "avg_days",
    tasks: { state: "completed" },
    rule: __(
      "Average days from a task's start date to its completion. Their finished tasks:"
    ),
    label: __("Avg days"),
    hint: __("Average days from a task's start date to its completion"),
    value: (p) => (p.avg_days == null ? "—" : String(p.avg_days)),
  },
  {
    key: "score",
    tasks: {},
    rule: __("Their Scoreboard score for the period. Their tasks:"),
    label: __("Productivity"),
    hint: __("The person's Scoreboard score for the period"),
    value: (p) =>
      p.productivity_score == null ? "—" : String(p.productivity_score),
  },
  {
    key: "performance",
    tasks: {},
    rule: __("The average of their completion and on-time rates. Their tasks:"),
    label: __("Performance"),
    value: (p) => pctText(p.performance),
  },
  {
    key: "rating",
    tasks: {},
    rule: __(
      "From their performance: Excellent, Good, Average or Needs improvement. Their tasks:"
    ),
    label: __("Rating"),
    value: (p) => (p.rating ? ratingLabel(p.rating) : "—"),
    cls: (p) => (p.rating ? `font-medium ${INK[ratingTone(p.rating)]}` : ""),
  },
  {
    key: "change",
    tasks: {},
    rule: __(
      "Their performance in the period before and in this one. Their tasks:"
    ),
    label: __("Previous → this period"),
    value: changeText,
  },
];

const MOBILE_KEYS = [
  "assigned",
  "completed",
  "overdue",
  "on_time_pct",
  "performance",
  "change",
];
const MOBILE_COLUMNS = COLUMNS.filter((c) => MOBILE_KEYS.includes(c.key));
</script>
