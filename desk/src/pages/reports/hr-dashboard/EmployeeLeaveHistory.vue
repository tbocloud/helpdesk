<template>
  <!-- one employee's leave: what is ahead, then what they took this year -->
  <p v-if="!rows.length" class="text-p-sm text-ink-gray-6">
    {{ __("No leave this year, and none ahead.") }}
  </p>
  <ul v-else class="flex flex-col divide-y divide-outline-gray-1" role="list">
    <li
      v-for="row in rows"
      :key="row.key"
      class="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-sm"
    >
      <span class="w-32 shrink-0 text-ink-gray-9">{{
        rangeText(row.from_date, row.to_date)
      }}</span>
      <span class="min-w-0 flex-1 text-ink-gray-7">{{
        row.leave_type || __("Leave")
      }}</span>
      <span v-if="row.when" class="text-xs text-info">{{ row.when }}</span>
      <span class="w-20 shrink-0 text-right tabular-nums text-ink-gray-8">{{
        daysText(row.days)
      }}</span>
    </li>
  </ul>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { computed } from "vue";
import { daysText, inDays, rangeText, type EmployeeLeave } from "./hrDashboard";

const props = defineProps<{ person: EmployeeLeave }>();

const rows = computed(() => [
  ...props.person.upcoming.map((l) => ({
    ...l,
    key: `ahead:${l.from_date}`,
    when: inDays(l.starts_in),
  })),
  ...props.person.leaves.map((l, i) => ({
    ...l,
    key: `taken:${i}`,
    when: "",
  })),
]);
</script>
