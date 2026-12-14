<template>
  <div class="grid grid-cols-1 gap-3" :class="columns">
    <section
      v-for="(card, i) in cards"
      :key="card.key"
      class="flex flex-col rounded-xl border border-outline-gray-2 bg-surface-base"
      :aria-label="card.title"
    >
      <h3 class="px-4 pb-2 pt-4 text-base font-semibold text-ink-gray-9">
        {{ i + 1 }}. {{ card.title }}
      </h3>
      <table class="w-full text-left text-sm">
        <thead class="border-y border-outline-gray-2 bg-surface-gray-1">
          <tr class="text-xs text-ink-gray-6">
            <th scope="col" class="h-9 px-4 font-medium">
              <span class="sr-only">{{ __("Measure") }}</span>
            </th>
            <th scope="col" class="px-3 text-right font-medium">
              {{ monthLabel(month) }}
            </th>
            <th scope="col" class="px-4 text-right font-medium">
              {{ monthLabel(previousMonth) }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in card.rows"
            :key="row.label"
            class="relative border-b border-outline-gray-1 last:border-0"
            :class="row.drill ? 'hover:bg-surface-gray-1' : ''"
          >
            <th scope="row" class="px-4 py-2 text-left font-normal">
              <button
                v-if="row.drill"
                type="button"
                class="text-left text-ink-gray-8 after:absolute after:inset-0 after:content-[''] focus-visible:outline-none focus-visible:after:rounded focus-visible:after:ring-2 focus-visible:after:ring-highlight"
                aria-haspopup="dialog"
                @click="emit('drill', row)"
              >
                {{ row.label }}
              </button>
              <span v-else class="text-ink-gray-8">{{ row.label }}</span>
            </th>
            <td
              class="px-3 text-right font-mono font-medium tabular-nums"
              :class="row.tone ? INK[row.tone] : 'text-ink-gray-9'"
            >
              {{ row.value }}
            </td>
            <td class="px-4 text-right font-mono tabular-nums text-ink-gray-6">
              {{ row.previous ?? "" }}
            </td>
          </tr>
        </tbody>
      </table>
      <p
        v-if="card.note"
        class="mt-auto border-t border-outline-gray-1 px-4 py-3 text-p-sm text-ink-gray-7"
      >
        {{ card.note }}
      </p>
    </section>
  </div>
</template>

<script setup lang="ts" generic="D extends string">
/**
 * A monthly report's review (HR section 7, Finance section 9): a card per summary, each a
 * table of this month against last month. A row with a `drill` is a button that opens
 * the rows behind it.
 */
import { INK, type Tone } from "@/components/tone";
import { monthLabel } from "@/pages/content/dmReport";
import { __ } from "@/translation";

export interface ReviewRow<K extends string = string> {
  drill: K | null;
  label: string;
  value: string;
  previous: string | null;
  tone: Exclude<Tone, "neutral" | "info"> | null;
}

export interface ReviewCard<K extends string = string> {
  key: string;
  title: string;
  rows: ReviewRow<K>[];
  note: string | null;
}

defineProps<{
  cards: ReviewCard<D>[];
  month: string;
  previousMonth: string;
  /** the grid's columns from lg up, e.g. "lg:grid-cols-2 xl:grid-cols-3" */
  columns: string;
}>();
const emit = defineEmits<{ drill: [row: ReviewRow<D>] }>();
</script>
