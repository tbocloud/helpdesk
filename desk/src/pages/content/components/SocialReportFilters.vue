<template>
  <div
    class="flex flex-wrap items-end gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
  >
    <div class="w-full sm:w-72">
      <FormControl
        :model-value="state.filters.customer"
        type="select"
        size="md"
        :label="__('Client')"
        :options="state.clientOptions"
        :disabled="!state.clientOptions.length"
        @update:model-value="(v: string) => state.setFilter('customer', v)"
      />
    </div>
    <div class="flex flex-col gap-1.5">
      <span class="text-xs text-ink-gray-5">{{ __("Period") }}</span>
      <TabButtons
        :model-value="state.filters.period"
        :aria-label="__('Period')"
        :options="state.periodOptions"
        @update:model-value="state.setPeriod"
      />
    </div>
    <template v-if="state.filters.period === 'custom'">
      <div class="w-full sm:w-44">
        <FormControl
          :model-value="state.filters.from_date"
          type="date"
          size="md"
          :label="__('From')"
          @update:model-value="(v: string) => state.setFilter('from_date', v)"
        />
      </div>
      <div class="w-full sm:w-44">
        <FormControl
          :model-value="state.filters.to_date"
          type="date"
          size="md"
          :label="__('To')"
          @update:model-value="(v: string) => state.setFilter('to_date', v)"
        />
      </div>
    </template>
    <span class="pb-2.5 text-[13px] text-ink-gray-6">{{
      state.periodLabel
    }}</span>
    <!-- what the page adds about the period, such as what it is compared with -->
    <slot />
  </div>
</template>

<script setup lang="ts">
import { FormControl, TabButtons } from "frappe-ui";
import type { SocialReportState } from "../useSocialReport";

defineProps<{ state: SocialReportState }>();
</script>
