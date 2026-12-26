<template>
  <!-- a Job Opening's page on the public careers site (docs/careers-site.md), in place of
       its route on the ERP site's own website -->
  <div class="flex min-w-0 flex-col gap-1.5">
    <span class="text-xs text-ink-gray-5">{{ __("Website link") }}</span>
    <a
      v-if="url"
      :href="url"
      target="_blank"
      rel="noopener"
      class="flex w-fit max-w-full items-start gap-1.5 rounded text-base text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
    >
      <span class="min-w-0 break-all">{{ url }}</span>
      <LucideExternalLink class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <span class="sr-only">{{ __("(opens in a new tab)") }}</span>
    </a>
    <p v-else class="text-p-sm text-ink-gray-6">
      {{
        __(
          "The link shows here once the job is saved as Open and published, and its closing date hasn't passed."
        )
      }}
    </p>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { computed } from "vue";
import LucideExternalLink from "~icons/lucide/external-link";
import { careersUrl, type RecordAnswer } from "./hrRecord";

const props = defineProps<{ answer: RecordAnswer }>();

const url = computed(() => careersUrl(props.answer));
</script>
