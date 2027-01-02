<template>
  <p
    v-if="!rows.length"
    class="px-4 py-10 text-center text-p-sm text-ink-gray-6"
  >
    {{ empty }}
  </p>
  <div v-else class="overflow-x-auto">
    <table class="w-full min-w-[40rem] text-left text-sm">
      <caption class="sr-only">
        {{
          caption
        }}
      </caption>
      <thead class="text-xs text-ink-gray-6">
        <tr class="border-b border-outline-gray-2">
          <th
            v-for="c in columns"
            :key="c.key"
            scope="col"
            class="whitespace-nowrap px-4 py-2 font-medium"
            :class="c.num ? 'text-right' : ''"
          >
            {{ c.label }}
          </th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="(row, i) in rows"
          :key="String(row.name ?? row.opening ?? row.user ?? i)"
          class="border-b border-outline-gray-1 last:border-b-0"
          :class="rowLink(row) ? ROW_CLASS : ''"
          @click="openRow($event, rowLink(row))"
        >
          <td
            v-for="c in columns"
            :key="c.key"
            class="px-4 py-2.5"
            :class="
              c.num
                ? 'text-right font-mono tabular-nums text-ink-gray-9'
                : 'text-ink-gray-8'
            "
          >
            <router-link
              v-if="c.link && c.link(row)"
              :to="c.link(row)!"
              class="font-medium text-ink-gray-9 hover:text-brand-ink hover:underline focus-visible:underline"
              >{{ text(row[c.key]) }}</router-link
            >
            <span
              v-else-if="c.status && row[c.key]"
              class="whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium"
              :class="TONE_CLASSES[statusTone(String(row[c.key]))]"
              >{{ __(String(row[c.key])) }}</span
            >
            <span
              v-else-if="c.date"
              class="whitespace-nowrap font-mono tabular-nums"
              >{{ row[c.key] ? dateText(String(row[c.key])) : "—" }}</span
            >
            <template v-else>{{ text(row[c.key]) }}</template>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<script setup lang="ts">
import { TONE_CLASSES, type Tone } from "@/components/tone";
import { __ } from "@/translation";
import type { RouteLocationRaw } from "vue-router";
import { ROW_CLASS, useOpenRow } from "../hr-dashboard/rowClick";
import { dateText } from "./hrReport";

export interface RecruitmentColumn {
  key: string;
  label: string;
  num?: boolean;
  date?: boolean;
  status?: boolean;
  /** the cell links to this record, when it gives one */
  link?: (row: Record<string, unknown>) => RouteLocationRaw | null;
}

const props = defineProps<{
  columns: RecruitmentColumn[];
  rows: Record<string, unknown>[];
  caption: string;
  empty: string;
}>();

const openRow = useOpenRow();
// a row opens what its linked cell does
function rowLink(row: Record<string, unknown>) {
  const column = props.columns.find((c) => c.link);
  return column?.link?.(row) ?? null;
}

// a status's colour says how it went; the status is always written beside it
const TONES: Record<string, Tone> = {
  Accepted: "success",
  Cleared: "success",
  Rejected: "danger",
  Hold: "warning",
  "Awaiting Response": "warning",
  "Under Review": "info",
};
const statusTone = (status: string): Tone => TONES[status] ?? "neutral";

const text = (value: unknown) =>
  value == null || value === "" ? "—" : String(value);
</script>
