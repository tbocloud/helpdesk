<template>
  <TaskyBadge
    :label="__(status)"
    :tone="status === 'Under AMC' ? 'success' : 'warning'"
    :icon="status === 'Under AMC' ? LucideShieldCheck : LucideTriangleAlert"
  />
</template>

<script setup lang="ts">
import TaskyBadge from "@/components/TaskyBadge.vue";
import type { AmcStatus } from "@/composables/supportHours";
import { __ } from "@/translation";
import LucideShieldCheck from "~icons/lucide/shield-check";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";

defineProps<{ status: AmcStatus }>();
</script>
