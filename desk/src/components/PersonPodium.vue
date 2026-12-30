<template>
  <!-- the top three on a podium: first in the middle and tallest, second left, third right -->
  <section
    class="flex min-w-0 flex-col gap-6 rounded-xl bg-hero p-5 text-hero-ink md:p-7"
    :aria-labelledby="headingId"
  >
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div class="flex min-w-0 flex-col gap-1">
        <p class="flex items-center gap-1.5 text-sm text-hero-muted">
          <LucideTrophy class="size-3.5 text-hero-pace" aria-hidden="true" />
          {{ eyebrow }}
        </p>
        <h2
          :id="headingId"
          class="text-xl font-bold tracking-[-0.01em] sm:text-2xl"
        >
          {{ title }}
        </h2>
      </div>
      <div v-if="$slots.chips" class="flex flex-wrap gap-2">
        <slot name="chips" />
      </div>
    </div>

    <ol class="grid grid-cols-3 items-end gap-2 sm:gap-3">
      <li
        v-for="spot in spots"
        :key="spot.place"
        class="min-w-0"
        :style="{ order: spot.order }"
      >
        <component
          :is="opens ? NativeButton : 'div'"
          v-if="spot.person"
          v-bind="
            opens ? { type: 'button', 'aria-label': spot.person.spoken } : {}
          "
          class="group flex w-full min-w-0 flex-col items-center gap-2 rounded-t-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
          @click="opens && emit('open', spot.person.id)"
        >
          <span v-if="!opens" class="sr-only">{{ spot.person.spoken }}</span>
          <span class="flex flex-col items-center" aria-hidden="true">
            <LucideCrown
              v-if="spot.place === 1"
              class="mb-1 size-6 fill-hero-pace text-hero-pace"
            />
            <PersonAvatar
              :name="spot.person.name"
              size="xl"
              class="ring-4"
              :class="spot.place === 1 ? 'ring-hero-pace' : 'ring-hero-track'"
            />
          </span>
          <span
            class="w-full truncate px-1 text-center text-sm font-semibold"
            aria-hidden="true"
            >{{ spot.person.name }}</span
          >
          <span
            class="flex w-full flex-col items-center justify-start rounded-t-xl px-2 pt-4 transition-opacity"
            :class="[
              spot.height,
              spot.place === 1 ? 'bg-hero-fill text-hero' : 'bg-hero-track',
              opens ? 'group-hover:opacity-90' : '',
            ]"
            aria-hidden="true"
          >
            <span
              class="text-2xl font-bold leading-none tabular-nums sm:text-[32px]"
              >{{ spot.person.value }}</span
            >
            <span
              class="mt-1.5 w-full truncate text-center text-xs tabular-nums"
              :class="spot.place === 1 ? 'text-hero' : 'text-hero-muted'"
              >{{ spot.person.note }}</span
            >
          </span>
        </component>
        <span
          v-else
          class="block rounded-t-xl border border-dashed border-hero-track"
          :class="spot.height"
          aria-hidden="true"
        />
      </li>
    </ol>
  </section>
</template>

<script lang="ts">
export interface PodiumPlace {
  id: string;
  name: string;
  /** the figure on their block */
  value: string;
  /** the small words under it */
  note: string;
  /** the place as a screen reader says it */
  spoken: string;
}
</script>

<script setup lang="ts">
import NativeButton from "@/components/NativeButton";
import PersonAvatar from "@/components/PersonAvatar.vue";
import { computed, useId } from "vue";
import LucideCrown from "~icons/lucide/crown";
import LucideTrophy from "~icons/lucide/trophy";

const props = defineProps<{
  /** first first; the podium takes the top three */
  people: PodiumPlace[];
  eyebrow: string;
  title: string;
  /** each place is a button; emits open with the person's id */
  opens?: boolean;
}>();
const emit = defineEmits<{ open: [id: string] }>();

const headingId = useId();

// in reading order first is in the middle; an empty place stays as an outline
const spots = computed(() =>
  [
    { place: 1, order: 2, height: "h-36 sm:h-40" },
    { place: 2, order: 1, height: "h-28 sm:h-32" },
    { place: 3, order: 3, height: "h-24 sm:h-24" },
  ].map((spot) => ({ ...spot, person: props.people[spot.place - 1] ?? null }))
);
</script>
