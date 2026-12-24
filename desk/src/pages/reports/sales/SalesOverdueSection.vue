<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("Follow-ups overdue by lead owner") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "Who has leads past their follow-up day, now. A lead counts once, however many of its follow-ups are overdue. Click a name for their leads."
          )
        }}
      </p>
    </div>
    <p
      v-if="error"
      class="rounded-xl bg-warning-soft px-4 py-3 text-p-sm text-warning"
    >
      {{ error }}
    </p>
    <ul
      v-else
      class="flex flex-col gap-1 rounded-xl border border-outline-gray-2 bg-surface-base p-2"
      style="--accent: var(--cc-red)"
    >
      <li v-for="row in owners" :key="row.user ?? ''">
        <!-- the Leads list can't be filtered to leads with no owner -->
        <component
          :is="row.user ? RouterLink : 'div'"
          v-bind="
            row.user ? { to: metricLink(report, 'overdue', row.user) } : {}
          "
          class="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1.5 rounded-lg px-2 py-1.5 text-sm sm:grid-cols-[minmax(8rem,14rem)_1fr_11rem]"
          :class="
            row.user &&
            'hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight'
          "
        >
          <span class="flex min-w-0 items-center gap-2.5">
            <PersonAvatar v-if="row.user" :name="row.full_name" />
            <span
              class="truncate"
              :class="
                row.user ? 'font-medium text-ink-gray-9' : 'text-ink-gray-7'
              "
              >{{ row.full_name }}</span
            >
          </span>
          <span
            class="order-last col-span-2 block h-3 overflow-hidden rounded-full bg-surface-gray-2 sm:order-none sm:col-span-1"
            aria-hidden="true"
          >
            <span
              class="block h-full rounded-full"
              :style="{
                width: `${Math.max((row.overdue * 100) / most, 2)}%`,
                background: 'var(--cc-red)',
              }"
            />
          </span>
          <span class="text-right text-ink-gray-6">
            <span class="font-mono font-semibold tabular-nums text-ink-gray-9">
              {{ row.overdue.toLocaleString() }}
            </span>
            {{
              row.open == null
                ? __("overdue")
                : __("of {0} open", row.open.toLocaleString())
            }}
          </span>
        </component>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { __ } from "@/translation";
import { computed, useId } from "vue";
import { RouterLink } from "vue-router";
import { metricLink, type HeadReport } from "./salesReport";

const props = defineProps<{ report: HeadReport; error?: string }>();
const headingId = useId();

const owners = computed(() => props.report.overdue_owners ?? []);
const most = computed(() => Math.max(1, ...owners.value.map((r) => r.overdue)));
</script>
