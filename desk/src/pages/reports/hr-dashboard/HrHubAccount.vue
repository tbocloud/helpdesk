<template>
  <!-- whether the employee signs in to the hub with their Microsoft 365 email, and Create
       user to make that account (docs/employee-onboarding.md, "From the Employee record");
       only for those who bring people in (employee_onboarding.get_hub_account) -->
  <HrAccountRow
    v-if="hub"
    :title="__('Hub account')"
    :line="line"
    :icon="LucideLogIn"
  >
    <template #actions>
      <span
        v-if="hub.state === 'already_agent'"
        class="inline-flex items-center gap-1.5 text-sm text-success"
      >
        <LucideCircleCheck class="size-4" aria-hidden="true" />
        {{ __("Has one") }}
      </span>
      <Button
        v-else-if="hub.state === 'invited' && licensed"
        size="sm"
        variant="solid"
        :label="__('Create user')"
        @click="creating = true"
      />
      <Button
        v-if="noErpUser"
        size="sm"
        variant="solid"
        :label="__('Create ERP user')"
        :loading="createErp.loading"
        @click="createErp.submit({ employee })"
      />
    </template>
    <p v-if="made" class="text-p-sm text-ink-gray-7" role="status">
      {{
        __(
          "Made just now: {0}. {1} was emailed a link to set the password.",
          made,
          record.first_name || email
        )
      }}
    </p>
    <div
      v-if="erpProblems.length"
      class="flex gap-2 rounded-lg bg-warning-soft px-3 py-2.5 text-p-sm text-ink-gray-8"
      role="alert"
    >
      <LucideTriangleAlert
        class="mt-0.5 size-4 shrink-0 text-warning"
        aria-hidden="true"
      />
      <div>
        <p>
          {{
            __(
              "The ERP site couldn't do all of it. Once a company or sales role is fixed there, save People in Settings → Companies:"
            )
          }}
        </p>
        <p v-for="problem in erpProblems" :key="problem">{{ problem }}</p>
      </div>
    </div>
  </HrAccountRow>

  <HrCreateUserDialog
    v-model:open="creating"
    :employee="employee"
    :email="email"
    :record="record"
    @created="created"
  />
</template>

<script setup lang="ts">
import { ONBOARDING_API } from "@/components/Settings/agents";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, toast } from "frappe-ui";
import { computed, ref } from "vue";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideLogIn from "~icons/lucide/log-in";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import HrAccountRow from "./HrAccountRow.vue";
import HrCreateUserDialog from "./HrCreateUserDialog.vue";

type HubState = "invited" | "already_invited" | "already_agent" | "needs_admin";

const props = defineProps<{
  employee: string;
  /** their Microsoft 365 email */
  email: string;
  /** whether its license is assigned: the mailbox gets the set-password email */
  licensed: boolean;
  record: Record<string, any>;
}>();
/** the employee's User ID may have been set on the ERP site */
const emit = defineEmits<{ (e: "linked"): void }>();

const load = createResource({
  url: `${ONBOARDING_API}.get_hub_account`,
  params: { email: props.email },
  auto: true,
});
const hub = computed<{ state: HubState } | null>(() => load.data ?? null);
const creating = ref(false);
// only when the person can read the field and it is empty
const noErpUser = computed(
  () =>
    hub.value?.state === "already_agent" &&
    props.licensed &&
    "user_id" in props.record &&
    !props.record.user_id
);
const made = ref("");
/** what the ERP site couldn't give for the role picked */
const erpProblems = ref<string[]>([]);

const line = computed(() => {
  const name = props.record.first_name || props.email;
  switch (hub.value?.state) {
    case "already_agent":
      return noErpUser.value
        ? __(
            "Signs in to the hub as {0}, but has no ERP user on this record.",
            props.email
          )
        : __("Signs in to the hub as {0}.", props.email);
    case "already_invited":
      return __(
        "An invite to {0} is waiting. Cancel it in Settings → Invite employees to make the account here.",
        props.email
      );
    case "needs_admin":
      return __(
        "{0} already has an account. Ask an admin to set it up.",
        props.email
      );
    default:
      return props.licensed
        ? __(
            "{0} has no hub account yet. Create user makes it from this record.",
            name
          )
        : __(
            "Create user comes once the Microsoft 365 license is assigned: the email to set a password goes to that mailbox."
          );
  }
});

function created(summary: string, problems: string[]) {
  made.value = summary;
  erpProblems.value = problems;
  load.reload();
  emit("linked");
}

// for a hub account made without one, or when the ERP site refused it then
const createErp = createResource({
  url: `${ONBOARDING_API}.create_erp_user`,
  onSuccess(data: { user: string; erp_problems: string[] }) {
    erpProblems.value = data.erp_problems;
    if (!data.erp_problems.length)
      toast.success(__("{0} is now their ERP user.", data.user));
    emit("linked");
  },
  onError(e: unknown) {
    toast.error(errorText(e, __("The ERP user wasn't made.")));
  },
});
</script>
