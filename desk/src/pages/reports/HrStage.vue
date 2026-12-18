<template>
  <!-- every stage list shares this route component, and the router reuses it from one
       stage to the next: the key builds the page afresh for each -->
  <HrStagePage :key="`${step}:${doctype}`" :step="step" :doctype="doctype" />
</template>

<script setup lang="ts">
import HrStagePage from "./hr-dashboard/HrStagePage.vue";
import type { HrStepKey } from "./hr-dashboard/hrStepRoutes";

defineProps<{ step: HrStepKey; doctype: string }>();
</script>
