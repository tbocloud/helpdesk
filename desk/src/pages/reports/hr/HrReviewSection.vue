<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("7. HR review") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "{0} against {1}. Click a row to see who or what is behind it.",
            label,
            previousLabel
          )
        }}
      </p>
    </div>
    <ReviewCards
      :cards="review"
      :current="label"
      :previous="previousLabel"
      columns="lg:grid-cols-2 xl:grid-cols-3"
      @drill="(row) => row.drill && emit('drill', row.drill)"
    />
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { useId } from "vue";
import ReviewCards from "../ReviewCards.vue";
import type { HrReport, ReviewDrill } from "./hrReport";

defineProps<{
  review: HrReport["review"];
  /** the period, and the one it is compared with */
  label: string;
  previousLabel: string;
}>();
const emit = defineEmits<{ drill: [what: ReviewDrill] }>();
const headingId = useId();
</script>
