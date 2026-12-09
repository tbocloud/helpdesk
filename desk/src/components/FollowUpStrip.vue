<template>
  <!-- stays until the work moves: own overdue, escalated and breached work, and what
       waits on this person as a reviewer, lead or head (docs/follow-ups.md); and what
       their meetings ask of them now (docs/meetings.md, "Needs your attention") -->
  <!-- the collapsed sidebar column: the bell tile with how many items are waiting -->
  <Tooltip
    v-if="shown && rail"
    :text="railLabel"
    placement="right"
    :hover-delay="0"
  >
    <RouterLink
      :to="primary"
      class="relative mx-auto grid size-10 place-items-center rounded-[10px] transition-colors hover:bg-surface-gray-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
      :aria-label="railLabel"
    >
      <span
        class="grid size-[26px] place-items-center rounded-[7px] bg-surface-gray-2"
        :class="urgent ? 'text-danger' : 'text-warning'"
        aria-hidden="true"
      >
        <LucideBellRing class="size-3.5" />
      </span>
      <span
        class="absolute -end-1 -top-1 min-w-4 rounded-full bg-surface-base px-1 text-center font-mono text-2xs leading-4 tabular-nums ring-1 ring-outline-gray-2"
        :class="urgent ? 'text-danger' : 'text-ink-gray-7'"
        aria-hidden="true"
      >
        {{ count > 99 ? "99+" : count }}
      </span>
    </RouterLink>
  </Tooltip>
  <!-- the menu panel's card: how much waits on this person, and the way to it -->
  <div
    v-else-if="shown && compact"
    class="flex flex-col gap-2.5 rounded-[14px] border p-4"
    :class="
      urgent
        ? 'border-danger/25 bg-danger-soft'
        : 'border-warning-border bg-warning-panel'
    "
  >
    <span
      class="flex items-center gap-2 text-[12px] font-semibold"
      :class="urgent ? 'text-danger' : 'text-warning'"
    >
      <LucideBellRing class="size-4 shrink-0" aria-hidden="true" />
      {{ __("Needs your attention") }}
    </span>
    <span class="text-[13px] text-ink-gray-8">
      <strong class="text-[22px] tabular-nums text-ink-gray-9">{{
        count
      }}</strong>
      {{
        count === 1
          ? __("item is waiting on you")
          : __("items are waiting on you")
      }}
    </span>
    <RouterLink
      v-if="showPartsLine"
      :to="{ name: 'MyWork' }"
      :class="lineClass"
    >
      <template v-for="(part, index) in parts" :key="part.key">
        <span v-if="index" aria-hidden="true"> · </span>
        <span
          class="tabular-nums"
          :class="part.danger && 'font-medium text-danger'"
          >{{ part.label }}</span
        >
      </template>
    </RouterLink>
    <RouterLink
      v-if="mParts.length"
      :to="{ name: 'Meetings' }"
      :class="[lineClass, 'flex items-start gap-1.5']"
    >
      <LucideCalendarClock
        class="mt-[3px] size-3.5 shrink-0"
        aria-hidden="true"
      />
      <span class="min-w-0">
        <span class="sr-only">{{ __("Meetings:") }}</span>
        <template v-for="(part, index) in mParts" :key="part.key">
          <span v-if="index" aria-hidden="true"> · </span>
          <span
            class="tabular-nums"
            :class="part.danger && 'font-medium text-danger'"
            >{{ part.label }}</span
          >
        </template>
      </span>
    </RouterLink>
    <RouterLink
      :to="primary"
      class="self-start rounded text-[12px] font-semibold hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
      :class="urgent ? 'text-danger' : 'text-warning'"
    >
      {{ __("Review now") }} <span aria-hidden="true">→</span>
    </RouterLink>
  </div>
  <template v-else-if="shown">
    <RouterLink
      v-for="strip in strips"
      :key="strip.key"
      :to="strip.to"
      class="flex min-w-0 items-start gap-2 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3 text-base text-ink-gray-8 transition-colors hover:border-outline-gray-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
    >
      <component
        :is="strip.icon"
        class="mt-0.5 size-4 shrink-0"
        :class="strip.urgent ? 'text-danger' : 'text-warning'"
        aria-hidden="true"
      />
      <span class="min-w-0 flex-1">
        <span class="sr-only">{{ strip.srLabel }}</span>
        <template v-for="(part, index) in strip.parts" :key="part.key">
          <span v-if="index" class="text-ink-gray-4" aria-hidden="true">
            ·
          </span>
          <span
            class="tabular-nums"
            :class="part.danger ? 'text-danger' : 'text-ink-gray-7'"
            >{{ part.label }}</span
          >
        </template>
        <span class="ms-2 font-semibold text-brand-ink">
          {{ strip.action }}
        </span>
      </span>
      <LucideChevronRight
        class="mt-0.5 size-4 shrink-0 text-ink-gray-4"
        aria-hidden="true"
      />
    </RouterLink>
  </template>
</template>

<script setup lang="ts">
import {
  meetingParts,
  summaryParts,
  type FollowUpSummary,
} from "@/components/followUps";
import { __ } from "@/translation";
import { Tooltip } from "frappe-ui";
import { computed } from "vue";
import { RouterLink } from "vue-router";
import LucideBellRing from "~icons/lucide/bell-ring";
import LucideCalendarClock from "~icons/lucide/calendar-clock";
import LucideChevronRight from "~icons/lucide/chevron-right";

const props = defineProps<{
  summary?: FollowUpSummary | null;
  /** the sidebar's smaller strip */
  compact?: boolean;
  /** the collapsed sidebar rail: an icon with a count */
  rail?: boolean;
}>();

const parts = computed(() => summaryParts(props.summary));
const mParts = computed(() => meetingParts(props.summary?.meetings));
const shown = computed(() => parts.value.length + mParts.value.length > 0);
const urgent = computed(() =>
  [...parts.value, ...mParts.value].some((p) => p.danger)
);
const count = computed(
  () => (props.summary?.total ?? 0) + (props.summary?.meetings?.total ?? 0)
);
// "2 waiting on you" alone under "2 items are waiting on you" only repeats the headline
const showPartsLine = computed(
  () =>
    parts.value.length > 0 &&
    !(
      parts.value.length === 1 &&
      parts.value[0].key === "waiting_on_you" &&
      !mParts.value.length
    )
);
/** where Review now goes: My Work when follow-ups wait, else the meetings */
const primary = computed(() =>
  parts.value.length ? { name: "MyWork" } : { name: "Meetings" }
);
const lineClass =
  "rounded text-p-sm text-ink-gray-7 hover:text-ink-gray-9 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight";

const railLabel = computed(() =>
  [
    parts.value.length &&
      `${__("Follow-ups:")} ${parts.value.map((p) => p.label).join(", ")}`,
    mParts.value.length &&
      `${__("Meetings:")} ${mParts.value.map((p) => p.label).join(", ")}`,
  ]
    .filter(Boolean)
    .join(" · ")
);

/** Home's strips: the follow-ups to My Work, the meetings to Meetings */
const strips = computed(() =>
  [
    {
      key: "follow-ups",
      to: { name: "MyWork" },
      icon: LucideBellRing,
      parts: parts.value,
      urgent: parts.value.some((p) => p.danger),
      srLabel: __("Follow-ups:"),
      action: __("Open My Work"),
    },
    {
      key: "meetings",
      to: { name: "Meetings" },
      icon: LucideCalendarClock,
      parts: mParts.value,
      urgent: mParts.value.some((p) => p.danger),
      srLabel: __("Meetings:"),
      action: __("Open Meetings"),
    },
  ].filter((s) => s.parts.length)
);
</script>
