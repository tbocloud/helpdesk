<template>
  <SectionCard
    :title="__('Expected and taken')"
    :description="
      __(
        'Tasks finished in the period: what they were expected to take, what they took, and why.'
      )
    "
    class="overflow-hidden"
  >
    <template #actions>
      <FormControl
        v-model="period"
        type="select"
        :aria-label="__('Period')"
        :options="PERIODS"
      />
    </template>
    <p
      v-if="report.error && !report.data"
      class="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-p-sm text-danger"
      role="alert"
    >
      {{ errorText(report.error, __("Couldn't load the figures.")) }}
      <Button size="sm" :label="__('Retry')" @click="report.reload()" />
    </p>
    <div
      v-else-if="!report.data"
      class="m-4 h-32 animate-pulse rounded bg-surface-gray-3"
      role="status"
      :aria-label="__('Loading')"
    />
    <p
      v-else-if="!people.length"
      class="px-4 py-8 text-center text-p-sm text-ink-gray-6"
    >
      {{
        __("No finished tasks with an expected time and hours in this period.")
      }}
    </p>
    <ul v-else role="list">
      <li
        class="hidden items-center gap-4 bg-surface-gray-1 px-4 py-2.5 text-xs font-medium text-ink-gray-6 lg:grid"
        :class="GRID"
        aria-hidden="true"
      >
        <span>{{ __("Person") }}</span>
        <span class="text-right">{{ __("Expected") }}</span>
        <span class="text-right">{{ __("Taken") }}</span>
        <span>{{ __("Taken against expected") }}</span>
        <span class="text-right">{{ __("Overtime approved") }}</span>
        <span>{{ __("Most given reason") }}</span>
      </li>
      <li
        v-for="person in people"
        :key="person.user"
        class="grid grid-cols-2 items-center gap-x-4 gap-y-2 border-t border-outline-gray-1 px-4 py-3 text-sm tabular-nums text-ink-gray-8"
        :class="GRID"
      >
        <span
          class="col-span-2 flex min-w-0 items-center gap-2 font-medium text-ink-gray-9 lg:col-span-1"
        >
          <PersonAvatar :name="person.full_name" size="md" />
          <span class="min-w-0">
            <span class="block truncate">{{ person.full_name }}</span>
            <span class="block text-xs font-normal text-ink-gray-6">
              {{
                __(
                  "{0} tasks, {1} over",
                  String(person.tasks),
                  String(person.over)
                )
              }}
            </span>
          </span>
        </span>
        <span class="lg:text-right">
          <span class="text-xs text-ink-gray-6 lg:hidden"
            >{{ __("Expected") }}:
          </span>
          {{ formatEstimate(person.expected) }}
        </span>
        <span class="lg:text-right">
          <span class="text-xs text-ink-gray-6 lg:hidden"
            >{{ __("Taken") }}:
          </span>
          {{ formatEstimate(person.taken) }}
        </span>
        <span class="col-span-2 flex items-center gap-3 lg:col-span-1">
          <template v-if="person.percent !== null">
            <!-- the mark in the middle is the expected time; a full bar is twice it -->
            <span
              class="relative h-2 min-w-0 flex-1 overflow-hidden rounded-full bg-surface-gray-3"
              aria-hidden="true"
            >
              <span
                class="absolute inset-y-0 left-0 rounded-full"
                :class="person.percent > 110 ? 'bg-warning' : 'bg-brand'"
                :style="{ width: `${Math.min(person.percent / 2, 100)}%` }"
              />
              <span class="absolute inset-y-0 left-1/2 w-0.5 bg-surface-base" />
            </span>
            <span class="w-12 text-right font-medium"
              >{{ person.percent }}%</span
            >
          </template>
          <template v-else>—</template>
        </span>
        <span class="lg:text-right">
          <span class="text-xs text-ink-gray-6 lg:hidden"
            >{{ __("Overtime") }}:
          </span>
          {{
            person.overtime_asked
              ? __(
                  "{0} of {1} h",
                  String(person.overtime_approved),
                  String(person.overtime_asked)
                )
              : "—"
          }}
        </span>
        <span class="min-w-0 break-words text-ink-gray-7">
          {{ person.reason ? __(person.reason) : "—" }}
        </span>
      </li>
    </ul>
    <p
      v-if="people.length"
      class="border-t border-outline-gray-1 px-4 py-3 text-p-sm text-ink-gray-6"
    >
      {{
        __(
          "Tasks whose expected time was agreed to be too short are left out. A task shared by several people counts in equal parts."
        )
      }}
    </p>
  </SectionCard>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import SectionCard from "@/components/SectionCard.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, FormControl, createResource, dayjs } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { formatEstimate } from "../taskMeta";

interface PersonTime {
  user: string;
  full_name: string;
  tasks: number;
  over: number;
  expected: number;
  taken: number;
  percent: number | null;
  overtime_asked: number;
  overtime_approved: number;
  reason: string | null;
}

const GRID =
  "lg:grid-cols-[minmax(0,1.3fr)_5.5rem_5.5rem_minmax(0,1fr)_7.5rem_minmax(0,1.1fr)]";
const PERIODS = [
  { label: __("This month"), value: "this" },
  { label: __("Last month"), value: "last" },
  { label: __("Last 90 days"), value: "90" },
];
const period = ref("this");

const range = computed(() => {
  const today = dayjs();
  const date = (d: ReturnType<typeof dayjs>) => d.format("YYYY-MM-DD");
  if (period.value === "90")
    return { from_date: date(today.subtract(89, "day")), to_date: date(today) };
  const month = period.value === "last" ? today.subtract(1, "month") : today;
  return {
    from_date: date(month.startOf("month")),
    to_date: date(month.endOf("month")),
  };
});
const report = createResource({
  url: "helpdesk.api.task_time.get_time_report",
  makeParams: () => range.value,
  auto: true,
  onError() {},
});
watch(range, () => report.reload());
const people = computed<PersonTime[]>(() => report.data?.people ?? []);
</script>
