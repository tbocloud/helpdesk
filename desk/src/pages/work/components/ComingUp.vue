<template>
  <!-- recurring work that is theirs, seen from the day it is set up: its task itself is made
       on the day shown -->
  <SectionCard
    :title="__('Coming up')"
    :count="items.length"
    :description="
      __('Work that repeats. Each task is added to this page on its day.')
    "
    :icon="LucideRepeat"
    class="overflow-hidden"
  >
    <ul role="list">
      <li
        v-for="item in items"
        :key="item.name"
        class="relative grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1 border-b border-outline-gray-1 px-4 py-3 transition-colors last:border-b-0 focus-within:bg-surface-gray-1 hover:bg-surface-gray-1"
      >
        <div class="flex min-w-0 items-start gap-3">
          <LucideRepeat
            class="mt-0.5 size-4 shrink-0 text-ink-gray-6"
            aria-hidden="true"
          />
          <div class="min-w-0">
            <div class="flex min-w-0 items-center gap-1.5">
              <!-- covers the whole row -->
              <RouterLink
                :to="{
                  name: 'TaskyRecurring',
                  params: { projectId: item.project },
                }"
                class="truncate text-base text-ink-gray-9 after:absolute after:inset-0 after:content-[''] focus-visible:outline-none"
              >
                {{ item.subject }}
              </RouterLink>
              <KeyTag v-if="item.is_key" />
            </div>
            <p class="mt-0.5 text-sm text-ink-gray-5">
              {{ item.project_name || item.project }} · {{ item.schedule }}
            </p>
          </div>
        </div>
        <div class="text-right text-sm">
          <p class="whitespace-nowrap text-ink-gray-7">
            {{ __("Comes {0}", day(item.next_create_on)) }}
          </p>
          <p
            v-if="
              item.next_due_date && item.next_due_date !== item.next_create_on
            "
            class="whitespace-nowrap text-ink-gray-5"
          >
            {{ __("Due {0}", day(item.next_due_date)) }}
          </p>
        </div>
      </li>
    </ul>
  </SectionCard>
</template>

<script setup lang="ts">
import SectionCard from "@/components/SectionCard.vue";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import { RouterLink } from "vue-router";
import LucideRepeat from "~icons/lucide/repeat";
import KeyTag from "./KeyTag.vue";
import type { UpcomingWork } from "../workMeta";

defineProps<{ items: UpcomingWork[] }>();

function day(date: string) {
  return dayjs(date).format("ddd D MMM");
}
</script>
