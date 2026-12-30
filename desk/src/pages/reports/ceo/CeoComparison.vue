<template>
  <ReportSection
    v-if="rows.length"
    :title="__('Against the month before')"
    :note="
      __(
        'Every figure that has one to compare with. The current month is still running.'
      )
    "
  >
    <ReportTable
      :caption="__('Against the month before')"
      :columns="COLUMNS"
      :rows="rows"
      :row-key="(row) => `${row.department}-${row.card.key}`"
      min-width="560px"
    />
  </ReportSection>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { computed } from "vue";
import ReportSection from "../project/ReportSection.vue";
import ReportTable, { type ReportColumn } from "../project/ReportTable.vue";
import type { CeoCard, CeoPart } from "./ceoReport";

const props = defineProps<{ parts: { label: string; data?: CeoPart }[] }>();

interface Row {
  department: string;
  card: CeoCard;
}
const COLUMNS: ReportColumn<Row>[] = [
  {
    key: "figure",
    label: __("Figure"),
    value: (row) => row.card.label,
    text: (row) => row.card.label,
  },
  {
    key: "department",
    label: __("Department"),
    value: (row) => row.department,
    text: (row) => row.department,
  },
  {
    key: "now",
    label: __("Month"),
    right: true,
    value: (row) => row.card.now,
    text: (row) => row.card.value,
  },
  {
    key: "before",
    label: __("Month before"),
    right: true,
    value: (row) => row.card.before,
    text: (row) => row.card.before_text ?? "—",
  },
  {
    key: "change",
    label: __("Change"),
    right: true,
    value: (row) => changePct(row.card),
    text: (row) => changeText(row.card),
  },
];

const rows = computed<Row[]>(() =>
  props.parts.flatMap(({ label, data }) =>
    (data?.cards ?? [])
      .filter((card) => card.delta != null)
      .map((card) => ({ department: label, card }))
  )
);

/** null when last month was nothing: there is no share of it to give. */
function changePct({ delta, before }: CeoCard) {
  return before ? Math.round(((delta ?? 0) / Math.abs(before)) * 100) : null;
}

function changeText(card: CeoCard) {
  if (!card.delta) return __("Same");
  // a share moves by points: 23% to 9% is 14 points down, not 61%
  if (card.value.endsWith("%"))
    return `${card.delta > 0 ? "↑" : "↓"} ${__(
      "{0} pts",
      String(Math.abs(card.delta))
    )}`;
  const pct = changePct(card);
  const way = card.delta > 0 ? "↑" : "↓";
  return `${way} ${pct === null ? __("from 0") : `${Math.abs(pct)}%`}`;
}
</script>
