<template>
  <!-- the newest notes in full, first on the page: whoever opens the lead reads where it
       stands before anything else (docs/leads.md, Notes on a stage move) -->
  <section
    v-if="notes.length"
    class="rounded-xl border border-outline-gray-2 bg-surface-base p-4"
    :aria-labelledby="titleId"
  >
    <div class="mb-1 flex flex-wrap items-center gap-2">
      <h2 :id="titleId" class="text-base font-semibold text-ink-gray-9">
        {{ __("Latest notes") }}
      </h2>
      <Button
        v-if="notes.length > SHOWN"
        class="ml-auto"
        size="sm"
        variant="ghost"
        :label="
          showAll
            ? __('Show fewer')
            : __('Show all {0} notes', String(notes.length))
        "
        :aria-expanded="showAll"
        @click="showAll = !showAll"
      />
    </div>
    <ul role="list" class="flex flex-col">
      <li
        v-for="(note, i) in showAll ? notes : notes.slice(0, SHOWN)"
        :key="note.ref || i"
        class="flex flex-col gap-1 border-b border-outline-gray-1 py-3 last:border-b-0 last:pb-0"
      >
        <div class="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
          <span class="text-base-medium text-ink-gray-9">{{
            note.who_name || note.who
          }}</span>
          <TaskyBadge
            v-if="note.stage"
            :label="note.stage"
            :title="__('The stage when this was written')"
          />
          <time
            v-if="note.at"
            class="ml-auto text-xs tabular-nums text-ink-gray-6"
            :datetime="note.at"
            :title="dayjs(note.at).fromNow()"
            >{{ dayjs(note.at).format("D MMM YYYY, h:mm a") }}</time
          >
        </div>
        <p class="whitespace-pre-line break-words text-p-base text-ink-gray-8">
          {{ note.text }}
        </p>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import { Button, dayjs } from "frappe-ui";
import { computed, ref, useId } from "vue";
import TaskyBadge from "@/components/TaskyBadge.vue";
import { __ } from "@/translation";
import type { LeadTimelineEntry } from "./leads";

/** the lead's timeline, newest first */
const props = defineProps<{ timeline: LeadTimelineEntry[] }>();

const SHOWN = 3;
const titleId = useId();
const showAll = ref(false);

/** The notes, each with the stage the lead was in: the last move at or before it, whose text
 * reads "Contacted → Proposal Sent". */
const notes = computed(() =>
  props.timeline.flatMap((entry, i) => {
    if (entry.kind !== "note" || !entry.text) return [];
    const move = props.timeline.slice(i + 1).find((e) => e.kind === "stage");
    return [{ ...entry, stage: move?.text?.split(" → ").pop() }];
  })
);
</script>
