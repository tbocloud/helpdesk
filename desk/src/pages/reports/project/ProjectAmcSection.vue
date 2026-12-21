<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("4. AMC overview") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "Projects under an annual maintenance contract, as of today. Revenue is the value of their AMC contracts, renewals included."
          )
        }}
      </p>
    </div>
    <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <StatTile
        v-for="tile in tiles"
        :key="tile.key"
        v-bind="tile.props"
        action
        @click="emit('drill', tile.key)"
      />
    </div>

    <div
      class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base"
    >
      <table class="w-full min-w-[860px] text-left text-sm">
        <caption class="sr-only">
          {{
            __("AMC-wise details")
          }}
        </caption>
        <thead
          class="border-b border-outline-gray-2 bg-surface-gray-1 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
        >
          <tr>
            <th scope="col" class="h-11 px-3 pl-4">{{ __("Project") }}</th>
            <th scope="col" class="px-3">{{ __("AMC contract") }}</th>
            <th scope="col" class="px-3">{{ __("Start") }}</th>
            <th scope="col" class="px-3">{{ __("Expiry") }}</th>
            <th scope="col" class="px-3 text-right">{{ __("AMC amount") }}</th>
            <th scope="col" class="px-3 pr-4">{{ __("Status") }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="!rows.length">
            <td colspan="6" class="px-4 py-6 text-center text-ink-gray-6">
              {{ __("No project is under AMC.") }}
            </td>
          </tr>
          <tr
            v-for="p in rows"
            :key="p.project"
            class="border-b border-outline-gray-1 last:border-0"
          >
            <th scope="row" class="px-3 py-2.5 pl-4 font-normal">
              <button
                type="button"
                aria-haspopup="dialog"
                class="rounded text-left font-medium text-ink-gray-9 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                @click="emit('project', p.project)"
              >
                {{ p.project_name }}
              </button>
              <div class="text-xs text-ink-gray-6">
                {{ p.customer || __("No client") }}
              </div>
            </th>
            <td class="px-3 text-ink-gray-8">
              {{ p.amc?.contract_name ?? __("No AMC contract") }}
            </td>
            <td class="px-3 text-xs text-ink-gray-7">
              {{ dateText(p.amc?.start) }}
            </td>
            <td
              class="px-3 text-xs"
              :class="expired(p) ? 'text-danger' : 'text-ink-gray-7'"
            >
              {{ dateText(p.amc?.end) }}
            </td>
            <td class="px-3 text-right font-mono tabular-nums">
              {{ p.amc ? moneyText(p.amc.value, p.amc.currency ?? null) : "—" }}
            </td>
            <td class="px-3 pr-4">
              <span
                class="inline-flex rounded-full px-2 py-0.5 text-xs font-medium"
                :class="TONE_CLASSES[amcState(p).tone]"
                >{{ amcState(p).label }}</span
              >
              <div class="text-xs text-ink-gray-6">{{ amcState(p).note }}</div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import { TONE_CLASSES } from "@/components/tone";
import { __ } from "@/translation";
import { computed, useId } from "vue";
import LucideBadgeIndianRupee from "~icons/lucide/badge-indian-rupee";
import LucideShield from "~icons/lucide/shield";
import LucideShieldCheck from "~icons/lucide/shield-check";
import LucideShieldX from "~icons/lucide/shield-x";
import {
  amcRevenueText,
  amcState,
  dateText,
  moneyText,
  type AmcDrill,
  type ProjectReport,
  type ProjectRow,
} from "./projectReport";

const props = defineProps<{ report: ProjectReport }>();
const emit = defineEmits<{
  drill: [what: AmcDrill];
  project: [name: string];
}>();
const headingId = useId();

const expired = (p: ProjectRow) => p.amc_status === "AMC Expired";

// expired first, the longest ago at the top; then by when the AMC ends
const rows = computed(() =>
  props.report.projects
    .filter((p) => p.amc_status)
    .sort(
      (a, b) =>
        Number(expired(b)) - Number(expired(a)) ||
        (a.amc?.end ?? "").localeCompare(b.amc?.end ?? "")
    )
);

const tiles = computed(() => {
  const s = props.report.summary;
  return [
    {
      key: "under_amc" as AmcDrill,
      props: {
        label: __("Total AMC projects"),
        value: s.under_amc,
        icon: LucideShield,
        sub: __("under AMC now"),
      },
    },
    {
      key: "active_amc" as AmcDrill,
      props: {
        label: __("Active AMC projects"),
        value: s.active_amc,
        icon: LucideShieldCheck,
        iconTone: s.active_amc ? "success" : "neutral",
        sub: __("with an AMC contract running today"),
      },
    },
    {
      key: "amc_expired" as AmcDrill,
      props: {
        label: __("Expired AMC projects"),
        value: s.amc_expired,
        icon: LucideShieldX,
        iconTone: s.amc_expired ? "danger" : "neutral",
        valueTone: s.amc_expired ? "danger" : "neutral",
        sub: __("to renew with the client"),
      },
    },
    {
      key: "amc_revenue" as AmcDrill,
      props: {
        label: __("AMC revenue"),
        value: amcRevenueText(s.amc_revenue),
        icon: LucideBadgeIndianRupee,
        sub: __("their AMC contracts, renewals included"),
      },
    },
  ];
});
</script>
