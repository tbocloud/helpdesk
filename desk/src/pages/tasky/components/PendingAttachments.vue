<template>
  <section
    :aria-labelledby="headingId"
    class="flex flex-col gap-2 rounded-lg"
    :class="dragging ? 'ring-2 ring-brand ring-offset-4' : ''"
    @dragenter.prevent="onDragEnter"
    @dragover.prevent
    @dragleave="onDragLeave"
    @drop.prevent="onDrop"
  >
    <div class="flex items-center justify-between gap-2">
      <h3
        :id="headingId"
        class="flex items-center gap-2 text-xs text-ink-gray-5"
      >
        {{ __("Attachments") }}
        <span
          v-if="modelValue.length"
          class="font-mono tabular-nums text-ink-gray-6"
        >
          {{ modelValue.length }}
        </span>
      </h3>
      <Button
        size="sm"
        :label="__('Add')"
        :aria-describedby="hintId"
        :disabled="disabled || !rules"
        @click="picker?.click()"
      >
        <template #prefix>
          <LucidePaperclip class="size-4" aria-hidden="true" />
        </template>
      </Button>
      <input
        ref="picker"
        type="file"
        multiple
        class="hidden"
        :accept="acceptList(rules)"
        @change="onPick"
      />
    </div>

    <ul
      v-if="modelValue.length || refused.length"
      :aria-label="__('Files to attach')"
      class="flex flex-col gap-1.5"
    >
      <li
        v-for="(file, i) in modelValue"
        :key="`${file.name}-${file.size}-${file.lastModified}`"
        class="flex min-w-0 items-center gap-2 rounded-md border border-outline-gray-2 px-3 py-2 text-p-sm"
      >
        <component
          :is="
            file.type.startsWith('video/')
              ? LucideVideo
              : file.type.startsWith('image/')
              ? LucideImage
              : fileIcon(file.name)
          "
          class="size-4 shrink-0 text-ink-gray-6"
          aria-hidden="true"
        />
        <span class="min-w-0 flex-1 truncate text-ink-gray-8">{{
          file.name
        }}</span>
        <span class="shrink-0 font-mono text-xs tabular-nums text-ink-gray-6">
          {{ formatBytes(file.size) }}
        </span>
        <button
          type="button"
          class="touch-target flex size-6 shrink-0 items-center justify-center rounded text-ink-gray-6 hover:bg-surface-gray-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4 disabled:opacity-50"
          :aria-label="__('Remove {0}', file.name)"
          :disabled="disabled"
          @click="removeAt(i)"
        >
          <LucideX class="size-4" aria-hidden="true" />
        </button>
      </li>
      <li
        v-for="(reason, i) in refused"
        :key="`refused-${i}`"
        role="alert"
        class="flex items-start gap-2 rounded-md border border-outline-gray-2 px-3 py-2 text-p-sm text-danger"
      >
        <LucideCircleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <span class="min-w-0 flex-1">{{ reason }}</span>
        <button
          type="button"
          class="touch-target flex size-6 shrink-0 items-center justify-center rounded text-ink-gray-6 hover:bg-surface-gray-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
          :aria-label="__('Dismiss')"
          @click="refused.splice(i, 1)"
        >
          <LucideX class="size-4" aria-hidden="true" />
        </button>
      </li>
    </ul>

    <p :id="hintId" class="text-p-xs text-ink-gray-5">
      <template v-if="rules">
        {{ attachmentHint(rules) }}
        {{ __("They're added when the task is created.") }}
      </template>
      <template v-else-if="rulesError">
        {{
          __(
            "Couldn't load the file types. You can add files from the task once it's created."
          )
        }}
      </template>
    </p>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button } from "frappe-ui";
import { ref, useId } from "vue";
import { fileIcon, formatBytes } from "../projectFiles";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideImage from "~icons/lucide/image";
import LucidePaperclip from "~icons/lucide/paperclip";
import LucideVideo from "~icons/lucide/video";
import LucideX from "~icons/lucide/x";
import {
  type AttachmentRules,
  acceptList,
  attachmentHint,
  attachmentProblem,
} from "../taskAttachments";

const props = defineProps<{
  /** The files picked so far; uploaded by the opener once the task exists. */
  modelValue: File[];
  rules?: AttachmentRules;
  rulesError?: boolean;
  disabled?: boolean;
}>();

const emit = defineEmits<{ "update:modelValue": [files: File[]] }>();

const headingId = useId();
const hintId = useId();
const picker = ref<HTMLInputElement | null>(null);
const refused = ref<string[]>([]);
const dragging = ref(false);
let dragDepth = 0;

function add(files: File[]) {
  if (props.disabled || !props.rules || !files.length) return;
  const taken: File[] = [];
  for (const file of files) {
    const reason = attachmentProblem(file, props.rules);
    if (reason) refused.value.push(reason);
    else taken.push(file);
  }
  if (taken.length) emit("update:modelValue", [...props.modelValue, ...taken]);
}

function removeAt(index: number) {
  emit(
    "update:modelValue",
    props.modelValue.filter((_, i) => i !== index)
  );
}

function onPick(e: Event) {
  const input = e.target as HTMLInputElement;
  add([...(input.files ?? [])]);
  input.value = "";
}

function onDragEnter(e: DragEvent) {
  if (props.disabled || !e.dataTransfer?.types.includes("Files")) return;
  dragDepth++;
  dragging.value = true;
}

function onDragLeave() {
  dragDepth = Math.max(dragDepth - 1, 0);
  if (!dragDepth) dragging.value = false;
}

function onDrop(e: DragEvent) {
  dragDepth = 0;
  dragging.value = false;
  add([...(e.dataTransfer?.files ?? [])]);
}

/** Clears refused-file notes, for when the dialog opens again. */
defineExpose({ reset: () => (refused.value = []) });
</script>
