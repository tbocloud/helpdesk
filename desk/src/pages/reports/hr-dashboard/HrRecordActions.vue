<template>
  <!-- approve, reject (with a reason) or submit one ERP record, or mark a submitted
       onboarding completed, as the signed-in person -->
  <div class="flex shrink-0 items-center justify-end gap-1.5">
    <Button
      v-for="action in actions"
      :key="action"
      size="sm"
      :variant="action === 'reject' ? 'ghost' : 'subtle'"
      :label="LABELS[action]"
      :loading="act.loading && doing === action"
      :disabled="act.loading"
      :aria-label="`${LABELS[action]} ${name}`"
      @click="action === 'reject' ? (rejecting = true) : run(action)"
    />
    <Dialog
      v-model:open="rejecting"
      :title="__('Reject {0}', name)"
      :message="__('The reason is kept on the record on the ERP site.')"
    >
      <Textarea
        v-model="reason"
        :label="__('Reason')"
        :rows="3"
        :placeholder="__('Why it is rejected')"
      />
      <template #actions>
        <div class="flex justify-end gap-2">
          <Button :label="__('Cancel')" @click="rejecting = false" />
          <Button
            variant="solid"
            theme="red"
            :label="__('Reject')"
            :disabled="!reason.trim()"
            :loading="act.loading"
            @click="run('reject')"
          />
        </div>
      </template>
    </Dialog>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, Dialog, Textarea, toast } from "frappe-ui";
import { ref } from "vue";
import type { RecordAction } from "./hrSteps";

const props = defineProps<{
  doctype: string;
  name: string;
  actions: RecordAction[];
}>();
const emit = defineEmits<{ (e: "done"): void }>();

const LABELS: Record<RecordAction, string> = {
  approve: __("Approve"),
  reject: __("Reject"),
  submit: __("Submit"),
  complete: __("Mark completed"),
};
const rejecting = ref(false);
const reason = ref("");
const doing = ref<RecordAction | null>(null);

const act = createResource({
  url: "helpdesk.api.hr_actions.act_on_hr_record",
  onSuccess() {
    const done = {
      approve: __("{0} approved", props.name),
      reject: __("{0} rejected", props.name),
      submit: __("{0} submitted", props.name),
      complete: __("{0} marked completed", props.name),
    };
    toast.success(done[doing.value ?? "submit"]);
    rejecting.value = false;
    reason.value = "";
    emit("done");
  },
  onError(e: unknown) {
    toast.error(errorText(e, __("The ERP site didn't take that.")));
  },
});

function run(action: RecordAction) {
  doing.value = action;
  act.submit({
    doctype: props.doctype,
    name: props.name,
    action,
    reason: action === "reject" ? reason.value.trim() : undefined,
  });
}
</script>
