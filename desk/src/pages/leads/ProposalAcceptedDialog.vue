<template>
  <!-- the client said yes outside the proposal's page (email, a call, a signed copy):
       recorded with how (docs/proposals.md, Accepted outside the page) -->
  <Dialog
    :open="open"
    size="md"
    :title="__('Mark the proposal accepted?')"
    @update:open="(value: boolean) => !value && close()"
  >
    <form class="flex flex-col gap-4" @submit.prevent="submit">
      <p class="text-p-sm text-ink-gray-7">
        {{
          outside
            ? __(
                "For a client who accepted the proposal you sent outside the system. It shows Accepted, the lead moves to Closed – Won and the next document opens. This can't be undone."
              )
            : __(
                "For a client who said yes by email, on a call or on a signed copy instead of on the proposal's page. It shows Accepted as if they had accepted it there: the lead moves on and the next document is prepared. This can't be undone."
              )
        }}
      </p>
      <FormControl
        v-model="note"
        type="textarea"
        :label="__('How did the client accept? (required)')"
        :placeholder="__('e.g. The director confirmed by email on 27 Nov')"
        :rows="2"
        maxlength="500"
        required
      />
      <ErrorMessage v-if="error" :message="error" role="alert" />
      <div class="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <Button :label="__('Cancel')" :disabled="save.loading" @click="close" />
        <Button
          type="submit"
          variant="solid"
          :label="__('Mark accepted')"
          :loading="save.loading"
          :disabled="!note.trim()"
        />
      </div>
    </form>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  createResource,
  Dialog,
  ErrorMessage,
  FormControl,
  toast,
} from "frappe-ui";
import { ref, watch } from "vue";
import type { DocumentChain } from "./proposals";

const props = defineProps<{
  leadId: string;
  /** the proposal was sent outside the system (no page the client could accept on) */
  outside?: boolean;
}>();
const open = defineModel<boolean>("open", { required: true });
const emit = defineEmits<{
  /** recorded on the ERP site: the lead's chain as it is now */
  saved: [chain: DocumentChain];
}>();

const note = ref("");
const error = ref("");

watch(open, (value) => {
  if (!value) return;
  note.value = "";
  error.value = "";
});

function close() {
  if (!save.loading) open.value = false;
}

const save = createResource({
  url: "helpdesk.api.proposals.mark_accepted",
  method: "POST",
  onSuccess(chain: DocumentChain) {
    toast.success(__("Proposal marked accepted"));
    open.value = false;
    emit("saved", chain);
  },
  onError(e: unknown) {
    error.value = errorText(e, __("Couldn't mark it accepted. Try again."));
  },
});

function submit() {
  const text = note.value.trim();
  if (!text || save.loading) return;
  error.value = "";
  save.submit({ lead: props.leadId, note: text });
}
</script>
