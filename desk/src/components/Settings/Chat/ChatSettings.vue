<template>
  <SettingsLayoutBase
    :title="__('Chat & Teams')"
    :description="
      __(
        'Reminders, mentions and escalations go to Microsoft Teams or Slack instead of email. Emails to customers are not affected.'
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
        <SettingsSection :title="__('Delivery')">
          <SettingRow v-slot="{ id }" :label="__('Platform')">
            <FormControl
              :id="id"
              v-model="form.platform"
              type="select"
              class="w-full sm:w-48"
              :options="[TEAMS, SLACK]"
            />
          </SettingRow>
          <SettingRow
            v-slot="{ id }"
            :label="__('Email people who can\'t be reached in chat')"
            :description="
              form.platform === SLACK
                ? __('People whose email isn\'t in the Slack workspace.')
                : __(
                    'When the TBO Copilot bot can\'t reach them (no personal chat with it, or Teams refused it), or sending fails.'
                  )
            "
          >
            <Switch :id="id" v-model="form.email_when_unreachable" />
          </SettingRow>
        </SettingsSection>

        <SettingsSection
          v-if="form.platform === TEAMS"
          :title="__('TBO Copilot bot')"
          :description="
            __(
              'Every Teams message comes from the bot: it messages each person in their personal chat, and posts in the channels picked here. Add TBO Copilot to a team in Teams and its channels appear in the lists.'
            )
          "
        >
          <p
            v-if="!bot.enabled"
            class="flex items-start gap-1.5 text-p-sm text-warning"
          >
            <LucideTriangleAlert
              class="mt-0.5 size-4 shrink-0"
              aria-hidden="true"
            />
            {{
              __(
                "The bot is off (HDS Copilot Settings → Teams bot): nothing is posted in Teams channels, and people get their messages by email when that is on."
              )
            }}
          </p>
          <SettingRow
            v-for="field in BOT_CHANNELS"
            :key="field.name"
            v-slot="{ id }"
            :label="field.label"
            :description="field.description"
          >
            <FormControl
              :id="id"
              v-model="form[field.name]"
              type="select"
              class="w-full sm:w-64"
              :options="channelOptions"
            />
          </SettingRow>
          <p
            v-if="fieldErrors.channels"
            role="alert"
            class="text-p-sm text-danger"
          >
            {{ fieldErrors.channels }}
          </p>
          <div class="flex flex-col gap-2">
            <h3 class="text-base-medium text-ink-gray-8">
              {{ __("Who the bot can't reach") }}
            </h3>
            <p class="text-p-sm text-ink-gray-6">
              {{
                __(
                  "Active agents without a personal chat with the bot, or whom Teams refused in the last day (the reason is shown; the bot tries again a day later). The Teams admin installs the app for the staff (Teams admin center → Teams apps → Manage apps → TBO Copilot → Users and groups → Install for)."
                )
              }}
            </p>
            <p
              v-if="!unreachable.length"
              class="flex items-start gap-1.5 text-p-sm text-success"
            >
              <LucideCircleCheck
                class="mt-0.5 size-4 shrink-0"
                aria-hidden="true"
              />
              {{ __("The bot can reach every active agent.") }}
            </p>
            <ul
              v-else
              role="list"
              class="flex flex-col gap-1 text-p-sm text-ink-gray-8"
            >
              <li v-for="person in unreachable" :key="person.user">
                {{ person.name }}
                <span class="text-ink-gray-5">{{ person.user }}</span>
                <span v-if="person.why" class="text-ink-gray-6">
                  · {{ person.why }}
                </span>
              </li>
            </ul>
          </div>
        </SettingsSection>

        <SettingsSection
          v-else
          :title="__('Slack')"
          :description="
            __(
              'A Slack app with the chat:write, users:read and users:read.email scopes. People are matched by email.'
            )
          "
        >
          <SecretField
            v-model="edits.slack_bot_token"
            :label="LABELS.slack_bot_token"
            :description="
              __(
                'From your Slack app (OAuth & Permissions), starts with xoxb-.'
              )
            "
            :status="secrets.slack_bot_token"
            :error="fieldErrors.slack_bot_token"
            type="password"
            placeholder="xoxb-…"
          >
            <SettingsAction
              :key="`direct-${saves}`"
              :method="SEND_TEST"
              :params="{ target: 'direct' }"
              :label="__('Send me a test')"
              :unsaved="isDirty"
            />
          </SecretField>
          <div class="flex flex-col items-start gap-2">
            <FormControl
              v-model="form.slack_escalation_channel"
              class="w-full sm:w-64"
              :label="__('Escalation Channel ID')"
              :description="
                __(
                  'Optional, e.g. C0123ABCD, under the channel\'s details in Slack. Invite the app to the channel.'
                )
              "
              placeholder="C0123ABCD"
            />
            <SettingsAction
              :key="`channel-${saves}`"
              :method="SEND_TEST"
              :params="{ target: 'channel' }"
              :label="__('Send a test to the channel')"
              :unsaved="isDirty"
            />
          </div>
        </SettingsSection>

        <SettingsSection
          :title="__('Test each kind')"
          :description="
            __(
              'One sample of each kind, marked Test: mentions, reminders, new tickets, task assignments, the follow-up digest and stand-up drafts to you; escalations, the error digest, stand-up summaries, alert notices and repair lines to their channels. Each says how it went.'
            )
          "
        >
          <SettingsAction
            :key="`each-${saves}`"
            method="helpdesk.api.chat_settings.send_test_of_each_kind"
            :label="__('Send a test of each kind')"
            :unsaved="isDirty"
          />
        </SettingsSection>

        <SettingsSection
          :title="__('Error alerts')"
          :description="
            __(
              'Every 10 minutes, new errors in the hub are grouped by title and posted once to the escalation channel, so problems are seen before customers report them.'
            )
          "
        >
          <SettingRow
            v-slot="{ id }"
            :label="__('Post hub errors to the escalation channel')"
          >
            <Switch :id="id" v-model="form.post_error_alerts" />
          </SettingRow>
          <FormControl
            v-if="form.post_error_alerts"
            v-model="form.ignored_error_titles"
            type="textarea"
            :rows="3"
            :label="__('Don\'t post errors whose title contains')"
            :description="
              __(
                'One per line, not case-sensitive. For known, harmless errors.'
              )
            "
          />
          <!-- the backlog a customer-site outage leaves behind; never cleared on its own -->
          <SettingsAction
            v-if="auth.isAdmin"
            method="helpdesk.api.chat_settings.mark_old_sync_errors_seen"
            :label="__('Mark old sync errors as seen')"
            :icon="LucideCheckCheck"
          />
        </SettingsSection>

        <SettingsSection
          v-if="lastProblem"
          :title="__('Last delivery problem')"
        >
          <p class="flex items-start gap-1.5 text-p-sm text-ink-gray-7">
            <LucideTriangleAlert
              class="mt-0.5 size-4 shrink-0 text-warning"
              aria-hidden="true"
            />
            <span>
              {{ lastProblem.title }},
              <time
                :datetime="lastProblem.at"
                :title="dateFormat(lastProblem.at, dateTooltipFormat)"
              >
                {{ timeAgo(lastProblem.at) }}</time
              >.
              {{
                __(
                  "Send a test message above to see the exact error and how to fix it."
                )
              }}
            </span>
          </p>
        </SettingsSection>
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { dateFormat, dateTooltipFormat, timeAgo } from "@/utils";
import { createResource, FormControl, Switch, toast } from "frappe-ui";
import { computed, reactive, ref } from "vue";
import LucideCheckCheck from "~icons/lucide/check-check";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import SettingRow from "../SettingRow.vue";
import SettingsSection from "../SettingsSection.vue";
import SecretField, {
  type SecretEdit,
  type SecretStatus,
} from "../SecretField.vue";
import { secretValue } from "../secretEdit";
import SettingsAction from "../SettingsAction.vue";

const TEAMS = "Microsoft Teams";
const SLACK = "Slack";
const SEND_TEST = "helpdesk.api.chat_settings.send_test";
const auth = useAuthStore();

const SECRETS = ["slack_bot_token"] as const;
type Secret = typeof SECRETS[number];

// Check fields come as 0/1 and go back the same way
const CHECKS = ["enabled", "email_when_unreachable", "post_error_alerts"];

// the TBO Copilot bot's channels (HDS Teams Channel), picked from the ones it knows
const BOT_CHANNELS = [
  {
    name: "teams_bot_channel",
    label: __("Escalation channel (TBO Copilot bot)"),
    description: __(
      "Escalations, the error digest and stand-up summaries of departments without a channel. Empty: they are not posted."
    ),
  },
  {
    name: "teams_infra_channel",
    label: __("Infrastructure channel (TBO Copilot bot)"),
    description: __(
      "A standard channel in a team whose members are only the infrastructure people (a bot can't be added to a private channel). Alert notices, repair lines and other infrastructure news go only here, never to the escalation channel. Empty: they are not posted."
    ),
  },
];

interface ChannelOption {
  value: string;
  label: string;
  active: boolean;
}

interface SettingsData {
  settings: Record<string, any>;
  secrets: Record<Secret, SecretStatus>;
  last_problem: { title: string; at: string } | null;
  teams_channels: ChannelOption[];
  bot: {
    enabled: boolean;
    unreachable: { user: string; name: string; why?: string | null }[];
  };
}

const form = ref<Record<string, any> | null>(null);
const initial = ref("");
const edits = reactive({} as Record<Secret, SecretEdit>);
const fieldErrors = reactive(
  {} as Partial<Record<Secret | "channels", string>>
);
// remounts the test buttons after a save, so an old result isn't shown for new settings
const saves = ref(0);

function load(data: SettingsData) {
  const f = { ...data.settings };
  for (const key of CHECKS) f[key] = Boolean(f[key]);
  // an empty Link comes as null; the select's "None" is ""
  for (const field of BOT_CHANNELS) f[field.name] = f[field.name] || "";
  form.value = f;
  initial.value = JSON.stringify(f);
  for (const key of SECRETS) {
    edits[key] = { mode: "keep", value: "" };
    delete fieldErrors[key];
  }
  delete fieldErrors.channels;
}

const settings = createResource({
  url: "helpdesk.api.chat_settings.get_settings",
  auto: true,
  onSuccess: load,
});

const data = computed(() => settings.data as SettingsData | undefined);
const secrets = computed(
  () => data.value?.secrets ?? ({} as Record<Secret, SecretStatus>)
);
const lastProblem = computed(() => data.value?.last_problem);
const bot = computed(
  () => data.value?.bot ?? { enabled: false, unreachable: [] }
);
const unreachable = computed(() => bot.value.unreachable);
const channelOptions = computed(() => [
  { label: __("None"), value: "" },
  ...(data.value?.teams_channels ?? []).map((c) => ({
    value: c.value,
    label: c.active ? c.label : __("{0} (the bot left it)", c.label),
  })),
]);

function secretParam(key: Secret): string | undefined {
  return secretValue(edits[key]);
}

const isDirty = computed(
  () =>
    !!form.value &&
    (JSON.stringify(form.value) !== initial.value ||
      SECRETS.some((key) => secretParam(key) !== undefined))
);

const LABELS: Record<Secret, string> = {
  slack_bot_token: __("Bot Token"),
};

const save = createResource({
  url: "helpdesk.api.chat_settings.save_settings",
  makeParams() {
    const values: Record<string, any> = { ...form.value };
    for (const key of CHECKS) values[key] = values[key] ? 1 : 0;
    for (const key of SECRETS) {
      const value = secretParam(key);
      if (value !== undefined) values[key] = value;
    }
    return { values };
  },
  onSuccess(saved: SettingsData) {
    settings.setData(saved);
    load(saved);
    saves.value++;
    toast.success(__("Chat settings saved"));
  },
  onError(e: { messages?: string[] }) {
    const message = e.messages?.[0] || __("Couldn't save the chat settings");
    // the doctype names the field first: "Escalation channel (TBO Copilot bot): …"
    for (const key of SECRETS)
      fieldErrors[key] = message.startsWith(`${LABELS[key]}:`)
        ? message
        : undefined;
    fieldErrors.channels = BOT_CHANNELS.some((field) =>
      message.startsWith(`${field.label}:`)
    )
      ? message
      : undefined;
    toast.error(message);
  },
});
</script>
