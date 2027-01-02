<template>
  <section
    v-if="notificationStore.visible"
    ref="target"
    class="fixed z-10 h-screen w-[380px] overflow-auto border-r border-outline-gray-2 bg-surface-base pb-4 shadow-xl"
    :style="{ left: sidebarStore.width }"
    :aria-label="__('Needs me')"
  >
    <div
      class="sticky top-0 z-10 flex items-center justify-between border-b border-outline-gray-2 bg-surface-base px-4 py-3"
    >
      <span class="text-base font-semibold text-ink-gray-9">{{
        __("Needs me")
      }}</span>
      <div class="flex items-center gap-1">
        <Button
          size="sm"
          variant="ghost"
          :label="__('See all')"
          @click="seeAll"
        />
        <Button
          size="sm"
          variant="ghost"
          :aria-label="__('Close')"
          @click="close"
        >
          <template #icon>
            <LucideX class="size-4" />
          </template>
        </Button>
      </div>
    </div>
    <NeedsMeTabs compact @opened="close" />
  </section>
</template>

<script setup lang="ts">
import { useNeedsMeStore } from "@/stores/needsMe";
import { useNotificationStore } from "@/stores/notification";
import { useSidebarStore } from "@/stores/sidebar";
import { __ } from "@/translation";
import { onClickOutside } from "@vueuse/core";
import { Button } from "frappe-ui";
import { ref, watch } from "vue";
import { useRouter } from "vue-router";
import LucideX from "~icons/lucide/x";
import NeedsMeTabs from "./NeedsMeTabs.vue";

const router = useRouter();
const needsMe = useNeedsMeStore();
const notificationStore = useNotificationStore();
const sidebarStore = useSidebarStore();
const target = ref<HTMLElement | null>(null);

watch(
  () => notificationStore.visible,
  (visible) => visible && needsMe.load()
);
onClickOutside(target, close, { ignore: ["#notifications-btn"] });

function close() {
  if (notificationStore.visible) notificationStore.toggle();
}

function seeAll() {
  close();
  router.push({ name: "NeedsMe" });
}
</script>
