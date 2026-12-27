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
        :href="fileLink"
        target="_blank"
        rel="noopener"
        class="inline-flex min-w-0 items-center gap-1.5 rounded text-sm text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
      >
        <img
          v-if="picture && broken !== modelValue"
          :src="fileLink"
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
import { errorText } from "@/utils";
import { Button, createResource } from "frappe-ui";
import { computed, ref } from "vue";
import LucidePaperclip from "~icons/lucide/paperclip";
import LucideUpload from "~icons/lucide/upload";

const MAX_BYTES = 10 * 1024 * 1024;
// the pictures the hub opens in the browser (leads.py PHOTO_TYPES)
const PICTURES = "image/jpeg,image/png,image/webp";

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
const error = ref("");
const picture = computed(() => props.fieldtype === "Attach Image");
/** the picture that couldn't be shown: its name shows instead */
const broken = ref<string | null>(null);

const fileName = computed(() =>
  decodeURIComponent((props.modelValue ?? "").split("/").pop() ?? "")
);
const fileLink = computed(
  () =>
    `/api/method/helpdesk.api.hr_actions.hr_file?${new URLSearchParams({
      file_url: props.modelValue ?? "",
      filename: fileName.value,
    })}`
);

const upload = createResource({
  url: "helpdesk.api.hr_actions.attach_hr_file",
  onSuccess(data: { file_url: string }) {
    emit("update:modelValue", data.file_url);
  },
  onError(e: unknown) {
    error.value = errorText(e, __("The ERP site didn't take the file."));
  },
});

function send(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  error.value = "";
  if (!file) return;
  if (file.size > MAX_BYTES) {
    error.value = __("A file can be at most 10 MB.");
    return;
  }
  const reader = new FileReader();
  reader.onload = () => {
    upload.submit({
      doctype: props.doctype,
      name: props.name || undefined,
      fieldname: props.fieldname,
      filename: file.name,
      content_base64: String(reader.result).split(",")[1] ?? "",
    });
  };
  reader.onerror = () => {
    error.value = __("Couldn't read that file.");
  };
  reader.readAsDataURL(file);
}
</script>
