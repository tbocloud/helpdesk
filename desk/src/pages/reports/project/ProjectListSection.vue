<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("2. Project-wise performance") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            'Tasks and hours over the whole project; "In range" is the time logged in the chosen dates. Click a project for its team\'s hours and overdue tasks.'
          )
        }}
      </p>
    </div>

    <p
      v-if="!projects.length"
      class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-14 text-center text-p-sm text-ink-gray-6"
    >
      {{ __("No project matches these filters.") }}
    </p>

    <div
      v-else
      class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base"
    >
      <table class="w-full min-w-[1200px] text-left text-sm">
        <thead
          class="border-b border-outline-gray-2 bg-surface-gray-1 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
        >
          <tr>
            <th
              scope="col"
              class="sticky left-0 z-10 h-11 bg-surface-gray-1 px-3 pl-4"
            >
              {{ __("Project") }}
            </th>
            <th scope="col" class="px-3">{{ __("Manager") }}</th>
            <th scope="col" class="px-3">{{ __("Status") }}</th>
            <th scope="col" class="px-3">{{ __("Dates") }}</th>
            <th scope="col" class="px-3 text-right">{{ __("Tasks") }}</th>
            <th scope="col" class="px-3 text-right">{{ __("Pending") }}</th>
            <th scope="col" class="px-3 text-right">{{ __("Overdue") }}</th>
            <th scope="col" class="w-40 px-3">{{ __("Complete") }}</th>
            <th
              scope="col"
              class="px-3 text-right"
              :title="__('Estimated hours of its tasks')"
            >
              {{ __("Est. h") }}
            </th>
            <th
              scope="col"
              class="px-3 text-right"
              :title="__('Hours ever logged on it')"
            >
              {{ __("Actual h") }}
            </th>
            <th scope="col" class="px-3 pr-4 text-right">
              {{ __("In range") }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="p in projects"
            :key="p.project"
            class="border-b border-outline-gray-1 last:border-0"
          >
            <th
              scope="row"
              class="sticky left-0 z-10 max-w-[260px] bg-surface-base px-3 py-2.5 pl-4 font-normal"
            >
              <button
                type="button"
                aria-haspopup="dialog"
                class="flex max-w-full flex-col rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                @click="emit('drill', p.project)"
              >
                <span
                  class="truncate font-medium text-ink-gray-9 hover:underline"
                  >{{ p.project_name }}</span
                >
                <span class="truncate text-xs text-ink-gray-6">{{
                  p.customer || __("No client")
                }}</span>
              </button>
            </th>
            <td class="px-3 text-ink-gray-8">
              <span class="block">{{ p.manager_name || "—" }}</span>
              <span
                class="block text-xs text-ink-gray-6"
                :title="p.members.join(', ')"
                >{{ __("{0} on the team", String(p.members.length)) }}</span
              >
            </td>
            <td class="px-3">
              <span
                class="inline-flex rounded-full px-2 py-0.5 text-xs font-medium"
                :class="TONE_CLASSES[STATE[p.state].tone]"
                >{{ STATE[p.state].label }}</span
              >
            </td>
            <td class="px-3 text-xs text-ink-gray-7">
              <span class="block">{{ dateText(p.start) }}</span>
              <span class="block" :class="p.days_late ? 'text-danger' : ''">{{
                p.days_late
                  ? __(
                      "{0}, {1} days late",
                      dateText(p.end),
                      String(p.days_late)
                    )
                  : dateText(p.end)
              }}</span>
            </td>
            <td class="px-3 text-right font-mono tabular-nums">
              {{ p.tasks.completed }} / {{ p.tasks.total }}
            </td>
            <td class="px-3 text-right font-mono tabular-nums">
              {{ p.tasks.pending }}
            </td>
            <td
              class="px-3 text-right font-mono tabular-nums"
              :class="p.tasks.overdue ? 'text-danger' : ''"
            >
              {{ p.tasks.overdue }}
            </td>
            <td class="px-3">
              <span class="flex items-center gap-2">
                <span
                  class="block h-1.5 flex-1 overflow-hidden rounded-full bg-surface-gray-2"
                  aria-hidden="true"
                >
                  <span
                    class="block h-full rounded-full bg-surface-gray-7"
                    :style="{ width: `${p.completion_pct ?? 0}%` }"
                  />
                </span>
                <span class="w-10 text-right font-mono text-xs tabular-nums">{{
                  pctText(p.completion_pct)
                }}</span>
              </span>
            </td>
            <td class="px-3 text-right font-mono tabular-nums">
              {{ p.estimated_hours || "—" }}
            </td>
            <td
              class="px-3 text-right font-mono tabular-nums"
              :class="p.over_estimate_pct ? 'text-danger' : ''"
              :title="
                p.over_estimate_pct
                  ? __('{0}% over the estimate', String(p.over_estimate_pct))
                  : undefined
              "
            >
              {{ p.actual_hours }}
            </td>
            <td class="px-3 pr-4 text-right font-mono tabular-nums">
              {{ p.range_hours }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup lang="ts">
import { TONE_CLASSES } from "@/components/tone";
import { __ } from "@/translation";
import { useId } from "vue";
import { dateText, pctText, STATE, type ProjectRow } from "./projectReport";

defineProps<{ projects: ProjectRow[] }>();
const emit = defineEmits<{ drill: [project: string] }>();
const headingId = useId();
</script>
