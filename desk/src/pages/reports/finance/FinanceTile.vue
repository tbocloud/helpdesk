<template>
  <!-- a figure that opens the rows behind it -->
  <StatTile
    v-bind="tile"
    :action="!!drill"
    @click="drill && emit('drill', { ...drill, tile })"
  />
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import type { Drill } from "./financeReport";

defineProps<{
  // StatTile's props
  tile: Record<string, unknown> & { label: string; value: string };
  drill?: Drill;
}>();
const emit = defineEmits<{ drill: [drill: Drill] }>();
</script>
