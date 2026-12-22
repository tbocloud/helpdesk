<template>
  <LeadReportingEditor
    v-if="reporting"
    :back-label="__('Back to companies')"
    @back="reporting = false"
  />
  <DivisionEditor
    v-else-if="editing !== undefined"
    :name="editing"
    @back="editing = undefined"
    @created="editing = $event"
  />
  <DivisionsList
    v-else
    @open="editing = $event"
    @open-reporting="reporting = true"
  />
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { ref } from "vue";
import DivisionEditor from "./DivisionEditor.vue";
import DivisionsList from "./DivisionsList.vue";
import LeadReportingEditor from "./LeadReportingEditor.vue";

// undefined: the list; null: a new company; a name: that company
const editing = ref<string | null | undefined>(undefined);
// the lead reporting setup open instead of the list
const reporting = ref(false);
</script>
