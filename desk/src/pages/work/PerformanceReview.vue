<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Performance review')"
      :subtitle="
        __('Each week, from the work itself. Everyone sees their own figures.')
      "
    >
      <template #right-header>
        <Button size="md" :label="__('How this works')" @click="rules = true" />
      </template>
    </LayoutHeader>
    <ReviewRulesDialog v-model="rules" />

    <div class="relative flex-1 overflow-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <div class="flex flex-wrap items-center gap-2">
          <Button
            v-if="person && page.data?.sees_team"
            size="md"
            :label="__('Everyone')"
            @click="open(null)"
          >
            <template #prefix>
              <LucideArrowLeft class="size-4" aria-hidden="true" />
            </template>
          </Button>
          <Button
            size="md"
            :aria-label="__('The week before')"
            @click="step(-1)"
          >
            <template #icon>
              <LucideChevronLeft class="size-4" aria-hidden="true" />
            </template>
          </Button>
          <span
            class="text-sm font-medium tabular-nums text-ink-gray-9"
            aria-live="polite"
          >
            {{ weekText(week, dayjs(week).add(6, "day").format("YYYY-MM-DD")) }}
          </span>
          <Button
            size="md"
            :aria-label="__('The week after')"
            :disabled="week >= thisWeek"
            @click="step(1)"
          >
            <template #icon>
              <LucideChevronRight class="size-4" aria-hidden="true" />
            </template>
          </Button>
          <TaskyBadge
            v-if="week === thisWeek"
            tone="info"
            :label="__('Still running')"
          />
        </div>

        <div
          v-if="current.error && !current.data"
          class="rounded-xl border border-outline-gray-2 bg-surface-base"
        >
          <TaskyState
            class="py-10"
            :icon="LucideCircleAlert"
            :title="__('Couldn\'t load the review')"
            :message="
              errorText(
                current.error,
                __('Check your connection and try again.')
              )
            "
            error
          >
            <Button :label="__('Retry')" @click="load" />
          </TaskyState>
        </div>

        <div
          v-else-if="!current.data || current.loading"
          class="flex flex-col gap-3"
          aria-busy="true"
        >
          <span class="sr-only">{{ __("Loading") }}</span>
          <span
            v-for="i in 5"
            :key="i"
            class="h-14 animate-pulse rounded-xl bg-surface-gray-3"
          />
        </div>

        <ReviewPersonDetail
          v-else-if="showsPerson"
          :data="detail.data"
          @changed="load"
        />

        <template v-else>
          <div
            v-if="!page.data.people.length"
            class="rounded-xl border border-outline-gray-2 bg-surface-base"
          >
            <TaskyState
              class="py-10"
              :icon="LucideGauge"
              :title="__('No review of this week')"
              :message="__('This week was before the reviews started.')"
            />
          </div>
          <template v-else>
            <div class="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
              <SectionCard :title="__('What stands out')">
                <ul
                  class="flex list-disc flex-col gap-2 py-4 pl-9 pr-4 text-p-base text-ink-gray-8"
                >
                  <li v-for="line in findings" :key="line">{{ line }}</li>
                </ul>
              </SectionCard>
              <SectionCard
                v-if="page.data.projects.length"
                :title="__('Projects held up')"
                :count="page.data.projects.length"
              >
                <ul role="list" class="max-h-72 overflow-y-auto">
                  <li
                    v-for="p in page.data.projects"
                    :key="p.project"
                    class="flex items-start justify-between gap-3 border-t border-outline-gray-1 px-4 py-2.5"
                  >
                    <div class="min-w-0">
                      <p class="truncate text-sm font-medium text-ink-gray-9">
                        {{ p.project_name }}
                      </p>
                      <p class="text-p-sm text-ink-gray-6">
                        {{ p.people.join(", ") }}
                        <template v-if="p.end_date">
                          ·
                          {{
                            __("ends {0}", dayjs(p.end_date).format("D MMM"))
                          }}
                        </template>
                      </p>
                    </div>
                    <span
                      class="shrink-0 text-right text-sm tabular-nums text-ink-gray-7"
                    >
                      {{ __("{0} late, {1} standing still", p.late, p.still) }}
                    </span>
                  </li>
                </ul>
              </SectionCard>
            </div>
            <ReviewPeople :people="page.data.people" @open="open" />
          </template>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import SectionCard from "@/components/SectionCard.vue";
import TaskyBadge from "@/components/TaskyBadge.vue";
import TaskyState from "@/components/TaskyState.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, dayjs } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideArrowLeft from "~icons/lucide/arrow-left";
import LucideChevronLeft from "~icons/lucide/chevron-left";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideGauge from "~icons/lucide/gauge";
import ReviewPeople from "./components/ReviewPeople.vue";
import ReviewPersonDetail from "./components/ReviewPersonDetail.vue";
import ReviewRulesDialog from "./components/ReviewRulesDialog.vue";
import { weekText, type ReviewPerson } from "./performanceReviewMeta";

const route = useRoute();
const router = useRouter();
const rules = ref(false);

/** the Monday of a day's week (dayjs weeks start on Sunday) */
function monday(day: string | undefined) {
  const d = dayjs(day);
  return d.subtract((d.day() + 6) % 7, "day").format("YYYY-MM-DD");
}

const thisWeek = monday(undefined);
const lastWeek = dayjs(thisWeek).subtract(7, "day").format("YYYY-MM-DD");
const week = computed(() => {
  const asked = route.query.week;
  return typeof asked === "string" && dayjs(asked).isValid()
    ? monday(asked)
    : lastWeek;
});
const person = computed(() =>
  typeof route.query.person === "string" ? route.query.person : null
);

const page = createResource({
  url: "helpdesk.api.performance_review.get_reviews",
  makeParams: () => ({ week: week.value }),
  onSuccess() {
    // someone who sees only themselves goes straight to their own week
    if (!page.data.sees_team && !person.value) detail.reload();
  },
});
const detail = createResource({
  url: "helpdesk.api.performance_review.get_person",
  makeParams: () => ({ person: person.value, week: week.value }),
});

const showsPerson = computed(
  () => !!person.value || (!!page.data && !page.data.sees_team)
);
const current = computed(() => (showsPerson.value ? detail : page));

function load() {
  page.reload();
  if (person.value) detail.reload();
}
watch([week, person], load, { immediate: true });

function go(query: Record<string, string | undefined>) {
  router.push({ query: { ...route.query, ...query } });
}
function open(user: string | null) {
  go({ person: user ?? undefined });
}
function step(by: number) {
  go({
    week: dayjs(week.value)
      .add(by * 7, "day")
      .format("YYYY-MM-DD"),
  });
}

const names = (people: ReviewPerson[]) => {
  const shown = people.slice(0, 4).map((p) => p.name);
  const more = people.length - shown.length;
  return more > 0
    ? __("{0} and {1} more", shown.join(", "), more)
    : shown.join(", ");
};

const findings = computed<string[]>(() => {
  const people = (page.data?.people ?? []) as ReviewPerson[];
  const of = (state: string) => people.filter((p) => p.state === state);
  const lines: string[] = [];
  const weak = of("Weak");
  if (weak.length) lines.push(__("Weak week: {0}.", names(weak)));
  const records = of("Too few records");
  if (records.length)
    lines.push(
      __("Hardly any time recorded, so no score: {0}.", names(records))
    );
  const slow = people
    .filter((p) => p.pace && p.pace >= 1.5)
    .sort((a, b) => b.pace! - a.pace!);
  if (slow.length)
    lines.push(
      __(
        "Took far longer than the work should, slowest first: {0}.",
        names(slow)
      )
    );
  const hours = people.filter((p) => p.needs_hours && p.hours_available);
  const missing = Math.round(hours.reduce((n, p) => n + p.hours_missing, 0));
  const all = Math.round(hours.reduce((n, p) => n + p.hours_available, 0));
  if (missing)
    lines.push(
      __("{0} of {1} working hours are not recorded anywhere.", missing, all)
    );
  const still = people.filter((p) => p.still).sort((a, b) => b.still - a.still);
  if (still.length)
    lines.push(__("Tasks stand still with: {0}.", names(still)));
  const idle = of("No work given");
  if (idle.length) lines.push(__("No work was given to: {0}.", names(idle)));
  return lines.length ? lines : [__("Nothing needs attention.")];
});
</script>
