<template>
  <!-- one invoice of the lead, read with the lead (TBO Smart hub-leads-api.md §2.8.1) -->
  <Dialog
    :open="open"
    :title="invoice ? __('Invoice {0}', invoice.name) : ''"
    size="xl"
    @update:open="(value: boolean) => emit('update:open', value)"
  >
    <div v-if="invoice" class="flex flex-col gap-5">
      <div class="flex flex-wrap items-center gap-2 text-sm text-ink-gray-6">
        <TaskyBadge :label="look.label" :tone="look.tone" :icon="look.icon" />
        <span v-if="invoice.customer" class="text-ink-gray-8">{{
          invoice.customer
        }}</span>
        <span class="tabular-nums">
          {{
            __("Posted {0}", dayjs(invoice.posting_date).format("D MMM YYYY"))
          }}
          <template v-if="invoice.due_date">
            ·
            <span :class="invoice.overdue ? 'text-danger' : ''">{{
              __("due {0}", dayjs(invoice.due_date).format("D MMM YYYY"))
            }}</span>
          </template>
        </span>
      </div>

      <dl class="grid grid-cols-3 gap-4">
        <div
          v-for="figure in figures"
          :key="figure.label"
          class="flex min-w-0 flex-col gap-0.5"
        >
          <dt class="text-xs text-ink-gray-6">{{ figure.label }}</dt>
          <dd
            class="truncate font-mono text-lg tabular-nums"
            :class="figure.alert ? 'text-danger' : 'text-ink-gray-9'"
          >
            {{ money(figure.value, currency) }}
          </dd>
        </div>
      </dl>

      <section :aria-labelledby="`${baseId}-items`">
        <h3
          :id="`${baseId}-items`"
          class="mb-2 text-sm font-medium text-ink-gray-8"
        >
          {{ __("What was billed") }}
        </h3>
        <p v-if="!invoice.items?.length" class="text-p-sm text-ink-gray-6">
          {{ __("The ERP site didn't send the invoice's lines.") }}
        </p>
        <div
          v-else
          class="overflow-x-auto rounded-lg border border-outline-gray-2"
        >
          <table class="w-full text-sm">
            <thead class="bg-surface-gray-1 text-xs text-ink-gray-6">
              <tr>
                <th scope="col" class="px-3 py-2 text-left font-medium">
                  {{ __("Item") }}
                </th>
                <th scope="col" class="px-3 py-2 text-right font-medium">
                  {{ __("Qty") }}
                </th>
                <th scope="col" class="px-3 py-2 text-right font-medium">
                  {{ __("Rate") }}
                </th>
                <th scope="col" class="px-3 py-2 text-right font-medium">
                  {{ __("Amount") }}
                </th>
              </tr>
            </thead>
            <tbody class="divide-y divide-outline-gray-2">
              <tr v-for="(item, i) in invoice.items" :key="i">
                <td class="px-3 py-2 text-ink-gray-8">
                  {{ item.item_name || item.item_code }}
                </td>
                <td
                  class="whitespace-nowrap px-3 py-2 text-right font-mono tabular-nums text-ink-gray-8"
                >
                  {{ item.qty }} {{ item.uom || "" }}
                </td>
                <td
                  class="whitespace-nowrap px-3 py-2 text-right font-mono tabular-nums text-ink-gray-8"
                >
                  {{ money(item.rate, currency) }}
                </td>
                <td
                  class="whitespace-nowrap px-3 py-2 text-right font-mono tabular-nums text-ink-gray-9"
                >
                  {{ money(item.amount, currency) }}
                </td>
              </tr>
            </tbody>
            <tfoot class="border-t border-outline-gray-2 text-ink-gray-7">
              <tr v-if="invoice.taxes">
                <th scope="row" colspan="3" class="px-3 py-1.5 text-right">
                  {{ __("Taxes") }}
                </th>
                <td
                  class="px-3 py-1.5 text-right font-mono tabular-nums text-ink-gray-8"
                >
                  {{ money(invoice.taxes, currency) }}
                </td>
              </tr>
              <tr>
                <th
                  scope="row"
                  colspan="3"
                  class="px-3 py-1.5 text-right font-medium text-ink-gray-9"
                >
                  {{ __("Invoice total") }}
                </th>
                <td
                  class="px-3 py-1.5 text-right font-mono tabular-nums text-ink-gray-9"
                >
                  {{ money(invoice.grand_total ?? invoice.amount, currency) }}
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
        <p
          v-if="
            invoice.grand_total &&
            Math.abs(invoice.grand_total - invoice.amount) > 1
          "
          class="mt-2 text-p-xs text-ink-gray-6"
        >
          {{
            __(
              "This invoice also bills other orders; {0} of it is this lead's.",
              money(invoice.amount, currency)
            )
          }}
        </p>
      </section>

      <section :aria-labelledby="`${baseId}-payments`">
        <h3
          :id="`${baseId}-payments`"
          class="mb-2 text-sm font-medium text-ink-gray-8"
        >
          {{ __("Payments received") }}
        </h3>
        <p v-if="!invoice.payments?.length" class="text-p-sm text-ink-gray-6">
          {{ __("Nothing received on this invoice yet.") }}
        </p>
        <ul
          v-else
          role="list"
          class="divide-y divide-outline-gray-2 rounded-lg border border-outline-gray-2"
        >
          <li
            v-for="payment in invoice.payments"
            :key="payment.entry"
            class="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2"
          >
            <div class="flex min-w-0 flex-1 flex-col gap-0.5">
              <span class="text-sm tabular-nums text-ink-gray-8">
                {{ dayjs(payment.posting_date).format("D MMM YYYY") }}
                <template v-if="payment.mode"> · {{ payment.mode }}</template>
              </span>
              <span class="truncate text-xs text-ink-gray-6">
                <span class="font-mono">{{ payment.entry }}</span>
                <template v-if="payment.reference_no">
                  · {{ __("Ref {0}", payment.reference_no) }}</template
                >
                <template v-if="payment.advance">
                  · {{ __("Advance, set against this invoice") }}</template
                >
              </span>
            </div>
            <span class="font-mono text-sm tabular-nums text-ink-gray-9">{{
              money(payment.amount, currency)
            }}</span>
          </li>
        </ul>
      </section>
    </div>

    <template #actions>
      <div class="flex justify-end gap-2">
        <!-- staff only: the ERPNext Sales Invoice on the ERP site's desk -->
        <Button
          v-if="invoice"
          :label="__('Open on the ERP site')"
          :link="invoice.url"
        >
          <template #suffix>
            <LucideExternalLink class="size-3.5" aria-hidden="true" />
          </template>
        </Button>
        <Button
          variant="solid"
          :label="__('Close')"
          @click="emit('update:open', false)"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { money, statusLook } from "@/components/invoicing/invoices";
import TaskyBadge from "@/components/TaskyBadge.vue";
import { __ } from "@/translation";
import { Button, dayjs, Dialog } from "frappe-ui";
import { computed, useId } from "vue";
import LucideExternalLink from "~icons/lucide/external-link";
import type { LeadInvoice } from "./leads";

const props = defineProps<{
  open: boolean;
  invoice: LeadInvoice | null;
  currency: string;
}>();
const emit = defineEmits<{ "update:open": [value: boolean] }>();

const baseId = `lead-invoice-${useId()}`;

const look = computed(() => statusLook(props.invoice?.status));

const figures = computed(() => {
  const invoice = props.invoice;
  if (!invoice) return [];
  return [
    { label: __("Amount"), value: invoice.amount },
    { label: __("Received"), value: invoice.amount - invoice.outstanding },
    {
      label: invoice.overdue ? __("Overdue") : __("Outstanding"),
      value: invoice.outstanding,
      alert: invoice.overdue,
    },
  ];
});
</script>
