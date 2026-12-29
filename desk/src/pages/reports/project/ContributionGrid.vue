<template>
  <section
    v-if="people.length"
    class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
    :aria-label="__('Team contribution')"
  >
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div>
        <h3 class="text-sm font-semibold text-ink-gray-9">
          {{ __("Team contribution: hours logged each day") }}
        </h3>
        <p class="text-xs text-ink-gray-6">
          {{ __("Darker is more hours. Hatched is a day off or on leave.") }}
        </p>
      </div>
      <div v-if="pages > 1" class="flex items-center gap-2 text-xs">
        <Button
          size="sm"
          :label="__('Earlier')"
          :disabled="!page"
          @click="page--"
        />
        <span class="text-ink-gray-7">{{
          rangeText(days[0].date, days.at(-1)!.date)
        }}</span>
        <Button
          size="sm"
          :label="__('Later')"
          :disabled="page === pages - 1"
          @click="page++"
        />
      </div>
    </div>
    <div class="overflow-x-auto">
      <table class="border-separate border-spacing-0.5 text-[11px]">
        <thead class="text-ink-gray-6">
          <tr>
            <th
              scope="col"
              class="sticky left-0 z-10 min-w-36 bg-surface-base px-2 text-left font-semibold"
            >
              {{ __("Person") }}
            </th>
            <th scope="col" class="min-w-16 px-2 text-right font-semibold">
              {{ __("Hours") }}
            </th>
            <th scope="col" class="min-w-12 px-2 text-right font-semibold">
              {{ __("Share") }}
            </th>
            <th
              v-for="d in days"
              :key="d.date"
              scope="col"
              class="w-7 min-w-7 text-center font-medium leading-tight"
              :title="dateText(d.date)"
            >
              {{ dayjs(d.date).format("dd")[0] }}<br />{{
                dayjs(d.date).date()
              }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in people" :key="p.user">
            <th
              scope="row"
              class="sticky left-0 z-10 max-w-44 bg-surface-base px-2 text-left font-medium"
            >
              <button
                type="button"
                aria-haspopup="dialog"
                class="block w-full truncate rounded text-left text-xs text-ink-gray-9 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                @click="emit('drill', p.user)"
              >
                {{ p.name }}
              </button>
            </th>
            <td class="px-2 text-right font-mono tabular-nums text-ink-gray-9">
              {{ hoursText(p.hours) }}
            </td>
            <td class="px-2 text-right font-mono tabular-nums text-ink-gray-7">
              {{ Math.round((p.hours / total) * 100) }}%
            </td>
            <td
              v-for="d in days"
              :key="d.date"
              class="h-7 rounded-sm text-center font-mono tabular-nums text-ink-gray-9"
              :class="
                logged(p.user, d.date)
                  ? ''
                  : away(p.user, d)
                  ? 'day-off'
                  : 'bg-surface-gray-1'
              "
              :style="
                logged(p.user, d.date)
                  ? { background: heat(logged(p.user, d.date), top) }
                  : undefined
              "
            >
              <template v-if="logged(p.user, d.date)">{{
                Math.round(logged(p.user, d.date) * 10) / 10
              }}</template>
              <span v-else-if="away(p.user, d)" class="sr-only">{{
                __("off")
              }}</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button, dayjs } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { heat } from "./projectCharts";
import {
  dateText,
  hoursText,
  rangeText,
  type ProjectReport,
} from "./projectReport";

const props = defineProps<{ report: ProjectReport }>();
const emit = defineEmits<{ drill: [user: string] }>();

const DAYS = 31;
const pages = computed(() => Math.ceil(props.report.days.length / DAYS));
const page = ref(0);
watch(
  () => props.report,
  () => (page.value = 0)
);
const days = computed(() =>
  props.report.days.slice(page.value * DAYS, (page.value + 1) * DAYS)
);

const people = computed(() =>
  props.report.people
    .filter((p) => p.hours)
    .sort((a, b) => b.hours - a.hours || a.name.localeCompare(b.name))
);
const total = computed(() => people.value.reduce((sum, p) => sum + p.hours, 0));
const top = computed(() =>
  Math.max(
    1,
    ...Object.values(props.report.daily_hours).flatMap((d) => Object.values(d))
  )
);
const logged = (user: string, day: string) =>
  props.report.daily_hours[user]?.[day] ?? 0;
const away = (user: string, day: { date: string; off: boolean }) =>
  day.off || !!props.report.leave_days[user]?.includes(day.date);
</script>

<style scoped>
.day-off {
  background: repeating-linear-gradient(
    -45deg,
    var(--surface-gray-2) 0 3px,
    var(--surface-gray-1) 3px 6px
  );
}
</style>
