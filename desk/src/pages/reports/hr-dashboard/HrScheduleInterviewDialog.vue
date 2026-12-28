<template>
  <!-- interviews for an applicant: the next round, and more up to MAX_ROUNDS when wanted -->
  <Dialog v-model:open="open" :title="__('Schedule interview')" size="4xl">
    <div class="flex flex-col gap-4">
      <p class="text-p-sm text-ink-gray-7">
        {{
          __(
            "For {0}. Only this round is needed; add the others now or later.",
            applicant.applicant_name || applicant.name
          )
        }}
      </p>
      <HrInterviewRound
        v-for="(round, index) in rounds"
        :key="round.key"
        ref="forms"
        v-model:round="round.round"
        :number="interviews.length + index + 1"
        :applicant="applicant"
        :taken="takenBesides(round)"
        :removable="rounds.length > 1"
        @remove="rounds = rounds.filter((r) => r !== round)"
      />
      <Button
        v-if="interviews.length + rounds.length < MAX_ROUNDS"
        class="w-fit"
        :label="
          __(
            'Add round {0} (optional)',
            String(interviews.length + rounds.length + 1)
          )
        "
        @click="add"
      >
        <template #prefix>
          <LucidePlus class="size-4" aria-hidden="true" />
        </template>
      </Button>
    </div>

    <template #actions>
      <div class="flex flex-wrap justify-end gap-2">
        <Button :label="__('Cancel')" @click="open = false" />
        <Button
          variant="solid"
          :label="
            rounds.length > 1
              ? __('Schedule {0} rounds', String(rounds.length))
              : __('Schedule')
          "
          :loading="saving"
          @click="schedule"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button, Dialog, toast } from "frappe-ui";
import { ref } from "vue";
import LucidePlus from "~icons/lucide/plus";
import HrInterviewRound from "./HrInterviewRound.vue";
import type { ApplicantInterview, Doc } from "./hrRecord";

const MAX_ROUNDS = 3;

type Round = { key: number; round: string };

const props = defineProps<{
  /** the Job Applicant */
  applicant: Doc;
  /** those they already have */
  interviews: ApplicantInterview[];
}>();
const open = defineModel<boolean>("open", { required: true });
const emit = defineEmits<{ (e: "scheduled"): void }>();

let lastKey = 0;
const newRound = (): Round => ({ key: ++lastKey, round: "" });
const rounds = ref<Round[]>([newRound()]);
const forms = ref<InstanceType<typeof HrInterviewRound>[]>([]);

function add() {
  rounds.value.push(newRound());
}

/** the rounds this one can't repeat: HRMS takes each once per applicant */
function takenBesides(round: Round) {
  return [
    ...props.interviews.map((i) => i.round),
    ...rounds.value.filter((r) => r !== round).map((r) => r.round),
  ].filter(Boolean);
}

const saving = ref(false);
async function schedule() {
  // every round is checked before the first is saved; refs aren't kept in the list's order
  const ordered = [...forms.value].sort((a, b) => a.number - b.number);
  if (ordered.map((form) => form.check()).includes(false)) return;
  saving.value = true;
  const queue = [...rounds.value];
  let done = 0;
  for (const form of ordered) {
    if (!(await form.save())) break;
    done++;
  }
  saving.value = false;
  if (done) {
    toast.success(
      done > 1
        ? __("{0} interviews scheduled", String(done))
        : __("Interview scheduled")
    );
    emit("scheduled");
  }
  // a refused round stays open with its reason; those saved before it go
  if (done === queue.length) open.value = false;
  else rounds.value = queue.slice(done);
}
</script>
