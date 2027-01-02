<template>
  <svg
    viewBox="0 0 160 90"
    preserveAspectRatio="xMidYMid slice"
    class="block size-full"
    aria-hidden="true"
  >
    <rect width="160" height="90" fill="#ffffff" />
    <g v-if="layout === 'cover'">
      <rect width="160" height="90" fill="#173a48" />
      <rect x="12" y="20" width="34" height="3" rx="1.5" fill="#5fd0b3" />
      <rect x="12" y="29" width="86" height="8" rx="2" fill="#ffffff" />
      <rect x="12" y="42" width="60" height="3" rx="1.5" fill="#b8c9d0" />
      <path
        d="M12 62h28v14H12zM46 62h28v14H46zM80 62h28v14H80zM114 62h28v14h-28z"
        fill="#2c5161"
      />
    </g>
    <template v-else>
      <rect x="10" y="9" width="58" height="5" rx="1.5" fill="#0f172a" />
      <rect x="10" y="18" width="84" height="2.5" rx="1.2" fill="#94a3b8" />
    </template>
    <g v-if="layout === 'tiles'">
      <template v-for="y in [27, 46, 65]" :key="y">
        <template v-for="x in [10, 46, 82, 118]" :key="x">
          <rect :x="x" :y="y" width="32" height="15" rx="2" fill="#e6eaee" />
          <rect :x="x + 4" :y="y + 6" width="18" height="4" fill="#17657f" />
        </template>
      </template>
    </g>
    <g v-else-if="layout === 'charts'">
      <g
        v-for="(chart, i) in drawn"
        :key="i"
        :transform="`translate(${10 + i * (width + 6)} 27)`"
      >
        <rect :width="width" height="54" rx="3" fill="#f1f4f7" />
        <g v-if="chart === 'donut'" fill="none" stroke-width="8">
          <circle :cx="width / 2" cy="27" r="16" stroke="#d69e2e" />
          <path :d="`M${width / 2} 11a16 16 0 1 1 -15 22`" stroke="#17657f" />
        </g>
        <path
          v-else-if="chart === 'columns'"
          :d="
            [20, 32, 14, 38, 26]
              .map((h, n) => `M${(width * (n + 1)) / 6} 48v-${h}`)
              .join('')
          "
          stroke="#17657f"
          stroke-width="5"
        />
        <path
          v-else
          :d="
            [0.8, 0.55, 0.4, 0.2]
              .map((share, n) => `M6 ${11 + n * 11}h${(width - 12) * share}`)
              .join('')
          "
          stroke="#17657f"
          stroke-width="5"
        />
      </g>
    </g>
    <g v-else-if="layout === 'table' || layout === 'heat'">
      <rect x="10" y="27" width="140" height="8" fill="#d5dbe2" />
      <path
        v-for="n in 8"
        :key="n"
        :d="`M12 ${35 + n * 5.4}h44m22 0h18m8 0h18m8 0h18`"
        stroke="#94a3b8"
        stroke-width="2.5"
      />
    </g>
    <g v-else-if="layout === 'notes'">
      <template v-for="y in [28, 42, 56, 70]" :key="y">
        <rect x="10" :y="y" width="140" height="10" rx="2" fill="#f1f4f7" />
        <rect x="10" :y="y" width="3" height="10" fill="#17657f" />
        <rect x="18" :y="y + 4" width="96" height="2.5" fill="#94a3b8" />
      </template>
    </g>
    <g v-else-if="layout === 'cards' || layout === 'review'">
      <template v-for="y in [27, 56]" :key="y">
        <template v-for="x in [10, 83]" :key="x">
          <rect :x="x" :y="y" width="67" height="25" rx="2" fill="#eef2f5" />
          <path
            :d="`M${x + 5} ${y + 7}h30`"
            stroke="#17657f"
            stroke-width="3"
          />
          <path
            :d="`M${x + 5} ${y + 14}h54m-54 5h44`"
            stroke="#94a3b8"
            stroke-width="2"
          />
        </template>
      </template>
    </g>
  </svg>
</template>

<script setup lang="ts">
/** A small picture of what kind of page this is, in the PDF's own (light) colours. */
import { computed } from "vue";
import type { PdfPage } from "./reportSections";

const props = defineProps<{
  layout: PdfPage["layout"];
  /** the chart cards side by side, when the server names them */
  charts: string[];
}>();

const drawn = computed(() =>
  props.charts.length ? props.charts : ["donut", "bars"]
);
const width = computed(
  () => (140 - 6 * (drawn.value.length - 1)) / drawn.value.length
);
</script>
