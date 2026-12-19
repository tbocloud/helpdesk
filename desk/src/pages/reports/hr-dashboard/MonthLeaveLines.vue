<template>
  <!-- one employee's leave in the month, a line each: dates, type and days -->
  <span v-if="!leaves.length" class="text-ink-gray-6">{{
    __("No leave")
  }}</span>
  <ul v-else class="flex flex-col gap-1" role="list">
    <li
      v-for="leave in leaves"
      :key="leave.from_date"
      class="flex flex-wrap gap-x-1.5"
    >
      <span class="whitespace-nowrap font-medium text-ink-gray-8">{{
        rangeText(leave.from_date, leave.to_date)
      }}</span>
      <span class="text-ink-gray-6"
        >· {{ leave.leave_type || __("Leave") }} ·
        {{ daysText(leave.days) }}</span
      >
    </li>
  </ul>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { daysText, rangeText, type LeaveReport } from "./hrDashboard";

defineProps<{ leaves: LeaveReport["people"][number]["leaves"] }>();
</script>
