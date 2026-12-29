<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("Team workload & contribution") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "By the tasks still open. Too much work: one and a half times the team's average open tasks, or more hours than available. Room for more: half the average or less; project leads are left out."
          )
        }}
      </p>
    </div>

    <div class="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
      <section
        v-for="group in groups"
        :key="group.key"
        class="flex flex-col gap-2 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
        :aria-label="group.title"
      >
        <h3 class="text-sm font-semibold text-ink-gray-9">{{ group.title }}</h3>
        <p v-if="!group.people.length" class="text-p-sm text-ink-gray-6">
          {{ __("Nobody") }}
        </p>
        <ul v-else class="flex flex-col gap-1.5">
          <li
            v-for="p in group.people"
            :key="p.user"
            class="flex items-center justify-between gap-2 text-sm"
          >
            <button
              type="button"
              aria-haspopup="dialog"
              class="truncate rounded text-left text-ink-gray-8 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
              @click="emit('drill', p.user)"
            >
              {{ p.name }}
            </button>
            <span
              class="shrink-0 font-mono text-xs tabular-nums"
              :class="group.tone ? INK[group.tone] : 'text-ink-gray-7'"
              >{{ group.figure(p) }}</span
            >
          </li>
        </ul>
      </section>
    </div>

    <!-- the distribution: each person's tasks and hours side by side -->
    <section
      v-if="ranked.length"
      class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
      :aria-label="__('Workload distribution')"
    >
      <div class="flex flex-wrap items-baseline justify-between gap-2">
        <h3 class="text-sm font-semibold text-ink-gray-9">
          {{ __("Workload distribution") }}
        </h3>
        <p class="flex items-center gap-4 text-xs text-ink-gray-6">
          <span class="flex items-center gap-1.5">
            <span class="size-2.5 rounded-sm bg-brand" aria-hidden="true" />
            {{ __("Open tasks") }}
          </span>
          <span class="flex items-center gap-1.5">
            <span
              class="size-2.5 rounded-sm bg-surface-gray-6"
              aria-hidden="true"
            />
            {{ __("Hours logged") }}
          </span>
        </p>
      </div>
      <ul class="flex flex-col gap-2">
        <li
          v-for="p in ranked"
          :key="p.user"
          class="grid grid-cols-[minmax(0,10rem)_1fr] items-center gap-3 text-xs"
        >
          <button
            type="button"
            aria-haspopup="dialog"
            class="truncate rounded text-left text-ink-gray-8 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
            @click="emit('drill', p.user)"
          >
            {{ p.name }}
          </button>
          <span class="flex flex-col gap-1">
            <span class="flex items-center gap-2">
              <span
                class="block h-2 rounded-sm bg-brand"
                :style="{ width: share(p.pending, maxTasks) }"
                aria-hidden="true"
              />
              <span class="font-mono tabular-nums text-ink-gray-7">{{
                __("{0} open", String(p.pending))
              }}</span>
            </span>
            <span class="flex items-center gap-2">
              <span
                class="block h-2 rounded-sm bg-surface-gray-6"
                :style="{ width: share(p.hours, maxHours) }"
                aria-hidden="true"
              />
              <span class="font-mono tabular-nums text-ink-gray-7">{{
                __("{0} h", hoursText(p.hours))
              }}</span>
            </span>
          </span>
        </li>
      </ul>
    </section>

    <ContributionGrid :report="report" @drill="(user) => emit('drill', user)" />
  </section>
</template>

<script setup lang="ts">
import { INK, type Tone } from "@/components/tone";
import { __ } from "@/translation";
import { computed, useId } from "vue";
import ContributionGrid from "./ContributionGrid.vue";
import { hoursText, type ProjectReport, type TeamRow } from "./projectReport";

const props = defineProps<{ report: ProjectReport }>();
const emit = defineEmits<{ drill: [user: string] }>();
const headingId = useId();

const byUser = computed(
  () => new Map(props.report.people.map((p) => [p.user, p]))
);
const pick = (users: string[]) =>
  users.map((u) => byUser.value.get(u)).filter(Boolean) as TeamRow[];

const groups = computed(() => {
  const w = props.report.workload;
  const hours = (p: TeamRow) => __("{0} h", hoursText(p.hours));
  const tasks = (p: TeamRow) => __("{0} open", String(p.pending));
  const list: {
    key: string;
    title: string;
    people: TeamRow[];
    figure: (p: TeamRow) => string;
    tone?: Tone;
  }[] = [
    {
      key: "most_hours",
      title: __("Most hours logged"),
      people: pick(w.most_hours),
      figure: hours,
    },
    {
      key: "least_hours",
      title: __("Fewest hours logged"),
      people: pick(w.least_hours),
      figure: hours,
    },
    {
      key: "most_projects",
      title: __("Most projects"),
      people: pick(w.most_projects),
      figure: (p) => __("{0} projects", String(p.projects)),
    },
    {
      key: "overloaded",
      title: __("Too much work"),
      people: pick(w.overloaded),
      figure: tasks,
      tone: "warning",
    },
    {
      key: "capacity",
      title: __("Room for more"),
      people: pick(w.capacity),
      figure: tasks,
    },
    {
      key: "frequent_overdue",
      title: __("Frequent overdue tasks"),
      people: pick(w.frequent_overdue),
      figure: (p) => __("{0} overdue", String(p.overdue)),
      tone: "danger",
    },
  ];
  return list;
});

const ranked = computed(() =>
  [...props.report.people]
    .filter((p) => p.pending || p.hours)
    .sort((a, b) => b.pending - a.pending || b.hours - a.hours)
);
const maxTasks = computed(() =>
  Math.max(1, ...ranked.value.map((p) => p.pending))
);
const maxHours = computed(() =>
  Math.max(1, ...ranked.value.map((p) => p.hours))
);
// at most 80% of the row, so the figure beside the bar always fits
const share = (value: number, max: number) =>
  `${Math.max(value ? 2 : 0, (value / max) * 80)}%`;
</script>
