<template>
  <SettingsLayoutBase
    :title="__('Tasks')"
    :description="
      __(
        'How the AI helps when tasks are created, support hours alerts, AMC reminders and agreements, and who gets the Friday project status report.'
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
        <SettingsSection
          :title="__('AI')"
          :description="
            aiStatus.data?.available === false
              ? aiStatus.data.reason
              : undefined
          "
        >
          <SettingRow
            v-slot="{ id }"
            :label="__('Write descriptions for new tasks with AI')"
            :description="
              __(
                'A task created without a description gets one in the background: the goal, the steps and when it is done. Text someone typed is never replaced.'
              )
            "
          >
            <Switch :id="id" v-model="form.ai_task_descriptions" />
          </SettingRow>
          <SettingRow
            v-slot="{ id }"
            :label="__('AI sets the time for new tasks')"
            :description="
              __(
                'A task created without a due date gets working days and hours from the task, the project type and how long similar tasks took.'
              )
            "
          >
            <Switch :id="id" v-model="form.ai_task_estimates" />
          </SettingRow>
          <SettingRow
            v-if="form.ai_task_estimates"
            v-slot="{ id }"
            :label="__('Longest estimate')"
            :description="__('Working days.')"
          >
            <FormControl
              :id="id"
              v-model="form.max_task_days"
              type="number"
              class="w-24"
              min="1"
              :aria-label="__('Longest estimate in working days')"
            />
          </SettingRow>
        </SettingsSection>
        <SettingsSection
          :title="__('Support hours')"
          :description="
            __(
              'The team is always told when a customer\'s support contract reaches its alert level and when its hours are used up.'
            )
          "
        >
          <SettingRow
            v-slot="{ id }"
            :label="__('Email the customer too')"
            :description="
              __(
                'The customer\'s contacts get the same two emails each period, with the hours used and left.'
              )
            "
          >
            <Switch :id="id" v-model="form.support_hours_email_customer" />
          </SettingRow>
        </SettingsSection>
        <SettingsSection
          :title="__('AMC')"
          :description="
            __(
              'Before a project\'s AMC contract ends, its project head gets this email and a notification. The contract is made on the project page.'
            )
          "
        >
          <SettingRow
            v-slot="{ id }"
            :label="__('Remind before an AMC contract ends')"
          >
            <Switch :id="id" v-model="form.amc_expiry_reminders" />
          </SettingRow>
          <template v-if="form.amc_expiry_reminders">
            <SettingRow
              v-slot="{ id }"
              :label="__('Days before the end date')"
              :description="
                __('Comma-separated: 7, 1 is a week before and a day before.')
              "
            >
              <FormControl
                :id="id"
                v-model="form.amc_reminder_days"
                class="w-32"
                :placeholder="__('7, 1')"
              />
            </SettingRow>
            <SettingRow
              v-slot="{ id }"
              :label="__('Also remind the account manager')"
              :description="
                __('The account manager set on the contract, if there is one.')
              "
            >
              <Switch :id="id" v-model="form.amc_reminder_account_manager" />
            </SettingRow>
            <div class="flex flex-col gap-4">
              <TextInput
                v-model="form.amc_reminder_cc"
                :label="__('Copy every reminder to')"
                :placeholder="__('name@company.com, name2@company.com')"
              />
              <div class="flex flex-col gap-1.5">
                <span class="text-xs text-ink-gray-5">{{
                  __("These are filled in from the contract:")
                }}</span>
                <p class="font-mono text-p-xs text-ink-gray-6">
                  {{ amcPlaceholderList }}
                </p>
              </div>
              <TextInput
                v-model="form.amc_reminder_subject"
                :label="__('Subject')"
                maxlength="140"
              />
              <div class="flex flex-col gap-1.5">
                <span class="text-xs text-ink-gray-5">{{ __("Message") }}</span>
                <CompactEditor
                  v-model="form.amc_reminder_body"
                  type="Email"
                  min-height="min-h-[200px]"
                />
              </div>
            </div>
          </template>
        </SettingsSection>
        <SettingsSection
          :title="__('Project report')"
          :description="
            __(
              'When an open project counts as needing attention, besides being past its end date or having an overdue payment.'
            )
          "
        >
          <SettingRow
            v-slot="{ id }"
            :label="__('Overdue tasks')"
            :description="__('This many or more.')"
          >
            <FormControl
              :id="id"
              v-model="form.attention_overdue_tasks"
              type="number"
              class="w-24"
              min="1"
            />
          </SettingRow>
          <SettingRow
            v-slot="{ id }"
            :label="__('Hours over the estimate')"
            :description="__('This percentage or more.')"
          >
            <FormControl
              :id="id"
              v-model="form.attention_over_estimate_pct"
              type="number"
              class="w-24"
              min="1"
            />
          </SettingRow>
        </SettingsSection>
        <SettingsSection
          :title="__('Project status report')"
          :description="
            __(
              'Every Friday at 17:00 the report goes to these people, in chat or by email. Left empty it goes to the System Managers and the project coordinators.'
            )
          "
        >
          <div class="flex flex-col gap-2">
            <span class="text-base-medium text-ink-gray-8">{{
              __("Send to")
            }}</span>
            <ChipListInput
              v-model="form.status_report_recipients"
              doctype="User"
              :filters="{ enabled: 1, user_type: 'System User' }"
              :placeholder="__('Add a person')"
              mono
            />
          </div>
        </SettingsSection>
        <SettingsSection :title="__('Performance reviews')">
          <SettingRow
            v-slot="{ id }"
            :label="__('Review everyone\'s work each week')"
            :description="
              __(
                'On Monday each person gets last week\'s review of their own work and can answer it. Their lead hears after two weak weeks in a row, management after three.'
              )
            "
          >
            <Switch :id="id" v-model="form.performance_reviews" />
          </SettingRow>
        </SettingsSection>
        <SettingsSection
          :title="__('Work report by email')"
          :description="
            __(
              'Tasks, performance and timesheets of the whole team, by email: every working day at 18:45, last week on Monday and last month on the 1st at 08:45. Left empty it goes to nobody.'
            )
          "
        >
          <div class="flex flex-col gap-2">
            <span class="text-base-medium text-ink-gray-8">{{
              __("Send to")
            }}</span>
            <ChipListInput
              v-model="form.work_report_recipients"
              doctype="User"
              :filters="{ enabled: 1, user_type: 'System User' }"
              :placeholder="__('Add a person')"
              mono
            />
          </div>
        </SettingsSection>
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { __ } from "@/translation";
import {
  createResource,
  FormControl,
  Switch,
  TextInput,
  toast,
} from "frappe-ui";
import { computed, ref } from "vue";
import CompactEditor from "@/components/CompactEditor.vue";
import ChipListInput from "../ChipListInput.vue";
import SettingRow from "../SettingRow.vue";
import SettingsSection from "../SettingsSection.vue";

interface TaskSettingsForm {
  ai_task_descriptions: boolean;
  ai_task_estimates: boolean;
  max_task_days: number;
  support_hours_email_customer: boolean;
  amc_expiry_reminders: boolean;
  amc_reminder_days: string;
  amc_reminder_account_manager: boolean;
  amc_reminder_cc: string;
  amc_reminder_subject: string;
  amc_reminder_body: string;
  attention_overdue_tasks: number;
  attention_over_estimate_pct: number;
  status_report_recipients: string[];
  work_report_recipients: string[];
  performance_reviews: boolean;
}

// what helpdesk/amc.py fills in (reminder_values)
const AMC_PLACEHOLDERS = [
  "project_name",
  "project_head_name",
  "customer_name",
  "contract_name",
  "start_date",
  "end_date",
  "days_left",
  "contract_link",
  "company_name",
];
const amcPlaceholderList = AMC_PLACEHOLDERS.map((p) => "{{ " + p + " }}").join(
  "  "
);

const DOCTYPE = "HD Work Settings";
const form = ref<TaskSettingsForm | null>(null);
const initial = ref("");

const settings = createResource({
  url: "frappe.client.get",
  params: { doctype: DOCTYPE, name: DOCTYPE },
  auto: true,
  onSuccess(doc) {
    form.value = {
      ai_task_descriptions: Boolean(doc.ai_task_descriptions),
      ai_task_estimates: Boolean(doc.ai_task_estimates),
      max_task_days: doc.max_task_days || 15,
      support_hours_email_customer: Boolean(doc.support_hours_email_customer),
      amc_expiry_reminders: Boolean(doc.amc_expiry_reminders),
      amc_reminder_days: doc.amc_reminder_days || "",
      amc_reminder_account_manager: Boolean(doc.amc_reminder_account_manager),
      amc_reminder_cc: doc.amc_reminder_cc || "",
      amc_reminder_subject: doc.amc_reminder_subject || "",
      amc_reminder_body: doc.amc_reminder_body || "",
      attention_overdue_tasks: doc.attention_overdue_tasks || 3,
      attention_over_estimate_pct: doc.attention_over_estimate_pct || 25,
      status_report_recipients: (doc.status_report_recipients || []).map(
        (row: { user: string }) => row.user
      ),
      performance_reviews: Boolean(doc.performance_reviews),
      work_report_recipients: (doc.work_report_recipients || []).map(
        (row: { user: string }) => row.user
      ),
    };
    initial.value = JSON.stringify(form.value);
  },
});

const aiStatus = createResource({
  url: "helpdesk.task_descriptions.get_ai_status",
  cache: "tasky-ai-description-status",
  auto: true,
});

const isDirty = computed(
  () => !!form.value && JSON.stringify(form.value) !== initial.value
);

const save = createResource({
  url: "frappe.client.set_value",
  makeParams() {
    const f = form.value!;
    return {
      doctype: DOCTYPE,
      name: DOCTYPE,
      fieldname: {
        ai_task_descriptions: f.ai_task_descriptions ? 1 : 0,
        ai_task_estimates: f.ai_task_estimates ? 1 : 0,
        max_task_days: Math.max(Number(f.max_task_days) || 15, 1),
        support_hours_email_customer: f.support_hours_email_customer ? 1 : 0,
        amc_expiry_reminders: f.amc_expiry_reminders ? 1 : 0,
        amc_reminder_days: f.amc_reminder_days.trim(),
        amc_reminder_account_manager: f.amc_reminder_account_manager ? 1 : 0,
        amc_reminder_cc: f.amc_reminder_cc.trim(),
        amc_reminder_subject: f.amc_reminder_subject.trim(),
        amc_reminder_body: f.amc_reminder_body,
        attention_overdue_tasks: Math.max(
          Number(f.attention_overdue_tasks) || 3,
          1
        ),
        attention_over_estimate_pct: Math.max(
          Number(f.attention_over_estimate_pct) || 25,
          1
        ),
        status_report_recipients: f.status_report_recipients.map((user) => ({
          user,
        })),
        performance_reviews: f.performance_reviews ? 1 : 0,
        work_report_recipients: f.work_report_recipients.map((user) => ({
          user,
        })),
      },
    };
  },
  onSuccess() {
    initial.value = JSON.stringify(form.value);
    toast.success(__("Task settings saved"));
  },
  onError(e: { messages?: string[] }) {
    toast.error(e.messages?.[0] || __("Couldn't save task settings"));
  },
});
</script>
