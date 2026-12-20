<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("9. Finance review") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "{0} against {1}. Click a row to see the invoices, clients or accounts behind it.",
            report.label,
            report.previous_label
          )
        }}
      </p>
    </div>
    <ReviewCards
      :cards="report.review"
      :current="report.label"
      :previous="report.previous_label"
      columns="lg:grid-cols-2"
      @drill="emit('drill', $event)"
    />
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { useId } from "vue";
import ReviewCards, { type ReviewRow } from "../ReviewCards.vue";
import { type FinanceReport, type ReviewDrill } from "./financeReport";

defineProps<{ report: FinanceReport }>();
const emit = defineEmits<{ drill: [row: ReviewRow<ReviewDrill>] }>();
const headingId = useId();
</script>
