<template>
  <section class="flex flex-col gap-4" :aria-labelledby="headingId">
    <div
      class="on-hero flex flex-wrap items-center gap-x-5 gap-y-3 rounded-xl bg-hero p-5 text-hero-ink"
    >
      <CeoRing :ring="request.data?.ring" :color="color" />
      <div class="flex min-w-0 flex-1 basis-56 flex-col gap-1">
        <h2 :id="headingId" class="text-xl font-bold tracking-[-0.01em]">
          {{ title }}
        </h2>
        <p class="text-sm text-hero-muted">
          <span class="font-semibold text-hero-ink">{{
            statusText(request)
          }}</span>
          <template v-if="request.data?.ring">
            · {{ request.data.ring.percent }}% {{ request.data.ring.label }}
          </template>
        </p>
      </div>
      <RouterLink
        v-if="link"
        :to="link"
        class="rounded text-sm font-medium text-hero-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
      >
        {{ linkLabel }} →
      </RouterLink>
    </div>

    <CeoPartState v-slot="{ data }" :request="request">
      <CeoCards :cards="data.cards" :month="data.month" />
      <PersonPodium
        v-if="data.top?.people.length"
        :people="places(data.top.people)"
        :eyebrow="data.top.about"
        :title="data.top.title"
      />
      <div class="grid gap-4 lg:grid-cols-2">
        <CeoChart
          v-for="chart in data.charts"
          :key="chart.key"
          :chart="chart"
          :color="color"
        />
      </div>
      <p v-if="data.missing.length" class="text-xs text-ink-gray-6">
        {{ __("Nothing to show this month:") }}
        {{ data.missing.map(missingText).join(" · ") }}
      </p>
      <SalesObservations
        v-if="data.notes.length"
        :title="__('What stands out')"
        :note="__('Why the department has its status.')"
        :observations="data.notes"
      />
    </CeoPartState>
  </section>
</template>

<script setup lang="ts">
import PersonPodium from "@/components/PersonPodium.vue";
import { __ } from "@/translation";
import { useId } from "vue";
import type { RouteLocationRaw } from "vue-router";
import SalesObservations from "../sales/SalesObservations.vue";
import CeoCards from "./CeoCards.vue";
import CeoChart from "./CeoChart.vue";
import CeoPartState from "./CeoPartState.vue";
import CeoRing from "./CeoRing.vue";
import { statusText, type CeoPart, type PartRequest } from "./ceoReport";

defineProps<{
  title: string;
  color: string;
  /** the department's own report, for someone who may open it */
  link?: RouteLocationRaw;
  linkLabel: string;
  request: PartRequest;
}>();
const headingId = useId();

const missingText = ({ label, reason }: CeoPart["missing"][number]) =>
  reason ? `${label} (${reason.replace(/\.$/, "")})` : label;

const places = (people: NonNullable<CeoPart["top"]>["people"]) =>
  people.map((p, i) => ({
    id: p.user,
    name: p.name,
    value: p.value,
    note: p.sub,
    spoken: __(
      "Place {0}: {1}, {2} {3}",
      String(i + 1),
      p.name,
      p.value,
      p.sub
    ),
  }));
</script>
