<template>
  <!-- a new employee's first sign-in after HR made their account: once, with confetti
       (docs/recruitment-emails.md, "New employees"; switched off there) -->
  <Dialog
    :open="!!welcome"
    size="md"
    bare
    @update:open="(open: boolean) => !open && dismiss()"
  >
    <div class="relative overflow-hidden px-6 pb-6 pt-10 text-center sm:px-8">
      <div
        class="confetti pointer-events-none absolute inset-0"
        aria-hidden="true"
      >
        <span
          v-for="piece in pieces"
          :key="piece.id"
          class="confetti-piece"
          :style="piece.style"
        />
      </div>
      <div class="relative z-10 flex flex-col items-center gap-3">
        <span class="text-5xl" aria-hidden="true">🎉</span>
        <DialogTitle class="text-2xl font-bold tracking-tight text-ink-gray-9">
          {{
            welcome?.first_name
              ? __("Welcome to {0}, {1}!", welcome.company, welcome.first_name)
              : __("Welcome to {0}!", welcome?.company ?? "")
          }}
        </DialogTitle>
        <DialogDescription class="text-p-base text-ink-gray-7">
          {{
            welcome?.division
              ? __(
                  "You're joining us as {0} in {1}. Your work, your team and your day are all here.",
                  welcome.job,
                  welcome.division
                )
              : __(
                  "You're joining us as {0}. Your work, your team and your day are all here.",
                  welcome?.job ?? ""
                )
          }}
        </DialogDescription>
        <p class="text-p-sm text-ink-gray-6">
          {{ __("We're so glad you're here.") }}
        </p>
        <Button
          class="mt-3"
          size="lg"
          variant="solid"
          :label="__('Let\'s get started')"
          @click="dismiss"
        />
      </div>
    </div>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button, createResource, Dialog } from "frappe-ui";
import { DialogDescription, DialogTitle } from "reka-ui";
import { computed, ref } from "vue";

const API = "helpdesk.api.employee_onboarding";
const COLOURS = [
  "var(--cc-blue)",
  "var(--cc-violet)",
  "var(--cc-pink)",
  "var(--cc-orange)",
  "var(--cc-amber)",
  "var(--cc-green)",
  "var(--cc-cyan)",
];

interface Welcome {
  first_name: string | null;
  job: string;
  /** the company that employs them; the hub's brand without one */
  company: string;
  /** the hub company they joined (India), if any */
  division: string;
}

const seen = ref(false);
const load = createResource({ url: `${API}.get_welcome`, auto: true });
const welcome = computed<Welcome | null>(() =>
  seen.value ? null : load.data ?? null
);
const forget = createResource({ url: `${API}.dismiss_welcome` });

function dismiss() {
  seen.value = true;
  forget.submit();
}

// the same pieces on every render: random once; down both sides, so the words stay clear
const pieces = Array.from({ length: 60 }, (_, id) => ({
  id,
  style: {
    left: `${(id % 2 ? 76 : 0) + Math.random() * 24}%`,
    background: COLOURS[id % COLOURS.length],
    animationDelay: `${Math.random() * 1.2}s`,
    animationDuration: `${2.4 + Math.random() * 1.6}s`,
    transform: `rotate(${Math.random() * 360}deg)`,
    width: `${6 + Math.random() * 5}px`,
    height: `${10 + Math.random() * 6}px`,
  },
}));
</script>

<style scoped>
.confetti-piece {
  position: absolute;
  top: -20px;
  border-radius: 2px;
  opacity: 0;
  animation-name: fall;
  animation-timing-function: cubic-bezier(0.25, 0.6, 0.5, 1);
  animation-fill-mode: forwards;
}

@keyframes fall {
  0% {
    opacity: 1;
    translate: 0 0;
  }
  85% {
    opacity: 1;
  }
  100% {
    opacity: 0;
    translate: 0 480px;
    rotate: 540deg;
  }
}

@media (prefers-reduced-motion: reduce) {
  .confetti {
    display: none;
  }
}
</style>
