<template>
  <Dialog v-model:open="open" :options="{ size: 'md' }">
    <template #body-title>
      <div class="flex flex-col gap-0.5">
        <h3 class="text-xl-semibold text-ink-gray-9">{{ copy.title }}</h3>
        <p v-if="post" class="truncate text-p-sm text-ink-gray-5">
          {{ copyOf(post) }} · {{ platformsOf(post).join(", ") }}
        </p>
      </div>
    </template>
    <template #body-content>
      <form
        v-if="post && action"
        id="entry-action-form"
        class="flex flex-col gap-4"
        @submit.prevent="submit"
      >
        <p v-if="copy.help" class="text-p-sm text-ink-gray-6">
          {{ copy.help }}
        </p>

        <FormControl
          v-if="action === 'publish'"
          v-model="url"
          type="url"
          :label="__('Published URL')"
          :placeholder="__('https://instagram.com/p/…')"
          required
        />

        <template v-if="action === 'postpone'">
          <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <FormControl
              v-model="date"
              type="date"
              :label="__('New posting date')"
              required
            />
            <FormControl
              v-model="time"
              type="time"
              format="h:mm A"
              :interval="5"
              :label="__('Time')"
              required
            />
          </div>
          <FormControl
            v-model="reason"
            type="textarea"
            :rows="3"
            :label="__('Reason')"
            :placeholder="__('e.g. Client approval delayed, creative pending')"
            required
          />
        </template>

        <FormControl
          v-if="action === 'head_send_back'"
          v-model="reason"
          type="textarea"
          :rows="3"
          :label="__('What needs to change')"
          :placeholder="__('e.g. Use the new logo, shorten the caption')"
          required
        />

        <FormControl
          v-if="action === 'cancel'"
          v-model="reason"
          type="textarea"
          :rows="3"
          :label="__('Reason (optional)')"
          :placeholder="__('Why is this post dropped?')"
        />

        <template v-if="action === 'assign'">
          <!-- picks made before everyone on the role loads would be overwritten -->
          <RoleHoursField
            v-if="teamLoaded"
            v-model:people="people"
            v-model:hours="hours"
            :label="__(roleLabel)"
            :placeholder="__('Pick one or more people')"
          />
          <p v-else-if="!error" class="text-p-sm text-ink-gray-5">
            {{ __("Loading who is on this role…") }}
          </p>
          <FormControl
            v-if="teamLoaded && people.length"
            v-model="due"
            type="date"
            :label="__('Due date')"
            :description="dueNote"
            required
          />
          <DueDateNote v-if="teamLoaded && people.length" :date="due" content />
          <p class="text-p-sm text-ink-gray-5">
            {{
              __(
                "Everyone on this gets the post's task for it, with these hours and due date. Remove everyone to unassign."
              )
            }}
          </p>
        </template>

        <MetaPublishPanel
          v-if="action === 'meta'"
          :post="post"
          :open="open"
          @changed="emit('done')"
        />

        <ErrorMessage :message="error" />
      </form>
    </template>
    <template #actions>
      <div class="flex justify-end gap-2">
        <Button :label="__('Close')" @click="open = false" />
        <Button
          v-if="action !== 'meta'"
          :variant="action === 'cancel' ? 'subtle' : 'solid'"
          :theme="action === 'cancel' ? 'red' : undefined"
          type="submit"
          form="entry-action-form"
          :loading="saving"
          :disabled="!teamLoaded"
          :label="copy.submit"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import DueDateNote from "@/components/DueDateNote.vue";
import { __ } from "@/translation";
import {
  Button,
  call,
  dayjs,
  Dialog,
  ErrorMessage,
  FormControl,
  toast,
} from "frappe-ui";
import { computed, ref, watch } from "vue";
import MetaPublishPanel from "./MetaPublishPanel.vue";
import RoleHoursField from "./RoleHoursField.vue";
import {
  type ContentPost,
  type EntryAction,
  platformsOf,
  TEAM_ROLES,
  type TeamRole,
  copyOf,
} from "../constants";

const props = defineProps<{
  post: ContentPost | null;
  action: EntryAction | null;
  role?: TeamRole;
  // postpone: start on this time (where the post was dragged on the calendar)
  publishOn?: string;
}>();
const open = defineModel<boolean>("open", { default: false });
const emit = defineEmits<{ (e: "done"): void }>();

const url = ref("");
const date = ref("");
const time = ref("10:00");
const reason = ref("");
const people = ref<string[]>([]);
const hours = ref<number | string | null>(null);
const due = ref("");
const publishDay = computed(() =>
  props.post?.publish_on
    ? dayjs(props.post.publish_on).format("YYYY-MM-DD")
    : undefined
);
// any date can be picked; one after go-live or in the past is only pointed out
// a date can be both (a post that already went live), so both notes show
const dueNote = computed(() => {
  const notes: string[] = [];
  if (due.value && publishDay.value && due.value > publishDay.value)
    notes.push(
      __(
        "This is after the post goes live on {0}.",
        dayjs(publishDay.value).format("D MMM")
      )
    );
  if (due.value && due.value < dayjs().format("YYYY-MM-DD"))
    notes.push(
      __(
        "This date has already passed, so the task will show as overdue unless it's on hold."
      )
    );
  return notes.length
    ? notes.join(" ")
    : __("When the task is due. Set from the posting date; change it here.");
});
const error = ref("");
const saving = ref(false);
// saving before everyone on the role has loaded would take the others off it
const teamLoaded = ref(true);
let teamRequest = 0;

const roleLabel = computed(
  () => TEAM_ROLES.find((r) => r.field === props.role)?.label || "Assign"
);

const copy = computed(() => {
  switch (props.action) {
    case "publish":
      return {
        title: __("Mark as published"),
        help: __("Paste the link to the live post."),
        submit: __("Mark published"),
      };
    case "postpone":
      return {
        title: __("Postpone"),
        help: __(
          "Pick the new date and say why. The reason is kept on the post's history."
        ),
        submit: __("Postpone"),
      };
    case "head_approve":
      return {
        title: __("Approve this post"),
        help: __(
          "The client has approved it. Once you approve, the team can schedule and publish it, and the digital marketer is told."
        ),
        submit: __("Approve"),
      };
    case "head_send_back":
      return {
        title: __("Send back to the team"),
        help: __(
          "It moves to Changes Requested, and the writer, designer and video editor are told what to change."
        ),
        submit: __("Send back"),
      };
    case "meta":
      return props.post?.status === "Published"
        ? {
            title: __("Boost this post"),
            help: __("Pay to show this live post to more people."),
            submit: "",
          }
        : {
            title: __("Publish to Meta"),
            help: __(
              "Post this approved entry to the client's Facebook Page and Instagram from here."
            ),
            submit: "",
          };
    case "cancel":
      return {
        title: __("Cancel this post"),
        help: __(
          "It leaves the calendar and never triggers a missed-post alert. You can find it again with the Cancelled filter."
        ),
        submit: __("Cancel post"),
      };
    default:
      return {
        title: __("Assign {0}", __(roleLabel.value).toLowerCase()),
        help: "",
        submit: __("Save"),
      };
  }
});

watch(open, (isOpen) => {
  if (!isOpen || !props.post) return;
  error.value = "";
  reason.value = "";
  url.value = props.post.published_url || "";
  people.value =
    props.role && props.post[props.role] ? [props.post[props.role]!] : [];
  // 0 shows as an empty box, the same as never estimated
  hours.value = (props.role && props.post[`${props.role}_hours`]) || null;
  const request = ++teamRequest;
  teamLoaded.value = true;
  due.value = "";
  if (props.action === "assign" && props.role) {
    const role = props.role;
    const name = props.post.name;
    teamLoaded.value = false;
    // the post list only carries the main person; everyone else comes from here
    Promise.all([
      call("helpdesk.api.content_board.get_team_task_status", {
        posts: [name],
      }),
      call("helpdesk.api.content_board.get_role_due", { post: name, role }),
    ])
      .then(([team, roleDue]) => {
        if (request !== teamRequest) return;
        const onRole = team?.[name]?.[role];
        if (onRole?.length)
          people.value = onRole.map((p: { user: string }) => p.user);
        due.value = roleDue || "";
        teamLoaded.value = true;
      })
      .catch((e: any) => {
        if (request !== teamRequest) return;
        error.value =
          e?.messages?.[0] ||
          __("Couldn't load who is on this role. Close and try again.");
      });
  }
  if (props.publishOn) {
    date.value = dayjs(props.publishOn).format("YYYY-MM-DD");
    time.value = dayjs(props.publishOn).format("HH:mm");
    return;
  }
  const next = dayjs(props.post.publish_on || undefined).add(1, "day");
  date.value = next.format("YYYY-MM-DD");
  time.value = props.post.publish_on
    ? dayjs(props.post.publish_on).format("HH:mm")
    : "10:00";
});

async function submit() {
  // the Meta panel has its own buttons; Enter in its fields must not run another action
  if (!teamLoaded.value || props.action === "meta") return;
  const post = props.post!;
  error.value = "";
  saving.value = true;
  try {
    if (props.action === "publish") {
      await call("frappe.client.set_value", {
        doctype: "HD Content Post",
        name: post.name,
        fieldname: { status: "Published", published_url: url.value.trim() },
      });
      toast.success(__("Marked as published"));
    } else if (props.action === "postpone") {
      await call("helpdesk.api.content_board.postpone", {
        post: post.name,
        publish_on: `${date.value} ${time.value}:00`,
        reason: reason.value,
      });
      toast.success(
        __(
          "Moved to {0}",
          dayjs(`${date.value} ${time.value}`).format("D MMM, h:mm A")
        )
      );
    } else if (props.action === "head_approve") {
      await call("helpdesk.api.content_board.head_approve", {
        post: post.name,
      });
      toast.success(__("Approved"));
    } else if (props.action === "head_send_back") {
      await call("helpdesk.api.content_board.head_send_back", {
        post: post.name,
        reason: reason.value,
      });
      toast.success(__("Sent back to the team"));
    } else if (props.action === "cancel") {
      await call("helpdesk.api.content_board.cancel", {
        post: post.name,
        reason: reason.value,
      });
      toast.success(__("Post cancelled"));
    } else {
      await call("helpdesk.api.content_board.assign", {
        post: post.name,
        role: props.role,
        users: people.value,
        // the box starts with the post's hours, so empty means none
        hours: Number(hours.value) || 0,
        due: due.value || undefined,
      });
      toast.success(
        people.value.length ? __("Team updated") : __("Unassigned")
      );
    }
    open.value = false;
    emit("done");
  } catch (e: any) {
    error.value = e?.messages?.[0] || __("Something went wrong. Try again.");
  } finally {
    saving.value = false;
  }
}
</script>
