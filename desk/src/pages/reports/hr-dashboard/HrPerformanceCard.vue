<template>
  <HrCard
    accent="orange"
    :icon="LucideAward"
    :title="__('Performance review')"
    :subtitle="
      __(
        'This month\'s work score from tasks and timesheets, and the appraisal cycle in HRMS.'
      )
    "
  >
    <div class="grid grid-cols-1 gap-6 lg:grid-cols-2">
      <!-- the hub's work score -->
      <div class="flex flex-col gap-4">
        <div class="flex items-center gap-4">
          <TargetRing
            :actual="performance.score ?? 0"
            :target="100"
            :tone="LEVEL_TONES[level ?? ''] ?? 'neutral'"
            :status-text="
              level ? LEVEL_LABELS[level] ?? level : __('Not rated')
            "
            :text="performance.score == null ? '—' : String(performance.score)"
          />
          <div class="flex min-w-0 flex-col gap-0.5">
            <span
              class="text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
              >{{ __("Team work score") }}</span
            >
            <LevelBadge :level="level" :score="null" />
            <span class="text-xs text-ink-gray-6">{{
              __("{0} people rated this month", String(performance.rated))
            }}</span>
          </div>
        </div>

        <ul class="flex flex-col gap-2" role="list">
          <li
            v-for="row in levelRows"
            :key="row.level"
            class="flex items-center gap-3 text-sm"
          >
            <span class="w-36 shrink-0 text-ink-gray-7">{{ row.label }}</span>
            <span
              class="block h-2 flex-1 overflow-hidden rounded-full bg-surface-gray-2"
              aria-hidden="true"
            >
              <span
                class="block h-full rounded-full"
                :class="FILL[row.tone]"
                :style="{ width: `${barWidth(row.count, largestLevel)}%` }"
              />
            </span>
            <span
              class="w-6 shrink-0 text-right font-mono tabular-nums text-ink-gray-9"
              >{{ row.count }}</span
            >
          </li>
        </ul>

        <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div class="flex flex-col gap-1.5">
            <h3
              class="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
            >
              <LucideTrophy class="size-3.5 text-success" aria-hidden="true" />
              {{ __("Top performers") }}
            </h3>
            <p v-if="!performance.top.length" class="text-p-sm text-ink-gray-6">
              —
            </p>
            <ul v-else class="flex flex-col gap-1.5" role="list">
              <li
                v-for="p in performance.top"
                :key="p.user"
                class="flex items-center gap-2 text-sm"
              >
                <PersonAvatar :name="p.name" size="xs" />
                <span class="min-w-0 flex-1 truncate text-ink-gray-8">{{
                  p.name
                }}</span>
                <span class="font-mono tabular-nums text-ink-gray-9">{{
                  p.score
                }}</span>
              </li>
            </ul>
          </div>
          <div class="flex flex-col gap-1.5">
            <h3
              class="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
            >
              <LucideLifeBuoy class="size-3.5 text-danger" aria-hidden="true" />
              {{ __("Needs support") }}
            </h3>
            <p
              v-if="!performance.support.length"
              class="text-p-sm text-ink-gray-6"
            >
              {{ __("No one this month.") }}
            </p>
            <ul v-else class="flex flex-col gap-1.5" role="list">
              <li
                v-for="p in performance.support.slice(0, 5)"
                :key="p.user"
                class="flex flex-col text-sm"
              >
                <span class="flex items-center gap-2">
                  <PersonAvatar :name="p.name" size="xs" />
                  <span class="min-w-0 flex-1 truncate text-ink-gray-8">{{
                    p.name
                  }}</span>
                  <span class="font-mono tabular-nums text-ink-gray-9">{{
                    p.score ?? "—"
                  }}</span>
                </span>
                <span
                  v-if="p.why?.length"
                  class="pl-7 text-xs text-ink-gray-6"
                  >{{ p.why.join("; ") }}</span
                >
              </li>
            </ul>
          </div>
        </div>
      </div>

      <!-- the appraisal cycle in HRMS -->
      <div
        class="flex flex-col gap-3 lg:border-l lg:border-outline-gray-1 lg:pl-6"
      >
        <HrPartState
          :loading="appraisals.loading"
          :error="appraisals.error"
          :data="appraisals.data"
          @retry="emit('retry')"
        >
          <p
            v-if="cycleData && !cycleData.cycle"
            class="py-4 text-p-sm text-ink-gray-6"
          >
            {{ __("No appraisal cycle in HRMS yet.") }}
          </p>
          <div v-else-if="cycleData?.cycle" class="flex flex-col gap-4">
            <div class="flex flex-wrap items-start justify-between gap-2">
              <div class="flex min-w-0 flex-col">
                <span
                  class="text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
                  >{{ __("Appraisal cycle") }}</span
                >
                <span class="truncate font-semibold text-ink-gray-9">{{
                  cycleData.cycle.title
                }}</span>
                <span class="text-xs text-ink-gray-6">{{
                  [
                    dayText(cycleData.cycle.start_date),
                    dayText(cycleData.cycle.end_date),
                  ].join(" – ")
                }}</span>
              </div>
              <span
                class="rounded-full px-2 py-0.5 text-xs font-medium"
                :class="
                  TONE_CLASSES[
                    cycleData.cycle.status === 'Completed'
                      ? 'success'
                      : cycleData.cycle.status === 'In Progress'
                      ? 'info'
                      : 'neutral'
                  ]
                "
                >{{ cycleData.cycle.status }}</span
              >
            </div>

            <dl class="grid grid-cols-2 gap-2">
              <div class="rounded-lg bg-surface-gray-1 px-3 py-2.5">
                <dt class="text-xs text-ink-gray-6">{{ __("Appraisals") }}</dt>
                <dd
                  class="font-mono text-xl font-semibold tabular-nums text-ink-gray-9"
                >
                  {{ cycleData.count }}
                </dd>
              </div>
              <div class="rounded-lg bg-surface-gray-1 px-3 py-2.5">
                <dt class="text-xs text-ink-gray-6">
                  {{ __("Average final score") }}
                </dt>
                <dd
                  class="font-mono text-xl font-semibold tabular-nums text-ink-gray-9"
                >
                  {{ cycleData.average ?? "—" }}
                </dd>
              </div>
            </dl>

            <ul
              v-if="statusRows.length"
              class="flex flex-wrap gap-1.5"
              role="list"
            >
              <li
                v-for="s in statusRows"
                :key="s.status"
                class="rounded-full border border-outline-gray-2 px-2.5 py-0.5 text-xs text-ink-gray-7"
              >
                {{ s.status }}
                <span
                  class="font-mono font-semibold tabular-nums text-ink-gray-9"
                  >{{ s.count }}</span
                >
              </li>
            </ul>

            <div
              v-if="cycleData.by_department.length"
              class="flex flex-col gap-2"
            >
              <h3
                class="text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
              >
                {{ __("Average score by department") }}
              </h3>
              <ul class="flex flex-col gap-2" role="list">
                <li
                  v-for="d in cycleData.by_department"
                  :key="d.department"
                  class="flex items-center gap-3 text-sm"
                >
                  <span class="w-32 shrink-0 truncate text-ink-gray-7">{{
                    d.department
                  }}</span>
                  <span
                    class="block h-2 flex-1 overflow-hidden rounded-full bg-surface-gray-2"
                    aria-hidden="true"
                  >
                    <span
                      class="block h-full rounded-full"
                      :style="{
                        width: `${barWidth(d.average, topScore)}%`,
                        background: 'var(--cc-orange)',
                      }"
                    />
                  </span>
                  <span
                    class="w-10 shrink-0 text-right font-mono tabular-nums text-ink-gray-9"
                    >{{ d.average }}</span
                  >
                </li>
              </ul>
            </div>
          </div>
        </HrPartState>
      </div>
    </div>
  </HrCard>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { FILL, TONE_CLASSES } from "@/components/tone";
import TargetRing from "@/pages/leads/TargetRing.vue";
import { __ } from "@/translation";
import { computed } from "vue";
import LucideAward from "~icons/lucide/award";
import LucideLifeBuoy from "~icons/lucide/life-buoy";
import LucideTrophy from "~icons/lucide/trophy";
import LevelBadge from "../hr/LevelBadge.vue";
import HrCard from "./HrCard.vue";
import HrPartState from "./HrPartState.vue";
import {
  barWidth,
  dayText,
  LEVEL_BAR_TONES,
  LEVEL_LABELS,
  LEVEL_TONES,
  LEVELS,
  levelOf,
  type Appraisals,
  type Dashboard,
} from "./hrDashboard";

const props = defineProps<{
  performance: Dashboard["performance"];
  appraisals: { loading: boolean; error: unknown; data: Appraisals | null };
}>();
const emit = defineEmits<{ (e: "retry"): void }>();

const level = computed(() => levelOf(props.performance.score));

const levelRows = computed(() =>
  [...LEVELS, "Not rated" as const].map((l) => ({
    level: l,
    label: l === "Not rated" ? __("Not rated") : LEVEL_LABELS[l] ?? l,
    count: props.performance.levels[l] ?? 0,
    tone: LEVEL_BAR_TONES[l],
  }))
);
const largestLevel = computed(() =>
  Math.max(0, ...levelRows.value.map((r) => r.count))
);

const cycleData = computed(() =>
  props.appraisals.data &&
  !props.appraisals.data.error &&
  !props.appraisals.data.missing
    ? props.appraisals.data
    : null
);
const statusRows = computed(() =>
  Object.entries(cycleData.value?.by_status ?? {}).map(([status, count]) => ({
    status,
    count,
  }))
);
const topScore = computed(() =>
  Math.max(0, ...(cycleData.value?.by_department ?? []).map((d) => d.average))
);
</script>
