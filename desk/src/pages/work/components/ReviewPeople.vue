<template>
  <SectionCard
    class="overflow-hidden"
    :title="__('People')"
    :count="shown.length"
    :description="__('Who needs attention first. Open a row for the evidence.')"
  >
    <template v-if="departments.length > 1" #actions>
      <FormControl
        v-model="department"
        type="select"
        class="w-44"
        :options="[
          { label: __('Every department'), value: '' },
          ...departments,
        ]"
        :aria-label="__('Department')"
      />
    </template>

    <div
      class="hidden h-11 items-center gap-3 border-b border-outline-gray-2 bg-surface-gray-1 px-5 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6 lg:grid"
      :class="GRID"
      aria-hidden="true"
    >
      <span>{{ __("Person") }}</span>
      <span>{{ __("Score") }}</span>
      <span v-for="part in PARTS" :key="part.key">{{ part.label }}</span>
      <span>{{ __("Result") }}</span>
    </div>

    <ul role="list">
      <li
        v-for="p in shown"
        :key="p.user"
        class="border-b border-outline-gray-1 last:border-b-0"
      >
        <NativeButton
          type="button"
          class="flex w-full flex-col gap-3 px-4 py-3 text-left transition-colors hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-outline-gray-4 lg:grid lg:items-center lg:px-5"
          :class="GRID"
          @click="emit('open', p.user)"
        >
          <span class="flex min-w-0 items-center gap-2.5">
            <PersonAvatar :name="p.name" size="md" />
            <span class="min-w-0">
              <span
                class="block truncate text-sm font-medium text-ink-gray-9"
                >{{ p.name }}</span
              >
              <span class="block truncate text-xs text-ink-gray-5">{{
                p.designation || p.department
              }}</span>
            </span>
          </span>
          <span class="text-base font-semibold tabular-nums text-ink-gray-9">
            <span class="sr-only">{{ __("Score") }}</span>
            {{ p.score ?? "–" }}
          </span>
          <span class="grid grid-cols-2 gap-x-4 gap-y-3 lg:contents">
            <span v-for="part in PARTS" :key="part.key" class="min-w-0">
              <span class="mb-0.5 block text-xs text-ink-gray-5 lg:sr-only">{{
                part.label
              }}</span>
              <ReviewMeasure
                :text="partText(p, part.key)"
                :value="p.parts[part.key]"
              />
            </span>
          </span>
          <span class="flex flex-col items-start gap-1">
            <TaskyBadge
              :tone="STATES[p.state].tone"
              :label="STATES[p.state].label"
            />
            <span v-if="note(p)" class="text-xs text-ink-gray-6">{{
              note(p)
            }}</span>
          </span>
        </NativeButton>
      </li>
    </ul>
  </SectionCard>
</template>

<script setup lang="ts">
import NativeButton from "@/components/NativeButton";
import PersonAvatar from "@/components/PersonAvatar.vue";
import SectionCard from "@/components/SectionCard.vue";
import TaskyBadge from "@/components/TaskyBadge.vue";
import { __ } from "@/translation";
import { FormControl } from "frappe-ui";
import { computed, ref } from "vue";
import {
  PARTS,
  partText,
  STATES,
  type ReviewPerson,
} from "../performanceReviewMeta";
import ReviewMeasure from "./ReviewMeasure.vue";

const props = defineProps<{ people: ReviewPerson[] }>();
const emit = defineEmits<{ (e: "open", user: string): void }>();

const GRID =
  "lg:grid-cols-[minmax(0,1.5fr)_56px_repeat(5,minmax(0,1fr))_minmax(0,1.1fr)]";

const department = ref("");
const departments = computed(() =>
  [...new Set(props.people.map((p) => p.department).filter(Boolean))]
    .sort()
    .map((d) => ({ label: d as string, value: d as string }))
);
const shown = computed(() =>
  props.people.filter(
    (p) => !department.value || p.department === department.value
  )
);

/** the one thing to know next: what was decided, said, or is wrong */
function note(p: ReviewPerson): string {
  if (p.decision) return __(p.decision);
  if (p.answer_kind) return __("Answered");
  if (p.weak_weeks > 1) return __("{0} weak weeks in a row", p.weak_weeks);
  if (p.still) return __("{0} standing still", p.still);
  if (p.held) return __("{0} waiting on others", p.held);
  return "";
}
</script>
