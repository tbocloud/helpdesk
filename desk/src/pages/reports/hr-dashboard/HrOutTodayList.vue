<template>
  <!-- who is on leave today: the type, and the day they are back -->
  <p
    v-if="!people.length"
    class="flex items-center gap-2 text-p-sm text-ink-gray-6"
  >
    <LucideCircleCheck class="size-4 text-success" aria-hidden="true" />
    {{ __("Everyone is in today.") }}
  </p>
  <ul v-else class="flex flex-col divide-y divide-outline-gray-1" role="list">
    <li
      v-for="p in people"
      :key="p.user + p.from_date"
      class="flex items-center gap-3 py-2.5"
    >
      <PersonAvatar :name="p.name" size="md" />
      <span class="flex min-w-0 flex-1 flex-col">
        <span class="truncate font-medium text-ink-gray-9">{{ p.name }}</span>
        <span class="truncate text-xs text-ink-gray-6">
          {{ [p.department, p.leave_type].filter(Boolean).join(" · ") }}
        </span>
      </span>
      <span class="flex shrink-0 flex-col items-end gap-0.5 text-xs">
        <span
          v-if="p.half_day"
          class="rounded-full bg-info-soft px-2 py-0.5 font-medium text-info"
          >{{ __("Half day") }}</span
        >
        <span class="text-ink-gray-6">{{
          __("Back {0}", dayText(p.back_on))
        }}</span>
      </span>
    </li>
  </ul>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { __ } from "@/translation";
import LucideCircleCheck from "~icons/lucide/circle-check";
import { dayText, type LeaveToday } from "./hrDashboard";

defineProps<{ people: LeaveToday[] }>();
</script>
