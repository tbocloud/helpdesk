<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
      <h3 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("Client report: {0}", customer) }}
      </h3>
      <router-link
        :to="clientReportLink"
        class="rounded text-sm text-brand-ink hover:underline"
      >
        {{ __("Open the Client report") }}
      </router-link>
    </div>

    <div
      v-if="client.error"
      class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-[13px] text-danger"
      role="alert"
    >
      {{ errorText(client.error, __("Couldn't load the client's report.")) }}
      <Button size="sm" :label="__('Retry')" @click="client.reload()" />
    </div>

    <div
      v-else-if="client.loading && !data"
      class="grid grid-cols-2 gap-3 lg:grid-cols-4"
      aria-busy="true"
    >
      <div
        v-for="i in 4"
        :key="i"
        class="h-36 animate-pulse rounded-xl bg-surface-gray-3"
      />
      <div
        v-for="i in 2"
        :key="`chart-${i}`"
        class="col-span-2 h-72 animate-pulse rounded-xl bg-surface-gray-3"
      />
    </div>

    <ClientReportBody
      v-else-if="data"
      :report="data.report"
      :insights-enabled="data.insights_enabled"
      :period-label="periodLabel"
      :class="client.loading ? 'opacity-60' : ''"
      :aria-busy="client.loading"
    />
  </section>
</template>

<script setup lang="ts">
/** The picked client's Client report for the period: its highlights, Meta insights and
 * content calendar, as the Client report page shows them. */
import { errorText } from "@/utils";
import { Button, createResource, dayjs } from "frappe-ui";
import { computed, useId, watch } from "vue";
import { type ClientReportData } from "../../socialReport";
import ClientReportBody from "../ClientReportBody.vue";

const props = defineProps<{
  /** the report's period, "YYYY-MM-DD" */
  from: string;
  to: string;
  customer: string;
}>();

const headingId = useId();

const client = createResource({
  url: "helpdesk.api.dm_report.get_client_report",
  makeParams: () => ({
    from_date: props.from,
    to_date: props.to,
    customer: props.customer,
  }),
  auto: true,
});
const data = computed(
  () =>
    client.data as
      | { insights_enabled: boolean; report: ClientReportData }
      | undefined
);
watch(
  () => [props.from, props.to, props.customer],
  () => client.reload()
);

const first = computed(() => dayjs(props.from));
const last = computed(() => dayjs(props.to));
const periodLabel = computed(
  () => `${first.value.format("D MMM")} – ${last.value.format("D MMM YYYY")}`
);
const clientReportLink = computed(() => ({
  name: "ContentClientReport",
  query: {
    customer: props.customer,
    period: "custom",
    from: first.value.format("YYYY-MM-DD"),
    to: last.value.format("YYYY-MM-DD"),
  },
}));
</script>
