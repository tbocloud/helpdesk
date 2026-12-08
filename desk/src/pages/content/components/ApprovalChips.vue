<template>
  <span v-if="chips.length" class="inline-flex flex-wrap items-center gap-1.5">
    <span
      v-for="chip in chips"
      :key="chip.label"
      class="inline-flex shrink-0 items-center whitespace-nowrap"
      :class="[
        TONES[chip.tone],
        size === 'lg'
          ? 'h-9 gap-2 rounded-lg border px-3 text-base font-semibold'
          : 'h-6 gap-1 rounded-full px-2 text-xs font-medium',
      ]"
    >
      <component
        :is="chip.icon"
        :class="size === 'lg' ? 'size-5' : 'size-3.5'"
        aria-hidden="true"
      />
      {{ chip.label }}
    </span>
  </span>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { computed, type Component } from "vue";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideCircleX from "~icons/lucide/circle-x";
import LucideClock from "~icons/lucide/clock";
import LucidePencil from "~icons/lucide/pencil";
import {
  clientApproval,
  clientAskedForChanges,
  managerApproval,
  type ApprovalFields,
  type ManagerApproval,
} from "../constants";

type Tone = "success" | "warning" | "danger";
interface Chip {
  label: string;
  tone: Tone;
  icon: Component;
}

// the manager's and the client's decisions, so who approved stands out on the card
// (owner's request, 2026-12-08); the board's compact rows keep them small
const props = withDefaults(
  defineProps<{ post: ApprovalFields; size?: "sm" | "lg" }>(),
  { size: "sm" }
);

const TONES: Record<Tone, string> = {
  success: "bg-success-soft text-success border-success",
  warning: "bg-warning-soft text-warning border-warning-border",
  danger: "bg-danger-soft text-danger border-danger",
};

const MANAGER_CHIPS: Record<ManagerApproval, Chip> = {
  waiting: {
    label: __("Waiting for manager"),
    tone: "warning",
    icon: LucideClock,
  },
  approved: {
    label: __("Manager approved"),
    tone: "success",
    icon: LucideCircleCheck,
  },
  changes: {
    label: __("Manager asked for changes"),
    tone: "danger",
    icon: LucidePencil,
  },
  rejected: {
    label: __("Manager rejected"),
    tone: "danger",
    icon: LucideCircleX,
  },
};

const chips = computed(() => {
  const list: Chip[] = [];
  const manager = managerApproval(props.post);
  if (manager) list.push(MANAGER_CHIPS[manager]);
  if (clientAskedForChanges(props.post))
    list.push({
      label: __("Client asked for changes"),
      tone: "danger",
      icon: LucidePencil,
    });
  const client = clientApproval(props.post.status);
  if (client === "awaiting" && props.post.status === "Client Review")
    list.push({
      label: __("Awaiting client"),
      tone: "danger",
      icon: LucideClock,
    });
  if (client === "approved")
    list.push({
      label: __("Client approved"),
      tone: "success",
      icon: LucideCircleCheck,
    });
  return list;
});
</script>
