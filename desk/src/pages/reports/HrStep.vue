<template>
  <!-- every step of the employee journey shares this route component, and the router
       reuses it from one step to the next: the key builds the page afresh for each. Leave
       has its own dashboard (docs/hr-dashboard.md, "Leave dashboard") -->
  <HrLeaveDashboard v-if="step === 'leave'" key="leave" />
  <HrStepPage v-else :key="step" :step="step" />
</template>

<script setup lang="ts">
import { defineAsyncComponent } from "vue";
import HrStepPage from "./hr-dashboard/HrStepPage.vue";
import type { HrStepKey } from "./hr-dashboard/hrStepRoutes";

const HrLeaveDashboard = defineAsyncComponent(
  () => import("./hr-dashboard/HrLeaveDashboard.vue")
);

defineProps<{ step: HrStepKey }>();
</script>
