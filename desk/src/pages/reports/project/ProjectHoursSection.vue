<template>
  <ReportSection
    :title="__('Hours')"
    :note="
      __(
        'Hours as logged in the timesheets. Estimated against actual covers each whole project; the matrix covers the chosen dates, and adds up to the team\'s hours.'
      )
    "
  >
    <div class="grid grid-cols-1 items-start gap-3 lg:grid-cols-2">
      <ReportBars
        :title="__('Actual against estimated hours')"
        :rows="against"
        :legend="[
          { label: __('Within the estimate'), color: COLORS.teal },
          { label: __('Over the estimate'), color: COLORS.red },
        ]"
        :empty="__('No project has estimated hours.')"
        :note="
          __(
            'The line marks the estimate. {0} of {1} projects have one.',
            String(report.summary.estimated),
            String(report.summary.total)
          )
        "
        opens
        @open="(key) => emit('project', key)"
      />
      <ReportBars
        :title="__('Hours logged in the chosen dates')"
        :rows="inRange"
        :empty="__('No time logged in these dates.')"
        opens
        @open="(key) => emit('entries', { project: key })"
      />
    </div>

    <section
      class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
      :aria-label="__('Timesheet: project by person')"
    >
      <div>
        <h3 class="text-sm font-semibold text-ink-gray-9">
          {{ __("Timesheet: project by person") }}
        </h3>
        <p class="text-xs text-ink-gray-6">
          {{
            __(
              "Hours in the chosen dates; darker is more. Click a figure for its time entries."
            )
          }}
        </p>
      </div>
      <p
        v-if="!sheet.rows.length"
        class="py-6 text-center text-p-sm text-ink-gray-6"
      >
        {{ __("No time logged in these dates.") }}
      </p>
      <div v-else class="max-h-[640px] overflow-auto">
        <table class="border-separate border-spacing-0.5 text-xs">
          <thead>
            <tr>
              <th
                scope="col"
                class="sticky left-0 top-0 z-20 min-w-44 bg-surface-base px-2 py-1.5 text-left font-semibold text-ink-gray-7"
              >
                {{ __("Project") }}
              </th>
              <th
                scope="col"
                class="sticky top-0 z-10 min-w-16 bg-surface-base px-2 py-1.5 text-right align-bottom font-semibold text-ink-gray-7"
              >
                {{ __("Total") }}
              </th>
              <th
                v-for="user in sheet.people"
                :key="user"
                scope="col"
                class="sticky top-0 z-10 min-w-16 max-w-24 bg-surface-base px-1 py-1.5 text-center align-bottom font-medium text-ink-gray-7"
              >
                {{ names.get(user) }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in sheet.rows" :key="row.project ?? ''">
              <th
                scope="row"
                class="sticky left-0 z-10 max-w-56 truncate bg-surface-base px-2 text-left font-medium text-ink-gray-9"
                :title="projectName(row)"
              >
                {{ projectName(row) }}
              </th>
              <td class="p-0">
                <button
                  type="button"
                  aria-haspopup="dialog"
                  class="block h-7 w-full rounded-sm px-2 text-right font-mono font-semibold tabular-nums text-ink-gray-9 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                  @click="emit('entries', { project: row.project ?? '' })"
                >
                  {{ hoursText(row.total) }}
                </button>
              </td>
              <td v-for="user in sheet.people" :key="user" class="p-0">
                <button
                  v-if="row.hours[user]"
                  type="button"
                  aria-haspopup="dialog"
                  class="block h-7 w-full rounded-sm text-center font-mono tabular-nums text-ink-gray-9 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                  :style="{ background: heat(row.hours[user], top) }"
                  :aria-label="
                    __(
                      '{0}, {1}: {2} hours',
                      projectName(row),
                      names.get(user) ?? user,
                      hoursText(row.hours[user])
                    )
                  "
                  @click="
                    emit('entries', {
                      project: row.project ?? '',
                      member: user,
                    })
                  "
                >
                  {{ hoursText(row.hours[user]) }}
                </button>
                <span v-else class="block h-7 rounded-sm bg-surface-gray-1" />
              </td>
            </tr>
          </tbody>
          <tfoot class="font-mono font-semibold tabular-nums text-ink-gray-9">
            <tr>
              <th
                scope="row"
                class="sticky bottom-0 left-0 z-20 bg-surface-base px-2 py-1.5 text-left font-sans"
              >
                {{ __("Total") }}
              </th>
              <td class="sticky bottom-0 bg-surface-base px-2 text-right">
                {{ hoursText(sheet.total) }}
              </td>
              <td
                v-for="user in sheet.people"
                :key="user"
                class="sticky bottom-0 bg-surface-base text-center"
              >
                {{ hoursText(personTotal(user)) }}
              </td>
            </tr>
          </tfoot>
        </table>
      </div>
    </section>
  </ReportSection>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { computed } from "vue";
import { heat } from "./projectCharts";
import { hoursText, type ProjectReport } from "./projectReport";
import ReportBars, { COLORS } from "./ReportBars.vue";
import ReportSection from "./ReportSection.vue";

/** The time entries to open; project "" is the time logged on none. */
export interface EntriesDrill {
  project?: string;
  member?: string;
}

const props = defineProps<{ report: ProjectReport }>();
const emit = defineEmits<{
  project: [project: string];
  entries: [what: EntriesDrill];
}>();

const MOST = 12;
const sheet = computed(() => props.report.timesheets);
const names = computed(
  () => new Map(props.report.people.map((p) => [p.user, p.name]))
);
const top = computed(() =>
  Math.max(1, ...sheet.value.rows.flatMap((r) => Object.values(r.hours)))
);
const projectName = (row: { project_name: string | null }) =>
  row.project_name ?? __("No project");
const personTotal = (user: string) =>
  sheet.value.rows.reduce((sum, r) => sum + (r.hours[user] ?? 0), 0);

const against = computed(() =>
  props.report.projects
    .filter((p) => p.estimated_hours)
    .sort((a, b) => b.actual_hours - a.actual_hours)
    .slice(0, MOST)
    .map((p) => ({
      key: p.project,
      name: p.project_name,
      parts: [
        {
          value: Math.min(p.actual_hours, p.estimated_hours),
          color: COLORS.teal,
        },
        {
          value: Math.max(p.actual_hours - p.estimated_hours, 0),
          color: COLORS.red,
        },
      ],
      mark: p.estimated_hours,
      text: `${hoursText(p.actual_hours)} / ${hoursText(p.estimated_hours)}`,
    }))
);
const inRange = computed(() =>
  sheet.value.rows.slice(0, MOST).map((r) => ({
    key: r.project ?? "",
    name: projectName(r),
    parts: [{ value: r.total, color: COLORS.teal }],
    text: `${hoursText(r.total)} h`,
  }))
);
</script>
