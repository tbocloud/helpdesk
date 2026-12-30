<template>
  <!-- an Attach field of an HR record (a picture shows itself): the file goes to the ERP site, private, and comes back
       through the hub, so it opens without signing in to the ERP site -->
  <div class="flex flex-col gap-1.5">
    <span class="text-xs text-ink-gray-5">
      {{ label }}
      <span v-if="required" class="text-danger" aria-hidden="true">*</span>
    </span>
    <div class="flex flex-wrap items-center gap-2">
      <a
        v-if="modelValue"
        :href="link"
        target="_blank"
        rel="noopener"
        class="inline-flex min-w-0 items-center gap-1.5 rounded text-sm text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
      >
        <img
          v-if="picture && broken !== modelValue"
          :src="link"
          :alt="label"
          class="size-20 rounded-lg border border-outline-gray-2 object-cover"
          @error="broken = modelValue"
        />
        <template v-else>
          <LucidePaperclip class="size-4 shrink-0" aria-hidden="true" />
          <span class="truncate">{{ fileName }}</span>
        </template>
      </a>
      <span v-else-if="locked" class="text-sm text-ink-gray-6">—</span>
      <template v-if="!locked">
        <Button
          size="sm"
          :label="
            modelValue
              ? __('Replace')
              : picture
              ? __('Attach a photo')
              : __('Attach a file')
          "
          :loading="upload.loading"
          @click="picker?.click()"
        >
          <template #prefix>
            <LucideUpload class="size-4" aria-hidden="true" />
          </template>
        </Button>
        <Button
          v-if="modelValue"
          size="sm"
          variant="ghost"
          :label="__('Remove')"
          @click="emit('update:modelValue', null)"
        />
      </template>
      <input
        ref="picker"
        type="file"
        class="sr-only"
        tabindex="-1"
        aria-hidden="true"
        :accept="picture ? PICTURES : undefined"
        @change="send"
      />
    </div>
    <p v-if="error" class="text-p-xs text-danger" role="alert">{{ error }}</p>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button } from "frappe-ui";
import { computed, ref } from "vue";
import LucidePaperclip from "~icons/lucide/paperclip";
import LucideUpload from "~icons/lucide/upload";
import { fileLink, fileNameOf } from "./hrRecord";
import { PICTURES, useHrFile } from "./useHrFile";

const props = defineProps<{
  modelValue: string | null;
  label: string;
  fieldtype: string;
  fieldname: string;
  /** the record the file goes on: its doctype, and its name once saved */
  doctype: string;
  name?: string | null;
  required?: boolean;
  locked?: boolean;
}>();
const emit = defineEmits<{
  (e: "update:modelValue", value: string | null): void;
}>();

const picker = ref<HTMLInputElement | null>(null);
const picture = computed(() => props.fieldtype === "Attach Image");
/** the picture that couldn't be shown: its name shows instead */
const broken = ref<string | null>(null);

const fileName = computed(() => fileNameOf(props.modelValue ?? ""));
const link = computed(() => fileLink(props.modelValue ?? ""));

const { error, upload, send } = useHrFile(
  () => props,
  (url) => emit("update:modelValue", url)
);
</script>
