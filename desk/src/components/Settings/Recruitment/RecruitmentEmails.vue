<template>
  <RecruitmentEmailWording
    v-if="editing"
    :email="editing"
    :rounds="rounds"
    @back="editing = null"
    @saved="onWordingSaved"
  />
  <SettingsLayoutBase
    v-else
    :title="__('Recruitment emails')"
    :description="
      __(
        'Tell HR about new applications and work anniversaries, applicants and interviewers about interviews, and welcome new employees.'
      )
    "
    :dirty="isDirty"
    :saving="save.loading"
    :loading="!form && !settings.error"
    :error="settings.error"
    @retry="settings.reload()"
    @save="save.submit()"
  >
    <template #content>
      <div v-if="form">
        <SettingsSection :title="__('New applications')">
          <SettingRow
            v-slot="{ id }"
            :label="__('Email HR about each new application')"
            :description="
              __(
                'From the careers page, the hub or the ERP site. Applications already there are not emailed.'
              )
            "
          >
            <Switch :id="id" v-model="form.email_hr" />
          </SettingRow>
          <TextInput
            v-if="form.email_hr"
            v-model="form.hr_recipients"
            :label="__('Send to')"
            :placeholder="__('hr@company.com, name@company.com')"
            required
          />
        </SettingsSection>

        <SettingsSection :title="__('Interviews')">
          <SettingRow
            v-slot="{ id }"
            :label="__('Email the applicant')"
            :description="
              __(
                'If Send Interview Reminder is on in the ERP site\'s HR Settings, turn it off there, or people are reminded twice.'
              )
            "
          >
            <Switch :id="id" v-model="form.email_applicants" />
          </SettingRow>
          <SettingRow
            v-slot="{ id }"
            :label="__('Email the interviewers')"
            :description="__('The interviewers listed on the interview.')"
          >
            <Switch :id="id" v-model="form.email_interviewers" />
          </SettingRow>
          <template v-if="aboutInterviews">
            <SettingRow v-slot="{ id }" :label="__('Which interviews')">
              <FormControl
                :id="id"
                v-model="form.which_interviews"
                type="select"
                class="w-full sm:w-56"
                :options="WHICH"
              />
            </SettingRow>
            <fieldset
              v-if="form.which_interviews === CHOSEN"
              class="flex flex-col gap-2 rounded-lg border border-outline-gray-2 p-3"
            >
              <legend class="px-1 text-sm text-ink-gray-6">
                {{ __("Rounds") }}
              </legend>
              <p v-if="rounds.loading" class="text-p-sm text-ink-gray-6">
                {{ __("Reading the rounds from the ERP site…") }}
              </p>
              <div
                v-else-if="rounds.error"
                role="alert"
                class="flex items-center justify-between gap-3 text-p-sm text-danger"
              >
                {{ errorText(rounds.error, __("Couldn't read the rounds.")) }}
                <Button
                  size="sm"
                  :label="__('Try again')"
                  @click="rounds.reload()"
                />
              </div>
              <p
                v-else-if="!roundOptions.length"
                class="text-p-sm text-ink-gray-6"
              >
                {{
                  __(
                    "The ERP site has no interview rounds yet. Add one in HR → Recruitment."
                  )
                }}
              </p>
              <Checkbox
                v-for="round in roundOptions"
                :key="round"
                :label="round"
                :model-value="form.rounds.includes(round)"
                @update:model-value="(on: boolean) => setRound(round, on)"
              />
            </fieldset>
            <SettingRow v-slot="{ id }" :label="__('When it is scheduled')">
              <Switch :id="id" v-model="form.on_scheduled" />
            </SettingRow>
            <SettingRow
              v-slot="{ id }"
              :label="__('When it is moved or cancelled')"
            >
              <Switch :id="id" v-model="form.on_changed" />
            </SettingRow>
            <SettingRow v-slot="{ id }" :label="__('Reminder')">
              <FormControl
                :id="id"
                v-model="form.reminder_hours"
                type="select"
                class="w-full sm:w-56"
                :options="reminderOptions"
              />
            </SettingRow>
            <TextInput
              v-model="form.reply_to"
              type="email"
              :label="__('Replies go to')"
              :placeholder="__('hr@company.com')"
              :description="
                __('Empty: replies go to the address the email is sent from.')
              "
            />
          </template>
        </SettingsSection>

        <SettingsSection
          :title="__('New employees')"
          :description="
            __(
              'When HR creates someone\'s hub account from their Employee record (Create user).'
            )
          "
        >
          <SettingRow
            v-slot="{ id }"
            :label="__('Send the Welcome onboard email')"
            :description="
              __(
                'To their company email: a warm welcome, the link to TBO Teams, the steps to sign in and the link to set their password. Off: Frappe\'s plain email with the link goes instead.'
              )
            "
          >
            <Switch :id="id" v-model="form.welcome_new_employees" />
          </SettingRow>
          <SettingRow
            v-slot="{ id }"
            :label="__('Celebrate their first sign-in')"
            :description="
              __(
                'A welcome with confetti the first time they open TBO Teams, with their job and company.'
              )
            "
          >
            <Switch :id="id" v-model="form.celebrate_first_sign_in" />
          </SettingRow>
        </SettingsSection>

        <SettingsSection
          :title="__('Work anniversaries')"
          :description="
            __(
              'From the joining dates of the ERP site\'s active employees, checked every morning at 9. Every HR person hears on the day, in the bell, on the phone and by email.'
            )
          "
        >
          <SettingRow
            v-slot="{ id }"
            :label="__('Remind HR Managers before')"
            :description="
              __(
                'So there is time to plan a wish or a gift. HR Managers also hear on the day.'
              )
            "
          >
            <FormControl
              :id="id"
              v-model="form.remind_hr_days"
              type="select"
              class="w-full sm:w-56"
              :options="daysAheadOptions"
            />
          </SettingRow>
          <SettingRow
            v-slot="{ id }"
            :label="__('Wish the employee on the day')"
            :description="
              __(
                'The Happy work anniversary email below, to their preferred or company email.'
              )
            "
          >
            <Switch :id="id" v-model="form.wish_employees" />
          </SettingRow>
        </SettingsSection>

        <SettingsSection :title="__('Sending')">
          <SettingRow
            v-slot="{ id }"
            :label="__('Send from')"
            :description="
              __(
                'For all the emails below. An admin adds addresses in Settings → Email Accounts.'
              )
            "
          >
            <FormControl
              :id="id"
              v-model="form.send_from"
              type="select"
              class="w-full sm:w-72"
              :options="senderOptions"
            />
          </SettingRow>
        </SettingsSection>

        <SettingsSection
          :title="__('Wording')"
          :description="
            isDirty
              ? __('Save your changes above before editing an email.')
              : __('Open an email to change its text or send yourself a test.')
          "
        >
          <div
            v-for="group in wordingGroups"
            :key="group.to"
            class="flex flex-col gap-2"
          >
            <h3 class="text-sm text-ink-gray-6">{{ group.label }}</h3>
            <SettingsList
              :items="group.emails"
              :label="group.label"
              row-key="kind"
              :empty-icon="LucideMail"
              :empty-title="__('No emails')"
            >
              <template #default="{ item }">
                <SettingsListItem
                  :title="item.label"
                  :subtitle="item.when"
                  :on-open="isDirty ? undefined : () => (editing = item)"
                >
                  <template #badges>
                    <TaskyBadge
                      v-if="isChanged(item)"
                      tone="brand"
                      :label="__('Edited')"
                    />
                  </template>
                </SettingsListItem>
              </template>
            </SettingsList>
          </div>
        </SettingsSection>
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import TaskyBadge from "@/components/TaskyBadge.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  Checkbox,
  createResource,
  FormControl,
  Switch,
  TextInput,
  toast,
} from "frappe-ui";
import { computed, ref, watch } from "vue";
import LucideMail from "~icons/lucide/mail";
import SettingRow from "../SettingRow.vue";
import SettingsList from "../SettingsList.vue";
import SettingsListItem from "../SettingsListItem.vue";
import SettingsSection from "../SettingsSection.vue";
import RecruitmentEmailWording from "./RecruitmentEmailWording.vue";
import type { EmailWording, RecruitmentEmailData } from "./recruitmentEmails";

const CHOSEN = "Chosen rounds";
const WHICH = [
  { label: __("Every interview"), value: "Every interview" },
  {
    label: __("The applicant's first interview only"),
    value: "First interview only",
  },
  { label: __("Chosen rounds"), value: CHOSEN },
];
const REMINDERS: Record<number, string> = {
  0: __("No reminder"),
  1: __("1 hour before"),
  2: __("2 hours before"),
  4: __("4 hours before"),
  24: __("1 day before"),
  48: __("2 days before"),
};
const DAYS_AHEAD: Record<number, string> = {
  0: __("On the day only"),
  1: __("1 day before"),
  2: __("2 days before"),
  3: __("3 days before"),
  7: __("1 week before"),
  14: __("2 weeks before"),
  30: __("1 month before"),
};
// Check fields come as 0/1 and go back the same way
const CHECKS = [
  "email_hr",
  "email_applicants",
  "email_interviewers",
  "on_scheduled",
  "on_changed",
  "welcome_new_employees",
  "celebrate_first_sign_in",
  "wish_employees",
] as const;

const form = ref<Record<string, any> | null>(null);
const initial = ref("");
const editing = ref<EmailWording | null>(null);
const isDirty = computed(
  () => !!form.value && JSON.stringify(form.value) !== initial.value
);

const aboutInterviews = computed(
  () => form.value?.email_applicants || form.value?.email_interviewers
);

function load(data: RecruitmentEmailData) {
  const values: Record<string, any> = {
    ...data.settings,
    rounds: [...data.settings.rounds],
    reminder_hours: String(data.settings.reminder_hours),
    remind_hr_days: String(data.settings.remind_hr_days),
  };
  for (const key of CHECKS) values[key] = !!values[key];
  form.value = values;
  initial.value = JSON.stringify(values);
}

const settings = createResource({
  url: "helpdesk.api.recruitment_emails.get_settings",
  auto: true,
  onSuccess: load,
});

const save = createResource({
  url: "helpdesk.api.recruitment_emails.save_settings",
  makeParams() {
    const values: Record<string, any> = {
      ...form.value,
      reminder_hours: Number(form.value!.reminder_hours),
      remind_hr_days: Number(form.value!.remind_hr_days),
    };
    for (const key of CHECKS) values[key] = values[key] ? 1 : 0;
    return { values };
  },
  onSuccess(data: RecruitmentEmailData) {
    settings.setData(data);
    load(data);
    toast.success(__("Recruitment emails saved"));
  },
  onError(e: unknown) {
    toast.error(errorText(e, __("Couldn't save the recruitment emails")));
  },
});

// a number of hours set on the desk still shows
const reminderOptions = computed(() => {
  const hours = new Set(Object.keys(REMINDERS).map(Number));
  if (form.value) hours.add(Number(form.value.reminder_hours));
  return [...hours]
    .sort((a, b) => a - b)
    .map((h) => ({
      value: String(h),
      label: REMINDERS[h] ?? __("{0} hours before", String(h)),
    }));
});

// a number of days set on the desk still shows
const daysAheadOptions = computed(() => {
  const days = new Set(Object.keys(DAYS_AHEAD).map(Number));
  if (form.value) days.add(Number(form.value.remind_hr_days));
  return [...days]
    .sort((a, b) => a - b)
    .map((d) => ({
      value: String(d),
      label: DAYS_AHEAD[d] ?? __("{0} days before", String(d)),
    }));
});

const senderOptions = computed(() => {
  const senders = (settings.data as RecruitmentEmailData).senders;
  const standard = senders.find((s) => s.default_outgoing);
  const options = [
    {
      value: "",
      label: standard
        ? __("Default ({0})", standard.email_id)
        : __("Default sending account"),
    },
    ...senders.map((s) => ({ value: s.name, label: s.email_id })),
  ];
  const chosen = form.value?.send_from;
  if (chosen && !senders.some((s) => s.name === chosen))
    options.push({
      value: chosen,
      label: __("{0} (no longer sends)", chosen),
    });
  return options;
});

const rounds = createResource({
  url: "helpdesk.api.recruitment_emails.get_rounds",
});
// one chosen before stays in the list after the ERP site drops it
const roundOptions = computed<string[]>(() => [
  ...new Set([...(rounds.data ?? []), ...(form.value?.rounds ?? [])]),
]);
watch(
  () => aboutInterviews.value && form.value?.which_interviews === CHOSEN,
  (needed) => {
    if (needed && !rounds.data) rounds.fetch();
  }
);

function setRound(round: string, on: boolean) {
  const others = form.value!.rounds.filter((r: string) => r !== round);
  form.value!.rounds = on ? [...others, round].sort() : others;
}

const GROUPS = [
  { to: "hr", label: __("To HR") },
  { to: "applicant", label: __("To the applicant") },
  { to: "interviewer", label: __("To the interviewers") },
  { to: "employee", label: __("To employees") },
];
const wordingGroups = computed(() =>
  GROUPS.map((group) => ({
    ...group,
    emails: (settings.data as RecruitmentEmailData).wording.filter(
      (email) => email.to === group.to
    ),
  }))
);

function isChanged(email: EmailWording) {
  return (
    !!Object.keys(email.rounds).length ||
    email.subject !== email.standard.subject ||
    email.body !== email.standard.body
  );
}

function onWordingSaved(data: RecruitmentEmailData) {
  settings.setData(data);
  editing.value = data.wording.find((w) => w.kind === editing.value?.kind)!;
}
</script>
