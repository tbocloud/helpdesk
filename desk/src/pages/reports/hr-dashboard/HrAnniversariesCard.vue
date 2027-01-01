<template>
  <HrCard
    accent="pink"
    :icon="LucidePartyPopper"
    :title="__('Work anniversaries')"
    :subtitle="__('Today and the next 30 days, from the joining dates.')"
  >
    <div class="flex flex-col gap-4">
      <p
        v-if="!anniversaries.available"
        class="flex items-start gap-2 rounded-lg bg-surface-gray-1 px-3 py-2.5 text-p-sm text-ink-gray-7"
        role="status"
      >
        <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        {{ anniversaries.reason }}
      </p>

      <template v-else>
        <!-- today's, set apart: who to congratulate -->
        <ul v-if="today.length" class="flex flex-col gap-2" role="list">
          <li
            v-for="a in today"
            :key="a.employee"
            class="flex cursor-pointer items-center gap-3 rounded-lg px-3 py-3"
            @click="openRow($event, recordRoute('Employee', a.employee))"
            :style="{
              background: 'color-mix(in srgb, var(--cc-pink) 9%, transparent)',
            }"
          >
            <PersonAvatar :name="a.name" size="lg" />
            <span class="flex min-w-0 flex-1 flex-col">
              <RouterLink
                :to="recordRoute('Employee', a.employee)"
                class="truncate rounded font-semibold text-ink-gray-9 hover:text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                >{{ a.name }}</RouterLink
              >
              <span class="truncate text-xs text-ink-gray-7">
                {{ __("{0} today", yearsText(a.years)) }}
                <template v-if="a.department"> · {{ a.department }}</template>
              </span>
            </span>
            <LucideCake
              class="size-5 shrink-0"
              :style="{ color: 'var(--cc-pink)' }"
              aria-hidden="true"
            />
          </li>
        </ul>

        <p
          v-if="!later.length && !today.length"
          class="py-4 text-center text-p-sm text-ink-gray-6"
        >
          {{ __("No work anniversaries in the next 30 days.") }}
        </p>
        <ul
          v-else-if="later.length"
          class="flex flex-col divide-y divide-outline-gray-1"
          role="list"
        >
          <li
            v-for="a in later"
            :key="a.employee"
            class="flex items-center gap-3 py-2.5"
            :class="ROW_CLASS"
            @click="openRow($event, recordRoute('Employee', a.employee))"
          >
            <PersonAvatar :name="a.name" size="sm" />
            <span class="flex min-w-0 flex-1 flex-col">
              <RouterLink
                :to="recordRoute('Employee', a.employee)"
                class="truncate rounded font-medium text-ink-gray-9 hover:text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                >{{ a.name }}</RouterLink
              >
              <span class="truncate text-xs text-ink-gray-6">
                {{
                  [a.department, a.designation].filter(Boolean).join(" · ") ||
                  __("Joined {0}", dayText(a.date_of_joining))
                }}
              </span>
            </span>
            <span class="flex shrink-0 flex-col items-end gap-0.5 text-xs">
              <span class="font-medium text-ink-gray-8">{{
                yearsText(a.years)
              }}</span>
              <span class="text-ink-gray-6"
                >{{ dayText(a.date) }} · {{ inDays(a.in_days) }}</span
              >
            </span>
          </li>
        </ul>
      </template>

      <p
        class="flex items-start gap-2 border-t border-outline-gray-1 pt-3 text-xs text-ink-gray-6"
      >
        <LucideBellRing class="mt-px size-3.5 shrink-0" aria-hidden="true" />
        <span v-if="hrPeople">
          {{
            hrPeople === 1
              ? __("The HR person gets a notice at 9:00 on each anniversary.")
              : __(
                  "The {0} HR people get a notice at 9:00 on each anniversary.",
                  String(hrPeople)
                )
          }}
        </span>
        <span v-else>
          {{
            __(
              "No one gets the anniversary notices yet: give the HR person the HR Manager or HR User role."
            )
          }}
        </span>
      </p>
    </div>
  </HrCard>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { __ } from "@/translation";
import { computed } from "vue";
import LucideBellRing from "~icons/lucide/bell-ring";
import LucideCake from "~icons/lucide/cake";
import LucideInfo from "~icons/lucide/info";
import LucidePartyPopper from "~icons/lucide/party-popper";
import HrCard from "./HrCard.vue";
import { dayText, inDays, yearsText, type Dashboard } from "./hrDashboard";
import { recordRoute } from "./hrRecord";
import { ROW_CLASS, useOpenRow } from "./rowClick";

const props = defineProps<{
  anniversaries: Dashboard["anniversaries"];
  hrPeople: number;
}>();

const openRow = useOpenRow();
const today = computed(() =>
  props.anniversaries.rows.filter((a) => a.in_days === 0)
);
const later = computed(() =>
  props.anniversaries.rows.filter((a) => a.in_days > 0)
);
</script>
