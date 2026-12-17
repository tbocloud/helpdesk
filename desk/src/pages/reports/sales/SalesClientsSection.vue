<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("Active clients by stage") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          today
            ? __(
                "The leads still being won today, not at the month's end, furthest on first. Click a client to open the lead."
              )
            : __(
                "The leads still being won, furthest on first. Click a client to open the lead."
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
    <p
      v-else-if="!groups.length"
      class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-14 text-center text-p-sm text-ink-gray-6"
    >
      {{ __("No lead is in an active stage.") }}
    </p>
    <div v-else class="grid grid-cols-1 gap-3 xl:grid-cols-2">
      <div
        v-for="group in groups"
        :key="group.stage"
        class="flex flex-col rounded-xl border border-outline-gray-2 bg-surface-base"
        :style="{ '--accent': accent(group.stage) }"
      >
        <div class="flex items-center gap-2 px-4 pb-2 pt-3.5">
          <h3 class="flex-1 text-sm font-semibold text-ink-gray-9">
            {{ group.stage }}
          </h3>
          <span
            class="rounded-full bg-surface-gray-2 px-2.5 py-0.5 font-mono text-xs font-semibold tabular-nums text-ink-gray-8"
          >
            {{
              group.count === 1
                ? __("1 client")
                : __("{0} clients", String(group.count))
            }}
          </span>
        </div>
        <ul
          class="divide-y divide-outline-gray-1 border-t border-outline-gray-1"
        >
          <li v-for="row in group.rows" :key="row.name">
            <RouterLink
              :to="leadLink(row.name)"
              class="flex items-center gap-3 px-4 py-2.5 hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-highlight"
            >
              <PersonAvatar :name="row.organization" neutral />
              <span class="min-w-0 flex-1">
                <span
                  class="block truncate text-sm font-medium text-ink-gray-9"
                >
                  {{ row.organization }}
                </span>
                <span class="block truncate text-xs text-ink-gray-6">
                  {{ row.contact || "—" }}
                  <template v-if="showOwner && row.owner_name">
                    · {{ row.owner_name }}
                  </template>
                </span>
              </span>
              <span
                v-if="row.mobile"
                class="font-mono text-xs tabular-nums text-ink-gray-7"
              >
                {{ row.mobile }}
              </span>
            </RouterLink>
          </li>
        </ul>
        <p
          v-if="group.count > group.rows.length"
          class="border-t border-outline-gray-1 px-4 py-2 text-xs text-ink-gray-6"
        >
          <RouterLink
            :to="stageLink(group.stage, owner)"
            class="text-brand-ink hover:underline"
          >
            {{
              __(
                "{0} more in the Leads list",
                String(group.count - group.rows.length)
              )
            }}
          </RouterLink>
        </p>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { __ } from "@/translation";
import { useId } from "vue";
import { RouterLink } from "vue-router";
import {
  leadLink,
  stageAccent,
  stageLink,
  type ClientGroup,
  type StageRow,
} from "./salesReport";

const props = defineProps<{
  groups: ClientGroup[];
  pipeline: StageRow[];
  error?: string;
  /** a past month's report: the lists are still today's */
  today?: boolean;
  owner?: string;
  /** the salesperson on each client, for the team's report */
  showOwner?: boolean;
}>();
const headingId = useId();

const accent = (stage: string) =>
  stageAccent(props.pipeline.find((p) => p.stage === stage)?.color ?? "");
</script>
