<template>
  <!-- the lead's customer on the ERP site, or making it once the proposal has gone
       (docs/leads.md, Create customer) -->
  <section
    class="rounded-xl border border-outline-gray-2 bg-surface-base p-4"
    :aria-labelledby="titleId"
  >
    <h2 :id="titleId" class="mb-2 text-base font-semibold text-ink-gray-9">
      {{ __("Customer") }}
    </h2>
    <template v-if="customer">
      <RouterLink
        v-if="customer.hub_customer && opensCustomers"
        :to="{ name: 'Customer', params: { id: customer.hub_customer } }"
        class="break-words rounded text-base-medium text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
        >{{ customer.customer_name }}</RouterLink
      >
      <p v-else class="break-words text-base-medium text-ink-gray-9">
        {{ customer.customer_name }}
      </p>
      <dl
        class="mt-2 grid grid-cols-[6.5rem_minmax(0,1fr)] gap-x-3 gap-y-2 text-sm"
      >
        <template v-for="field in fields" :key="field.label">
          <dt class="text-ink-gray-6">{{ field.label }}</dt>
          <dd
            class="min-w-0 break-words text-ink-gray-8"
            :class="field.mono ? 'font-mono tabular-nums' : ''"
          >
            {{ field.value }}
          </dd>
        </template>
      </dl>
      <a
        v-if="customer.url"
        :href="customer.url"
        target="_blank"
        rel="noopener"
        class="mt-3 inline-flex items-center gap-1 rounded text-sm text-ink-gray-7 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
      >
        {{ __("Open on the ERP site") }}
        <LucideExternalLink class="size-3 shrink-0" aria-hidden="true" />
      </a>
    </template>
    <template v-else>
      <p class="mb-3 text-p-sm text-ink-gray-6">
        {{
          __(
            "The proposal has been sent. You can now make this lead a customer."
          )
        }}
      </p>
      <Button :label="__('Create customer')" @click="ask">
        <template #prefix>
          <LucideBuilding2 class="size-4" aria-hidden="true" />
        </template>
      </Button>
    </template>

    <Dialog
      :open="open"
      size="md"
      :title="existing ? __('Already a customer') : __('Create customer?')"
      @update:open="(value: boolean) => !value && close()"
    >
      <div class="flex flex-col gap-4">
        <p class="break-words text-p-sm text-ink-gray-7">
          {{
            existing
              ? __(
                  "The ERP site already has a customer named {0}. Link this lead to it if it is the same client. If it isn't, change the lead's company name first.",
                  existing.customer_name
                )
              : __(
                  "{0} becomes a customer on the ERP site and here, with this lead's details, and the lead is linked to it.",
                  client
                )
          }}
        </p>
        <ErrorMessage v-if="error" :message="error" role="alert" />
      </div>
      <template #actions>
        <div class="flex justify-end gap-2">
          <Button
            :label="__('Cancel')"
            :disabled="create.loading"
            @click="close"
          />
          <Button
            variant="solid"
            :label="existing ? __('Link to customer') : __('Create customer')"
            :loading="create.loading"
            @click="submit"
          />
        </div>
      </template>
    </Dialog>
  </section>
</template>

<script setup lang="ts">
import { routeOpen, routeTicked } from "@/components/layouts/companyFeatures";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  createResource,
  dayjs,
  Dialog,
  ErrorMessage,
  toast,
} from "frappe-ui";
import { computed, ref, useId } from "vue";
import { RouterLink } from "vue-router";
import LucideBuilding2 from "~icons/lucide/building-2";
import LucideExternalLink from "~icons/lucide/external-link";
import type { LeadCustomer } from "./leads";

const props = defineProps<{
  leadId: string;
  /** the name the customer gets: the lead's company, else its person */
  client: string;
  customer?: LeadCustomer | null;
}>();
const emit = defineEmits<{ changed: [] }>();

const titleId = useId();
const authStore = useAuthStore();

/** The router keeps some departments off the Customers pages (docs/departments.md): they
 * read the customer here, with no link that would send them away. */
const opensCustomers = computed(() => {
  const permissions = authStore.companyPermissions;
  return (
    routeOpen(permissions, "Customer") &&
    (routeTicked(permissions, "Customer") ||
      !(
        authStore.isSalesEmployee ||
        authStore.isContentTeam ||
        authStore.isDmEmployee
      ))
  );
});

const fields = computed(() => {
  const c = props.customer;
  if (!c) return [];
  return [
    {
      label: __("Customer ID"),
      value: c.name === c.customer_name ? "" : c.name,
      mono: true,
    },
    { label: __("Type"), value: c.customer_type },
    { label: __("Group"), value: c.customer_group },
    { label: __("Territory"), value: c.territory },
    { label: __("Email"), value: c.email_id, mono: true },
    { label: __("Mobile"), value: c.mobile_no, mono: true },
    {
      label: __("Customer since"),
      value: c.creation ? dayjs(c.creation).format("D MMM YYYY") : "",
    },
  ].filter((field) => field.value);
});

const open = ref(false);
const error = ref("");
/** the customer that already has the client's name, to confirm linking to it */
const existing = ref<LeadCustomer | null>(null);

function ask() {
  error.value = "";
  existing.value = null;
  open.value = true;
}

function close() {
  if (!create.loading) open.value = false;
}

const create = createResource({
  url: "helpdesk.api.leads.create_lead_customer",
  method: "POST",
  onSuccess(result: { customer?: LeadCustomer; existing?: LeadCustomer }) {
    if (result.existing) {
      existing.value = result.existing;
      return;
    }
    toast.success(
      existing.value ? __("Linked to the customer") : __("Customer created")
    );
    open.value = false;
    emit("changed");
  },
  onError(e: unknown) {
    error.value = errorText(e, __("Couldn't create the customer. Try again."));
  },
});

function submit() {
  if (create.loading) return;
  error.value = "";
  create.submit({ name: props.leadId, link_existing: existing.value ? 1 : 0 });
}
</script>
