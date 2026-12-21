<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("Team performance") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "Each salesperson's month, most invoiced first. Click a name for their own report."
          )
        }}
      </p>
    </div>
    <p
      v-if="!team.length"
      class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-14 text-center text-p-sm text-ink-gray-6"
    >
      {{ __("Nobody on the sales team had leads this month.") }}
    </p>
    <div
      v-else
      class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base"
      style="--accent: var(--cc-blue)"
    >
      <table class="w-full min-w-[900px] text-left text-sm">
        <thead
          class="border-b border-outline-gray-2 bg-surface-gray-1 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
        >
          <tr>
            <th scope="col" class="h-10 px-4">{{ __("Salesperson") }}</th>
            <th
              v-for="col in COLUMNS"
              :key="col.key"
              scope="col"
              class="px-3 text-right"
            >
              {{ col.label }}
            </th>
            <th scope="col" class="w-40 px-4">{{ __("Targets reached") }}</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in team"
            :key="row.user"
            class="border-b border-outline-gray-1 last:border-0 hover:bg-surface-gray-1"
          >
            <th scope="row" class="px-4 py-2.5 font-normal">
              <RouterLink
                :to="{
                  name: 'SalesEmployeeReport',
                  query: { month, employee: row.user },
                }"
                class="flex items-center gap-2.5 rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
              >
                <PersonAvatar :name="row.full_name" />
                <span class="font-medium text-ink-gray-9 hover:underline">{{
                  row.full_name
                }}</span>
              </RouterLink>
            </th>
            <td
              v-for="col in COLUMNS"
              :key="col.key"
              class="px-3 text-right font-mono tabular-nums text-ink-gray-9"
            >
              {{
                col.key === "invoiced"
                  ? row.invoiced == null
                    ? "—"
                    : moneyText(row.invoiced, currency)
                  : row[col.key].toLocaleString()
              }}
            </td>
            <td class="px-4">
              <template v-if="row.targets">
                <span class="font-mono text-xs tabular-nums text-ink-gray-8">
                  {{ row.targets.reached }} / {{ row.targets.counted }}
                </span>
                <span
                  class="mt-1 block h-1.5 overflow-hidden rounded-full bg-surface-gray-2"
                  aria-hidden="true"
                >
                  <span
                    class="block h-full rounded-full bg-success"
                    :style="{
                      width: `${
                        (row.targets.reached * 100) / row.targets.counted
                      }%`,
                    }"
                  />
                </span>
              </template>
              <span v-else class="text-xs text-ink-gray-5">{{
                __("No targets")
              }}</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { __ } from "@/translation";
import { useId } from "vue";
import { RouterLink } from "vue-router";
import { moneyText, type TeamRow } from "./salesReport";

defineProps<{ team: TeamRow[]; currency: string; month: string }>();
const headingId = useId();

const COLUMNS: {
  key:
    | "new"
    | "contacted"
    | "open"
    | "meetings"
    | "proposals"
    | "won"
    | "invoiced";
  label: string;
}[] = [
  { key: "new", label: __("New") },
  { key: "contacted", label: __("Contacted") },
  { key: "open", label: __("Open") },
  { key: "meetings", label: __("Meetings") },
  { key: "proposals", label: __("Proposals") },
  { key: "won", label: __("Won") },
  { key: "invoiced", label: __("Invoiced") },
];
</script>
