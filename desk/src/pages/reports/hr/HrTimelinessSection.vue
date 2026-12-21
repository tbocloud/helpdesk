<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
      {{ __("4. Task timeliness") }}
    </h2>

    <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <StatTile
        compact
        action
        :label="__('Completed')"
        :value="numberText(summary.completed)"
        @click="emit('review', 'completed')"
      />
      <StatTile
        compact
        action
        :label="__('Within due date')"
        :value="numberText(summary.on_time)"
        @click="emit('drill', 'on_time')"
      />
      <StatTile
        compact
        action
        :label="__('Late')"
        :value="numberText(summary.late)"
        @click="emit('drill', 'late')"
      />
      <StatTile
        compact
        action
        :label="__('Still overdue')"
        :value="numberText(summary.overdue)"
        :value-tone="summary.overdue ? 'danger' : 'neutral'"
        @click="emit('drill', 'overdue')"
      />
    </div>

    <!-- items 40 and 41: by team and by project -->
    <div class="grid grid-cols-1 gap-3 xl:grid-cols-2">
      <div
        v-for="group in groups"
        :key="group.key"
        class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base"
      >
        <table class="w-full min-w-[480px] text-left text-sm">
          <caption
            class="px-4 pb-2 pt-3 text-left text-[11px] font-bold uppercase tracking-[0.06em] text-ink-gray-7"
          >
            {{
              group.title
            }}
          </caption>
          <thead class="border-y border-outline-gray-2 bg-surface-gray-1">
            <tr class="text-xs text-ink-gray-6">
              <th scope="col" class="h-9 px-3 pl-4 font-medium">
                {{ group.nameLabel }}
              </th>
              <th scope="col" class="px-3 text-right font-medium">
                {{ __("Done") }}
              </th>
              <th scope="col" class="px-3 text-right font-medium">
                {{ __("Late") }}
              </th>
              <th scope="col" class="px-3 text-right font-medium">
                {{ __("Overdue") }}
              </th>
              <th scope="col" class="px-3 pr-4 text-right font-medium">
                {{ __("Timely") }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!group.rows.length">
              <td colspan="5" class="px-4 py-8 text-center text-ink-gray-6">
                {{ __("No tasks in this period.") }}
              </td>
            </tr>
            <tr
              v-for="row in group.rows"
              :key="row.name"
              class="border-b border-outline-gray-1 last:border-0"
            >
              <th
                scope="row"
                class="px-3 py-2 pl-4 font-normal text-ink-gray-8"
              >
                {{ row.name }}
              </th>
              <td class="px-3 text-right font-mono tabular-nums">
                {{ row.completed }}
              </td>
              <td class="px-3 text-right font-mono tabular-nums">
                {{ row.late }}
              </td>
              <td
                class="px-3 text-right font-mono tabular-nums"
                :class="row.overdue ? 'text-danger' : ''"
              >
                {{ row.overdue }}
              </td>
              <td class="px-3 pr-4 text-right font-mono tabular-nums">
                {{ pctText(row.timely_pct) }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- items 42 and 43: the tasks themselves, the first few here and all of them in the panel -->
    <div class="grid grid-cols-1 gap-3 xl:grid-cols-2">
      <div
        v-for="list in lists"
        :key="list.key"
        class="flex flex-col rounded-xl border border-outline-gray-2 bg-surface-base"
      >
        <div class="flex items-center justify-between gap-2 px-4 pb-2 pt-3">
          <h3
            class="text-[11px] font-bold uppercase tracking-[0.06em] text-ink-gray-7"
          >
            {{ list.title }}
          </h3>
          <Button
            v-if="list.tasks.length > PREVIEW"
            size="sm"
            variant="ghost"
            aria-haspopup="dialog"
            :label="__('Show all {0}', String(list.tasks.length))"
            @click="emit('drill', list.key)"
          />
        </div>
        <p
          v-if="!list.tasks.length"
          class="px-4 pb-6 pt-2 text-center text-p-sm text-ink-gray-6"
        >
          {{ list.empty }}
        </p>
        <ul v-else class="flex flex-col px-4 pb-2">
          <li
            v-for="task in list.tasks.slice(0, PREVIEW)"
            :key="task.name"
            class="flex items-start justify-between gap-3 border-t border-outline-gray-1 py-2"
          >
            <span class="flex min-w-0 flex-col">
              <span class="truncate text-sm text-ink-gray-9">{{
                task.subject || task.name
              }}</span>
              <span class="truncate text-xs text-ink-gray-6">
                {{
                  [task.project, task.people.join(", "), task.priority]
                    .filter(Boolean)
                    .join(" · ")
                }}
              </span>
            </span>
            <span
              class="shrink-0 text-right text-xs tabular-nums"
              :class="task.days_overdue ? 'text-danger' : 'text-ink-gray-7'"
            >
              {{
                task.days_overdue
                  ? __(
                      "due {0}, {1} days overdue",
                      dateText(task.due),
                      String(task.days_overdue)
                    )
                  : __(
                      "due {0}, done {1}",
                      dateText(task.due),
                      dateText(task.completed_on)
                    )
              }}
            </span>
          </li>
        </ul>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import { __ } from "@/translation";
import { Button } from "frappe-ui";
import { computed, useId } from "vue";
import { dateText, numberText, pctText, type HrReport } from "./hrReport";

const PREVIEW = 8;

const props = defineProps<{
  summary: HrReport["summary"];
  timeliness: HrReport["timeliness"];
}>();
const emit = defineEmits<{
  drill: [what: "on_time" | "late" | "overdue"];
  review: [what: "completed"];
}>();
const headingId = useId();

const groups = computed(() => [
  {
    key: "team",
    title: __("Timely completion by team"),
    nameLabel: __("Team"),
    rows: props.timeliness.by_team,
  },
  {
    key: "project",
    title: __("Timely completion by project"),
    nameLabel: __("Project"),
    rows: props.timeliness.by_project,
  },
]);

const lists = computed(() => [
  {
    key: "overdue" as const,
    title: __("Overdue tasks"),
    tasks: props.timeliness.overdue,
    empty: __("Nothing overdue."),
  },
  {
    key: "on_time" as const,
    title: __("Completed on time"),
    tasks: props.timeliness.on_time,
    empty: __("No task was completed on time in this period."),
  },
]);
</script>
