<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("Meeting & proposal tracker") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "The leads met or sent a proposal this month, with the latest remark on each."
          )
        }}
        <template v-if="tracker && tracker.rows.length > tracker.remarks_for">
          {{
            __(
              "Remarks are read for the first {0}.",
              String(tracker.remarks_for)
            )
          }}
        </template>
      </p>
    </div>

    <p
      v-if="error"
      class="rounded-xl bg-warning-soft px-4 py-3 text-p-sm text-warning"
    >
      {{ error }}
    </p>
    <p
      v-else-if="!tracker?.rows.length"
      class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-14 text-center text-p-sm text-ink-gray-6"
    >
      {{ __("No meeting or proposal this month.") }}
    </p>
    <div
      v-else
      class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base"
      style="--accent: var(--cc-cyan)"
    >
      <table class="w-full min-w-[760px] text-left text-sm">
        <thead
          class="border-b border-outline-gray-2 bg-surface-gray-1 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
        >
          <tr>
            <th scope="col" class="h-10 px-4">{{ __("Client") }}</th>
            <th scope="col" class="px-3">{{ __("Stage now") }}</th>
            <th v-if="showOwner" scope="col" class="px-3">
              {{ __("Salesperson") }}
            </th>
            <th scope="col" class="px-3 text-center">
              {{ __("1st meeting") }}
            </th>
            <th scope="col" class="px-3 text-center">
              {{ __("Proposal sent") }}
            </th>
            <th scope="col" class="w-2/5 px-4">{{ __("Remarks") }}</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in tracker.rows"
            :key="row.name"
            class="border-b border-outline-gray-1 align-top last:border-0"
          >
            <th scope="row" class="px-4 py-2.5 font-medium">
              <RouterLink
                :to="leadLink(row.name)"
                class="rounded text-ink-gray-9 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
              >
                {{ row.organization }}
              </RouterLink>
            </th>
            <td class="px-3 py-2.5 text-ink-gray-7">{{ row.stage }}</td>
            <td v-if="showOwner" class="px-3 py-2.5 text-ink-gray-7">
              {{ row.owner_name }}
            </td>
            <td class="px-3 py-2.5 text-center">
              <YesNo :value="row.first_meeting" />
            </td>
            <td class="px-3 py-2.5 text-center">
              <YesNo :value="row.proposal_sent" />
            </td>
            <td class="px-4 py-2.5 text-p-sm text-ink-gray-7">
              {{ row.remark || "—" }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup lang="ts">
import { TONE_CLASSES } from "@/components/tone";
import { __ } from "@/translation";
import { defineComponent, h, useId } from "vue";
import { RouterLink } from "vue-router";
import LucideCheck from "~icons/lucide/check";
import LucideX from "~icons/lucide/x";
import { leadLink, type Tracker } from "./salesReport";

defineProps<{
  tracker: Tracker | null;
  error?: string;
  showOwner?: boolean;
}>();
const headingId = useId();

/** A Yes or No pill: green with a tick, red with a cross. */
const YesNo = defineComponent({
  props: { value: { type: Boolean, required: true } },
  setup(props) {
    return () =>
      h(
        "span",
        {
          class: [
            "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold",
            TONE_CLASSES[props.value ? "success" : "danger"],
          ],
        },
        [
          h(props.value ? LucideCheck : LucideX, {
            class: "size-3",
            "aria-hidden": "true",
          }),
          props.value ? __("Yes") : __("No"),
        ]
      );
  },
});
</script>
