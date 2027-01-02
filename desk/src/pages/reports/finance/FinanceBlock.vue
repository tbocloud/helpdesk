<template>
  <!-- number cards, as on the slide: one card in the teal of the net figures -->
  <div
    v-if="block.kind === 'tiles'"
    class="grid grid-cols-2 gap-3 sm:grid-cols-3"
    :class="block.tiles.length > 4 ? 'lg:grid-cols-7' : 'lg:grid-cols-4'"
  >
    <div
      v-for="tile in block.tiles"
      :key="tile.label"
      class="flex min-w-0 flex-col rounded-xl border px-3.5 py-3"
      :class="
        tile.strong
          ? 'border-[#17657f] bg-[#17657f] text-white'
          : 'border-outline-gray-2 bg-surface-base text-ink-gray-9'
      "
    >
      <span
        class="truncate text-xs font-medium"
        :class="tile.strong ? 'text-white' : 'text-ink-gray-7'"
        >{{ tile.label }}</span
      >
      <span class="mt-1 truncate text-2xl font-bold tabular-nums">{{
        tile.value
      }}</span>
      <span
        v-if="tile.sub"
        class="mt-0.5 truncate text-xs"
        :class="tile.strong ? 'text-white/80' : 'text-ink-gray-6'"
        >{{ tile.sub }}</span
      >
      <span
        v-if="tile.bar !== null"
        class="mt-2 h-1.5 rounded-full bg-surface-gray-3"
        aria-hidden="true"
      >
        <span
          class="block h-1.5 rounded-full bg-[#17657f]"
          :style="{ width: `${Math.min(tile.bar, 100)}%` }"
        />
      </span>
    </div>
  </div>

  <FinanceGrid
    v-else-if="block.kind === 'table' && !block.plain"
    :table="block"
    :caption="caption"
  />

  <section
    v-else
    class="flex h-full min-w-0 flex-col rounded-xl border border-outline-gray-2 bg-surface-base p-4"
    :aria-label="title"
  >
    <h3 class="text-sm font-semibold text-ink-gray-9">
      {{ title }}
      <span
        v-if="block.kind === 'table' && block.note"
        class="ml-1.5 text-xs font-normal text-ink-gray-6"
        >{{ block.note }}</span
      >
    </h3>
    <div
      v-if="'legend' in block && block.legend.length"
      class="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-gray-6"
    >
      <span
        v-for="key in block.legend"
        :key="key.label"
        class="flex items-center gap-1.5"
      >
        <span
          class="size-2.5 rounded-sm"
          :style="{ background: key.color }"
          aria-hidden="true"
        />{{ key.label }}
      </span>
    </div>

    <!-- quoted against converted per department, then the expense split -->
    <div v-if="block.kind === 'mix'" class="mt-3 flex flex-col gap-3 text-xs">
      <p v-if="block.empty" class="py-6 text-center text-sm text-ink-gray-5">
        {{ block.empty }}
      </p>
      <template v-else>
        <div v-for="group in block.groups" :key="group.label">
          <div class="flex items-baseline justify-between gap-2">
            <span class="font-semibold text-ink-gray-9">{{ group.label }}</span>
            <span class="text-ink-gray-6">
              {{ group.summary }} ·
              <b class="text-ink-gray-8">{{ group.converted }}</b> ·
              {{ group.rate }}
            </span>
          </div>
          <div
            v-for="bar in group.bars"
            :key="bar.text"
            class="mt-1 flex items-center gap-2"
          >
            <span
              class="h-3 shrink-0 rounded-sm"
              :style="{
                width: `${bar.share * 0.62}%`,
                background: bar.color,
              }"
              aria-hidden="true"
            />
            <span class="truncate tabular-nums text-ink-gray-8">{{
              bar.text
            }}</span>
          </div>
        </div>
      </template>
      <div class="border-t border-outline-gray-2 pt-2">
        <div class="flex items-baseline justify-between">
          <span class="font-semibold text-ink-gray-9">{{
            block.split.label
          }}</span>
          <span class="tabular-nums text-ink-gray-6">{{
            block.split.total
          }}</span>
        </div>
        <div
          class="mt-1.5 flex h-3 gap-0.5 overflow-hidden bg-surface-gray-2"
          aria-hidden="true"
        >
          <span
            v-for="part in block.split.parts"
            :key="part.label"
            :style="{ width: `${part.share}%`, background: part.color }"
          />
        </div>
        <div class="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-ink-gray-7">
          <span
            v-for="part in block.split.parts"
            :key="part.label"
            class="flex items-center gap-1.5"
          >
            <span
              class="size-2.5 rounded-sm"
              :style="{ background: part.color }"
              aria-hidden="true"
            />{{ part.label }} <b class="tabular-nums">{{ part.text }}</b>
          </span>
        </div>
      </div>
    </div>

    <!-- bars, the longest full, each with its figure -->
    <template v-else-if="block.kind === 'bars'">
      <p
        v-if="block.empty"
        class="my-auto py-6 text-center text-sm text-ink-gray-5"
      >
        {{ block.empty }}
      </p>
      <ul v-else class="mt-3 flex flex-col gap-2 text-xs">
        <li
          v-for="row in block.rows"
          :key="row.label"
          class="grid grid-cols-[minmax(0,34%)_1fr_auto] items-center gap-2"
        >
          <span class="truncate text-ink-gray-7" :title="row.label">{{
            row.label
          }}</span>
          <span
            class="flex h-2.5 gap-px overflow-hidden rounded-sm bg-surface-gray-2"
            aria-hidden="true"
          >
            <span
              v-for="(part, i) in row.parts"
              :key="i"
              :style="{ width: `${part.share}%`, background: part.color }"
            />
          </span>
          <span
            class="min-w-[72px] text-right font-semibold tabular-nums text-ink-gray-9"
            >{{ row.text }}</span
          >
        </li>
      </ul>
      <FinanceGrid
        v-if="block.table && block.table.rows.length"
        class="mt-3"
        :table="block.table"
        :caption="block.title"
      />
    </template>

    <!-- grouped columns on a round axis -->
    <template v-else-if="block.kind === 'columns'">
      <p
        v-if="block.empty"
        class="my-auto py-6 text-center text-sm text-ink-gray-5"
      >
        {{ block.empty }}
      </p>
      <div v-else class="mt-3 flex min-h-[200px] flex-1 gap-2 text-[11px]">
        <div
          class="flex flex-col-reverse justify-between pb-5 text-right text-ink-gray-5"
          aria-hidden="true"
        >
          <span
            v-for="tick in block.ticks"
            :key="tick.value"
            class="leading-none"
            >{{ tick.label }}</span
          >
        </div>
        <div class="relative flex flex-1 flex-col">
          <div
            class="absolute inset-x-0 bottom-5 top-0 flex flex-col-reverse justify-between"
            aria-hidden="true"
          >
            <span
              v-for="tick in block.ticks"
              :key="tick.value"
              class="border-t border-outline-gray-1"
            />
          </div>
          <div class="relative flex flex-1 items-end">
            <div
              v-for="(label, i) in block.labels"
              :key="label + i"
              class="flex h-full flex-1 items-end justify-center gap-0.5"
            >
              <span
                v-for="(series, k) in block.series"
                :key="k"
                class="w-[28%] max-w-[18px] rounded-t-sm"
                :style="{
                  height: `${Math.min(series.values[i], 100)}%`,
                  background: series.color,
                }"
                :title="`${label}: ${series.texts[i]}`"
              />
            </div>
          </div>
          <div class="flex h-5 items-end text-ink-gray-6">
            <span
              v-for="(label, i) in block.labels"
              :key="label + i"
              class="flex-1 truncate text-center"
              >{{ label }}</span
            >
          </div>
        </div>
      </div>
    </template>

    <!-- a small table in its card -->
    <FinanceGrid
      v-else-if="block.kind === 'table'"
      class="mt-2"
      :table="block"
      :caption="block.title ?? undefined"
      plain
    />

    <!-- how late the money is: the total, its bands on one bar, then each band -->
    <template v-else-if="block.kind === 'ageing'">
      <p class="mt-1 text-2xl font-bold tabular-nums text-ink-gray-9">
        {{ block.total }}
      </p>
      <div
        class="mt-2 flex h-6 gap-0.5 overflow-hidden rounded bg-surface-gray-2"
        aria-hidden="true"
      >
        <span
          v-for="band in block.bands"
          :key="band.label"
          :style="{ width: `${band.share}%`, background: band.color }"
        />
      </div>
      <table class="mt-3 w-full text-[13px] tabular-nums">
        <thead>
          <tr class="text-xs text-ink-gray-6">
            <th scope="col" class="py-1.5 text-left font-normal">
              {{ __("Overdue by") }}
            </th>
            <th scope="col" class="py-1.5 text-right font-normal">
              {{ block.counted }}
            </th>
            <th scope="col" class="py-1.5 text-right font-normal">
              {{ __("Amount") }}
            </th>
            <th scope="col" class="py-1.5 text-right font-normal">
              {{ __("Share") }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="band in block.bands"
            :key="band.label"
            class="border-t border-outline-gray-1"
          >
            <td class="py-2 text-ink-gray-8">
              <span
                class="mr-1.5 inline-block size-2.5 rounded-sm align-[-1px]"
                :style="{ background: band.color }"
                aria-hidden="true"
              />{{ band.label }}
            </td>
            <td class="py-2 text-right text-ink-gray-8">{{ band.count }}</td>
            <td class="py-2 text-right font-semibold text-ink-gray-9">
              {{ band.amount }}
            </td>
            <td class="py-2 text-right text-ink-gray-6">
              {{ band.share_text }}
            </td>
          </tr>
        </tbody>
      </table>
    </template>

    <!-- this month, last month and till date side by side -->
    <table
      v-else-if="block.kind === 'review'"
      class="mt-2 w-full table-fixed text-[13px] tabular-nums"
    >
      <thead>
        <tr class="text-xs text-ink-gray-6">
          <th scope="col" class="w-[34%]">
            <span class="sr-only">{{ __("Figure") }}</span>
          </th>
          <th
            v-for="label in block.labels"
            :key="label"
            scope="col"
            class="truncate py-1.5 text-right font-normal"
          >
            {{ label }}
          </th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="row in block.rows"
          :key="row.label"
          class="border-t border-outline-gray-1"
        >
          <th
            scope="row"
            class="truncate py-2 text-left font-normal text-ink-gray-8"
          >
            {{ row.label }}
          </th>
          <td
            v-for="(key, i) in FIGURES"
            :key="key"
            class="truncate py-2 text-right"
            :class="[
              i === 0 ? 'font-semibold' : '',
              row.tones?.[i] === 'good'
                ? 'text-success'
                : row.tones?.[i] === 'bad'
                ? 'text-danger'
                : i === 0
                ? 'text-ink-gray-9'
                : 'text-ink-gray-7',
            ]"
          >
            {{ row[key] }}
          </td>
        </tr>
      </tbody>
    </table>

    <!-- who to chase and who to pay first -->
    <div
      v-else-if="block.kind === 'follow'"
      class="mt-2 flex flex-col gap-1.5 text-[13px] text-ink-gray-7"
    >
      <p v-for="line in block.lines" :key="line.lead">
        <b class="text-ink-gray-9">{{ line.lead }}</b> {{ line.text }}
      </p>
    </div>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { computed } from "vue";
import FinanceGrid from "./FinanceGrid.vue";
import type { Block } from "./financeReport";

const props = defineProps<{
  block: Block;
  /** the slide's title, for a table without its own */
  caption?: string;
}>();

const FIGURES = ["now", "before", "till"] as const;
const title = computed(() =>
  "title" in props.block ? props.block.title ?? "" : ""
);
</script>
