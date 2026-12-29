<template>
  <!-- an employee's accounts in their form's User Details: the hub account, made with the
       Microsoft 365 email, on top as what HR does next; then the Microsoft 365 account (TBO
       Smart's docs/microsoft-365.md), shown only when the ERP site has the feature on and the
       person may create or see it -->
  <HrHubAccount
    v-if="account?.user_id && account.email"
    :key="account.email"
    :employee="employee"
    :email="account.email"
    :licensed="active"
    :record="record"
    @linked="emit('created')"
  />

  <HrAccountRow
    v-if="account"
    :title="__('Microsoft 365')"
    :line="line"
    :icon="LucideMail"
  >
    <template #actions>
      <span
        v-if="account.user_id"
        class="inline-flex items-center gap-1.5 text-sm"
        :class="active ? 'text-success' : 'text-warning'"
      >
        <LucideCircleCheck v-if="active" class="size-4" aria-hidden="true" />
        <LucideClock v-else class="size-4" aria-hidden="true" />
        {{ active ? __("Active") : __("License pending") }}
      </span>
      <Button
        v-if="account.user_id && !active && account.can_refresh"
        size="sm"
        :label="__('Refresh status')"
        :loading="refresh.loading"
        @click="refresh.submit({ employee })"
      />
      <Button
        v-if="account.can_create && !existingEmail"
        size="sm"
        variant="solid"
        :label="__('Create Microsoft 365 account')"
        @click="open"
      />
    </template>
    <p v-if="pending" class="text-p-sm text-ink-gray-7">
      {{
        __(
          "The account exists but has no {0} license yet. Ask IT to assign one, then refresh.",
          account.license
        )
      }}
    </p>
  </HrAccountRow>

  <Dialog
    v-model:open="dialog"
    :title="made ? __('Account created') : __('Create Microsoft 365 account')"
    :dismissible="!create.loading && !made"
    @after-leave="made = null"
  >
    <!-- the temporary password is shown here once and kept nowhere -->
    <div v-if="made" class="flex flex-col gap-4">
      <dl
        class="grid grid-cols-[auto_1fr] items-center gap-x-4 gap-y-2 text-sm"
      >
        <dt class="text-ink-gray-6">{{ __("Email") }}</dt>
        <dd class="font-mono text-ink-gray-9">{{ made.upn }}</dd>
        <dt class="text-ink-gray-6">{{ __("Temporary password") }}</dt>
        <dd class="flex items-center gap-2">
          <span class="font-mono text-ink-gray-9">{{
            made.temporary_password
          }}</span>
          <Button
            size="sm"
            variant="ghost"
            :aria-label="__('Copy the temporary password')"
            @click="copyToClipboard(made.temporary_password)"
          >
            <template #icon>
              <LucideCopy class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </dd>
      </dl>
      <p class="text-p-sm text-ink-gray-7">
        {{
          __(
            "Give it to the employee now: it is shown only once. They choose their own at first sign-in."
          )
        }}
      </p>
      <p
        v-if="!made.licensed"
        class="flex gap-2 rounded-lg bg-warning-soft px-3 py-2.5 text-p-sm text-warning"
        role="status"
      >
        <LucideTriangleAlert
          class="mt-0.5 size-4 shrink-0"
          aria-hidden="true"
        />
        {{
          __(
            "The license wasn't assigned ({0}). Ask IT to assign it, then refresh the status.",
            made.license_error || __("Microsoft refused it")
          )
        }}
      </p>
      <p
        v-else-if="made.grace_seat"
        class="flex gap-2 rounded-lg bg-warning-soft px-3 py-2.5 text-p-sm text-warning"
        role="status"
      >
        <LucideTriangleAlert
          class="mt-0.5 size-4 shrink-0"
          aria-hidden="true"
        />
        {{
          __(
            "The seat used is in a subscription that has expired or is unpaid. Tell IT."
          )
        }}
      </p>
    </div>
    <form v-else class="flex flex-col gap-3" @submit.prevent="submit">
      <div class="flex items-end gap-2">
        <TextInput
          v-model="username"
          class="flex-1"
          :label="__('Username')"
          autocomplete="off"
          spellcheck="false"
          :disabled="create.loading"
        />
        <span class="pb-1.5 font-mono text-sm text-ink-gray-6"
          >@{{ account?.domain }}</span
        >
      </div>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "Creates the account with a {0} license. The email is also set as the employee's company email.",
            account?.license
          )
        }}
      </p>
      <p
        v-if="create.error"
        class="rounded-lg bg-danger-soft px-3 py-2.5 text-p-sm text-danger"
        role="alert"
      >
        {{ errorText(create.error, __("The account wasn't created.")) }}
      </p>
    </form>
    <template #actions>
      <div class="flex justify-end gap-2">
        <template v-if="made">
          <Button variant="solid" :label="__('Done')" @click="dialog = false" />
        </template>
        <template v-else>
          <Button
            :label="__('Cancel')"
            :disabled="create.loading"
            @click="dialog = false"
          />
          <Button
            variant="solid"
            :label="__('Create account')"
            :disabled="!username.trim()"
            :loading="create.loading"
            @click="submit"
          />
        </template>
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { copyToClipboard, errorText } from "@/utils";
import { Button, createResource, Dialog, TextInput, toast } from "frappe-ui";
import { computed, ref } from "vue";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideClock from "~icons/lucide/clock";
import LucideCopy from "~icons/lucide/copy";
import LucideMail from "~icons/lucide/mail";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import HrAccountRow from "./HrAccountRow.vue";
import HrHubAccount from "./HrHubAccount.vue";

interface Account {
  user_id: string | null;
  status: "Active" | "License pending" | null;
  email: string | null;
  suggestion: string | null;
  domain: string;
  license: string;
  can_create: boolean;
  can_refresh: boolean;
}

interface Made {
  upn: string;
  licensed: boolean;
  license_error: string | null;
  temporary_password: string;
  grace_seat: boolean;
}

const props = defineProps<{
  employee: string;
  /** the Employee record, for the hub account's form */
  record: Record<string, any>;
}>();
const emit = defineEmits<{ (e: "created"): void }>();

const load = createResource({
  url: "helpdesk.api.hr_actions.get_m365_account",
  params: { employee: props.employee },
  auto: true,
});
const account = computed<Account | null>(() => load.data ?? null);
const active = computed(() => account.value?.status === "Active");
const pending = computed(() => !!account.value?.user_id && !active.value);
/** a User ID on the Microsoft 365 domain: their account was made outside this page, so the
 * ERP site has no Microsoft ID for it and would still offer to create one */
const existingEmail = computed(() => {
  const user: string = props.record.user_id || "";
  const domain = account.value?.domain;
  if (!domain || account.value?.user_id) return "";
  return user.toLowerCase().endsWith(`@${domain.toLowerCase()}`) ? user : "";
});
const line = computed(() => {
  if (account.value?.user_id) return account.value.email || "";
  if (existingEmail.value)
    return __("Already uses {0}, their User ID.", existingEmail.value);
  return __("No account yet. It is made with {0}.", account.value?.license);
});

const dialog = ref(false);
const username = ref("");
const made = ref<Made | null>(null);

function open() {
  username.value = account.value?.suggestion ?? "";
  create.reset();
  dialog.value = true;
}

const create = createResource({
  url: "helpdesk.api.hr_actions.create_m365_account",
  onSuccess(data: Made) {
    made.value = data;
    load.reload();
    emit("created");
  },
});

function submit() {
  if (!username.value.trim() || create.loading) return;
  create.submit({ employee: props.employee, username: username.value.trim() });
}

const refresh = createResource({
  url: "helpdesk.api.hr_actions.refresh_m365_status",
  onSuccess(status: string) {
    if (status === "Active") toast.success(__("The license is assigned."));
    else toast.info(__("Still no license. Ask IT to assign one."));
    load.reload();
  },
  onError(e: unknown) {
    toast.error(errorText(e, __("Couldn't read the status from Microsoft.")));
  },
});
</script>
