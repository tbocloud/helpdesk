<template>
  <div class="flex h-screen w-screen">
    <MobileSidebar />
    <div class="flex h-full flex-1 flex-col overflow-auto bg-canvas">
      <MobileAppHeader />
      <slot />
    </div>
    <PendingCalls v-if="authStore.canUseLeads" />
    <CallBox v-if="authStore.canUseLeads" />
    <WelcomeCelebration v-if="authStore.isAgent" />
    <TaskTimeQuestion v-if="authStore.isAgent" />
    <EscalationQuestions v-if="authStore.isAgent" />
  </div>
</template>
<script setup>
import EscalationQuestions from "@/components/EscalationQuestions.vue";
import TaskTimeQuestion from "@/components/TaskTimeQuestion.vue";
import WelcomeCelebration from "@/components/WelcomeCelebration.vue";
import CallBox from "@/pages/leads/CallBox.vue";
import PendingCalls from "@/pages/leads/PendingCalls.vue";
import { useAuthStore } from "@/stores/auth";
import MobileSidebar from "./MobileSidebar.vue";
import MobileAppHeader from "./MobileAppHeader.vue";

const authStore = useAuthStore();
</script>
