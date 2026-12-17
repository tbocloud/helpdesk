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

    <template v-else>
      <!-- GST on the fees, at the rate the proposal's price charges -->
      <div
        class="flex items-start justify-between gap-3 rounded-md border border-outline-gray-2 bg-surface-base px-3 py-2"
      >
        <div class="min-w-0">
          <p :id="gstLabelId" class="text-sm text-ink-gray-8">
            {{
              taxRate
                ? __("Include GST ({0}%)", String(taxRate))
                : __("Include GST")
            }}
          </p>
          <p class="text-p-xs text-ink-gray-6">
            {{
              taxRate
                ? __(
                    "The client sees each fee with GST added, at the rate of the proposal's price."
                  )
                : includeGst
                ? __(
                    "The price has no GST now, so the fees can't be worked out again. Price it with GST, or switch this off."
                  )
                : __("Price the proposal with GST first.")
            }}
          </p>
        </div>
        <Switch
          :model-value="includeGst"
          :disabled="!editable || (!taxRate && !includeGst)"
          :aria-labelledby="gstLabelId"
          @update:model-value="setGst"
        />
      </div>

      <template v-if="mode === 'percent'">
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
                >{{ money(row.shown ?? row.fee, currency, true) }}</span
              >
              <span
                v-if="row.fee !== null && row.shown !== null"
                class="block text-p-xs text-ink-gray-6"
                >{{
                  __(
                    "{0} + GST {1}",
                    money(row.fee, currency, true),
                    money(row.shown - row.fee, currency, true)
                  )
                }}</span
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
              {{ amountInWords(row.shown ?? row.fee, currency) }}
            </p>
          </li>
        </ul>
      </template>

      <template v-else>
        <p v-if="includeGst && taxRate" class="text-p-sm text-ink-gray-6">
          {{ __("Type each fee before GST; the client sees it with GST.") }}
        </p>
        <ul role="list" class="flex flex-col divide-y divide-outline-gray-1">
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
              :model-value="manualFees[i] ?? ''"
              type="number"
              min="0"
              step="1"
              :disabled="!editable"
              :aria-label="
                __('{0}: yearly fee before GST in {1}', plan, currency)
              "
              @update:model-value="setFee(i, $event)"
            />
            <span
              v-if="includeGst && taxRate && manualFees[i] !== null"
              class="w-full text-p-xs text-ink-gray-6 sm:w-auto sm:min-w-[9rem] sm:text-right"
              >{{
                __(
                  "{0} with GST",
                  money(
                    withGstAmount(manualFees[i] ?? 0, taxRate),
                    currency,
                    true
                  )
                )
              }}</span
            >
          </li>
        </ul>
      </template>
    </template>
  </div>
</template>

<script setup lang="ts">
import { money } from "@/components/invoicing/invoices";
import { __ } from "@/translation";
import { FormControl, Switch, TabButtons } from "frappe-ui";
import { computed, ref, useId, watch } from "vue";
import {
  amcPercents,
  amcTable,
  amountInWords,
  beforeGstAmount,
  defaultPercent,
  feeAmount,
  feeCell,
  feesIncludeGst,
  percentNote,
  percentOf,
  withAmcFees,
  withGstAmount,
} from "./amcFees";

const props = defineProps<{
  body: string;
  /** the project price before tax (the quotation's net total); null until it is priced */
  base: number | null;
  /** the GST % the price charges (its taxes over its net total); null when it has none */
  taxRate: number | null;
  currency: string;
  editable: boolean;
}>();
const emit = defineEmits<{ (e: "update:body", value: string): void }>();

type Mode = "percent" | "manual";
const modeOptions = [
  { label: __("Percentage"), value: "percent" },
  { label: __("Manual pricing"), value: "manual" },
];
const gstLabelId = useId();

const table = computed(() => amcTable(props.body));
const percents = computed(() => amcPercents(props.body));
/** Percentage picked before the proposal had a price, so nothing could be written yet. */
const pickedPercent = ref(false);
const mode = computed<Mode>(() =>
  Object.keys(percents.value).length || pickedPercent.value
    ? "percent"
    : "manual"
);
/** GST switched on before any fee was written. */
const pickedGst = ref(false);
const includeGst = computed(
  () => feesIncludeGst(table.value) || pickedGst.value
);

/** what is typed in each percentage box, so "22." stays while typing 22.5 */
const drafts = ref<Record<string, string>>({});
const invalid = ref<Record<string, boolean>>({});

function percentFor(plan: string) {
  return percents.value[plan] ?? defaultPercent(plan);
}

/** with GST at the price's rate, when the fees include it */
function shownAmount(amount: number, gst = includeGst.value) {
  return gst && props.taxRate ? withGstAmount(amount, props.taxRate) : null;
}

const percentRows = computed(() =>
  (table.value?.plans ?? []).map((plan) => {
    const percent = percentFor(plan);
    const fee = props.base === null ? null : percentOf(props.base, percent);
    return {
      plan,
      percent,
      fee,
      shown: fee === null ? null : shownAmount(fee),
    };
  })
);

/**
 * Each plan's fee before GST, as the manual boxes show it: a fee cell that includes GST is
 * worked back at `rate` (the rate it was written at).
 */
function feesBeforeGst(rate = props.taxRate): (number | null)[] {
  const t = table.value;
  if (!t) return [];
  const gst = feesIncludeGst(t);
  return t.fees.map((cell) => {
    const amount = feeAmount(cell);
    if (amount === null) return null;
    return gst && rate ? beforeGstAmount(amount, rate) : amount;
  });
}
const manualFees = computed(() => feesBeforeGst());

function write(body: string) {
  if (props.editable && body !== props.body) emit("update:body", body);
}

/** The fee row and a line a plan ("Basic: 15% of the project price before tax, …"). */
function writePercents(chosen: Record<string, number>, gst = includeGst.value) {
  const plans = table.value?.plans;
  const base = props.base;
  if (!plans || base === null) return;
  const cur = props.currency;
  const rows = plans.map((plan) => {
    const percent = chosen[plan] ?? percentFor(plan);
    const amount = percentOf(base, percent);
    return { plan, percent, amount, shown: shownAmount(amount, gst) };
  });
  write(
    withAmcFees(
      props.body,
      rows.map((r) =>
        feeCell(money(r.shown ?? r.amount, cur, true), r.shown !== null)
      ),
      rows.map((r) =>
        percentNote(
          r.plan,
          r.percent,
          money(r.amount, cur, true),
          amountInWords(r.shown ?? r.amount, cur),
          r.shown === null
            ? undefined
            : {
                tax: money(r.shown - r.amount, cur, true),
                total: money(r.shown, cur, true),
              }
        )
      )
    )
  );
}

/** The manual fees (before GST) as cells, with GST when it is on. */
function writeManual(fees: (number | null)[], gst = includeGst.value) {
  if (!table.value) return;
  const cells = table.value.plans.map((_, i) => {
    const amount = fees[i];
    if (amount === null || amount === undefined) return "";
    const shown = shownAmount(amount, gst);
    return feeCell(
      money(shown ?? amount, props.currency, true),
      shown !== null
    );
  });
  write(withAmcFees(props.body, cells, []));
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
  writeManual(manualFees.value);
}

function setGst(value: boolean) {
  pickedGst.value = value;
  if (mode.value === "percent") return writePercents(current(), value);
  // the fees before GST stay; only what the client sees changes
  writeManual(manualFees.value, value);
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
  const fees = [...manualFees.value];
  fees[i] =
    value === "" || value === null ? null : Math.max(Number(value) || 0, 0);
  writeManual(fees);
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

// a new GST rate on the price: the fees with GST follow it
watch(
  () => props.taxRate,
  (rate, before) => {
    if (!includeGst.value || !rate || rate === before) return;
    if (mode.value === "percent") return writePercents(current());
    // the manual fees were written with the old rate
    writeManual(feesBeforeGst(before ?? rate));
  }
);
</script>
