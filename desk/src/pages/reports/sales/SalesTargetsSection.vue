<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("Sales targets") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          personName
            ? __(
                "Targets set for {0} this month, against what they reached. Red is behind the month's pace.",
                personName
              )
            : __(
                "Each person's targets for the month against what they reached. Red is behind the month's pace."
              )
        }}
      </p>
    </div>
    <p
      v-if="error"
      class="rounded-xl bg-warning-soft px-4 py-3 text-p-sm text-warning"
    >
      {{ error }}
    </p>
    <p
      v-else-if="!people?.length"
      class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-14 text-center text-p-sm text-ink-gray-6"
    >
      {{
        personName
          ? __("No targets were set for {0} this month.", personName)
          : __("Nobody has targets for this month.")
      }}
    </p>
    <div v-else class="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
      <div
        v-for="person in people"
        :key="person.user"
        class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
      >
        <div class="flex items-center gap-2.5">
          <PersonAvatar :name="person.full_name" size="md" />
          <h3 class="flex-1 truncate text-sm font-semibold text-ink-gray-9">
            {{ person.full_name }}
          </h3>
          <span
            v-if="reachedCount(person)"
            class="rounded-full bg-success-soft px-2 py-0.5 text-xs font-semibold text-success"
          >
            {{ __("{0} reached", String(reachedCount(person))) }}
          </span>
        </div>
        <p
          v-if="person.assigned_by_name"
          class="-mt-1.5 text-p-xs text-ink-gray-6"
        >
          {{ __("Set by {0}", person.assigned_by_name) }}
        </p>
        <p v-if="person.reason" class="text-p-sm text-ink-gray-6">
          {{ person.reason }}
        </p>
        <ul class="flex flex-col gap-2.5">
          <li v-for="row in person.criteria" :key="row.criterion">
            <span class="flex items-baseline justify-between gap-2 text-sm">
              <span class="truncate text-ink-gray-7">{{ row.criterion }}</span>
              <span class="shrink-0 font-mono tabular-nums text-ink-gray-9">
                {{ figure(row) }}
              </span>
            </span>
            <span
              class="mt-1 block h-2 overflow-hidden rounded-full bg-surface-gray-2"
              aria-hidden="true"
            >
              <span
                class="block h-full rounded-full"
                :class="FILL[tone(row)]"
                :style="{ width: `${Math.min(fill(row), 100)}%` }"
              />
            </span>
          </li>
        </ul>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { FILL, type Tone } from "@/components/tone";
import { __ } from "@/translation";
import { useId } from "vue";
import { moneyText, type PersonTargets, type TargetRow } from "./salesReport";

const props = defineProps<{
  people: PersonTargets[] | null;
  currency: string;
  error?: string;
  /** the one salesperson the report is about, by name */
  personName?: string;
}>();
const headingId = useId();

function amount(value: number | string | null, row: TargetRow) {
  if (value == null || value === "") return "—";
  if (row.value_type === "Amount")
    return moneyText(Number(value), props.currency);
  if (row.value_type === "Percent") return `${Number(value)}%`;
  return Number(value).toLocaleString();
}

function figure(row: TargetRow) {
  if (row.value_type === "Text") return row.kpi_status || __("Not done yet");
  const text = `${amount(row.achieved, row)} / ${amount(row.target, row)}`;
  return row.percent == null ? text : `${text} · ${row.percent}%`;
}

function fill(row: TargetRow) {
  if (row.value_type === "Text") return row.kpi_status ? 100 : 0;
  return row.percent ?? 0;
}

function tone(row: TargetRow): Tone {
  if (fill(row) >= 100) return "success";
  return row.behind ? "danger" : "info";
}

const reachedCount = (person: PersonTargets) =>
  person.criteria.filter(
    (c) => c.value_type !== "Text" && (c.percent ?? 0) >= 100
  ).length;
</script>
