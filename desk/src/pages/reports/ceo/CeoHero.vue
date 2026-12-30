<template>
  <!-- every department's headline figure and how it is doing; each opens its tab -->
  <section
    class="on-hero flex flex-col gap-5 rounded-xl bg-hero p-5 text-hero-ink md:p-6"
    :aria-labelledby="headingId"
  >
    <h2 :id="headingId" class="text-xl font-bold tracking-[-0.01em]">
      {{ __("How each department is doing") }}
    </h2>
    <ul class="grid grid-cols-2 gap-x-3 gap-y-6 md:grid-cols-3 xl:grid-cols-6">
      <li v-for="p in parts" :key="p.key" class="min-w-0">
        <button
          type="button"
          class="flex w-full min-w-0 flex-col items-center gap-2 rounded-lg p-2 text-center transition-colors hover:bg-hero-track focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
          @click="emit('open', p.key)"
        >
          <span class="flex items-center gap-1.5 text-sm font-semibold">
            <component :is="p.icon" class="size-4" aria-hidden="true" />
            {{ p.label }}
          </span>
          <span
            v-if="!p.resource.data && !p.resource.error"
            class="size-16 animate-pulse rounded-full bg-hero-track"
            aria-hidden="true"
          />
          <CeoRing v-else :ring="p.resource.data?.ring" :color="p.color" />
          <span class="flex w-full flex-col gap-0.5">
            <span class="text-sm font-medium">{{
              statusText(p.resource)
            }}</span>
            <span class="line-clamp-2 text-xs text-hero-muted">{{
              p.resource.data?.ring?.label ??
              (p.resource.data?.available ? __("No figure this month") : "")
            }}</span>
          </span>
        </button>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { useId } from "vue";
import CeoRing from "./CeoRing.vue";
import {
  statusText,
  type PARTS,
  type PartKey,
  type PartRequest,
} from "./ceoReport";

defineProps<{ parts: (typeof PARTS[number] & { resource: PartRequest })[] }>();
const emit = defineEmits<{ open: [key: PartKey] }>();
const headingId = useId();
</script>
