<template>
  <Dialog v-model:open="open" :options="{ size: 'lg' }">
    <template #body-title>
      <h3 class="text-xl-semibold text-ink-gray-9">
        {{ __("Send client portal email") }}
      </h3>
    </template>
    <template #body-content>
      <form
        id="share-portal-form"
        class="flex flex-col gap-4"
        @submit.prevent="submit"
      >
        <p class="text-p-sm text-ink-gray-6">
          {{
            __(
              "The client gets the portal link and a 6-digit code by email. They sign in to review, approve and comment on posts that are in Client Review."
            )
          }}
        </p>

        <Link
          v-model="customer"
          doctype="HD Customer"
          :label="__('Customer') + ' *'"
          :placeholder="__('Select customer')"
        />
        <BranchSelect
          v-model="branch"
          :customer="customer"
          :label="__('Branch')"
          :description="
            __(
              'A branch\'s approvers see only that branch\'s posts. Whole customer: every post.'
            )
          "
        />

        <div
          v-if="customer && access.loading && !access.data"
          class="h-20 animate-pulse rounded bg-surface-gray-2"
        />
        <div
          v-else-if="access.error"
          class="text-p-sm text-danger"
          role="alert"
        >
          {{ access.error.messages?.[0] || __("Couldn't load portal access") }}
        </div>

        <template v-else-if="customer && access.data">
          <div
            v-if="!access.data.enabled"
            class="flex items-start gap-2 rounded-lg bg-warning-soft px-3 py-2.5 text-p-sm text-warning"
            role="status"
          >
            <LucideCircleAlert
              class="mt-0.5 size-4 shrink-0"
              aria-hidden="true"
            />
            {{
              __(
                "The client portal is turned off. Turn it on in Settings → Content."
              )
            }}
          </div>

          <template v-else>
            <FormControl
              v-if="access.data.emails.length"
              v-model="choice"
              type="select"
              :label="__('Send to')"
              :options="[
                ...access.data.emails,
                { label: __('Another email…'), value: OTHER },
              ]"
            />
            <FormControl
              v-if="choice === OTHER || !access.data.emails.length"
              v-model="typedEmail"
              type="email"
              :label="access.data.emails.length ? __('Email') : __('Send to')"
              :placeholder="__('client@company.com')"
              :description="
                branch
                  ? __(
                      'Saved as an approver of {0} so they can sign in.',
                      branch
                    )
                  : __(
                      'Saved as a contact of {0} so they can sign in.',
                      customer
                    )
              "
              required
            />

            <section
              v-if="access.data.posts_in_review"
              class="flex flex-col gap-2 rounded-lg bg-info-soft p-3"
              :aria-label="__('Waiting for the client\'s review')"
            >
              <p
                class="flex items-center gap-2 text-sm font-medium text-ink-gray-9"
              >
                <LucideHourglass
                  class="size-4 shrink-0 text-info"
                  aria-hidden="true"
                />
                <span>
                  <span class="font-mono tabular-nums">{{
                    access.data.posts_in_review
                  }}</span>
                  {{
                    access.data.posts_in_review === 1
                      ? __("post is already waiting for the client's review")
                      : __("posts are already waiting for the client's review")
                  }}
                </span>
              </p>
              <ul
                class="flex max-h-48 flex-col divide-y divide-outline-gray-1 overflow-y-auto rounded-md border border-outline-gray-2 bg-surface-base"
              >
                <li
                  v-for="post in inReview"
                  :key="post.name"
                  class="flex items-center gap-3 px-3 py-2"
                >
                  <span
                    class="w-28 shrink-0 font-mono text-xs tabular-nums text-ink-gray-6"
                    >{{ dayjs(post.publish_on).format("D MMM, h:mm A") }}</span
                  >
                  <span class="min-w-0 flex-1 truncate text-sm text-ink-gray-8">
                    {{ copyOf(post) }}
                  </span>
                  <span
                    v-if="post.branch"
                    class="shrink-0 truncate text-xs text-ink-gray-5"
                    >{{ post.branch }}</span
                  >
                </li>
              </ul>
              <p class="text-p-xs text-ink-gray-6">
                {{
                  __(
                    "The email reminds them to review these too. They're already on the portal."
                  )
                }}
              </p>
            </section>
            <p v-else-if="!ready.length" class="text-p-sm text-ink-gray-5">
              {{
                __(
                  "No posts are waiting for their review. Move posts to Client Review so they show up for approval."
                )
              }}
            </p>

            <section
              class="flex flex-col gap-2"
              :aria-label="__('Manager-approved entries')"
            >
              <div class="flex items-center gap-2">
                <p class="min-w-0 flex-1 text-sm font-medium text-ink-gray-8">
                  {{ __("Manager-approved entries · {0}", periodLabel) }}
                </p>
                <label
                  v-if="ready.length"
                  class="inline-flex cursor-pointer items-center gap-2 text-sm text-ink-gray-7"
                >
                  <input
                    type="checkbox"
                    class="size-4 text-brand"
                    :checked="picked.length === ready.length"
                    :indeterminate="
                      !!picked.length && picked.length < ready.length
                    "
                    @change="
                      picked =
                        picked.length === ready.length
                          ? []
                          : ready.map((p) => p.name)
                    "
                  />
                  {{ __("Select all") }}
                </label>
              </div>
              <ul
                v-if="ready.length"
                class="flex max-h-60 flex-col divide-y divide-outline-gray-1 overflow-y-auto rounded-lg border border-outline-gray-2"
              >
                <li v-for="post in ready" :key="post.name">
                  <label
                    class="flex cursor-pointer items-center gap-3 px-3 py-2 hover:bg-surface-gray-1"
                  >
                    <input
                      v-model="picked"
                      type="checkbox"
                      class="size-4 shrink-0 text-brand"
                      :value="post.name"
                    />
                    <span
                      class="w-28 shrink-0 font-mono text-xs tabular-nums text-ink-gray-6"
                      >{{
                        dayjs(post.publish_on).format("D MMM, h:mm A")
                      }}</span
                    >
                    <span
                      class="min-w-0 flex-1 truncate text-sm text-ink-gray-8"
                    >
                      {{ copyOf(post) }}
                    </span>
                    <span
                      v-if="post.branch"
                      class="shrink-0 truncate text-xs text-ink-gray-5"
                      >{{ post.branch }}</span
                    >
                  </label>
                </li>
              </ul>
              <p
                v-else
                class="rounded-lg border border-dashed border-outline-gray-2 px-3 py-4 text-center text-p-sm text-ink-gray-5"
              >
                {{
                  __(
                    "No manager-approved entries for this client in {0}. The email still sends the portal link.",
                    periodLabel
                  )
                }}
              </p>
              <p v-if="picked.length" class="text-p-sm text-ink-gray-5">
                {{
                  picked.length === 1
                    ? __("1 entry goes to Client Review with this email.")
                    : __(
                        "{0} entries go to Client Review with this email.",
                        String(picked.length)
                      )
                }}
              </p>
            </section>

            <section
              v-if="notApproved.length"
              class="flex flex-col gap-2"
              :aria-label="__('Not approved by the manager')"
            >
              <p class="text-sm font-medium text-ink-gray-8">
                {{ __("Not approved by the manager · {0}", periodLabel) }}
              </p>
              <ul
                class="flex max-h-60 flex-col divide-y divide-outline-gray-1 overflow-y-auto rounded-lg border border-outline-gray-2"
              >
                <li
                  v-for="post in notApproved"
                  :key="post.name"
                  class="flex flex-col gap-1 px-3 py-2"
                >
                  <div class="flex items-center gap-3">
                    <span
                      class="w-28 shrink-0 font-mono text-xs tabular-nums text-ink-gray-6"
                      >{{
                        dayjs(post.publish_on).format("D MMM, h:mm A")
                      }}</span
                    >
                    <span
                      class="min-w-0 flex-1 truncate text-sm text-ink-gray-8"
                    >
                      {{ copyOf(post) }}
                    </span>
                    <span
                      v-if="post.status === 'Internal Review'"
                      class="inline-flex shrink-0 items-center gap-1 rounded-full bg-warning-soft px-2 py-0.5 text-xs text-warning"
                    >
                      <LucideClock class="size-3" aria-hidden="true" />
                      {{ __("Waiting for manager") }}
                    </span>
                    <span
                      v-else-if="
                        post.status === MANAGER_REJECTED ||
                        post.manager_decision === 'Rejected'
                      "
                      class="inline-flex shrink-0 items-center gap-1 rounded-full bg-danger-soft px-2 py-0.5 text-xs text-danger"
                    >
                      <LucideCircleX class="size-3" aria-hidden="true" />
                      {{ __("Rejected") }}
                    </span>
                    <span
                      v-else
                      class="inline-flex shrink-0 items-center gap-1 rounded-full bg-danger-soft px-2 py-0.5 text-xs text-danger"
                    >
                      <LucidePencil class="size-3" aria-hidden="true" />
                      {{ __("Changes requested") }}
                    </span>
                  </div>
                  <p
                    v-if="post.manager_feedback"
                    class="pl-[7.75rem] text-p-xs text-ink-gray-6"
                  >
                    {{ post.manager_feedback }}
                  </p>
                </li>
              </ul>
              <p class="text-p-sm text-ink-gray-5">
                {{
                  __(
                    "These stay with the team until the manager approves them."
                  )
                }}
              </p>
            </section>
          </template>
        </template>

        <div
          v-if="access.data?.portal_url"
          class="flex flex-col gap-1.5 border-t border-outline-gray-2 pt-4"
        >
          <span class="text-xs text-ink-gray-5">{{ __("Portal link") }}</span>
          <div class="flex flex-wrap items-center gap-2">
            <code
              class="min-w-0 flex-1 truncate rounded bg-surface-gray-2 px-2.5 py-1.5 font-mono text-sm text-ink-gray-8"
              >{{ access.data.portal_url }}</code
            >
            <Button :label="__('Copy')" @click="copyLink">
              <template #prefix
                ><LucideCopy class="size-4" aria-hidden="true"
              /></template>
            </Button>
            <Button :label="__('Open portal')" :link="access.data.portal_url">
              <template #prefix
                ><LucideExternalLink class="size-4" aria-hidden="true"
              /></template>
            </Button>
          </div>
        </div>

        <ErrorMessage :message="error" />
      </form>
    </template>
    <template #actions>
      <div class="flex justify-end gap-2">
        <Button :label="__('Close')" @click="open = false" />
        <Button
          variant="solid"
          type="submit"
          form="share-portal-form"
          :label="__('Send email')"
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
import { Link } from "@/components";
import { __ } from "@/translation";
import {
  Button,
  createResource,
  Dialog,
  dayjs,
  ErrorMessage,
  FormControl,
  toast,
} from "frappe-ui";
import { computed, ref, watch } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideClock from "~icons/lucide/clock";
import LucideCopy from "~icons/lucide/copy";
import LucideExternalLink from "~icons/lucide/external-link";
import LucideHourglass from "~icons/lucide/hourglass";
import LucideMail from "~icons/lucide/mail";
import LucidePencil from "~icons/lucide/pencil";
import LucideCircleX from "~icons/lucide/circle-x";
import { copyOf, MANAGER_REJECTED } from "../constants";
import BranchSelect from "./BranchSelect.vue";

interface ReadyPost {
  name: string;
  title?: string;
  format?: string;
  branch?: string | null;
  publish_on: string;
}

interface NotApprovedPost extends ReadyPost {
  status: "Internal Review" | "Changes Requested" | "Manager Rejected";
  manager_decision?: string | null;
  manager_feedback?: string | null;
}

interface PortalAccess {
  enabled: boolean;
  emails: string[];
  posts_in_review: number;
  // the account's posts already in Client Review, which the client hasn't decided on
  in_review: ReadyPost[];
  // manager-approved posts in the period, which this email can send to the client
  ready: ReadyPost[];
  // the period's posts the manager hasn't approved, shown but not sendable
  not_approved: NotApprovedPost[];
  portal_url: string;
}

const OTHER = "__other__";

const props = defineProps<{
  customer?: string;
  branch?: string;
  // the period the calendar shows: its manager-approved entries are offered
  start: string;
  end: string;
  periodLabel: string;
}>();
const open = defineModel<boolean>("open", { default: false });
const emit = defineEmits<{ (e: "sent"): void }>();

const customer = ref("");
const branch = ref("");
const choice = ref("");
const typedEmail = ref("");
const error = ref("");
// the manager-approved entries ticked to go to the client; all of them to begin with
const picked = ref<string[]>([]);

const access = createResource({
  url: "helpdesk.api.content_portal.get_portal_access",
  makeParams: () => ({
    customer: customer.value,
    branch: branch.value || undefined,
    start: props.start,
    end: props.end,
  }),
  onSuccess(data: PortalAccess) {
    choice.value = data.emails[0] || OTHER;
    picked.value = data.ready.map((p) => p.name);
  },
});
const ready = computed<ReadyPost[]>(() => access.data?.ready || []);
const inReview = computed<ReadyPost[]>(() => access.data?.in_review || []);
const notApproved = computed<NotApprovedPost[]>(
  () => access.data?.not_approved || []
);

const email = computed(() =>
  choice.value === OTHER || !access.data?.emails.length
    ? typedEmail.value.trim()
    : choice.value
);
const canSend = computed(
  () => !!customer.value && !!access.data?.enabled && !!email.value
);

let loadedFor: string | null = null;
function load() {
  const key = `${customer.value}\u0000${branch.value}`;
  if (key === loadedFor) return;
  loadedFor = key;
  error.value = "";
  access.reset();
  picked.value = [];
  if (customer.value) access.reload();
}

watch(open, (isOpen) => {
  if (!isOpen) return;
  typedEmail.value = "";
  loadedFor = null;
  customer.value = props.customer || "";
  branch.value = props.branch || "";
  load();
});

watch([customer, branch], () => open.value && load());

const send = createResource({
  url: "helpdesk.api.content_portal.send_portal_access",
  onSuccess(data: {
    success: boolean;
    message: string;
    sent_to_client?: number;
  }) {
    if (!data.success) {
      error.value = data.message;
      return;
    }
    toast.success(__("Portal email sent to {0}", email.value));
    if (data.sent_to_client) {
      toast.success(
        data.sent_to_client === 1
          ? __("1 manager-approved post moved to Client Review")
          : __(
              "{0} manager-approved posts moved to Client Review",
              String(data.sent_to_client)
            )
      );
      emit("sent");
    }
    open.value = false;
  },
  onError(e: { messages?: string[] }) {
    error.value = e.messages?.[0] || __("Couldn't send the email");
  },
});

function submit() {
  error.value = "";
  if (!canSend.value) return;
  send.submit({
    customer: customer.value,
    email: email.value,
    branch: branch.value || undefined,
    posts: JSON.stringify(picked.value),
  });
}

async function copyLink() {
  try {
    await navigator.clipboard.writeText(access.data.portal_url);
    toast.success(__("Link copied"));
  } catch {
    toast.error(__("Couldn't copy. Select the link and copy it yourself."));
  }
}
</script>
