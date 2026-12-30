<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("Top performers") }}
      </h2>
      <RouterLink
        :to="{ name: 'TeamDashboard' }"
        class="rounded text-sm font-medium text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
      >
        {{ __("Open Scoreboard") }} →
      </RouterLink>
    </div>
    <CeoPartState v-slot="{ data }" :request="request">
      <div class="grid gap-4 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <PersonPodium
          v-if="data.top.length"
          :people="places(data)"
          :eyebrow="`${__('Scoreboard')} · ${monthLabel(data.month)}`"
          :title="__('Top of the company')"
        />
        <p
          v-else
          class="grid place-items-center rounded-xl bg-hero p-8 text-center text-p-base text-hero-ink"
        >
          {{
            data.closed
              ? __("Nobody finished enough work this month to be ranked.")
              : __("Nobody has finished enough work yet to be ranked.")
          }}
        </p>
        <div class="grid content-start gap-4 sm:grid-cols-2 lg:grid-cols-1">
          <section
            v-for="list in lists(data)"
            :key="list.title"
            class="flex min-w-0 flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
            style="--accent: var(--cc-amber)"
          >
            <h3 class="text-sm font-semibold text-ink-gray-9">
              {{ list.title }}
            </h3>
            <p v-if="!list.rows.length" class="text-p-sm text-ink-gray-6">
              {{ list.empty }}
            </p>
            <ul v-else class="flex flex-col gap-2.5">
              <li
                v-for="row in list.rows"
                :key="row.label"
                class="flex items-center gap-2.5 text-sm"
              >
                <PersonAvatar :name="row.name" />
                <span class="flex min-w-0 flex-1 flex-col">
                  <span class="truncate font-medium text-ink-gray-9">{{
                    row.name
                  }}</span>
                  <span class="truncate text-xs text-ink-gray-6">{{
                    row.label
                  }}</span>
                </span>
                <span
                  class="font-mono font-semibold tabular-nums text-ink-gray-9"
                  >{{ row.score }}</span
                >
              </li>
            </ul>
          </section>
        </div>
      </div>
      <p class="text-xs text-ink-gray-6">
        {{
          __(
            "Scores count tasks, posts, hours and sales work. Champions are fixed when the month closes, so later changes to its work can move the podium but not the champion."
          )
        }}
      </p>
    </CeoPartState>
  </section>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import PersonPodium from "@/components/PersonPodium.vue";
import { __ } from "@/translation";
import { useId } from "vue";
import { monthLabel } from "../sales/salesReport";
import CeoPartState from "./CeoPartState.vue";
import type { CeoScoreboardData, PartRequest } from "./ceoReport";

defineProps<{ request: PartRequest<CeoScoreboardData> }>();
const headingId = useId();

const places = (data: CeoScoreboardData) =>
  data.top.map((p, i) => ({
    id: p.user,
    name: p.name,
    value: String(p.score),
    note: p.department ?? "",
    spoken: __(
      "Place {0}: {1}, score {2}",
      String(i + 1),
      p.name,
      String(p.score)
    ),
  }));

const lists = (data: CeoScoreboardData) => [
  {
    title: __("Best in each department"),
    rows: data.departments.map((d) => ({ ...d, label: d.department })),
    empty: __("No department has a champion this month yet."),
  },
  {
    title: __("Champion each month"),
    rows: data.champions.map((c) => ({ ...c, label: monthLabel(c.month) })),
    empty: __("No month of this year has closed with a champion yet."),
  },
];
</script>
