<template>
  <SettingsLayoutBase
    :title="__('Lead ads')"
    :description="
      __(
        'Every lead from a lead form on a connected Facebook Page becomes a lead on the ERP site, with the answers as its first note.'
      )
    "
    :dirty="isDirty"
    :saving="save.loading"
    :loading="!form && !settings.error"
    :error="settings.error"
    @retry="settings.reload()"
    @save="save.submit()"
  >
    <template v-if="form" #header-actions>
      <Switch v-model="form.leads_enabled" :label="__('Enabled')" />
    </template>
    <template #content>
      <div v-if="form">
        <p
          v-if="!data?.meta_enabled"
          role="status"
          class="mb-4 flex items-start gap-2 rounded-lg border border-outline-gray-2 bg-surface-gray-1 p-3 text-p-sm text-ink-gray-7"
        >
          <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {{
            __(
              "Lead ads use the Meta app in Settings → Meta. Turn Meta on there first."
            )
          }}
        </p>

        <SettingsSection
          :title="__('Where the leads go')"
          :description="
            __(
              'A number or email that is already on a lead adds a note to that lead instead of a second lead. A project in a division sends its leads to that division\'s ERP site.'
            )
          "
        >
          <SettingRow
            v-slot="{ id, labelledby }"
            :label="__('Create leads as')"
            :description="
              __(
                'The ERP site records the leads as made by this person. They need a sales role there.'
              )
            "
          >
            <Link
              :id="id"
              :labelledby="labelledby"
              v-model="form.lead_user"
              doctype="User"
              :filters="{ enabled: 1, user_type: 'System User' }"
              class="w-full sm:w-56"
              :placeholder="__('Pick a person')"
            />
          </SettingRow>
          <ErrorMessage v-if="fieldError" role="alert" :message="fieldError" />
          <FormControl
            v-model="form.lead_department"
            :label="__('Default lead department')"
            :description="
              __(
                'The default lead department on the ERP site, by name. Each project can pick its own on its Meta page. The department\'s assignment rule picks the owner. Blank: none.'
              )
            "
          />
          <FormControl
            v-model="form.lead_source"
            :label="__('Lead source')"
            :description="__('Must be one of the ERP site\'s Lead Sources.')"
            placeholder="Meta Lead Ads"
          />
        </SettingsSection>

        <SettingsSection
          :title="__('Webhook')"
          :description="
            __(
              'In the Meta app: Webhooks → Page → Subscribe to this object with this callback URL and verify token, then subscribe to the leadgen field.'
            )
          "
        >
          <div
            v-for="row in webhookRows"
            :key="row.label"
            class="flex flex-col gap-1.5"
          >
            <span class="text-sm text-ink-gray-6">{{ row.label }}</span>
            <div class="flex flex-wrap items-center gap-2">
              <code
                :aria-label="row.label"
                class="min-w-0 flex-1 break-all rounded border border-outline-gray-2 bg-surface-gray-1 px-2 py-1.5 font-mono text-sm text-ink-gray-8"
              >
                {{ row.value }}
              </code>
              <Button
                :label="__('Copy')"
                :aria-label="__('Copy {0}', row.label)"
                @click="copyToClipboard(row.value, row.copied)"
              >
                <template #prefix>
                  <LucideCopy class="size-4" aria-hidden="true" />
                </template>
              </Button>
            </div>
          </div>
        </SettingsSection>

        <SettingsSection :title="__('What the app needs from Meta')">
          <ol
            class="flex list-decimal flex-col gap-1 ps-5 text-p-sm text-ink-gray-7"
          >
            <li>
              {{
                __(
                  "App Review for leads_retrieval, pages_manage_metadata and pages_manage_ads. Until it passes, only the app's testers and developers can connect for lead ads."
                )
              }}
            </li>
            <li>
              {{
                __(
                  "Clients already connected connect again from their project to allow them; the hub then subscribes their Page."
                )
              }}
            </li>
            <li>
              {{
                __(
                  "A client who limits lead access in Meta Business Settings → Leads Access must allow this app there."
                )
              }}
            </li>
          </ol>
        </SettingsSection>

        <SettingsSection
          v-if="data?.settings.leads_enabled"
          :title="__('Recent leads')"
        >
          <MetaRecentLeads />
        </SettingsSection>
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import { Link } from "@/components";
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { __ } from "@/translation";
import { copyToClipboard } from "@/utils";
import {
  Button,
  createResource,
  ErrorMessage,
  FormControl,
  Switch,
  toast,
} from "frappe-ui";
import { computed, ref } from "vue";
import LucideCopy from "~icons/lucide/copy";
import LucideInfo from "~icons/lucide/info";
import SettingRow from "../SettingRow.vue";
import SettingsSection from "../SettingsSection.vue";
import MetaRecentLeads from "./MetaRecentLeads.vue";

interface LeadSettings {
  settings: {
    leads_enabled: number;
    lead_user: string | null;
    lead_department: string | null;
    lead_source: string | null;
  };
  meta_enabled: boolean;
  webhook_url: string;
  verify_token: string;
}

const form = ref<Record<string, any> | null>(null);
const initial = ref("");
const fieldError = ref<string>();

function load(data: LeadSettings) {
  const f = {
    ...data.settings,
    leads_enabled: Boolean(data.settings.leads_enabled),
  };
  form.value = f;
  initial.value = JSON.stringify(f);
  fieldError.value = undefined;
}

const settings = createResource({
  url: "helpdesk.api.meta.get_lead_settings",
  auto: true,
  onSuccess: load,
});

const data = computed(() => settings.data as LeadSettings | undefined);

const webhookRows = computed(() => [
  {
    label: __("Callback URL"),
    value: data.value?.webhook_url ?? "",
    copied: __("Callback URL copied"),
  },
  {
    label: __("Verify token"),
    value: data.value?.verify_token ?? "",
    copied: __("Verify token copied"),
  },
]);

const isDirty = computed(
  () => !!form.value && JSON.stringify(form.value) !== initial.value
);

const save = createResource({
  url: "helpdesk.api.meta.save_lead_settings",
  makeParams: () => ({
    values: { ...form.value, leads_enabled: form.value?.leads_enabled ? 1 : 0 },
  }),
  onSuccess(saved: LeadSettings) {
    settings.setData(saved);
    load(saved);
    toast.success(__("Lead ads settings saved"));
  },
  onError(e: { messages?: string[] }) {
    const message =
      e.messages?.[0] || __("Couldn't save the lead ads settings");
    // HDMetaSettings.require_lead_user starts its messages with the field's label
    fieldError.value = message.startsWith(`${__("Create Leads As")}:`)
      ? message
      : undefined;
    toast.error(message);
  },
});
</script>
