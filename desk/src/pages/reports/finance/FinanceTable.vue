<template>
  <!-- rows of figures: a table on wider screens, one card per row on phones -->
  <p v-if="!rows.length" class="py-4 text-p-sm text-ink-gray-6">{{ empty }}</p>
  <template v-else>
    <div class="hidden overflow-x-auto md:block">
      <table class="w-full text-sm">
        <caption v-if="caption" class="sr-only">
          {{
            caption
          }}
        </caption>
        <thead>
          <tr class="border-b border-outline-gray-2">
            <th
              v-for="column in columns"
              :key="column.key"
              scope="col"
              class="whitespace-nowrap px-3 py-2 text-[11px] font-bold uppercase tracking-[0.06em] text-ink-gray-6"
              :class="numeric(column) ? 'text-right' : 'text-left'"
            >
              {{ column.label }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="(row, index) in rows"
            :key="index"
            class="border-b border-outline-gray-1 last:border-0"
            :class="clickable ? 'cursor-pointer hover:bg-surface-gray-1' : ''"
            @click="clickable && emit('select', row)"
          >
            <td
              v-for="(column, i) in columns"
              :key="column.key"
              class="px-3 py-2"
              :class="
                numeric(column)
                  ? 'whitespace-nowrap text-right font-mono tabular-nums text-ink-gray-9'
                  : 'text-ink-gray-8'
              "
            >
              <!-- the row's first cell is its button, so the keyboard reaches it too -->
              <button
                v-if="clickable && i === 0"
                type="button"
                class="rounded text-left font-medium text-brand-ink underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                aria-haspopup="dialog"
                @click.stop="emit('select', row)"
              >
                <template v-if="column.nameKey">
                  <span class="block">{{ partyText(row, column).name }}</span>
                  <span
                    v-if="partyText(row, column).id"
                    class="block font-mono text-xs font-normal text-ink-gray-6"
                    >{{ partyText(row, column).id }}</span
                  >
                </template>
                <template v-else>{{
                  cellText(row[column.key], column, currency)
                }}</template>
              </button>
              <template v-else-if="column.nameKey">
                <span class="block">{{ partyText(row, column).name }}</span>
                <span
                  v-if="partyText(row, column).id"
                  class="block font-mono text-xs text-ink-gray-6"
                  >{{ partyText(row, column).id }}</span
                >
              </template>
              <template v-else>{{
                cellText(row[column.key], column, currency)
              }}</template>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <ul class="flex flex-col gap-2 md:hidden">
      <li
        v-for="(row, index) in rows"
        :key="index"
        class="rounded-lg border border-outline-gray-2 p-3"
      >
        <component
          :is="clickable ? NativeButton : 'div'"
          v-bind="
            clickable ? { type: 'button', 'aria-haspopup': 'dialog' } : {}
          "
          class="w-full text-left"
          @click="clickable && emit('select', row)"
        >
          <p class="font-medium text-ink-gray-9">
            {{
              columns[0].nameKey
                ? partyText(row, columns[0]).name
                : cellText(row[columns[0].key], columns[0], currency)
            }}
          </p>
          <p
            v-if="columns[0].nameKey && partyText(row, columns[0]).id"
            class="font-mono text-xs text-ink-gray-6"
          >
            {{ partyText(row, columns[0]).id }}
          </p>
          <dl class="mt-1.5 grid grid-cols-2 gap-x-3 gap-y-1 text-sm">
            <template v-for="column in columns.slice(1)" :key="column.key">
              <dt class="text-ink-gray-6">{{ column.label }}</dt>
              <dd
                class="text-right text-ink-gray-9"
                :class="numeric(column) ? 'font-mono tabular-nums' : ''"
              >
                {{
                  column.nameKey
                    ? partyText(row, column).name
                    : cellText(row[column.key], column, currency)
                }}
              </dd>
            </template>
          </dl>
        </component>
      </li>
    </ul>
  </template>
</template>

<script setup lang="ts">
import NativeButton from "@/components/NativeButton";
import { cellText, partyText, type Column, type Row } from "./financeReport";

withDefaults(
  defineProps<{
    columns: Column[];
    rows: Row[];
    currency: string;
    empty: string;
    caption?: string;
    /** each row opens its details */
    clickable?: boolean;
  }>(),
  { clickable: false }
);
const emit = defineEmits<{ select: [row: Row] }>();

const numeric = (column: Column) =>
  column.kind === "money" || column.kind === "count";
</script>
