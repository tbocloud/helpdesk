<template>
  <!-- each counted target added up across the team: what was achieved of the team's total,
       with today's pace ticked -->
  <section
    class="flex min-w-0 flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-4 md:p-5"
    :aria-labelledby="heading"
  >
    <div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
      <h2 :id="heading" class="text-base font-semibold text-ink-gray-9">
        {{ __("Team totals by target") }}
      </h2>
      <p v-if="totals.length" class="text-xs text-ink-gray-6 tabular-nums">
        {{
          from === 1
            ? __("Counted so far from 1 person")
            : __("Counted so far from {0} people", String(from))
        }}<template v-if="pace.state === 'running'">
          · {{ __("tick = today's pace") }}</template
        >
      </p>
    </div>

    <p v-if="!totals.length" class="py-6 text-center text-sm text-ink-gray-6">
      {{ __("Nothing counted yet. Totals add up once progress is counted.") }}
    </p>
    <ul v-else class="flex flex-col gap-3.5">
      <li v-for="total in totals" :key="total.name" class="flex flex-col">
        <!-- a click shows who the total adds up, each opening their leads behind it -->
        <button
          type="button"
          class="grid grid-cols-[minmax(0,8.5rem)_minmax(0,1fr)_auto_auto] items-center gap-4 rounded-lg text-left hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
          :aria-expanded="open === total.name"
          :aria-controls="`${heading}-${total.key}`"
          :title="__('Who makes up {0}', total.name)"
          @click="open = open === total.name ? null : total.name"
        >
          <span class="truncate text-sm font-medium text-ink-gray-8">{{
            total.name
          }}</span>
          <span
            class="relative h-2.5 rounded-full bg-surface-gray-2"
            role="meter"
            :aria-valuenow="Math.round(total.percent)"
            aria-valuemin="0"
            aria-valuemax="100"
            :aria-label="__('{0}: {1}', total.name, total.standingText)"
          >
            <span
              class="block h-full rounded-full"
              :class="STANDING_LOOK[total.standing].fill"
              :style="{ width: `${Math.min(total.percent, 100)}%` }"
            />
            <span
              v-if="pace.state === 'running'"
              class="absolute -top-1 h-[18px] w-0.5 rounded-full bg-surface-gray-9"
              :style="{ left: `calc(${pace.percent}% - 1px)` }"
              aria-hidden="true"
            />
          </span>
          <span class="text-right text-sm text-ink-gray-6 tabular-nums">
            <strong class="font-semibold text-ink-gray-9">{{
              total.achieved
            }}</strong>
            / {{ total.target }}
          </span>
          <LucideChevronDown
            class="size-4 text-ink-gray-5 transition-transform"
            :class="open === total.name && 'rotate-180'"
            aria-hidden="true"
          />
        </button>
        <ul
          v-if="open === total.name"
          :id="`${heading}-${total.key}`"
          class="mt-2 flex flex-col divide-y divide-outline-gray-1 rounded-lg border border-outline-gray-2"
        >
          <li v-for="part in total.parts" :key="part.user">
            <component
              :is="part.link ? RouterLink : 'div'"
              :to="part.link ?? undefined"
              class="flex items-center gap-3 px-3 py-2"
              :class="
                part.link &&
                'hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight'
              "
            >
              <PersonAvatar :name="part.name" size="sm" />
              <span class="min-w-0 flex-1 truncate text-sm text-ink-gray-8">{{
                part.name
              }}</span>
              <span class="text-sm text-ink-gray-6 tabular-nums">
                <strong class="font-semibold text-ink-gray-9">{{
                  part.achieved
                }}</strong>
                / {{ part.target }}
              </span>
              <span
                v-if="part.link"
                class="flex items-center gap-1 text-xs font-medium text-brand-ink"
              >
                {{ __("See leads") }}
                <LucideArrowRight class="size-3.5" aria-hidden="true" />
              </span>
            </component>
          </li>
        </ul>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { computed, ref, useId } from "vue";
import { RouterLink, type RouteLocationRaw } from "vue-router";
import LucideArrowRight from "~icons/lucide/arrow-right";
import LucideChevronDown from "~icons/lucide/chevron-down";
import {
  figureText,
  leadsLink,
  STANDING_LOOK,
  type Criterion,
  type monthPace,
  type Standing,
  type TeamRow,
} from "./salesTargets";

const props = defineProps<{
  rows: TeamRow[];
  columns: Criterion[];
  currency: string;
  pace: ReturnType<typeof monthPace>;
}>();
const heading = useId();
const canUseLeads = computed(() => useAuthStore().canUseLeads);
// the total whose people are shown, by name
const open = ref<string | null>(null);

/** Sums and counts add up; a rate (Percent) doesn't, so it is left out. */
const summed = computed(() => {
  const counters = new Set<string>();
  const list = props.columns
    .filter((c) => c.measure && ["Amount", "Number"].includes(c.value_type))
    .flatMap((column, index) => {
      const name = column.criterion.toLowerCase();
      const parts: {
        user: string;
        name: string;
        achieved: string;
        target: string;
        link: RouteLocationRaw | null;
      }[] = [];
      let achieved = 0;
      let target = 0;
      let counted = false;
      for (const row of props.rows) {
        if (row.progress?.state !== "counted") continue;
        const criterion = row.person.target?.criteria.find(
          (c) => c.criterion.toLowerCase() === name
        );
        const measured =
          criterion && row.progress.criteria?.[criterion.criterion];
        if (!criterion || measured?.achieved == null) continue;
        achieved += measured.achieved;
        target += Number(criterion.target) || 0;
        counted = true;
        counters.add(row.person.user);
        parts.push({
          user: row.person.user,
          name: row.person.full_name,
          achieved: figureText(column, measured.achieved, props.currency),
          target: figureText(
            column,
            Number(criterion.target) || 0,
            props.currency
          ),
          link: canUseLeads.value
            ? leadsLink(criterion, row.progress, row.person.user)
            : null,
        });
      }
      if (!counted) return [];
      const percent = target > 0 ? (achieved / target) * 100 : 100;
      const standing: Standing =
        percent >= 100
          ? "done"
          : props.pace.state === "over"
          ? "short"
          : percent >= props.pace.percent
          ? "on_pace"
          : "behind";
      return [
        {
          key: index,
          name: column.criterion,
          parts,
          achieved: figureText(column, achieved, props.currency),
          target: figureText(column, target, props.currency),
          percent,
          standing,
          standingText:
            standing === "done"
              ? __("reached")
              : standing === "on_pace"
              ? __("on pace")
              : __("behind pace"),
        },
      ];
    });
  return { list, from: counters.size };
});
const totals = computed(() => summed.value.list);
const from = computed(() => summed.value.from);
</script>
