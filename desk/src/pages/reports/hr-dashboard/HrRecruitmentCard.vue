<template>
  <HrCard
    accent="violet"
    :icon="LucideBriefcaseBusiness"
    :title="__('Recruitment')"
    :subtitle="
      __(
        'Open vacancies, their applicants, and the interviews ahead, from HRMS.'
      )
    "
  >
    <HrPartState
      :loading="part.loading"
      :error="part.error"
      :data="part.data"
      :rows="4"
      @retry="emit('retry')"
    >
      <div v-if="data" class="flex flex-col gap-5">
        <dl class="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
          <div
            v-for="figure in figures"
            :key="figure.label"
            class="flex flex-col gap-0.5 rounded-lg bg-surface-gray-1 px-3 py-2.5"
          >
            <dt class="text-xs text-ink-gray-6">{{ figure.label }}</dt>
            <dd
              class="font-mono text-xl font-semibold tabular-nums text-ink-gray-9"
            >
              {{ figure.value }}
            </dd>
          </div>
        </dl>

        <!-- applicants by stage, as one bar with its legend -->
        <div v-if="stages.length" class="flex flex-col gap-2">
          <h3
            class="text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
          >
            {{ __("Applicants by stage") }}
          </h3>
          <div
            class="flex h-3 overflow-hidden rounded-full bg-surface-gray-2"
            role="img"
            :aria-label="stages.map((s) => `${s.label}: ${s.count}`).join(', ')"
          >
            <span
              v-for="s in stages"
              :key="s.label"
              class="h-full border-r-2 border-surface-base last:border-r-0"
              :style="{
                width: `${(s.count * 100) / applicants}%`,
                background: s.color,
              }"
            />
          </div>
          <ul
            class="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-gray-7"
            role="list"
          >
            <li
              v-for="s in stages"
              :key="s.label"
              class="flex items-center gap-1.5"
            >
              <span
                class="size-2 rounded-full"
                :style="{ background: s.color }"
                aria-hidden="true"
              />
              {{ s.label }}
              <span
                class="font-mono font-semibold tabular-nums text-ink-gray-9"
                >{{ s.count }}</span
              >
            </li>
          </ul>
        </div>

        <div class="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <div class="flex flex-col gap-2">
            <h3
              class="text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
            >
              {{ __("Open vacancies") }}
            </h3>
            <p
              v-if="!data.openings.length"
              class="py-4 text-p-sm text-ink-gray-6"
            >
              {{ __("No vacancies are open.") }}
            </p>
            <ul v-else class="flex flex-col gap-2" role="list">
              <li
                v-for="o in data.openings"
                :key="o.name"
                class="flex flex-col gap-2 rounded-lg border border-outline-gray-2 px-3 py-2.5"
                :class="ROW_CLASS"
                @click="openRow($event, recordRoute('Job Opening', o.name))"
              >
                <div class="flex items-start justify-between gap-3">
                  <span class="flex min-w-0 flex-col">
                    <RouterLink
                      :to="recordRoute('Job Opening', o.name)"
                      class="truncate rounded font-medium text-ink-gray-9 hover:text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                      >{{ o.job_title || o.designation || o.name }}</RouterLink
                    >
                    <span class="truncate text-xs text-ink-gray-6">{{
                      [o.department, o.location, o.employment_type]
                        .filter(Boolean)
                        .join(" · ") || o.name
                    }}</span>
                  </span>
                  <span
                    v-if="o.vacancies"
                    class="shrink-0 rounded-full bg-surface-gray-2 px-2 py-0.5 text-xs font-medium text-ink-gray-8"
                  >
                    {{
                      o.vacancies === 1
                        ? __("1 post")
                        : __("{0} posts", String(o.vacancies))
                    }}
                  </span>
                </div>
                <div
                  class="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-gray-6"
                >
                  <span class="flex items-center gap-1.5">
                    <LucideUsers class="size-3.5" aria-hidden="true" />
                    {{
                      o.applicants === 1
                        ? __("1 applicant")
                        : __("{0} applicants", String(o.applicants))
                    }}
                  </span>
                  <span
                    v-if="o.closes_on"
                    :class="closesSoon(o.closes_on) ? 'text-warning' : ''"
                  >
                    {{ __("Closes {0}", dayText(o.closes_on)) }}
                  </span>
                  <span v-else-if="o.days_open != null">
                    {{ __("Open {0}", daysText(o.days_open)) }}
                  </span>
                </div>
              </li>
            </ul>
          </div>

          <div class="flex flex-col gap-2">
            <h3
              class="text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
            >
              {{ __("Interviews ahead") }}
            </h3>
            <p
              v-if="!data.upcoming_interviews.length"
              class="py-4 text-p-sm text-ink-gray-6"
            >
              {{ __("No interviews are scheduled.") }}
            </p>
            <ul
              v-else
              class="flex flex-col divide-y divide-outline-gray-1"
              role="list"
            >
              <li
                v-for="i in data.upcoming_interviews"
                :key="i.name"
                class="flex items-center gap-3 py-2.5"
                :class="ROW_CLASS"
                @click="openRow($event, recordRoute('Interview', i.name))"
              >
                <span
                  class="flex w-12 shrink-0 flex-col items-center rounded-lg py-1"
                  :class="
                    isToday(i.scheduled_on)
                      ? 'bg-brand-soft'
                      : 'border border-outline-gray-2'
                  "
                  aria-hidden="true"
                >
                  <span
                    class="text-[10px] font-semibold uppercase text-ink-gray-6"
                    >{{ dayjs(i.scheduled_on).format("ddd") }}</span
                  >
                  <span
                    class="font-mono text-base font-semibold tabular-nums text-ink-gray-9"
                    >{{ dayjs(i.scheduled_on).format("D") }}</span
                  >
                </span>
                <span class="flex min-w-0 flex-1 flex-col">
                  <RouterLink
                    :to="recordRoute('Interview', i.name)"
                    class="truncate rounded font-medium text-ink-gray-9 hover:text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                    >{{ i.applicant_name }}</RouterLink
                  >
                  <span class="truncate text-xs text-ink-gray-6">{{
                    [i.interview_round, i.designation]
                      .filter(Boolean)
                      .join(" · ")
                  }}</span>
                </span>
                <span class="shrink-0 text-right text-xs text-ink-gray-7">
                  <span class="block font-mono tabular-nums">{{
                    i.from_time
                      ? [i.from_time, i.to_time]
                          .filter(Boolean)
                          .map(timeText)
                          .join(" – ")
                      : "—"
                  }}</span>
                  <span class="text-ink-gray-6">{{
                    dayText(i.scheduled_on)
                  }}</span>
                </span>
              </li>
            </ul>

            <template v-if="data.offers.length">
              <h3
                class="mt-3 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
              >
                {{ __("Offers") }}
              </h3>
              <ul
                class="flex flex-col divide-y divide-outline-gray-1"
                role="list"
              >
                <li
                  v-for="o in data.offers"
                  :key="o.name"
                  class="flex items-center gap-3 py-2"
                  :class="ROW_CLASS"
                  @click="openRow($event, recordRoute('Job Offer', o.name))"
                >
                  <PersonAvatar :name="o.applicant_name" size="sm" />
                  <span class="flex min-w-0 flex-1 flex-col">
                    <RouterLink
                      :to="recordRoute('Job Offer', o.name)"
                      class="truncate text-sm rounded font-medium text-ink-gray-9 hover:text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                      >{{ o.applicant_name ?? o.name }}</RouterLink
                    >
                    <span class="truncate text-xs text-ink-gray-6">{{
                      [o.designation, dayText(o.offer_date)]
                        .filter(Boolean)
                        .join(" · ")
                    }}</span>
                  </span>
                  <span
                    class="shrink-0 rounded-full px-2 py-0.5 text-xs font-medium"
                    :class="TONE_CLASSES[offerTone(o.status)]"
                    >{{ o.status }}</span
                  >
                </li>
              </ul>
            </template>
          </div>
        </div>
      </div>
    </HrPartState>
  </HrCard>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { TONE_CLASSES, type Tone } from "@/components/tone";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import { computed } from "vue";
import LucideBriefcaseBusiness from "~icons/lucide/briefcase-business";
import LucideUsers from "~icons/lucide/users";
import HrCard from "./HrCard.vue";
import HrPartState from "./HrPartState.vue";
import {
  APPLICANT_STAGES,
  dayText,
  daysText,
  type Recruitment,
} from "./hrDashboard";
import { recordRoute, timeText } from "./hrRecord";
import { ROW_CLASS, useOpenRow } from "./rowClick";

const props = defineProps<{
  part: { loading: boolean; error: unknown; data: Recruitment | null };
}>();
const emit = defineEmits<{ (e: "retry"): void }>();
const openRow = useOpenRow();

const data = computed(() =>
  props.part.data && !props.part.data.error && !props.part.data.missing
    ? props.part.data
    : null
);

const figures = computed(() => {
  const t = data.value?.totals;
  if (!t) return [];
  return [
    { label: __("Open roles"), value: t.openings },
    { label: __("Vacancies"), value: t.vacancies },
    { label: __("Applicants"), value: t.applicants },
    { label: __("Interviews this week"), value: t.interviews_this_week },
    { label: __("Offers waiting"), value: t.offers_waiting },
  ];
});

// a stage's colour, always named in the legend with its count
const STAGE_COLORS: Record<string, string> = {
  Open: "var(--cc-blue)",
  Replied: "var(--cc-cyan)",
  Hold: "var(--cc-amber)",
  Accepted: "var(--success)",
  Rejected: "var(--cc-red)",
};

const applicants = computed(() => data.value?.totals.applicants ?? 0);
const stages = computed(() => {
  const pipeline = data.value?.pipeline ?? {};
  const order = [
    ...APPLICANT_STAGES,
    ...Object.keys(pipeline).filter((s) => !APPLICANT_STAGES.includes(s)),
  ];
  return order
    .filter((s) => pipeline[s])
    .map((s) => ({
      label: __(s),
      count: pipeline[s] ?? 0,
      color: STAGE_COLORS[s] ?? "var(--cc-violet)",
    }));
});

const isToday = (day: string) => dayjs(day).isSame(dayjs(), "day");
const closesSoon = (day: string) => dayjs(day).diff(dayjs(), "day") <= 7;

function offerTone(status: string | null): Tone {
  if (status === "Accepted") return "success";
  if (status === "Rejected") return "danger";
  if (status === "Awaiting Response") return "warning";
  return "neutral";
}
</script>
