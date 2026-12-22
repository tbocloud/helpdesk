<template>
  <SettingsLayoutBase
    :title="__('Invite employees')"
    :description="
      __(
        'Send new employees an email. When they accept, their account is made and they start in the company and role, or the team, you pick.'
      )
    "
  >
    <template #content>
      <div>
        <SettingsSection :title="__('New invites')">
          <form class="flex flex-col gap-5" @submit.prevent="onSubmit">
            <FormControl
              v-model="emails"
              type="textarea"
              :required="true"
              :label="__('Company email')"
              placeholder="user1@example.com, user2@example.com, ..."
              :description="
                __('Separate several with commas. An invite lasts 3 days.')
              "
            />
            <FormControl
              v-if="divisionOptions.length > 1"
              v-model="division"
              type="select"
              :label="__('Company')"
              :options="divisionOptions"
            />
            <FormControl
              v-if="division"
              v-model="companyRole"
              type="select"
              :label="__('Role in the company')"
              :options="companyRoleOptions"
              :description="
                __(
                  'Their role decides what they open and their team; set roles in Roles & permissions.'
                )
              "
            />
            <FormControl
              v-else
              v-model="wall"
              type="select"
              :label="__('Team')"
              :options="TEAMS"
              :description="teamHelp"
            />
            <div
              v-if="problems.length"
              role="status"
              class="flex items-start gap-2 rounded-lg bg-warning-soft px-3 py-2 text-p-sm text-warning"
            >
              <LucideTriangleAlert
                class="mt-0.5 size-4 shrink-0"
                aria-hidden="true"
              />
              <ul class="list-disc pl-4">
                <li v-for="problem in problems" :key="problem">
                  {{ problem }}
                </li>
              </ul>
            </div>
            <Button
              type="submit"
              variant="solid"
              class="w-fit"
              :loading="sending"
              :label="__('Send invites')"
            />
          </form>
        </SettingsSection>
        <SettingsSection
          :title="__('Pending invites')"
          :description="__('Invites that haven\'t been accepted yet.')"
        >
          <SettingsList
            :items="onboarding.data?.invites"
            :label="__('Pending invites')"
            :loading="onboarding.loading"
            :error="onboarding.error"
            :empty-icon="LucideMail"
            :empty-title="__('No pending invites')"
            @retry="onboarding.reload()"
          >
            <template #default="{ item: invite }">
              <SettingsListItem
                :title="invite.email"
                :subtitle="inviteDetail(invite)"
              >
                <template #actions>
                  <Button
                    variant="ghost"
                    :tooltip="__('Cancel invitation')"
                    :label="__('Cancel invitation for {0}', invite.email)"
                    :loading="cancelling === invite.name"
                    :disabled="!!cancelling"
                    @click="cancel(invite)"
                  >
                    <template #icon>
                      <LucideX class="size-4" aria-hidden="true" />
                    </template>
                  </Button>
                </template>
              </SettingsListItem>
            </template>
          </SettingsList>
        </SettingsSection>
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, call, createResource, FormControl, toast } from "frappe-ui";
import { computed, ref, watch } from "vue";
import LucideMail from "~icons/lucide/mail";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import LucideX from "~icons/lucide/x";
import { ONBOARDING_API } from "./agents";
import SettingsList from "./SettingsList.vue";
import SettingsListItem from "./SettingsListItem.vue";
import SettingsSection from "./SettingsSection.vue";

interface EmployeeInvite {
  name: string;
  email: string;
  division: string | null;
  division_role: string | null;
  department_wall: string | null;
}

interface InviteRole {
  name: string;
  role_name: string;
  preset: string | null;
}

// the walls of Settings → Agents, in HR's words (helpdesk.api.departments.WALL_ROLES)
const TEAMS = [
  { value: "", label: __("No team: developers, HR and others") },
  { value: "ERP Employee", label: __("ERP team") },
  { value: "DM Employee", label: __("Digital team") },
  { value: "Sales Employee", label: __("Sales team") },
];
const TEAM_HELP: Record<string, string> = {
  "": __("Works in any department, and sees no content calendar."),
  "ERP Employee": __("Works on tickets. Sees no Digital projects or content."),
  "DM Employee": __("Gets the content calendar. Sees no ERP projects."),
  "Sales Employee": __(
    "Sees only the sales pages. Their Sales Head then gives them leads access in Sales team."
  ),
};

const auth = useAuthStore();
const emails = ref("");
const wall = ref("");
const division = ref(
  auth.divisions.find((d) => d.name === auth.activeDivision)?.name ??
    auth.divisions[0]?.name ??
    ""
);
const companyRole = ref("");
const sending = ref(false);
const cancelling = ref("");
const problems = ref<string[]>([]);

const onboarding = createResource({
  url: `${ONBOARDING_API}.get_onboarding`,
  auto: true,
});

const teamHelp = computed(() => TEAM_HELP[wall.value]);
const divisionOptions = computed(() => [
  { value: "", label: __("No company") },
  ...auth.divisions.map((d) => ({ value: d.name, label: d.division_name })),
]);

const companyRoles = computed<InviteRole[]>(
  () => onboarding.data?.roles?.[division.value] ?? []
);
const companyRoleOptions = computed(() =>
  companyRoles.value.map((r) => ({ label: r.role_name, value: r.name }))
);
// a company's roles are its own: start on its Employee role, or its first
watch(companyRoles, (list) => {
  if (list.some((r) => r.name === companyRole.value)) return;
  companyRole.value =
    list.find((r) => r.preset === "Employee")?.name ?? list[0]?.name ?? "";
});

function inviteDetail(invite: EmployeeInvite) {
  const role = (onboarding.data?.roles?.[invite.division ?? ""] ?? []).find(
    (r: InviteRole) => r.name === invite.division_role
  );
  return [
    role?.role_name ??
      TEAMS.find((t) => t.value && t.value === invite.department_wall)?.label,
    divisionOptions.value.find((d) => d.value && d.value === invite.division)
      ?.label,
  ]
    .filter(Boolean)
    .join(" · ");
}

async function onSubmit() {
  if (!emails.value.trim()) {
    toast.error(__("Add at least one email."));
    return;
  }
  sending.value = true;
  problems.value = [];
  try {
    const r = await call(`${ONBOARDING_API}.invite`, {
      emails: emails.value,
      wall: division.value ? "" : wall.value,
      division: division.value,
      company_role: division.value ? companyRole.value : "",
    });
    if (r.invited.length) {
      toast.success(__("{0} invited", String(r.invited.length)));
      emails.value = "";
    }
    problems.value = [
      ...r.already_invited.map((e: string) =>
        __("{0} already has an invite waiting.", e)
      ),
      ...r.already_agent.map((e: string) =>
        __("{0} already works here. Change their team in Employees.", e)
      ),
      ...r.needs_admin.map((e: string) =>
        __("{0} already has an account. Ask an admin to set it up.", e)
      ),
    ];
  } catch (e) {
    toast.error(errorText(e, __("Couldn't send the invites.")));
  } finally {
    sending.value = false;
    // an invite whose email failed is still made: shown here, to cancel and send again
    onboarding.reload();
  }
}

async function cancel(invite: EmployeeInvite) {
  cancelling.value = invite.name;
  try {
    await call(`${ONBOARDING_API}.cancel_invite`, { name: invite.name });
    toast.success(__("Invitation for {0} cancelled", invite.email));
    onboarding.reload();
  } catch (e) {
    toast.error(errorText(e, __("Couldn't cancel the invitation.")));
  } finally {
    cancelling.value = "";
  }
}
</script>
