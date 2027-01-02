<template>
  <SettingsLayoutBase
    :title="__('Postiz')"
    :description="
      __(
        'Publish approved content posts to LinkedIn, YouTube, Threads and other networks through TBO\'s Postiz. Facebook and Instagram stay on Meta.'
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
      <Switch v-model="form.enabled" :label="__('Enabled')" />
    </template>
    <template #content>
      <div v-if="form">
        <SettingsSection
          :title="__('Postiz server')"
          :description="
            __(
              'Postiz only answers the TBO cloud server, so test from a hub hosted there.'
            )
          "
        >
          <FormControl
            v-model="form.base_url"
            :label="__('API address')"
            placeholder="https://social.teambackoffice.com/api/public/v1"
            autocomplete="off"
          />
          <SecretField
            v-model="edit"
            :label="__('API key')"
            :description="
              __(
                'Postiz → Settings → Public API. It never comes back to the browser once saved.'
              )
            "
            :status="secret"
            type="password"
            removable
          >
            <SettingsAction
              v-if="secret.set"
              :key="`test-${saves}`"
              method="helpdesk.api.postiz.test_connection"
              :label="__('Test the key')"
              :icon="LucideKeyRound"
              :unsaved="isDirty"
            />
          </SecretField>
        </SettingsSection>

        <SettingsSection
          v-if="data?.webhook_url"
          :title="__('Webhook')"
          :description="
            __(
              'Add this in Postiz → Settings → Webhooks, for all channels, so posts show as live sooner. Without it the hub still checks every five minutes.'
            )
          "
        >
          <div class="flex flex-wrap items-center gap-2">
            <code
              :aria-label="__('Webhook URL')"
              class="min-w-0 flex-1 break-all rounded border border-outline-gray-2 bg-surface-gray-1 px-2 py-1.5 font-mono text-sm text-ink-gray-8"
            >
              {{ data.webhook_url }}
            </code>
            <Button
              :label="__('Copy')"
              @click="
                copyToClipboard(data.webhook_url, __('Webhook URL copied'))
              "
            >
              <template #prefix>
                <LucideCopy class="size-4" aria-hidden="true" />
              </template>
            </Button>
          </div>
          <p class="text-p-sm text-ink-gray-6">
            {{
              __(
                "The link carries a secret: share it only with whoever sets up Postiz."
              )
            }}
          </p>
        </SettingsSection>

        <SettingsSection :title="__('Connecting clients')">
          <p class="text-p-sm text-ink-gray-7">
            {{
              __(
                "Each project's Social tab sends the client a link to connect their accounts, then picks which Postiz channels are theirs. Full steps: docs/postiz-publishing.md in the helpdesk repository."
              )
            }}
          </p>
        </SettingsSection>
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { __ } from "@/translation";
import { copyToClipboard } from "@/utils";
import { Button, createResource, FormControl, Switch, toast } from "frappe-ui";
import { computed, ref } from "vue";
import LucideCopy from "~icons/lucide/copy";
import LucideKeyRound from "~icons/lucide/key-round";
import SecretField, {
  type SecretEdit,
  type SecretStatus,
} from "../SecretField.vue";
import { secretValue } from "../secretEdit";
import SettingsAction from "../SettingsAction.vue";
import SettingsSection from "../SettingsSection.vue";

interface SettingsData {
  settings: { enabled: number; base_url: string };
  secrets: { api_key: SecretStatus };
  webhook_url: string | null;
}

const form = ref<{ enabled: boolean; base_url: string } | null>(null);
const initial = ref("");
const edit = ref<SecretEdit>({ mode: "keep", value: "" });
// remounts the test button after a save, so an old result isn't shown for a new key
const saves = ref(0);

function load(data: SettingsData) {
  const f = { ...data.settings, enabled: Boolean(data.settings.enabled) };
  form.value = f;
  initial.value = JSON.stringify(f);
  edit.value = { mode: "keep", value: "" };
}

const settings = createResource({
  url: "helpdesk.api.postiz.get_settings",
  auto: true,
  onSuccess: load,
});

const data = computed(() => settings.data as SettingsData | undefined);
const secret = computed(
  () => data.value?.secrets.api_key ?? { set: false, masked: "" }
);

const isDirty = computed(
  () =>
    !!form.value &&
    (JSON.stringify(form.value) !== initial.value ||
      secretValue(edit.value) !== undefined)
);

const save = createResource({
  url: "helpdesk.api.postiz.save_settings",
  makeParams() {
    const values: Record<string, unknown> = {
      ...form.value,
      enabled: form.value?.enabled ? 1 : 0,
    };
    const secretEdit = secretValue(edit.value);
    if (secretEdit !== undefined) values.api_key = secretEdit;
    return { values };
  },
  onSuccess(saved: SettingsData) {
    settings.setData(saved);
    load(saved);
    saves.value++;
    toast.success(__("Postiz settings saved"));
  },
  onError(e: { messages?: string[] }) {
    toast.error(e.messages?.[0] || __("Couldn't save the Postiz settings"));
  },
});
</script>
