<template>
  <nav
    :aria-label="__('Areas')"
    class="flex h-full w-16 shrink-0 flex-col items-center gap-1.5 bg-[color:var(--surface-rail)] py-[18px]"
  >
    <BrandLogo class="!size-10 !rounded-xl" />

    <div
      class="my-2 h-px w-6 bg-[color:var(--rail-hover)]"
      aria-hidden="true"
    />

    <ul ref="list" class="relative flex flex-col items-center gap-1.5">
      <li
        ref="pill"
        class="nav-pill rounded-xl bg-[color:color-mix(in_srgb,var(--rail-dot)_14%,transparent)] ring-1 ring-inset ring-[color:color-mix(in_srgb,var(--rail-dot)_40%,transparent)]"
        role="presentation"
      />
      <li v-for="area in areas" :key="area.id">
        <RailButton
          :label="area.label"
          :active="area.id === selectedAreaId"
          :current="area.id === activeAreaId"
          :data-pill="area.id === selectedAreaId ? 'area' : undefined"
          sliding
          :mobile="mobile"
          :aria-current="area.id === activeAreaId ? 'true' : undefined"
          @click="emit('select', area.id)"
        >
          <component :is="area.icon" class="size-5" aria-hidden="true" />
        </RailButton>
      </li>
    </ul>

    <div class="mt-auto flex flex-col items-center gap-1.5">
      <RailButton
        v-if="!mobile"
        :label="
          sidebarStore.isPanelOpen ? __('Collapse menu') : __('Expand menu')
        "
        aria-controls="nav-panel"
        :aria-expanded="sidebarStore.isPanelOpen"
        @click="sidebarStore.isPanelOpen = !sidebarStore.isPanelOpen"
      >
        <LucidePanelLeftClose
          v-if="sidebarStore.isPanelOpen"
          class="size-4"
          aria-hidden="true"
        />
        <LucidePanelLeftOpen v-else class="size-4" aria-hidden="true" />
      </RailButton>
      <!-- the staff assistant's panel (Phase 6): the same chat as the TBO Copilot bot in Teams -->
      <RailButton
        v-if="!mobile && !isCustomerPortal"
        id="copilot-btn"
        :label="__('TBO Copilot')"
        :active="copilotChat.visible"
        :aria-pressed="copilotChat.visible"
        @click="copilotChat.toggle()"
      >
        <LucideBot class="size-5" aria-hidden="true" />
      </RailButton>
      <RailButton
        v-if="!isCustomerPortal"
        id="notifications-btn"
        :label="notificationLabel"
        :mobile="mobile"
        :count="needsMe.count"
        :dot="notificationStore.unread > 0"
        @click="emit('notifications')"
      >
        <LucideBell class="size-5" aria-hidden="true" />
      </RailButton>
      <RailButton
        v-if="!mobile && !isCustomerPortal"
        :label="__('Settings')"
        @click="showSettingsModal = true"
      >
        <LucideSettings class="size-5" aria-hidden="true" />
      </RailButton>
      <Dropdown :options="profileSettings" side="right" align="end">
        <template #default="{ open }">
          <button
            type="button"
            class="mt-1 rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
            :class="open && 'ring-2 ring-[color:var(--ink-rail)]'"
            :aria-label="__('{0} menu', String(authStore.userName || ''))"
          >
            <Avatar
              :image="authStore.userImage"
              :label="authStore.userName"
              size="md"
              class="rounded-full ring-1 ring-outline-gray-3 old-look:ring-0"
            />
          </button>
        </template>
      </Dropdown>
    </div>
  </nav>
</template>

<script setup lang="ts">
import BrandLogo from "@/components/BrandLogo.vue";
import { showSettingsModal } from "@/components/Settings/settingsModal";
import { useAuthStore } from "@/stores/auth";
import { useCopilotChatStore } from "@/stores/copilotChat";
import { useNeedsMeStore } from "@/stores/needsMe";
import { useNotificationStore } from "@/stores/notification";
import { useSidebarStore } from "@/stores/sidebar";
import { __ } from "@/translation";
import { isCustomerPortal } from "@/utils";
import { Avatar, Dropdown } from "frappe-ui";
import { computed, ref } from "vue";
import LucideBell from "~icons/lucide/bell";
import LucideBot from "~icons/lucide/bot";
import LucidePanelLeftClose from "~icons/lucide/panel-left-close";
import LucidePanelLeftOpen from "~icons/lucide/panel-left-open";
import LucideSettings from "~icons/lucide/settings";
import RailButton from "./RailButton.vue";
import type { NavArea } from "./navigation";
import { useSlidingPill } from "./useSlidingPill";

const props = defineProps<{
  areas: NavArea[];
  selectedAreaId?: string | null;
  /** the area holding the page being viewed */
  activeAreaId?: string | null;
  profileSettings: any[];
  mobile?: boolean;
}>();

const emit = defineEmits<{
  (e: "select", areaId: string): void;
  (e: "notifications"): void;
}>();

const list = ref<HTMLElement | null>(null);
const pill = ref<HTMLElement | null>(null);
useSlidingPill(list, pill, "area");

const authStore = useAuthStore();
const copilotChat = useCopilotChatStore();
const needsMe = useNeedsMeStore();
const notificationStore = useNotificationStore();
const sidebarStore = useSidebarStore();

const notificationLabel = computed(() => {
  if (needsMe.count) return __("Needs me ({0})", String(needsMe.count));
  return notificationStore.unread ? __("Needs me (news)") : __("Needs me");
});
</script>
