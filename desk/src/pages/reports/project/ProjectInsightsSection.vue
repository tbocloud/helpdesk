<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("6. Management insights") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "An open project needs attention when it is past its end date, has an overdue payment, {0} or more overdue tasks, or more than {1}% over its estimated hours; any project but a cancelled one when its AMC has expired. Click a row for the projects or people behind it.",
            String(report.thresholds.attention_overdue_tasks),
            String(report.thresholds.attention_over_estimate_pct)
          )
        }}
      </p>
    </div>
    <ReviewCards
      :cards="report.insights"
      :current="rangeText(report.from_date, report.to_date)"
      columns="lg:grid-cols-3"
      @drill="(row) => row.drill && emit('drill', row.drill)"
    />
    <div
      v-if="attention.length"
      class="overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base"
    >
      <h3
        class="border-b border-outline-gray-2 px-4 py-3 text-sm font-semibold text-ink-gray-9"
      >
        {{ __("Projects requiring immediate attention") }}
      </h3>
      <ul class="divide-y divide-outline-gray-1">
        <li
          v-for="p in attention"
          :key="p.project"
          class="grid grid-cols-1 gap-1 px-4 py-2.5 md:grid-cols-[minmax(0,280px)_1fr] md:gap-4"
        >
          <button
            type="button"
            aria-haspopup="dialog"
            class="truncate rounded text-left text-sm font-medium text-ink-gray-9 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
            @click="emit('project', p.project)"
          >
            {{ p.project_name }}
          </button>
          <p class="flex items-start gap-1.5 text-p-sm text-danger">
            <LucideCircleAlert
              class="mt-0.5 size-3.5 shrink-0"
              aria-hidden="true"
            />
            {{ p.attention.join(" · ") }}
          </p>
        </li>
      </ul>
    </div>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { computed, useId } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import ReviewCards from "../ReviewCards.vue";
import {
  rangeText,
  type InsightDrill,
  type ProjectReport,
} from "./projectReport";

const props = defineProps<{ report: ProjectReport }>();
const emit = defineEmits<{
  drill: [what: InsightDrill];
  project: [project: string];
}>();
const headingId = useId();

const attention = computed(() =>
  props.report.projects.filter((p) => p.attention.length)
);
</script>
