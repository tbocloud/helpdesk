<template>
  <!-- who it is, the channel, and how much of the reply time is left as a ring -->
  <span class="relative block size-11 shrink-0" aria-hidden="true">
    <svg
      v-if="share"
      class="absolute inset-0 size-11 -rotate-90"
      viewBox="0 0 44 44"
    >
      <circle cx="22" cy="22" r="20.5" class="inbox-ring-track" />
      <circle
        cx="22"
        cy="22"
        r="20.5"
        :class="`inbox-ring-${urgency}`"
        :stroke-dasharray="`${ROUND * share} ${ROUND}`"
      />
    </svg>
    <span class="inbox-face" :style="{ '--inbox-hue': hueOf(name) }">{{
      initials(name)
    }}</span>
    <span class="inbox-channel" :class="`inbox-channel-${mark.id}`">
      <component :is="mark.icon" class="size-2.5" />
    </span>
  </span>
</template>

<script setup lang="ts">
import { initials } from "@/components/channel-chat/channelLooks";
import type { ReplyWindow } from "@/pages/messages/replyWindow";
import { computed, type Component } from "vue";
import LucideCamera from "~icons/lucide/camera";
import LucideGlobe from "~icons/lucide/globe";
import LucideMail from "~icons/lucide/mail";
import LucideMessageCircle from "~icons/lucide/message-circle";
import LucideMessageSquare from "~icons/lucide/message-square";
import LucideMonitor from "~icons/lucide/monitor";
import { hueOf, minutesLeft, shareLeft, urgencyOf } from "./inbox";

const ROUND = 2 * Math.PI * 20.5;
const MARKS: Record<string, { id: string; icon: Component }> = {
  "Channel::Whatsapp": { id: "whatsapp", icon: LucideMessageCircle },
  "Channel::Instagram": { id: "instagram", icon: LucideCamera },
  "Channel::FacebookPage": { id: "facebook", icon: LucideMessageSquare },
  "Channel::WebWidget": { id: "website", icon: LucideGlobe },
  "Channel::Email": { id: "email", icon: LucideMail },
  erp: { id: "erp", icon: LucideMonitor },
};

const props = withDefaults(
  defineProps<{
    name: string;
    channelKey: string;
    /** the reply window, only while the chat waits for us: then the ring shows */
    window?: ReplyWindow | null;
  }>(),
  { window: null }
);

const mark = computed(
  () => MARKS[props.channelKey] || { id: "website", icon: LucideMessageSquare }
);
const share = computed(() => shareLeft(props.window));
const urgency = computed(() => urgencyOf(minutesLeft(props.window) ?? 0));
</script>

<style>
.inbox-face {
  position: absolute;
  inset: 5px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: hsl(var(--inbox-hue) 45% 91%);
  color: hsl(var(--inbox-hue) 45% 26%);
  font-size: 12.5px;
  font-weight: 600;
}
[data-theme="dark"] .inbox-face {
  background: hsl(var(--inbox-hue) 30% 24%);
  color: hsl(var(--inbox-hue) 60% 86%);
}
.inbox-ring-track,
.inbox-ring-hot,
.inbox-ring-soon,
.inbox-ring-fine {
  fill: none;
  stroke-width: 2.5;
  stroke-linecap: round;
}
.inbox-ring-track {
  stroke: var(--surface-gray-4);
}
.inbox-ring-hot {
  stroke: var(--inbox-hot);
}
.inbox-ring-soon {
  stroke: var(--inbox-soon);
}
.inbox-ring-fine {
  stroke: var(--inbox-fine);
}
:root {
  --inbox-hot: #b42318;
  --inbox-soon: #8a5300;
  --inbox-fine: #136b4a;
}
[data-theme="dark"] {
  --inbox-hot: #ff9a8f;
  --inbox-soon: #f0c064;
  --inbox-fine: #6ed3a8;
}
.inbox-alert {
  color: var(--inbox-hot);
}
.inbox-ok {
  color: var(--inbox-fine);
}
.inbox-time-hot {
  color: var(--inbox-hot);
  font-weight: 600;
}
.inbox-time-soon {
  color: var(--inbox-soon);
  font-weight: 600;
}
.inbox-channel {
  position: absolute;
  right: -3px;
  bottom: -3px;
  display: grid;
  width: 20px;
  height: 20px;
  place-items: center;
  border: 2px solid var(--surface-base);
  border-radius: 50%;
  color: #ffffff;
}
.inbox-channel-whatsapp {
  background: #1c7a43;
}
.inbox-channel-instagram {
  background: #b8306f;
}
.inbox-channel-facebook {
  background: #2f5fc4;
}
.inbox-channel-website,
.inbox-channel-email {
  background: #475569;
}
.inbox-channel-erp {
  background: #17657f;
}
</style>
