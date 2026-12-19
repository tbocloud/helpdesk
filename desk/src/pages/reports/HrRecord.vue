<template>
  <!-- every HR record shares this route component: the key builds the page afresh for each
       record type, while within one the page follows its route from a new record to its
       saved name without reading it again -->
  <HrRecordPage
    :key="doctype"
    :doctype="doctype"
    :name="name"
    :from-doctype="fromDoctype"
    :from-name="fromName"
  />
</template>

<script setup lang="ts">
import HrRecordPage from "./hr-dashboard/HrRecordPage.vue";

defineProps<{
  doctype: string;
  name: string;
  fromDoctype?: string;
  fromName?: string;
}>();
</script>
