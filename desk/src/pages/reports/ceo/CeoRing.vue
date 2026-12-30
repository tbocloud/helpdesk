<template>
  <!-- a department's headline figure on the hero panel; "—" when it has none -->
  <TargetRing
    :actual="ring?.percent ?? 0"
    :target="100"
    tone="neutral"
    :color="color"
    :text="ring ? `${ring.percent}%` : '—'"
    :status-text="ring?.label ?? __('no figure this month')"
    on-hero
  />
</template>

<script setup lang="ts">
import TargetRing from "@/pages/leads/TargetRing.vue";
import { __ } from "@/translation";
import type { CeoPart } from "./ceoReport";

defineProps<{ ring?: CeoPart["ring"]; color: string }>();
</script>
