<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ title }}
      </h2>
      <RouterLink
        :to="link"
        class="rounded text-sm font-medium text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
      >
        {{ linkLabel }} →
      </RouterLink>
    </div>

    <div
      v-if="error"
      class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-[13px] text-danger"
      role="alert"
    >
      {{ errorText(error, __("Couldn't load this part.")) }}
      <Button size="sm" :label="__('Retry')" @click="emit('retry')" />
    </div>
    <div
      v-else-if="!part"
      class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4"
      aria-busy="true"
    >
      <div
        v-for="i in 4"
        :key="i"
        class="h-28 animate-pulse rounded-xl bg-surface-gray-3"
      />
    </div>
    <div
      v-else-if="!part.available"
      class="flex items-start gap-3 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3.5 text-sm text-ink-gray-7"
      role="status"
    >
      <LucideInfo
        class="mt-0.5 size-4 shrink-0 text-ink-gray-6"
        aria-hidden="true"
      />
      {{ part.reason }}
    </div>
    <div
      v-else
      class="grid grid-cols-1 gap-3 transition-opacity sm:grid-cols-2"
      :class="[
        part.cards.length % 4 ? 'lg:grid-cols-3' : 'lg:grid-cols-4',
        loading ? 'opacity-60' : '',
      ]"
      :aria-busy="loading"
    >
      <!-- blue when a figure is neither good nor bad: a neutral tile takes its turn
           through the palette, and could come out red -->
      <StatTile
        v-for="card in part.cards"
        :key="card.key"
        :label="card.label"
        :value="card.value"
        :sub="card.sub || undefined"
        :hint="card.hint"
        :icon="CARD_ICONS[card.key]"
        :icon-tone="card.tone ?? 'info'"
        :delta="card.delta"
        :delta-text="card.delta_text ?? undefined"
      />
    </div>
  </section>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button } from "frappe-ui";
import { useId } from "vue";
import type { RouteLocationRaw } from "vue-router";
import LucideInfo from "~icons/lucide/info";
import { CARD_ICONS, type CeoPart } from "./ceoReport";

defineProps<{
  title: string;
  /** the department's own report */
  link: RouteLocationRaw;
  linkLabel: string;
  part?: CeoPart;
  loading: boolean;
  error?: unknown;
}>();
const emit = defineEmits<{ retry: [] }>();
const headingId = useId();
</script>
