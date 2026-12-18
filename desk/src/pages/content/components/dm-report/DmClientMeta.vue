<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
      <h3 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("{0} on Instagram and Facebook", customer) }}
      </h3>
      <router-link
        :to="clientReportLink"
        class="rounded text-sm text-brand-ink hover:underline"
      >
        {{ __("Open the Client report") }}
      </router-link>
    </div>

    <div
      v-if="meta.error"
      class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-[13px] text-danger"
      role="alert"
    >
      {{ errorText(meta.error, __("Couldn't load the Meta numbers.")) }}
      <Button size="sm" :label="__('Retry')" @click="meta.reload()" />
    </div>

    <div
      v-else-if="meta.loading && !data"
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

    <div
      v-else-if="data"
      class="flex flex-col gap-4 transition-opacity"
      :class="meta.loading ? 'opacity-60' : ''"
      :aria-busy="meta.loading"
    >
      <MetaAccountNotices
        :accounts="data.accounts"
        :has-social="!!data.social"
        :insights-enabled="data.insights_enabled"
        :no-social-text="
          __(
            'No social media account is connected for this client. Connect Meta from the client\'s project, on its Meta tab.'
          )
        "
      />
      <template v-if="data.social">
        <MetaInsights :social="data.social" :period-label="periodLabel" />
        <MetaDefinitions />
      </template>
    </div>
  </section>
</template>

<script setup lang="ts">
/** The picked client's Meta insights for the month, as the Client report shows them. */
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, dayjs } from "frappe-ui";
import { computed, useId, watch } from "vue";
import { type Account, type Social } from "../../socialReport";
import MetaAccountNotices from "../MetaAccountNotices.vue";
import MetaDefinitions from "../MetaDefinitions.vue";
import MetaInsights from "../MetaInsights.vue";

const props = defineProps<{
  /** "2026-12" */
  month: string;
  customer: string;
}>();

const headingId = useId();

const meta = createResource({
  url: "helpdesk.api.dm_report.get_client_meta",
  makeParams: () => ({ month: props.month, customer: props.customer }),
  auto: true,
});
const data = computed(
  () =>
    meta.data as
      | {
          insights_enabled: boolean;
          accounts: Account[];
          social: Social | null;
        }
      | undefined
);
watch(
  () => [props.month, props.customer],
  () => meta.reload()
);

const first = computed(() => dayjs(`${props.month}-01`));
const last = computed(() => first.value.endOf("month"));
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
