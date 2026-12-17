<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("9. Monthly finance review") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "{0} against {1}. Click a row to see the invoices, clients or accounts behind it.",
            monthLabel(report.month),
            monthLabel(report.previous_month)
          )
        }}
      </p>
    </div>
    <ReviewCards
      :cards="report.review"
      :current="monthLabel(report.month)"
      :previous="monthLabel(report.previous_month)"
      columns="lg:grid-cols-2"
      @drill="emit('drill', $event)"
    />
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { useId } from "vue";
import ReviewCards, { type ReviewRow } from "../ReviewCards.vue";
import {
  monthLabel,
  type FinanceReport,
  type ReviewDrill,
} from "./financeReport";

defineProps<{ report: FinanceReport }>();
const emit = defineEmits<{ drill: [row: ReviewRow<ReviewDrill>] }>();
const headingId = useId();
</script>
