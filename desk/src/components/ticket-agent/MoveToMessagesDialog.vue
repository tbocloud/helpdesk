<template>
  <Dialog v-model:open="open" :title="__('Move to Messages?')">
    <form
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="move"
    >
      <p class="text-p-sm text-ink-gray-7">
        {{
          __(
            "For a mail that isn't support: a job, a sales question, a partner. Its mails become a thread in Messages, where its team answers, and Copilot stops."
          )
        }}
      </p>
      <FormControl
        v-if="options.purposes.length"
        v-model="purpose"
        type="select"
        :label="__('What is it about?')"
        :options="choices"
        required
      />
      <p v-if="error" role="alert" class="text-p-sm text-danger">
        {{ error }}
      </p>
    </form>
    <template #actions="{ close }">
      <div class="flex justify-end gap-2">
        <Button :label="__('Cancel')" @click="close" />
        <Button
          variant="solid"
          type="submit"
          :form="formId"
          :label="__('Move to Messages')"
          :loading="moving"
          :disabled="!!options.purposes.length && !purpose"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { reloadTicket } from "@/composables/useTicket";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, call, Dialog, FormControl, toast } from "frappe-ui";
import { computed, ref, useId, watch } from "vue";
import { useRouter } from "vue-router";

export interface MoveOptions {
  can_move: boolean;
  /** The purposes a team answers; none while purposes are off. */
  purposes: { name: string; label: string }[];
  /** The AI's own guess, if it is one of them. */
  purpose: string;
}

const props = defineProps<{ ticket: string; options: MoveOptions }>();
const open = defineModel<boolean>("open", { required: true });

const router = useRouter();
const formId = `move-to-messages-${useId()}`;
const purpose = ref("");
const error = ref("");
const moving = ref(false);

const choices = computed(() => [
  { label: __("Choose…"), value: "" },
  ...props.options.purposes.map((p) => ({ label: p.label, value: p.name })),
]);

watch(
  open,
  (shown) => {
    if (!shown) return;
    purpose.value = props.options.purpose;
    error.value = "";
  },
  { immediate: true }
);

async function move() {
  if (moving.value) return;
  moving.value = true;
  error.value = "";
  try {
    const moved = await call("helpdesk.api.messages.move_to_messages", {
      ticket: props.ticket,
      purpose: purpose.value || null,
    });
    open.value = false;
    toast.success(__("Moved to Messages"));
    // someone who doesn't work that team's mail can't open it there
    if (moved.conversation) {
      router.push({
        name: "Messages",
        query: { c: moved.conversation, view: "all" },
      });
    } else {
      reloadTicket(props.ticket);
      router.push({ name: "TicketsAgent" });
    }
  } catch (e) {
    error.value = errorText(e, __("Not moved"));
  } finally {
    moving.value = false;
  }
}
</script>
