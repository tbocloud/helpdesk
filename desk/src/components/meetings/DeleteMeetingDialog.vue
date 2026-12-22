<template>
  <Dialog
    :open="!!meeting"
    :title="__('Delete meeting?')"
    size="md"
    @update:open="(isOpen: boolean) => !isOpen && close()"
  >
    <p class="text-p-sm text-ink-gray-7">
      {{ message }}
    </p>
    <template #actions>
      <div class="flex justify-end gap-2">
        <Button :label="__('Keep it')" @click="close" />
        <Button
          variant="solid"
          theme="red"
          :label="__('Delete meeting')"
          :loading="remove.loading"
          @click="confirm"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, Dialog, createResource, toast } from "frappe-ui";
import { computed } from "vue";

/** the meeting to delete: its organiser's before it starts, any for a Meetings Admin;
 * null keeps the dialog closed */
const meeting = defineModel<{
  name: string;
  subject: string;
  status?: string;
} | null>("meeting", { default: null });

/** still to happen or under way: its people are told; a past one goes quietly */
const live = computed(() =>
  ["Scheduled", "In Progress", undefined].includes(meeting.value?.status)
);

const message = computed(() => {
  const subject = meeting.value?.subject || "";
  if (meeting.value?.status === "Scheduled" || !meeting.value?.status)
    return __(
      "{0} is removed for good, and everyone invited is told.",
      subject
    );
  if (live.value)
    return __(
      "{0} is under way. It is removed for good with its minutes of meeting, and everyone invited is told. Tasks given from its action items stay.",
      subject
    );
  return __(
    "{0} is removed for good with its minutes of meeting. Nobody is emailed. Tasks given from its action items stay.",
    subject
  );
});

const emit = defineEmits<{ deleted: [name: string] }>();

function close() {
  meeting.value = null;
}

const remove = createResource({
  url: "helpdesk.api.meetings.delete_meeting",
  onSuccess(data: { name: string; told: boolean }) {
    toast.success(
      data.told
        ? __("Meeting deleted. Attendees have been told.")
        : __("Meeting deleted.")
    );
    close();
    emit("deleted", data.name);
  },
  onError(err: unknown) {
    toast.error(errorText(err, __("Couldn't delete the meeting.")));
  },
});

function confirm() {
  if (!meeting.value || remove.loading) return;
  remove.submit({ meeting: meeting.value.name });
}
</script>
