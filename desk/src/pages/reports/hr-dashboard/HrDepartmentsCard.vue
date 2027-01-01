<template>
  <HrCard
    accent="blue"
    :icon="LucideClock"
    :title="__('Timesheets by department')"
    :subtitle="
      __(
        'This month so far: hours logged against the hours available, timesheets kept, and the work score. Open a department to see its people.'
      )
    "
    flush
  >
    <p v-if="!departments.length" class="px-4 pb-6 text-p-sm text-ink-gray-6">
      {{ __("No one to show yet.") }}
    </p>
    <div v-else class="overflow-x-auto">
      <table
        class="w-full min-w-[760px] border-t border-outline-gray-2 text-sm"
      >
        <thead>
          <tr
            class="h-11 bg-surface-gray-1 text-left text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
          >
            <th scope="col" class="pl-4 pr-3">{{ __("Department") }}</th>
            <th scope="col" class="px-3 text-right">{{ __("People") }}</th>
            <th scope="col" class="w-[24%] px-3">{{ __("Hours logged") }}</th>
            <th scope="col" class="px-3 text-right">
              {{ __("Timesheets kept") }}
            </th>
            <th scope="col" class="px-3 text-right">
              {{ __("Logged today") }}
            </th>
            <th scope="col" class="px-3">{{ __("Score") }}</th>
            <th scope="col" class="pl-3 pr-4">{{ __("Levels") }}</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="d in departments" :key="d.department">
            <tr
              class="border-b border-outline-gray-1"
              :class="ROW_CLASS"
              @click="isRowClick($event) && toggle(d.department)"
            >
              <th scope="row" class="py-3 pl-4 pr-3 text-left font-normal">
                <button
                  type="button"
                  class="flex items-center gap-2 rounded text-left font-medium text-ink-gray-9 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                  :aria-expanded="open.has(d.department)"
                  @click="toggle(d.department)"
                >
                  <LucideChevronRight
                    class="size-4 shrink-0 text-ink-gray-5 transition-transform"
                    :class="open.has(d.department) ? 'rotate-90' : ''"
                    aria-hidden="true"
                  />
                  {{ d.department }}
                </button>
              </th>
              <td class="px-3 text-right font-mono tabular-nums">
                {{ d.people }}
              </td>
              <td class="px-3">
                <div class="flex flex-col gap-1">
                  <span
                    class="flex items-baseline justify-between gap-2 text-xs"
                  >
                    <span class="font-mono tabular-nums text-ink-gray-9">
                      {{ hoursText(d.hours) }}
                      <span class="text-ink-gray-6"
                        >/ {{ hoursText(d.available_hours) }}</span
                      >
                    </span>
                    <span class="font-mono tabular-nums text-ink-gray-7">{{
                      pctText(d.utilization_pct)
                    }}</span>
                  </span>
                  <span
                    class="block h-1.5 overflow-hidden rounded-full bg-surface-gray-2"
                    aria-hidden="true"
                  >
                    <span
                      class="block h-full rounded-full bg-brand"
                      :style="{
                        width: `${Math.min(100, d.utilization_pct ?? 0)}%`,
                      }"
                    />
                  </span>
                </div>
              </td>
              <td
                class="px-3 text-right font-mono tabular-nums"
                :class="
                  d.compliance_pct != null && d.compliance_pct < 80
                    ? 'text-warning'
                    : 'text-ink-gray-8'
                "
              >
                {{ pctText(d.compliance_pct) }}
              </td>
              <td
                class="px-3 text-right font-mono tabular-nums text-ink-gray-8"
              >
                {{ d.logged_today
                }}<span class="text-ink-gray-5"
                  >/{{ d.people - d.on_leave_today }}</span
                >
              </td>
              <td class="px-3">
                <LevelChip :score="d.score" :level="levelOf(d.score)" />
              </td>
              <td class="pl-3 pr-4">
                <LevelMix :levels="d.levels" />
              </td>
            </tr>
            <tr
              v-if="open.has(d.department)"
              class="border-b border-outline-gray-1 bg-surface-gray-1/60"
            >
              <td colspan="7" class="px-4 py-3">
                <ul
                  class="grid grid-cols-1 gap-2 md:grid-cols-2 2xl:grid-cols-3"
                  role="list"
                >
                  <li
                    v-for="m in d.members"
                    :key="m.user"
                    class="flex items-center gap-3 rounded-lg border border-outline-gray-2 bg-surface-base px-3 py-2.5"
                  >
                    <PersonAvatar :name="m.name" size="md" />
                    <span class="flex min-w-0 flex-1 flex-col">
                      <span class="truncate font-medium text-ink-gray-9">{{
                        m.name
                      }}</span>
                      <span class="truncate text-xs text-ink-gray-6">
                        {{
                          [
                            __("{0} this month", hoursText(m.hours)),
                            __("{0} kept", pctText(m.compliance_pct)),
                            m.today
                              ? __("{0} today", hoursText(m.today))
                              : null,
                          ]
                            .filter(Boolean)
                            .join(" · ")
                        }}
                      </span>
                    </span>
                    <LevelChip :score="m.score" :level="m.level" />
                  </li>
                </ul>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>
  </HrCard>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { __ } from "@/translation";
import { ref } from "vue";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideClock from "~icons/lucide/clock";
import HrCard from "./HrCard.vue";
import { levelOf, pctText, type Department } from "./hrDashboard";
import LevelChip from "../hr/LevelBadge.vue";
import LevelMix from "./LevelMix.vue";
import { isRowClick, ROW_CLASS } from "./rowClick";

defineProps<{ departments: Department[] }>();

const open = ref(new Set<string>());
function toggle(name: string) {
  const next = new Set(open.value);
  if (next.has(name)) next.delete(name);
  else next.add(name);
  open.value = next;
}

const hoursText = (hours: number) => `${Math.round(hours * 10) / 10}h`;
</script>
