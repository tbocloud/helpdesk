<template>
  <!-- the meeting's clock while it runs, how long it took once done; red once it runs
       past its planned length, with the extra time beside it -->
  <span
    v-if="taken"
    class="inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-mono text-2xs tabular-nums"
    :class="
      taken.extra
        ? BADGE_CLASSES.danger
        : taken.running
        ? BADGE_CLASSES.info
        : BADGE_CLASSES.neutral
    "
    :title="__('Planned: {0}', durationLabel(meeting.planned_minutes))"
  >
    <LucideTimer class="size-3" aria-hidden="true" />
    <span class="sr-only">
      {{ taken.running ? __("Running for") : __("Took") }}
    </span>
    {{
      taken.running && meeting.started_at
        ? elapsedClock(meeting.started_at, now.getTime())
        : durationLabel(taken.ran)
    }}
    <template v-if="taken.extra">
      · {{ __("{0} extra", durationLabel(taken.extra)) }}
    </template>
  </span>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { useNow } from "@vueuse/core";
import { computed, watch } from "vue";
import LucideTimer from "~icons/lucide/timer";
import {
  BADGE_CLASSES,
  durationLabel,
  elapsedClock,
  timeTaken,
  type MeetingRow,
} from "./meetingBoard";

const props = defineProps<{
  meeting: Pick<
    MeetingRow,
    | "status"
    | "started_at"
    | "planned_minutes"
    | "actual_minutes"
    | "extra_minutes"
  >;
}>();

// ticks only while the meeting runs, and only this badge re-renders
const { now, pause, resume } = useNow({ interval: 1000, controls: true });
watch(
  () => props.meeting.status,
  (status) => (status === "In Progress" ? resume() : pause()),
  { immediate: true }
);

const taken = computed(() => timeTaken(props.meeting, now.value.getTime()));
</script>
