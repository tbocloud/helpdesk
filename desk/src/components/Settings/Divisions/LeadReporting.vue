<template>
  <SettingsSection
    :title="__('Lead reporting')"
    :description="
      __(
        'The copy of the ERP site\'s leads behind the company overview: which lead fields mean what and how its statuses count. Every company is on that one site, split by its ERP company.'
      )
    "
  >
    <div class="flex flex-col gap-4">
      <SettingsList
        :items="reporting.data?.source ? [reporting.data.source] : []"
        :label="__('Lead reporting')"
        :loading="reporting.loading && !reporting.data"
        :empty-icon="LucideDatabase"
        :empty-title="__('Not set up yet')"
        :empty-message="
          reporting.data?.crm_connection.site_url
            ? __(
                'Set it up to count {0}\'s leads per company.',
                reporting.data.crm_connection.site_url
              )
            : __('Set up the connection in Settings → CRM first.')
        "
        row-key="name"
      >
        <template #default="{ item }">
          <SettingsListItem
            :title="item.source_name"
            :subtitle="syncSummary(item, (d) => dayjs(d).fromNow())"
            :muted="!item.enabled"
            @open="emit('open')"
          >
            <template #badges>
              <TaskyBadge v-if="!item.enabled" :label="__('Off')" />
              <TaskyBadge
                v-else-if="item.last_sync_status === 'Failed'"
                tone="danger"
                :icon="LucideCircleAlert"
                :label="__('Can\'t be read')"
              />
            </template>
          </SettingsListItem>
        </template>
      </SettingsList>
      <div v-if="reporting.data && !reporting.data.source">
        <Button
          :label="__('Set up lead reporting')"
          :disabled="!reporting.data.crm_connection.site_url"
          @click="emit('open')"
        />
      </div>
      <p v-if="reporting.error" role="alert" class="text-p-sm text-danger">
        {{ errorText(reporting.error, __("Couldn't load lead reporting.")) }}
      </p>
      <SettingRow
        :label="__('Reporting currency')"
        :description="
          __(
            'The company overview shows money in this currency; each company converts its own at its rate.'
          )
        "
        v-slot="{ id, labelledby }"
      >
        <Link
          :id="id"
          :labelledby="labelledby"
          :model-value="reporting.data?.currency || ''"
          class="w-full sm:w-48"
          doctype="Currency"
          :placeholder="__('Pick a currency')"
          @update:model-value="setCurrency"
        />
      </SettingRow>
    </div>
  </SettingsSection>
</template>

<script setup lang="ts">
import { Link } from "@/components";
import TaskyBadge from "@/components/TaskyBadge.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, call, createResource, dayjs, toast } from "frappe-ui";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideDatabase from "~icons/lucide/database";
import SettingRow from "../SettingRow.vue";
import SettingsList from "../SettingsList.vue";
import SettingsListItem from "../SettingsListItem.vue";
import SettingsSection from "../SettingsSection.vue";
import {
  LEAD_REPORTING_API,
  LEAD_REPORTING_CACHE,
  syncSummary,
  type LeadReportingData,
} from "./leadReporting";

const emit = defineEmits<{ open: [] }>();

const reporting = createResource<LeadReportingData>({
  url: `${LEAD_REPORTING_API}.get_reporting`,
  cache: LEAD_REPORTING_CACHE,
  auto: true,
});

async function setCurrency(currency: string) {
  if (!currency || currency === reporting.data?.currency) return;
  try {
    await call(`${LEAD_REPORTING_API}.set_currency`, { currency });
    toast.success(__("Reporting currency saved"));
    reporting.reload();
  } catch (e) {
    toast.error(errorText(e, __("Couldn't save the currency. Try again.")));
  }
}
</script>
