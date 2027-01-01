<template>
  <!-- people and their leave, a line for each: this month's, or what waits for approval -->
  <p v-if="!people.length" class="text-p-sm text-ink-gray-6">{{ empty }}</p>
  <ul v-else class="flex flex-col divide-y divide-outline-gray-1" role="list">
    <li
      v-for="p in people"
      :key="p.key"
      class="flex items-start gap-3 py-2.5"
      :class="p.to ? ROW_CLASS : ''"
      @click="openRow($event, p.to)"
    >
      <PersonAvatar :name="p.name" size="md" />
      <span class="flex min-w-0 flex-1 flex-col gap-0.5">
        <RouterLink
          v-if="p.to"
          :to="p.to"
          class="truncate rounded font-medium text-ink-gray-9 hover:text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
          >{{ p.name }}</RouterLink
        >
        <span v-else class="truncate font-medium text-ink-gray-9">{{
          p.name
        }}</span>
        <span v-if="p.detail" class="truncate text-xs text-ink-gray-6">{{
          p.detail
        }}</span>
        <span
          v-for="(l, i) in p.leaves"
          :key="i"
          class="flex items-center gap-2 text-xs text-ink-gray-7"
        >
          <span
            class="size-2 shrink-0 rounded-sm"
            :style="{ background: colour(l.leave_type) }"
            aria-hidden="true"
          />
          <span class="tabular-nums">
            {{ rangeText(l.from_date, l.to_date) }} ·
            {{ l.leave_type ?? __("Leave") }}
            <template v-if="p.leaves.length > 1"
              >· {{ daysText(l.days) }}</template
            >
          </span>
        </span>
      </span>
      <span class="shrink-0 text-sm font-semibold tabular-nums text-ink-gray-9">
        {{ daysText(p.days) }}
      </span>
    </li>
  </ul>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { __ } from "@/translation";
import { daysText, rangeText, type EmployeeLeave } from "./hrDashboard";
import type { RouteLocationRaw } from "vue-router";
import { ROW_CLASS, useOpenRow } from "./rowClick";

const openRow = useOpenRow();

defineProps<{
  people: {
    key: string;
    name: string;
    detail: string | null;
    days: number;
    leaves: EmployeeLeave["leaves"];
    /** the record the row opens, when it stands for one */
    to?: RouteLocationRaw;
  }[];
  empty: string;
  colour: (leaveType: string | null) => string;
}>();
</script>
