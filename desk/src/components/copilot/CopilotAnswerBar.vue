<template>
  <!-- under an answer: copy it, or say whether it helped -->
  <div class="mt-1">
    <div
      class="flex items-center gap-0.5 transition-opacity"
      :class="
        latest || vote || asking
          ? ''
          : 'opacity-0 focus-within:opacity-100 group-hover:opacity-100 [@media(hover:none)]:opacity-100'
      "
    >
      <Button
        variant="ghost"
        size="sm"
        :tooltip="__('Copy')"
        :aria-label="__('Copy this answer')"
        @click="copy"
      >
        <template #icon>
          <LucideCheck v-if="copied" class="size-3.5" />
          <LucideCopy v-else class="size-3.5" />
        </template>
      </Button>
      <Button
        :variant="vote === 'up' ? 'subtle' : 'ghost'"
        size="sm"
        :tooltip="__('Good answer')"
        :aria-label="__('Good answer')"
        :aria-pressed="vote === 'up'"
        @click="good"
      >
        <template #icon><LucideThumbsUp class="size-3.5" /></template>
      </Button>
      <Button
        :variant="vote === 'down' || asking ? 'subtle' : 'ghost'"
        size="sm"
        :tooltip="__('Something is wrong')"
        :aria-label="__('Something is wrong')"
        :aria-pressed="vote === 'down'"
        :aria-expanded="asking"
        @click="asking = !asking"
      >
        <template #icon><LucideThumbsDown class="size-3.5" /></template>
      </Button>
      <span role="status" class="ml-1 text-p-sm text-ink-gray-5">{{
        note
      }}</span>
    </div>

    <form
      v-if="asking"
      class="mt-1.5 rounded-lg border border-outline-gray-2 p-3"
      @submit.prevent="wrong"
    >
      <p class="text-base-medium text-ink-gray-9">
        {{ __("What was wrong?") }}
      </p>
      <div class="mt-2 flex flex-wrap gap-1.5">
        <Button
          v-for="reason in REASONS"
          :key="reason"
          type="button"
          size="sm"
          :variant="reasons.includes(reason) ? 'solid' : 'outline'"
          :aria-pressed="reasons.includes(reason)"
          @click="pick(reason)"
        >
          {{ reason }}
        </Button>
      </div>
      <textarea
        v-model="better"
        rows="2"
        maxlength="500"
        :placeholder="__('What should it have said? (optional)')"
        :aria-label="__('What should it have said? (optional)')"
        class="mt-2 w-full resize-none rounded border-outline-gray-2 bg-surface-white text-sm"
      />
      <div class="mt-2 flex justify-end gap-1.5">
        <Button type="button" size="sm" variant="ghost" @click="asking = false">
          {{ __("Cancel") }}
        </Button>
        <Button
          type="submit"
          size="sm"
          variant="solid"
          :disabled="!reasons.length && !better.trim()"
        >
          {{ __("Send") }}
        </Button>
      </div>
    </form>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button } from "frappe-ui";
import type { CopilotRating } from "@/stores/copilotChat";
import { computed, ref } from "vue";
import LucideCheck from "~icons/lucide/check";
import LucideCopy from "~icons/lucide/copy";
import LucideThumbsDown from "~icons/lucide/thumbs-down";
import LucideThumbsUp from "~icons/lucide/thumbs-up";

const props = defineProps<{
  text: string;
  latest: boolean;
  rating: CopilotRating;
  save: (rating: CopilotRating, note?: string) => Promise<boolean>;
}>();

const REASONS = [
  __("Wrong facts"),
  __("Did not understand me"),
  __("Something is missing"),
  __("Too long"),
  __("Wrong language"),
];

const vote = computed(
  () => ({ Good: "up", Wrong: "down", "": "" }[props.rating])
);
const asking = ref(false);
const reasons = ref<string[]>([]);
const better = ref("");
const note = ref("");
const copied = ref(false);

async function copy() {
  await navigator.clipboard.writeText(props.text);
  copied.value = true;
  note.value = __("Copied");
  setTimeout(() => {
    copied.value = false;
    note.value = "";
  }, 2000);
}

function pick(reason: string) {
  reasons.value = reasons.value.includes(reason)
    ? reasons.value.filter((r) => r !== reason)
    : [...reasons.value, reason];
}

async function good() {
  const rating = vote.value === "up" ? "" : "Good";
  asking.value = false;
  if (await props.save(rating)) note.value = rating ? __("Thank you") : "";
}

async function wrong() {
  const said = [reasons.value.join(", "), better.value.trim()];
  if (!(await props.save("Wrong", said.filter(Boolean).join("\n")))) return;
  asking.value = false;
  note.value = __("Thank you, noted");
}
</script>
