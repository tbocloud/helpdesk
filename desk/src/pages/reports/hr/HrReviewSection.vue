<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("7. Monthly HR review") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "{0} against {1}. Click a row to see who or what is behind it.",
            monthLabel(month),
            monthLabel(previousMonth)
          )
        }}
      </p>
    </div>
    <ReviewCards
      :cards="review"
      :current="monthLabel(month)"
      :previous="monthLabel(previousMonth)"
      columns="lg:grid-cols-2 xl:grid-cols-3"
      @drill="(row) => row.drill && emit('drill', row.drill)"
    />
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { useId } from "vue";
import ReviewCards from "../ReviewCards.vue";
import { monthLabel, type HrReport, type ReviewDrill } from "./hrReport";

defineProps<{
  review: HrReport["review"];
  month: string;
  previousMonth: string;
}>();
const emit = defineEmits<{ drill: [what: ReviewDrill] }>();
const headingId = useId();
</script>
