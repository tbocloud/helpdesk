<template>
  <div class="flex h-screen w-full overflow-hidden bg-surface-sidebar">
    <Sidebar />
    <!-- The page sits on the gray canvas, its content in white cards; it scrolls on its own.
         tabindex="-1": Escape in the auto-hide sidebar hands keyboard focus here. -->
    <main
      ref="page"
      tabindex="-1"
      class="relative flex min-w-0 flex-1 flex-col overflow-auto bg-canvas"
    >
      <AppHeader />
      <slot />
    </main>
    <Notifications />
    <!-- the staff assistant's panel (Phase 6): the same chat as the TBO Copilot bot in Teams -->
    <CopilotChatPanel v-if="!isCustomerPortal && authStore.isAgent" />
    <PendingCalls v-if="authStore.canUseLeads" />
    <CallBox v-if="authStore.canUseLeads" />
    <WelcomeCelebration v-if="!isCustomerPortal && authStore.isAgent" />
    <TaskTimeQuestion v-if="!isCustomerPortal && authStore.isAgent" />
    <EscalationQuestions v-if="!isCustomerPortal && authStore.isAgent" />
  </div>
</template>
<script setup>
import { nextTick, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { Notifications } from "@/components";
import CopilotChatPanel from "@/components/copilot/CopilotChatPanel.vue";
import EscalationQuestions from "@/components/EscalationQuestions.vue";
import TaskTimeQuestion from "@/components/TaskTimeQuestion.vue";
import WelcomeCelebration from "@/components/WelcomeCelebration.vue";
import CallBox from "@/pages/leads/CallBox.vue";
import PendingCalls from "@/pages/leads/PendingCalls.vue";
import { useAuthStore } from "@/stores/auth";
import { isCustomerPortal } from "@/utils";
import AppHeader from "./AppHeader.vue";
import Sidebar from "./Sidebar.vue";
import { flowIn } from "./useSlidingPill";

const authStore = useAuthStore();

// a new page rises into place; a tab or a filter of the same page stays still
const route = useRoute();
const page = ref(null);
watch(
  () => route.name,
  async () => {
    await nextTick();
    const shown = page.value?.lastElementChild;
    if (shown) flowIn([shown], 0, 12);
  }
);
</script>
