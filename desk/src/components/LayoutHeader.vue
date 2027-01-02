<template>
  <Teleport to="#app-header" v-if="showHeader">
    <slot>
      <!-- the page's title and its actions, sitting on the canvas above the page's cards -->
      <header
        class="mx-4 flex min-h-12 flex-wrap items-center justify-between gap-x-4 gap-y-2 md:mx-0 md:min-h-9 md:items-end"
      >
        <div class="flex min-w-0 flex-1 items-center gap-2">
          <span
            v-if="icon"
            class="mr-2 hidden size-12 shrink-0 items-center justify-center rounded-xl bg-brand-soft text-brand-ink md:inline-flex"
            aria-hidden="true"
          >
            <component :is="icon" class="size-6" />
          </span>
          <div v-if="title" class="flex min-w-0 flex-col gap-1">
            <h1
              class="truncate text-lg font-bold text-ink-gray-9 md:text-[28px] md:font-semibold md:leading-[34px] md:tracking-[-0.025em] old-look:md:text-[22px] old-look:md:font-bold old-look:md:leading-[1.25] old-look:md:tracking-[-0.01em]"
            >
              {{ title }}
            </h1>
            <p v-if="subtitle" class="hidden text-sm text-ink-gray-6 md:block">
              {{ subtitle }}
            </p>
          </div>
          <slot name="left-header" />
        </div>
        <div class="flex shrink-0 flex-wrap items-center gap-2.5">
          <slot name="right-header" />
        </div>
      </header>
    </slot>
  </Teleport>
</template>
<script setup lang="ts">
import { nextTick, ref, type Component } from "vue";

defineProps<{
  /** the page's mark beside the title, on a brand-soft square (wider screens only) */
  icon?: Component;
  /** the page's name, as the page's one h1 */
  title?: string;
  /** one sentence under the title on wider screens: what the page is for */
  subtitle?: string;
}>();

const showHeader = ref(false);

nextTick(() => {
  showHeader.value = true;
});
</script>
