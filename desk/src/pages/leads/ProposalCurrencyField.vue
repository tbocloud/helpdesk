<template>
  <!-- the currency the proposal is priced in; its prices are converted when it changes
       (docs/proposals.md, Currency) -->
  <div class="flex flex-col gap-1.5">
    <FormControl
      class="sm:max-w-64"
      :model-value="currency"
      type="select"
      :label="__('Currency')"
      :options="choices"
      :disabled="loading"
      @update:model-value="pick"
    />
    <p v-if="error" class="text-p-sm text-danger" role="alert">
      {{ error }}
    </p>
    <p v-else-if="loading" class="text-p-xs text-ink-gray-6" role="status">
      {{ __("Getting the exchange rate…") }}
    </p>
    <p v-else-if="currency !== home" class="text-p-xs text-ink-gray-6">
      {{
        __(
          "1 {0} = {1}, fixed on this proposal. For a client abroad, check whether {2} applies: change it in the quotation's pricing.",
          currency,
          rateText,
          taxName
        )
      }}
    </p>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { call, FormControl } from "frappe-ui";
import { computed, ref } from "vue";
import {
  useTaxName,
  type CurrencyChange,
  type ProposalCurrency,
} from "./proposals";

const props = defineProps<{
  currency: string;
  /** the company currency one unit of it is worth */
  rate: number;
  /** the ERP company's currency, which list prices are kept in */
  home: string;
  currencies: ProposalCurrency[];
}>();
const emit = defineEmits<{ (e: "change", value: CurrencyChange): void }>();
const taxName = useTaxName();

const loading = ref(false);
const error = ref("");

const choices = computed(() =>
  props.currencies.map((c) => ({
    label: c.symbol && c.symbol !== c.name ? `${c.name} (${c.symbol})` : c.name,
    value: c.name,
  }))
);

/** A weak currency's rate is below 1, so it keeps more decimals than money does. */
const rateText = computed(
  () =>
    `${props.home} ${props.rate.toLocaleString(undefined, {
      maximumSignificantDigits: 6,
    })}`
);

async function pick(value: string) {
  if (!value || value === props.currency || loading.value) return;
  error.value = "";
  let rate = 1;
  if (value !== props.home) {
    loading.value = true;
    try {
      const found = await call("helpdesk.api.proposals.get_exchange_rate", {
        currency: value,
      });
      rate = Number(found?.exchange_rate) || 0;
    } catch (e) {
      error.value = errorText(e, __("Couldn't get the exchange rate."));
      return;
    } finally {
      loading.value = false;
    }
    if (!rate) {
      error.value = __("There is no exchange rate for {0}.", value);
      return;
    }
  }
  emit("change", { currency: value, rate, factor: props.rate / rate });
}
</script>
