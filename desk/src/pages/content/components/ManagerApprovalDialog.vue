<template>
  <Dialog v-model:open="open" :options="{ size: 'lg' }">
    <template #body-title>
      <h3 class="text-xl-semibold text-ink-gray-9">
        {{ __("Send for manager approval") }}
      </h3>
    </template>
    <template #body-content>
      <form
        id="manager-approval-form"
        class="flex flex-col gap-4"
        @submit.prevent="submit"
      >
        <p class="text-p-sm text-ink-gray-6">
          {{
            __(
              "Each manager gets the portal link and a 6-digit code by email. The posts move to Internal Review; once a manager approves one it shows as Manager Approved, and Send portal email then sends it to the client."
            )
          }}
        </p>

        <div
          class="rounded-lg border border-outline-gray-2 bg-surface-gray-1 px-3 py-2"
        >
          <p class="text-sm font-medium text-ink-gray-8">
            <span class="font-mono tabular-nums">{{ posts.length }}</span>
            {{
              posts.length === 1 ? __("post selected") : __("posts selected")
            }}
          </p>
          <ul class="mt-1 flex flex-col gap-0.5 text-sm text-ink-gray-6">
            <li v-for="post in shown" :key="post.name" class="truncate">
              {{ clientOf(post) }} · {{ copyOf(post) }}
            </li>
            <li v-if="posts.length > shown.length">
              {{ __("and {0} more", String(posts.length - shown.length)) }}
            </li>
          </ul>
        </div>

        <div
          v-if="access.loading && !access.data"
          class="h-16 animate-pulse rounded bg-surface-gray-2"
        />
        <div
          v-else-if="access.error"
          class="text-p-sm text-danger"
          role="alert"
        >
          {{ access.error.messages?.[0] || __("Couldn't load the managers") }}
        </div>
        <div
          v-else-if="access.data && !access.data.enabled"
          class="flex items-start gap-2 rounded-lg bg-warning-soft px-3 py-2.5 text-p-sm text-warning"
          role="status"
        >
          <LucideCircleAlert
            class="mt-0.5 size-4 shrink-0"
            aria-hidden="true"
          />
          {{
            __(
              "The content portal is turned off. Turn it on in Settings → Content."
            )
          }}
        </div>

        <template v-else-if="access.data">
          <div class="flex flex-col gap-1.5">
            <span class="text-xs text-ink-gray-5">{{ __("Managers") }} *</span>
            <div class="rounded bg-surface-gray-2 p-1">
              <EmailMultiSelect
                v-model="emails"
                scope="agents"
                allow-custom-email
                :validate="validateEmailWithZod"
                :placeholder="__('Add an agent or type an email')"
                :empty-placeholder="__('Type an email and press Enter')"
              />
            </div>
          </div>
          <div
            v-if="access.data.recent_emails.length"
            class="flex flex-col gap-1.5"
          >
            <span class="text-xs text-ink-gray-5">{{
              __("Sent to lately")
            }}</span>
            <div class="flex flex-wrap gap-2">
              <ChipToggle
                v-for="email in access.data.recent_emails"
                :key="email"
                :label="email"
                :pressed="emails.includes(email)"
                @toggle="toggle(email)"
              />
            </div>
          </div>
        </template>

        <ErrorMessage :message="error" />
      </form>
    </template>
    <template #actions>
      <div class="flex justify-end gap-2">
        <Button :label="__('Cancel')" @click="open = false" />
        <Button
          variant="solid"
          type="submit"
          form="manager-approval-form"
          :label="__('Send for approval')"
          :loading="send.loading"
          :disabled="!canSend"
        >
          <template #prefix
            ><LucideMail class="size-4" aria-hidden="true"
          /></template>
        </Button>
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import EmailMultiSelect from "@/components/EmailMultiSelect.vue";
import { __ } from "@/translation";
import { validateEmailWithZod } from "@/utils";
import { Button, createResource, Dialog, ErrorMessage, toast } from "frappe-ui";
import { computed, ref, watch } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideMail from "~icons/lucide/mail";
import { clientOf, copyOf, type ContentPost } from "../constants";
import ChipToggle from "./ChipToggle.vue";

const props = defineProps<{ posts: ContentPost[] }>();
const open = defineModel<boolean>("open", { default: false });
const emit = defineEmits<{ (e: "sent"): void }>();

const emails = ref<string[]>([]);
const error = ref("");

const shown = computed(() => props.posts.slice(0, 5));
const canSend = computed(
  () => !!props.posts.length && !!access.data?.enabled && !!emails.value.length
);

const access = createResource({
  url: "helpdesk.api.content_portal.get_manager_access",
});

watch(open, (isOpen) => {
  if (!isOpen) return;
  emails.value = [];
  error.value = "";
  access.reload();
});

function toggle(email: string) {
  emails.value = emails.value.includes(email)
    ? emails.value.filter((e) => e !== email)
    : [...emails.value, email];
}

const send = createResource({
  url: "helpdesk.api.content_portal.send_for_manager_approval",
  onSuccess(data: { sent: number; emailed: string[]; waiting: string[] }) {
    toast.success(
      data.sent === 1
        ? __("1 post sent for manager approval")
        : __("{0} posts sent for manager approval", String(data.sent))
    );
    if (data.waiting.length)
      toast.warning(
        __(
          "{0} got a code under a minute ago, so no new email went out. They see these posts when they sign in.",
          data.waiting.join(", ")
        )
      );
    open.value = false;
    emit("sent");
  },
  onError(e: { messages?: string[] }) {
    error.value = e.messages?.[0] || __("Couldn't send for approval");
  },
});

function submit() {
  error.value = "";
  if (!canSend.value) return;
  send.submit({
    posts: props.posts.map((p) => p.name),
    emails: emails.value,
  });
}
</script>
