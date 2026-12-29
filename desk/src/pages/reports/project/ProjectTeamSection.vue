<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("Individual team performance") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "Tasks due in the chosen dates and the hours logged in them, department by department. Est. vs actual: the estimated hours of those tasks against the hours the person logged on them. Click a name or a figure for the tasks."
          )
        }}
      </p>
    </div>

    <p
      v-if="!busy.length"
      class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-14 text-center text-p-sm text-ink-gray-6"
    >
      {{ __("Nobody had tasks or logged time on these projects.") }}
    </p>

    <div
      v-else
      class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base"
    >
      <table class="w-full min-w-[1150px] text-left text-sm">
        <thead
          class="border-b border-outline-gray-2 bg-surface-gray-1 text-xs font-semibold text-ink-gray-7"
        >
          <tr>
            <th
              scope="col"
              class="sticky left-0 z-10 h-11 bg-surface-gray-1 px-3 pl-4"
            >
              {{ __("Team member") }}
            </th>
            <th
              v-for="col in COLUMNS"
              :key="col.key"
              scope="col"
              class="px-3 text-right last:pr-4"
              :title="col.hint"
            >
              {{ col.label }}
            </th>
          </tr>
        </thead>
        <tbody v-for="group in groups" :key="group.department ?? ''">
          <tr
            v-if="groups.length > 1"
            class="border-b border-outline-gray-2 bg-surface-gray-1"
          >
            <th
              scope="rowgroup"
              :colspan="COLUMNS.length + 1"
              class="h-9 px-3 pl-4 text-left text-xs font-semibold text-ink-gray-7"
            >
              {{ group.department ?? __("No department") }}
              <span class="ml-1 font-mono font-normal text-ink-gray-6">{{
                group.people.length
              }}</span>
            </th>
          </tr>
          <tr
            v-for="person in group.people"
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
                    @click="emit('drill', { user: person.user })"
                  >
                    {{ person.name }}
                  </button>
                  <span
                    v-if="
                      person.department || person.team || person.designation
                    "
                    class="truncate text-xs text-ink-gray-6"
                    >{{
                      person.department || person.team || person.designation
                    }}</span
                  >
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
                class="rounded px-1 font-mono hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                @click="
                  emit('drill', {
                    user: person.user,
                    tasks: col.tasks,
                    label: col.label,
                  })
                "
              >
                {{ col.value(person) }}
              </button>
              <span v-else class="font-mono">{{ col.value(person) }}</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="busy.length && idle" class="text-xs text-ink-gray-6">
      {{
        __("{0} more people had no tasks due and logged no time.", String(idle))
      }}
    </p>
  </section>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { INK } from "@/components/tone";
import { __ } from "@/translation";
import { computed, useId } from "vue";
import { WORKLOAD } from "../hr/hrReport";
import { hoursText, pctText, type TeamRow } from "./projectReport";

/** Which of a person's tasks a figure opens. */
export type TaskPick =
  | "all"
  | "done"
  | "pending"
  | "overdue"
  | "on_time"
  | "late";
export interface PersonDrill {
  user: string;
  tasks?: TaskPick;
  label?: string;
}

const props = defineProps<{ people: TeamRow[] }>();
const emit = defineEmits<{ drill: [what: PersonDrill] }>();
const headingId = useId();

/** Whoever had tasks or logged time; the rest are only counted. */
const busy = computed(() => props.people.filter((p) => p.assigned || p.hours));
const idle = computed(() => props.people.length - busy.value.length);

/** The people department by department, in the order the report sorts them. */
const groups = computed(() => {
  const out: { department: string | null; people: TeamRow[] }[] = [];
  for (const person of busy.value) {
    const department = person.department || null;
    if (out.at(-1)?.department !== department)
      out.push({ department, people: [] });
    out.at(-1)!.people.push(person);
  }
  return out;
});

interface Column {
  key: string;
  label: string;
  hint?: string;
  value: (p: TeamRow) => string;
  cls?: (p: TeamRow) => string;
  tasks?: TaskPick;
}

const COLUMNS: Column[] = [
  {
    key: "projects",
    label: __("Projects"),
    value: (p) => String(p.projects),
  },
  {
    key: "assigned",
    label: __("Tasks"),
    value: (p) => String(p.assigned),
    tasks: "all",
  },
  {
    key: "completed",
    label: __("Done"),
    value: (p) => String(p.completed),
    tasks: "done",
  },
  {
    key: "pending",
    label: __("Pending"),
    value: (p) => String(p.pending),
    tasks: "pending",
  },
  {
    key: "overdue",
    label: __("Overdue"),
    value: (p) => String(p.overdue),
    cls: (p) => (p.overdue ? "text-danger" : ""),
    tasks: "overdue",
  },
  {
    key: "on_time",
    label: __("On time"),
    hint: __("Done by the due date"),
    value: (p) => String(p.on_time),
    tasks: "on_time",
  },
  {
    key: "late",
    label: __("Late"),
    hint: __("Done after the due date"),
    value: (p) => String(p.late),
    tasks: "late",
  },
  {
    key: "completion",
    label: __("Complete"),
    value: (p) => pctText(p.completion_pct),
  },
  {
    key: "hours",
    label: __("Hours"),
    hint: __("Hours logged in the chosen dates"),
    value: (p) => hoursText(p.hours),
  },
  {
    key: "estimate",
    label: __("Est. vs actual"),
    hint: __(
      "Estimated hours of their tasks against the hours they logged on them"
    ),
    value: (p) =>
      `${hoursText(p.estimated_hours)} / ${hoursText(p.task_hours)}`,
    cls: (p) =>
      p.estimated_hours != null && p.task_hours > p.estimated_hours
        ? "text-danger"
        : "",
  },
  {
    key: "overtime",
    label: __("Overtime"),
    hint: __("Hours logged past the work day"),
    value: (p) => hoursText(p.overtime),
  },
  {
    key: "workload",
    label: __("Workload"),
    hint: __("Their open tasks against the team's average"),
    value: (p) => (p.workload ? WORKLOAD[p.workload].label : "—"),
    cls: (p) => (p.workload ? INK[WORKLOAD[p.workload].tone] : ""),
  },
];
</script>
