<template>
  <!-- a slide's table: the page's copy of the PDF's, all its rows -->
  <div class="overflow-x-auto">
    <p
      v-if="!table.rows.length && table.empty"
      class="px-1 py-6 text-center text-sm text-ink-gray-5"
    >
      {{ table.empty }}
    </p>
    <table
      v-else
      class="w-full table-fixed border-separate border-spacing-0 text-[13px] tabular-nums"
      :class="plain ? '' : 'min-w-[720px]'"
    >
      <caption v-if="caption" class="sr-only">
        {{
          caption
        }}
      </caption>
      <colgroup>
        <col
          v-for="(col, i) in table.columns"
          :key="i"
          :style="{ width: `${(col.weight * 100) / weights}%` }"
        />
      </colgroup>
      <thead>
        <tr>
          <th
            v-for="(col, i) in table.columns"
            :key="i"
            scope="col"
            class="truncate px-2 py-2 text-xs"
            :class="[
              col.align === 'r' ? 'text-right' : 'text-left',
              plain
                ? 'border-b border-outline-gray-2 font-normal text-ink-gray-6'
                : 'bg-[#1e3a5f] font-semibold text-white first:rounded-tl-lg last:rounded-tr-lg',
            ]"
          >
            {{ col.label }}
          </th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(row, r) in table.rows" :key="r">
          <td
            v-for="(c, i) in row"
            :key="i"
            class="border-b border-outline-gray-1 px-2"
            :class="[
              table.compact ? 'py-1' : 'py-2',
              table.columns[i]?.align === 'r' ? 'text-right' : 'text-left',
            ]"
          >
            <FinanceCell :cell="c" />
          </td>
        </tr>
        <tr v-if="table.total" class="bg-surface-gray-2 font-semibold">
          <td
            v-for="(c, i) in table.total"
            :key="i"
            class="px-2 py-2"
            :class="[
              table.columns[i]?.align === 'r' ? 'text-right' : 'text-left',
              i === 0 ? 'rounded-bl-lg' : '',
              i === table.total.length - 1 ? 'rounded-br-lg' : '',
            ]"
          >
            <FinanceCell :cell="c" />
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import FinanceCell from "./FinanceCell.vue";
import type { TableBlock } from "./financeReport";

const props = defineProps<{
  table: TableBlock;
  caption?: string;
  /** light headings, inside a card */
  plain?: boolean;
}>();
const weights = computed(() =>
  props.table.columns.reduce((sum, col) => sum + col.weight, 0)
);
</script>
