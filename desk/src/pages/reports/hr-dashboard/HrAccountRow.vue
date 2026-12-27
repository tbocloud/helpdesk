<template>
  <!-- one of an employee's accounts in their form's User Details: what it is, its state on
       one line, and what can be done with it -->
  <div
    class="flex flex-col gap-3 rounded-lg border border-outline-gray-2 px-4 py-3"
  >
    <div class="flex flex-wrap items-center gap-3">
      <component
        :is="icon"
        class="size-5 shrink-0 text-ink-gray-6"
        aria-hidden="true"
      />
      <div class="min-w-0 flex-1">
        <h3 class="text-base-medium text-ink-gray-9">{{ title }}</h3>
        <p class="text-p-sm text-ink-gray-6">{{ line }}</p>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <slot name="actions" />
      </div>
    </div>
    <slot />
  </div>
</template>

<script setup lang="ts">
import type { Component } from "vue";

defineProps<{ title: string; line: string; icon: Component }>();
</script>
