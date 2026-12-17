<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("Leads by stage") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          report.stages_on
            ? __("Every lead, by the stage it was at {0}.", stagesWhen(report))
            : __(
                "Every lead, by the stage it is at today. Click a stage for its leads."
              )
        }}
      </p>
    </div>
    <p
      v-if="!report.pipeline.length"
      class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-14 text-center text-p-sm text-ink-gray-6"
    >
      {{ __("No leads yet.") }}
    </p>
    <div
      v-else
      class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base"
    >
      <table class="w-full text-left text-sm">
        <caption class="sr-only">
          {{
            __("Leads by stage")
          }}
        </caption>
        <thead
          class="border-b border-outline-gray-2 bg-surface-gray-1 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
        >
          <tr>
            <th scope="col" class="h-10 px-4">{{ __("Stage") }}</th>
            <th scope="col" class="px-3 text-right">{{ __("Leads") }}</th>
            <th scope="col" class="px-3 text-right">{{ __("Share") }}</th>
            <th scope="col" class="w-1/2 px-4">
              <span class="sr-only">{{ __("Chart") }}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in report.pipeline"
            :key="row.stage"
            class="relative border-b border-outline-gray-1 last:border-0 hover:bg-surface-gray-1"
          >
            <th scope="row" class="px-4 py-2 font-normal">
              <!-- the Leads list is today's, so a past month's stage opens nothing -->
              <component
                :is="report.stages_on ? 'span' : RouterLink"
                v-bind="
                  report.stages_on ? {} : { to: stageLink(row.stage, owner) }
                "
                class="flex items-center gap-2 text-ink-gray-8 after:absolute after:inset-0 after:content-[''] focus-visible:outline-none focus-visible:after:rounded focus-visible:after:ring-2 focus-visible:after:ring-highlight"
              >
                <span
                  class="size-2.5 shrink-0 rounded-sm"
                  :style="{ background: stageAccent(row.color) }"
                  aria-hidden="true"
                />
                {{ row.stage }}
              </component>
            </th>
            <td class="px-3 text-right font-mono tabular-nums text-ink-gray-9">
              {{ row.count.toLocaleString() }}
            </td>
            <td class="px-3 text-right font-mono tabular-nums text-ink-gray-6">
              {{ shareText(row.share) }}
            </td>
            <td class="px-4" aria-hidden="true">
              <span
                class="block h-2.5 overflow-hidden rounded-full bg-surface-gray-2"
              >
                <span
                  class="block h-full rounded-full"
                  :style="{
                    width: `${Math.max((row.count * 100) / largest, 1)}%`,
                    background: stageAccent(row.color),
                  }"
                />
              </span>
            </td>
          </tr>
        </tbody>
        <tfoot>
          <tr class="border-t border-outline-gray-2 bg-surface-gray-1">
            <th scope="row" class="px-4 py-2 text-left font-semibold">
              {{ __("Total") }}
            </th>
            <td
              class="px-3 text-right font-mono font-semibold tabular-nums text-ink-gray-9"
            >
              {{ report.summary.total.toLocaleString() }}
            </td>
            <td class="px-3 text-right font-mono tabular-nums text-ink-gray-6">
              100%
            </td>
            <td />
          </tr>
        </tfoot>
      </table>
    </div>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { computed, useId } from "vue";
import { RouterLink } from "vue-router";
import {
  shareText,
  stageAccent,
  stageLink,
  stagesWhen,
  type SalesReport,
} from "./salesReport";

const props = defineProps<{ report: SalesReport; owner?: string }>();
const headingId = useId();
const largest = computed(() =>
  Math.max(1, ...props.report.pipeline.map((r) => r.count))
);
</script>
