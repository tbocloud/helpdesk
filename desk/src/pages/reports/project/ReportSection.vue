<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ title }}
      </h2>
      <p v-if="note" class="text-p-sm text-ink-gray-6">{{ note }}</p>
    </div>
    <slot />
  </section>
</template>

<script setup lang="ts">
import { useId } from "vue";

defineProps<{ title: string; note?: string }>();
const headingId = useId();
</script>
