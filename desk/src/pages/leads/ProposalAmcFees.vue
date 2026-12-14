<template>
  <!-- the AMC plans' yearly fees, written into the section's text (docs/proposals.md §AMC fees) -->
  <div class="flex flex-col gap-3 rounded-lg bg-surface-gray-1 p-3">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h3 class="text-sm font-medium text-ink-gray-8">
        {{ __("Yearly fees") }}
      </h3>
      <TabButtons
        v-if="table && editable"
        :model-value="mode"
        :options="modeOptions"
        :aria-label="__('How the yearly fees are set')"
        @update:model-value="setMode"
      />
      <span v-else-if="table" class="text-xs text-ink-gray-6">{{
        mode === "percent" ? __("Percentage") : __("Manual pricing")
      }}</span>
    </div>

    <p v-if="!table" class="text-p-sm text-ink-gray-6">
      {{
        __(
          "Add the plan table to the text (“What you get | Basic | Premium”) to set its yearly fees here."
        )
      }}
    </p>

    <template v-else-if="mode === 'percent'">
      <p class="text-p-sm text-ink-gray-6">
        {{
          base === null
            ? __(
                "Price the proposal first: each fee is a share of its total before tax."
              )
            : __(
                "Each fee is a share of the project price before tax, {0}.",
                money(base, currency)
              )
        }}
      </p>
      <ul role="list" class="flex flex-col divide-y divide-outline-gray-1">
        <li
          v-for="row in percentRows"
          :key="row.plan"
          class="flex flex-wrap items-center gap-x-3 gap-y-1 py-2"
        >
          <span class="min-w-0 flex-1 truncate text-sm text-ink-gray-8">{{
            row.plan
          }}</span>
          <span class="flex items-center gap-1.5">
            <FormControl
              class="w-24"
              :model-value="drafts[row.plan] ?? String(row.percent)"
              type="number"
              min="0"
              max="100"
              step="any"
              :disabled="!editable"
              :aria-label="__('{0}: % of the project price', row.plan)"
              :aria-invalid="invalid[row.plan] ? 'true' : undefined"
              @update:model-value="setPercent(row.plan, $event)"
            />
            <span class="text-sm text-ink-gray-6" aria-hidden="true">%</span>
          </span>
          <span class="w-full sm:w-auto sm:min-w-[9rem] sm:text-right">
            <span
              v-if="row.fee !== null"
              class="block font-mono text-sm tabular-nums text-ink-gray-9"
              >{{ money(row.fee, currency, true) }}</span
            >
          </span>
          <p
            v-if="invalid[row.plan]"
            class="w-full text-p-xs text-danger"
            role="alert"
          >
            {{ __("Enter a percentage from 0 to 100.") }}
          </p>
          <p
            v-else-if="row.fee !== null"
            class="w-full text-p-xs text-ink-gray-6"
          >
            {{ amountInWords(row.fee, currency) }}
          </p>
        </li>
      </ul>
    </template>

    <ul v-else role="list" class="flex flex-col divide-y divide-outline-gray-1">
      <li
        v-for="(plan, i) in table.plans"
        :key="plan"
        class="flex flex-wrap items-center gap-x-3 gap-y-1 py-2"
      >
        <span class="min-w-0 flex-1 truncate text-sm text-ink-gray-8">{{
          plan
        }}</span>
        <FormControl
          class="w-36"
          :model-value="feeAmount(table.fees[i] ?? '') ?? ''"
          type="number"
          min="0"
          step="1"
          :disabled="!editable"
          :aria-label="__('{0}: yearly fee in {1}', plan, currency)"
          @update:model-value="setFee(i, $event)"
        />
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
import { money } from "@/components/invoicing/invoices";
import { __ } from "@/translation";
import { FormControl, TabButtons } from "frappe-ui";
import { computed, ref, watch } from "vue";
import {
  amcPercents,
  amcTable,
  amountInWords,
  defaultPercent,
  feeAmount,
  percentNote,
  percentOf,
  withAmcFees,
} from "./amcFees";

const props = defineProps<{
  body: string;
  /** the project price before tax (the quotation's net total); null until it is priced */
  base: number | null;
  currency: string;
  editable: boolean;
}>();
const emit = defineEmits<{ (e: "update:body", value: string): void }>();

type Mode = "percent" | "manual";
const modeOptions = [
  { label: __("Percentage"), value: "percent" },
  { label: __("Manual pricing"), value: "manual" },
];

const table = computed(() => amcTable(props.body));
const percents = computed(() => amcPercents(props.body));
/** Percentage picked before the proposal had a price, so nothing could be written yet. */
const pickedPercent = ref(false);
const mode = computed<Mode>(() =>
  Object.keys(percents.value).length || pickedPercent.value
    ? "percent"
    : "manual"
);

/** what is typed in each percentage box, so "22." stays while typing 22.5 */
const drafts = ref<Record<string, string>>({});
const invalid = ref<Record<string, boolean>>({});

function percentFor(plan: string) {
  return percents.value[plan] ?? defaultPercent(plan);
}

const percentRows = computed(() =>
  (table.value?.plans ?? []).map((plan) => {
    const percent = percentFor(plan);
    return {
      plan,
      percent,
      fee: props.base === null ? null : percentOf(props.base, percent),
    };
  })
);

function write(body: string) {
  if (props.editable && body !== props.body) emit("update:body", body);
}

/** The fee row and a line a plan ("Basic: 15% of the project price before tax, …"). */
function writePercents(chosen: Record<string, number>) {
  const plans = table.value?.plans;
  const base = props.base;
  if (!plans || base === null) return;
  const rows = plans.map((plan) => {
    const percent = chosen[plan] ?? percentFor(plan);
    const amount = percentOf(base, percent);
    return { plan, percent, amount, fee: money(amount, props.currency, true) };
  });
  write(
    withAmcFees(
      props.body,
      rows.map((r) => r.fee),
      rows.map((r) =>
        percentNote(
          r.plan,
          r.percent,
          r.fee,
          amountInWords(r.amount, props.currency)
        )
      )
    )
  );
}

function current() {
  return Object.fromEntries(
    (table.value?.plans ?? []).map((p) => [p, percentFor(p)])
  );
}

function setMode(value: unknown) {
  drafts.value = {};
  invalid.value = {};
  pickedPercent.value = value === "percent";
  if (value === "percent") return writePercents(current());
  // the fees stay as they were worked out, now typed by hand
  if (table.value) write(withAmcFees(props.body, table.value.fees, []));
}

function setPercent(plan: string, value: string | number | null) {
  const text = String(value ?? "").trim();
  drafts.value = { ...drafts.value, [plan]: text };
  const percent = Number(text);
  const ok =
    text !== "" && Number.isFinite(percent) && percent >= 0 && percent <= 100;
  invalid.value = { ...invalid.value, [plan]: !ok };
  if (ok) writePercents({ ...current(), [plan]: percent });
}

function setFee(i: number, value: string | number | null) {
  if (!table.value) return;
  const fees = [...table.value.fees];
  fees[i] =
    value === "" || value === null
      ? ""
      : money(Math.max(Number(value) || 0, 0), props.currency, true);
  write(withAmcFees(props.body, fees, []));
}

// a repriced proposal moves its percentage fees with it (Save, then Save again for the text),
// and one picked as a percentage before it had a price gets its fees once it has one
watch(
  () => props.base,
  () => {
    if (mode.value === "percent") writePercents(current());
  },
  { immediate: true }
);
</script>
