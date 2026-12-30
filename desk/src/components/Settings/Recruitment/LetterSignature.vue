<template>
  <!-- docs/hr-dashboard.md, "HR's signature and the company seal" -->
  <SettingsLayoutBase
    :title="__('Letter signature')"
    :description="
      __(
        'Printed on experience certificates above HR Department. Certificates already issued stay as they are.'
      )
    "
    :loading="!settings.data && !settings.error"
    :error="settings.error"
    @retry="settings.reload()"
  >
    <template #content>
      <div class="flex flex-col gap-6">
        <section
          v-for="image in IMAGES"
          :key="image.name"
          class="flex flex-col gap-3"
          :aria-label="image.label"
        >
          <SettingRow
            v-slot="{ id }"
            :label="image.label"
            :description="image.hint"
          >
            <div class="flex items-center gap-2">
              <input
                :id="id"
                :ref="(el) => (inputs[image.name] = el as HTMLInputElement)"
                type="file"
                accept="image/png,image/jpeg"
                class="hidden"
                @change="upload(image.name, $event)"
              />
              <Button
                :label="settings.data[image.name] ? __('Change') : __('Upload')"
                :aria-label="
                  settings.data[image.name]
                    ? __('Change the {0}', image.label)
                    : __('Upload the {0}', image.label)
                "
                :loading="busy === image.name"
                :disabled="!!busy"
                @click="inputs[image.name]?.click()"
              >
                <template #prefix>
                  <LucideImageUp class="size-4" aria-hidden="true" />
                </template>
              </Button>
              <Button
                v-if="settings.data[image.name]"
                :label="__('Remove')"
                :aria-label="__('Remove the {0}', image.label)"
                :disabled="!!busy"
                @click="save(image.name, '')"
              />
            </div>
          </SettingRow>
          <!-- paper is white in dark too -->
          <img
            v-if="settings.data[image.name]"
            :src="settings.data[image.name]"
            :alt="image.label"
            class="h-28 w-fit max-w-full rounded-lg border border-outline-gray-2 bg-white object-contain p-3"
          />
        </section>
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { readBase64 } from "@/pages/leads/place";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, toast } from "frappe-ui";
import { reactive, ref } from "vue";
import LucideImageUp from "~icons/lucide/image-up";
import SettingRow from "../SettingRow.vue";

type ImageName = "signature" | "seal";

const IMAGES: { name: ImageName; label: string; hint: string }[] = [
  {
    name: "signature",
    label: __("HR signature"),
    hint: __(
      "PNG or JPG, up to 5 MB. A PNG with a transparent background, cropped close, prints best."
    ),
  },
  {
    name: "seal",
    label: __("Company seal"),
    hint: __("PNG or JPG, up to 5 MB. Printed beside the signature."),
  },
];
// as helpdesk.api.hr_letter_settings
const MAX_MB = 5;

const inputs = reactive<Partial<Record<ImageName, HTMLInputElement>>>({});
const busy = ref<ImageName | null>(null);

const settings = createResource<Record<ImageName, string>>({
  url: "helpdesk.api.hr_letter_settings.get_settings",
  auto: true,
});
const saving = createResource({
  url: "helpdesk.api.hr_letter_settings.save_image",
});

async function upload(image: ImageName, event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  // the same file can be picked again
  input.value = "";
  if (!file) return;
  if (file.size > MAX_MB * 1024 * 1024) {
    toast.error(__("The image is larger than {0} MB.", String(MAX_MB)));
    return;
  }
  await save(image, file);
}

async function save(image: ImageName, file: File | "") {
  busy.value = image;
  try {
    const content = file && (await readBase64(file));
    settings.setData(await saving.submit({ image, content }));
    toast.success(content ? __("Image saved") : __("Image removed"));
  } catch (error) {
    toast.error(errorText(error, __("Couldn't save the image.")));
  } finally {
    busy.value = null;
  }
}
</script>
