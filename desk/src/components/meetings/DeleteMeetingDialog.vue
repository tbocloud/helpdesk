<template>
  <Dialog
    :open="!!meeting"
    :title="__('Delete meeting?')"
    size="md"
    @update:open="(isOpen: boolean) => !isOpen && close()"
  >
    <p class="text-p-sm text-ink-gray-7">
      {{
        __(
          "{0} is removed for good, and everyone invited is told. A meeting that has started can only be cancelled.",
          meeting?.subject || ""
        )
      }}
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

/** the meeting to delete (not started yet); null keeps the dialog closed */
const meeting = defineModel<{ name: string; subject: string } | null>(
  "meeting",
  { default: null }
);

const emit = defineEmits<{ deleted: [name: string] }>();

function close() {
  meeting.value = null;
}

const remove = createResource({
  url: "helpdesk.api.meetings.delete_meeting",
  onSuccess(data: { name: string }) {
    toast.success(__("Meeting deleted. Attendees have been told."));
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
