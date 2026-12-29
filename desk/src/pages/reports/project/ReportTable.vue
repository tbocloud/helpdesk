<template>
  <div
    class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base"
  >
    <table class="w-full text-left text-sm" :style="{ minWidth }">
      <caption class="sr-only">
        {{
          caption
        }}
      </caption>
      <thead
        class="border-b border-outline-gray-2 bg-surface-gray-1 text-xs font-semibold text-ink-gray-7"
      >
        <tr>
          <th
            v-for="(col, i) in columns"
            :key="col.key"
            scope="col"
            class="h-11 whitespace-nowrap px-3 first:pl-4 last:pr-4"
            :class="[
              col.right ? 'text-right' : '',
              i ? '' : 'sticky left-0 z-10 bg-surface-gray-1',
            ]"
            :aria-sort="
              sort.key === col.key
                ? sort.down
                  ? 'descending'
                  : 'ascending'
                : undefined
            "
          >
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded hover:text-ink-gray-9 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
              :title="col.hint"
              @click="sortBy(col)"
            >
              {{ col.label }}
              <LucideArrowDown
                v-if="sort.key === col.key"
                class="size-3"
                :class="sort.down ? '' : 'rotate-180'"
                aria-hidden="true"
              />
            </button>
          </th>
        </tr>
      </thead>
      <tbody>
        <tr v-if="!rows.length">
          <td
            :colspan="columns.length"
            class="px-4 py-10 text-center text-p-sm text-ink-gray-6"
          >
            {{ empty }}
          </td>
        </tr>
        <tr
          v-for="row in shown"
          :key="rowKey(row)"
          class="border-b border-outline-gray-1 last:border-0"
        >
          <component
            :is="i ? 'td' : 'th'"
            v-for="(col, i) in columns"
            :key="col.key"
            :scope="i ? undefined : 'row'"
            class="px-3 py-2.5 first:pl-4 last:pr-4"
            :class="[
              col.right
                ? 'whitespace-nowrap text-right font-mono tabular-nums'
                : '',
              col.nowrap ? 'whitespace-nowrap' : '',
              i
                ? ''
                : 'sticky left-0 z-10 max-w-[260px] bg-surface-base font-medium text-ink-gray-9',
              i ? INK[col.tone?.(row) ?? 'neutral'] : '',
            ]"
          >
            <button
              v-if="!i && opens"
              type="button"
              aria-haspopup="dialog"
              class="rounded text-left hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
              @click="emit('open', row)"
            >
              {{ col.text(row) }}
            </button>
            <span
              v-else-if="col.badge?.(row)"
              class="inline-flex whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium"
              :class="TONE_CLASSES[col.badge(row)!]"
              >{{ col.text(row) }}</span
            >
            <span
              v-else-if="col.bar && col.bar(row) != null"
              class="flex items-center gap-2"
            >
              <span
                class="block h-1.5 w-16 overflow-hidden rounded-full bg-surface-gray-2"
                aria-hidden="true"
              >
                <span
                  class="block h-full rounded-full"
                  :class="FILL[col.barTone?.(row) ?? 'info']"
                  :style="{ width: `${Math.min(col.bar(row) ?? 0, 100)}%` }"
                />
              </span>
              <span class="font-mono text-xs tabular-nums">{{
                col.text(row)
              }}</span>
            </span>
            <template v-else>{{ col.text(row) }}</template>
          </component>
        </tr>
      </tbody>
      <tfoot v-if="total && rows.length">
        <tr
          class="border-t border-outline-gray-2 bg-surface-gray-1 font-semibold text-ink-gray-9"
        >
          <td
            v-for="(col, i) in columns"
            :key="col.key"
            class="px-3 py-2.5 first:pl-4 last:pr-4"
            :class="[
              col.right ? 'text-right font-mono tabular-nums' : '',
              i ? '' : 'sticky left-0 bg-surface-gray-1',
            ]"
          >
            {{ total[col.key] ?? "" }}
          </td>
        </tr>
      </tfoot>
    </table>
    <div
      v-if="sorted.length > limit"
      class="flex items-center justify-between gap-3 border-t border-outline-gray-2 px-4 py-2.5 text-xs text-ink-gray-6"
    >
      {{ __("Showing {0} of {1}", String(shown.length), String(rows.length)) }}
      <Button
        size="sm"
        :label="all ? __('Show fewer') : __('Show all')"
        @click="all = !all"
      />
    </div>
  </div>
</template>

<script lang="ts">
import type { Tone } from "@/components/tone";

/** A column of ReportTable: `value` sorts it, `text` is what a cell reads. */
export interface ReportColumn<Row> {
  key: string;
  label: string;
  hint?: string;
  right?: boolean;
  /** keeps its words on one line, e.g. a date */
  nowrap?: boolean;
  value: (row: Row) => string | number | null | undefined;
  text: (row: Row) => string;
  /** colours the words */
  tone?: (row: Row) => Tone | undefined;
  /** the words as a badge */
  badge?: (row: Row) => Tone | undefined;
  /** a small bar before the words, 0-100 */
  bar?: (row: Row) => number | null;
  barTone?: (row: Row) => Tone;
}
</script>

<script setup lang="ts" generic="Row">
import { FILL, INK, TONE_CLASSES } from "@/components/tone";
import { __ } from "@/translation";
import { Button } from "frappe-ui";
import { computed, reactive, ref } from "vue";
import LucideArrowDown from "~icons/lucide/arrow-down";

const props = withDefaults(
  defineProps<{
    caption: string;
    columns: ReportColumn<Row>[];
    rows: Row[];
    rowKey: (row: Row) => string;
    /** the total line, by column key */
    total?: Record<string, string>;
    /** the first column opens the row's details; emits open */
    opens?: boolean;
    empty?: string;
    minWidth?: string;
    limit?: number;
  }>(),
  { minWidth: "900px", limit: 25, empty: "", total: undefined }
);
const emit = defineEmits<{ open: [row: Row] }>();

// no key: the order the report gives
const sort = reactive({ key: "", down: false });
const all = ref(false);

function sortBy(col: ReportColumn<Row>) {
  if (sort.key === col.key) sort.down = !sort.down;
  else Object.assign(sort, { key: col.key, down: !!col.right });
}

const sorted = computed(() => {
  const col = props.columns.find((c) => c.key === sort.key);
  if (!col) return props.rows;
  const way = sort.down ? -1 : 1;
  return [...props.rows].sort((a, b) => {
    const x = col.value(a);
    const y = col.value(b);
    // rows without a value stay last either way
    if (x == null || y == null) return Number(x == null) - Number(y == null);
    return typeof x === "number" && typeof y === "number"
      ? (x - y) * way
      : String(x).localeCompare(String(y)) * way;
  });
});
const shown = computed(() =>
  all.value ? sorted.value : sorted.value.slice(0, props.limit)
);
</script>
