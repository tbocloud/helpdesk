<template>
  <!-- every step of the employee journey shares this route component, and the router
       reuses it from one step to the next: the key builds the page afresh for each -->
  <HrStepPage :key="step" :step="step" />
</template>

<script setup lang="ts">
import HrStepPage from "./hr-dashboard/HrStepPage.vue";
import type { HrStepKey } from "./hr-dashboard/hrStepRoutes";

defineProps<{ step: HrStepKey }>();
</script>
