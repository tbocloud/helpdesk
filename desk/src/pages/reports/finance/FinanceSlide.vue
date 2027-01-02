<template>
  <!-- one slide of the report, laid out as its PDF page -->
  <section
    class="flex flex-col gap-3 rounded-2xl bg-surface-gray-1 p-4 md:p-5"
    :aria-labelledby="`finance-slide-${slide.id}`"
  >
    <header class="border-l-[5px] border-[#17657f] pl-3">
      <h2
        :id="`finance-slide-${slide.id}`"
        class="text-xl font-bold text-ink-gray-9"
      >
        {{ slide.title }}
      </h2>
      <p v-if="slide.note" class="mt-0.5 text-sm text-ink-gray-6">
        {{ slide.note }}
      </p>
    </header>
    <div
      v-for="(row, r) in slide.rows"
      :key="r"
      class="grid grid-cols-1 gap-3 lg:grid-cols-12"
    >
      <div
        v-for="(block, b) in row.blocks"
        :key="b"
        class="min-w-0"
        :class="SPANS[block.span] ?? 'lg:col-span-12'"
      >
        <FinanceBlock :block="block" :caption="slide.title" />
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import FinanceBlock from "./FinanceBlock.vue";
import type { Slide } from "./financeReport";

defineProps<{ slide: Slide }>();

// a block's span of 12, as Tailwind needs to see the classes written out
const SPANS: Record<number, string> = {
  4: "lg:col-span-4",
  6: "lg:col-span-6",
  12: "lg:col-span-12",
};
</script>
