<template>
  <!-- a panel from the right for a number's details: the monthly reports' drill-downs -->
  <TransitionRoot :show="open" as="template">
    <Dialog as="div" class="relative z-40" @close="close">
      <TransitionChild
        as="template"
        enter="transition-opacity ease-linear duration-150"
        enter-from="opacity-0"
        enter-to="opacity-100"
        leave="transition-opacity ease-linear duration-150"
        leave-from="opacity-100"
        leave-to="opacity-0"
      >
        <div class="fixed inset-0 bg-black-overlay-500" aria-hidden="true" />
      </TransitionChild>
      <div class="fixed inset-y-0 right-0 flex max-w-full">
        <TransitionChild
          as="template"
          enter="transform transition ease-out duration-200 motion-reduce:transition-none"
          enter-from="translate-x-full"
          enter-to="translate-x-0"
          leave="transform transition ease-in duration-150 motion-reduce:transition-none"
          leave-from="translate-x-0"
          leave-to="translate-x-full"
        >
          <DialogPanel
            class="flex h-full w-screen max-w-2xl flex-col border-l border-outline-gray-2 bg-surface-base shadow-xl"
          >
            <div
              class="flex items-start justify-between gap-3 border-b border-outline-gray-2 px-5 py-4"
            >
              <div class="min-w-0">
                <DialogTitle class="text-xl font-bold text-ink-gray-9">
                  {{ title }}
                </DialogTitle>
                <p v-if="subtitle" class="mt-0.5 text-p-sm text-ink-gray-6">
                  {{ subtitle }}
                </p>
              </div>
              <Button
                variant="ghost"
                :aria-label="__('Close')"
                :tooltip="__('Close')"
                @click="close"
              >
                <template #icon>
                  <LucideX class="size-4" />
                </template>
              </Button>
            </div>
            <div class="min-h-0 flex-1 overflow-y-auto px-5 py-4">
              <slot />
            </div>
            <div
              class="flex items-center justify-between gap-3 border-t border-outline-gray-2 px-5 py-3"
            >
              <slot name="footer">
                <Button
                  v-if="copyText"
                  size="md"
                  :label="__('Copy')"
                  @click="copy"
                />
                <span v-else />
              </slot>
              <Button
                size="md"
                variant="solid"
                :label="__('Close')"
                @click="close"
              />
            </div>
          </DialogPanel>
        </TransitionChild>
      </div>
    </Dialog>
  </TransitionRoot>
</template>

<script setup lang="ts">
import {
  Dialog,
  DialogPanel,
  DialogTitle,
  TransitionChild,
  TransitionRoot,
} from "@headlessui/vue";
import { Button, toast } from "frappe-ui";
import LucideX from "~icons/lucide/x";

import { __ } from "@/translation";

const props = defineProps<{
  title: string;
  subtitle?: string;
  /** shows "Copy", which puts this on the clipboard */
  copyText?: string;
}>();
const open = defineModel<boolean>("open", { required: true });

function close() {
  open.value = false;
}

async function copy() {
  try {
    await navigator.clipboard.writeText(props.copyText ?? "");
    toast.success(__("Copied"));
  } catch {
    toast.error(__("Couldn't copy. Select the text and copy it instead."));
  }
}
</script>
