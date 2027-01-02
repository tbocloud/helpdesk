<template>
  <TaskyState
    v-if="!figures"
    class="rounded-xl border border-outline-gray-2 bg-surface-base"
    :icon="LucideGauge"
    :title="__('No review of this week')"
    :message="
      __(
        'This week was before the reviews started, or this person isn\'t part of them.'
      )
    "
  />
  <div
    v-else
    class="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]"
  >
    <div class="flex min-w-0 flex-col gap-4">
      <SectionCard :title="data.is_me ? __('Your week') : data.name">
        <template #actions>
          <TaskyBadge
            :tone="STATES[figures.state].tone"
            :label="
              figures.score === null
                ? STATES[figures.state].label
                : `${STATES[figures.state].label} · ${figures.score}`
            "
          />
        </template>
        <ul role="list" class="px-4 pb-2">
          <li
            v-for="part in PARTS"
            :key="part.key"
            class="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] items-center gap-x-3 gap-y-1 border-t border-outline-gray-1 py-3 sm:grid-cols-[130px_130px_minmax(0,1fr)]"
          >
            <span class="text-sm font-medium text-ink-gray-9">{{
              part.label
            }}</span>
            <ReviewMeasure
              :text="partText(figures, part.key)"
              :value="figures.parts[part.key]"
            />
            <span class="col-span-2 text-p-sm text-ink-gray-6 sm:col-span-1">{{
              detail(part.key)
            }}</span>
          </li>
        </ul>
      </SectionCard>

      <SectionCard
        v-for="list in lists"
        :key="list.title"
        :title="list.title"
        :description="list.about"
        :count="list.rows.length"
      >
        <ul role="list">
          <li
            v-for="t in list.rows"
            :key="t.task"
            class="border-t border-outline-gray-1 px-4 py-3"
          >
            <div class="flex items-center justify-between gap-3">
              <RouterLink
                :to="{ name: 'MyWork', query: { task: t.task } }"
                class="min-w-0 rounded text-sm font-medium text-ink-gray-9 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
                >{{ t.subject }}</RouterLink
              >
              <span class="shrink-0 text-sm tabular-nums text-ink-gray-7">{{
                list.value(t)
              }}</span>
            </div>
            <p v-if="list.note(t)" class="mt-0.5 text-p-sm text-ink-gray-6">
              {{ list.note(t) }}
            </p>
          </li>
        </ul>
      </SectionCard>
    </div>

    <!-- on a phone the reading and the answer come before the evidence -->
    <div class="order-first flex min-w-0 flex-col gap-4 lg:order-none">
      <section
        v-if="data.reading"
        class="rounded-xl bg-brand-soft px-4 py-4"
        :aria-labelledby="`${uid}-reading`"
      >
        <h2
          :id="`${uid}-reading`"
          class="text-base font-semibold text-ink-gray-9"
        >
          {{ data.reading.ai ? __("The AI's reading") : __("In short") }}
        </h2>
        <p class="mt-2 text-p-base text-ink-gray-8">
          {{ data.reading.summary }}
        </p>
        <p v-if="data.reading.cause" class="mt-2 text-p-base text-ink-gray-8">
          {{ data.reading.cause }}
        </p>
        <template v-if="data.reading.do.length">
          <h3 class="mt-3 text-sm font-semibold text-ink-gray-9">
            {{ __("What to do now") }}
          </h3>
          <ul class="mt-1 flex list-disc flex-col gap-1 pl-5">
            <li
              v-for="step in data.reading.do"
              :key="step"
              class="text-p-base text-ink-gray-8"
            >
              {{ step }}
            </li>
          </ul>
        </template>
      </section>

      <SectionCard
        v-if="data.review && (data.is_me || data.review.answer)"
        :title="data.is_me ? __('Your answer') : __('What {0} says', data.name)"
      >
        <div class="flex flex-col gap-3 px-4 py-4">
          <div v-if="data.review.answer && !editing">
            <TaskyBadge
              v-if="data.review.answer_kind !== 'Answer'"
              class="mb-2"
              tone="warning"
              :label="__(data.review.answer_kind || '')"
            />
            <p class="whitespace-pre-line text-p-base text-ink-gray-8">
              {{ data.review.answer }}
            </p>
            <Button
              v-if="data.is_me"
              class="mt-3"
              :label="__('Change')"
              @click="editing = true"
            />
          </div>
          <template v-else-if="data.is_me">
            <FormControl
              v-model="text"
              type="textarea"
              :rows="4"
              :maxlength="1000"
              :label="
                __('What slowed you down? It is read beside the figures.')
              "
            />
            <FormControl
              v-model="kind"
              type="select"
              :label="__('This is')"
              :options="KINDS"
            />
            <div>
              <Button
                variant="solid"
                size="md"
                :label="__('Send')"
                :disabled="!text.trim()"
                :loading="answer.loading"
                @click="answer.submit()"
              />
            </div>
          </template>
        </div>
      </SectionCard>

      <SectionCard
        v-if="data.review && (data.can_decide || data.review.decision)"
        :title="data.review.decision ? __('Decided') : __('Decide')"
        :description="
          data.can_decide
            ? __('{0} is told what you choose.', data.name)
            : undefined
        "
      >
        <div class="flex flex-col gap-3 px-4 py-4">
          <div v-if="data.review.decision">
            <p class="text-sm font-medium text-ink-gray-9">
              {{ __(data.review.decision) }}
              <span class="font-normal text-ink-gray-6">{{
                __("by {0}", data.review.decided_by || "")
              }}</span>
            </p>
            <p
              v-if="data.review.decision_note"
              class="mt-1 whitespace-pre-line text-p-base text-ink-gray-7"
            >
              {{ data.review.decision_note }}
            </p>
          </div>
          <template v-if="data.can_decide">
            <FormControl
              v-model="note"
              type="textarea"
              :rows="2"
              :maxlength="1000"
              :label="__('Note (optional)')"
            />
            <div class="flex flex-wrap gap-2">
              <Button
                v-for="d in DECISIONS"
                :key="d.value"
                size="md"
                :label="d.label"
                :disabled="decide.loading"
                @click="decide.submit(d.value)"
              />
            </div>
          </template>
        </div>
      </SectionCard>

      <SectionCard
        v-if="data.history.length > 1"
        :title="__('The weeks before')"
      >
        <ol role="list" class="flex h-40 items-stretch gap-2 px-4 py-4">
          <li
            v-for="w in data.history"
            :key="w.week_start"
            class="flex min-w-0 flex-1 flex-col items-center justify-end gap-1"
            :title="STATES[w.state].label"
          >
            <span class="text-xs tabular-nums text-ink-gray-7">{{
              w.score ?? "–"
            }}</span>
            <span
              class="w-full max-w-8 rounded-t"
              :class="FILL[STATES[w.state].tone]"
              :style="{ height: `${Math.max(w.score ?? 0, 3)}%` }"
              aria-hidden="true"
            />
            <span class="whitespace-nowrap text-xs text-ink-gray-5">{{
              dayjs(w.week_start).format("D/M")
            }}</span>
            <span class="sr-only">{{ STATES[w.state].label }}</span>
          </li>
        </ol>
      </SectionCard>
    </div>
  </div>
</template>

<script setup lang="ts">
import SectionCard from "@/components/SectionCard.vue";
import TaskyBadge from "@/components/TaskyBadge.vue";
import TaskyState from "@/components/TaskyState.vue";
import { FILL } from "@/components/tone";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, dayjs, FormControl, toast } from "frappe-ui";
import { computed, ref, useId, watch } from "vue";
import LucideGauge from "~icons/lucide/gauge";
import {
  DECISIONS,
  hoursText,
  PARTS,
  partText,
  STATES,
  type PartKey,
  type PersonReview,
  type ReviewTask,
} from "../performanceReviewMeta";
import ReviewMeasure from "./ReviewMeasure.vue";

const props = defineProps<{ data: PersonReview }>();
const emit = defineEmits<{ (e: "changed"): void }>();

const uid = useId();
const figures = computed(() => props.data.figures);

const KINDS = [
  { label: __("An explanation"), value: "Answer" },
  { label: __("A figure is wrong"), value: "A figure is wrong" },
  { label: __("I need help"), value: "Help needed" },
];

const editing = ref(false);
const text = ref("");
const kind = ref("Answer");
const note = ref("");
watch(
  () => props.data,
  (data) => {
    editing.value = false;
    text.value = data.review?.answer || "";
    kind.value = data.review?.answer_kind || "Answer";
    note.value = "";
  },
  { immediate: true }
);

const answer = createResource({
  url: "helpdesk.api.performance_review.answer_review",
  makeParams: () => ({
    name: props.data.review?.name,
    text: text.value,
    kind: kind.value,
  }),
  onSuccess() {
    toast.success(__("Sent"));
    emit("changed");
  },
  onError: (e: unknown) =>
    toast.error(errorText(e, __("Couldn't send the answer"))),
});

const decide = createResource({
  url: "helpdesk.api.performance_review.decide_review",
  makeParams: (decision: string) => ({
    name: props.data.review?.name,
    decision,
    note: note.value,
  }),
  onSuccess() {
    toast.success(__("Saved, and {0} is told", props.data.name));
    emit("changed");
  },
  onError: (e: unknown) =>
    toast.error(errorText(e, __("Couldn't save the decision"))),
});

function detail(key: PartKey): string {
  const f = figures.value!;
  if (key === "finished") {
    const kinds = [
      f.tasks && __("{0} tasks", f.tasks),
      f.tickets && __("{0} tickets", f.tickets),
      f.posts && __("{0} posts", f.posts),
      f.sales && __("{0} sales steps", f.sales),
    ].filter(Boolean);
    return [...kinds, __("{0} open", f.open)].join(", ");
  }
  if (key === "on_time")
    return f.dated
      ? __("Of the work that had a date")
      : __("Nothing had a date");
  if (key === "pace") {
    if (!f.pace)
      return __("No finished task has both hours and a planned time");
    const own = __(
      "{0} taken, {1} planned with AI tools.",
      hoursText(f.taken),
      hoursText(f.expected)
    );
    return f.team_pace ? `${own} ${__("The team: {0}×", f.team_pace)}` : own;
  }
  if (key === "hours") {
    if (!f.needs_hours) return __("Sales work isn't on timesheets");
    if (!f.hours_available) return __("No working day is over yet");
    const missing = __("{0} not recorded", hoursText(f.hours_missing));
    const overtime = f.overtime
      ? ` ${__("Overtime: {0}.", hoursText(f.overtime))}`
      : "";
    return f.empty_days.length
      ? `${missing}. ${__(
          "Nothing on {0}.",
          f.empty_days.map((d) => dayjs(d).format("ddd")).join(", ")
        )}${overtime}`
      : `${missing}.${overtime}`;
  }
  return f.sent_back
    ? __("{0} sent back or reopened", f.sent_back)
    : f.quality === null
    ? __("The lead hasn't rated any of it")
    : __("Nothing was sent back");
}

const days = (t: ReviewTask) => __("{0} days", t.days ?? 0);
const project = (t: ReviewTask) => t.project_name || "";

const lists = computed(() => {
  const f = figures.value!;
  return [
    {
      title: __("Took much longer than it should"),
      about: undefined,
      rows: f.slow_tasks,
      value: (t: ReviewTask) =>
        __("{0} of {1}", hoursText(t.taken || 0), hoursText(t.expected || 0)),
      note: (t: ReviewTask) =>
        t.reason
          ? [__(t.reason), t.note].filter(Boolean).join(": ") +
            (t.outside ? ` (${__("not counted")})` : "")
          : __("No reason given"),
    },
    {
      title: __("Late now"),
      about: undefined,
      rows: f.late_tasks,
      value: days,
      note: project,
    },
    {
      title: __("Standing still"),
      about: __("In hand, but nobody put time on it for three working days."),
      rows: f.still_tasks,
      value: days,
      note: project,
    },
    {
      title: __("Waiting on someone else"),
      about: __("On hold. Not held against anyone."),
      rows: f.held_tasks,
      value: days,
      note: (t: ReviewTask) =>
        [t.reason && __(t.reason), t.project_name].filter(Boolean).join(" · "),
    },
  ].filter((list) => list.rows.length);
});
</script>
