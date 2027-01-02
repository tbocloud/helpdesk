<template>
  <!-- leave applications waiting for approval on the ERP site, each with the employee's
       balance of that type, approved or rejected here as the signed-in person -->
  <HrCard
    accent="red"
    :icon="LucideInbox"
    :title="__('Waiting for approval')"
    :subtitle="subtitle"
    flush
  >
    <template v-if="rows.length > PAGE" #actions>
      <Button
        size="sm"
        variant="ghost"
        :label="
          all ? __('Show fewer') : __('View all {0}', String(rows.length))
        "
        @click="all = !all"
      />
    </template>
    <HrPartState
      :loading="requests.loading"
      :error="requests.error"
      :data="requests.data"
      @retry="emit('retry')"
    >
      <p
        v-if="!rows.length"
        class="flex items-center justify-center gap-2 border-t border-outline-gray-1 py-8 text-p-sm text-ink-gray-6"
      >
        <LucideCircleCheck class="size-4 text-success" aria-hidden="true" />
        {{ __("No leave is waiting for approval.") }}
      </p>
      <div v-else class="overflow-x-auto border-t border-outline-gray-1">
        <table class="w-full min-w-[760px] text-left text-sm">
          <thead>
            <tr
              class="h-10 bg-surface-gray-1 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
            >
              <th scope="col" class="pl-4 pr-3">{{ __("Employee") }}</th>
              <th scope="col" class="px-3">{{ __("Leave type") }}</th>
              <th scope="col" class="px-3">{{ __("Dates") }}</th>
              <th scope="col" class="px-3 text-right">{{ __("Days") }}</th>
              <th scope="col" class="px-3 text-right">{{ __("Balance") }}</th>
              <th scope="col" class="pl-3 pr-4 text-right">
                {{ __("Decision") }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="r in shown"
              :key="r.name"
              class="border-b border-outline-gray-1 last:border-b-0"
              :class="ROW_CLASS"
              @click="openRow($event, recordRoute('Leave Application', r.name))"
            >
              <td class="py-2.5 pl-4 pr-3">
                <span class="flex items-center gap-2.5">
                  <PersonAvatar :name="r.employee_name" size="sm" />
                  <span class="flex min-w-0 flex-col">
                    <RouterLink
                      :to="recordRoute('Leave Application', r.name)"
                      class="truncate rounded font-semibold text-ink-gray-9 hover:text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                      >{{ r.employee_name ?? r.employee }}</RouterLink
                    >
                    <span class="truncate text-xs text-ink-gray-6">{{
                      [r.department, applied(r.waiting_days)]
                        .filter(Boolean)
                        .join(" · ")
                    }}</span>
                  </span>
                </span>
              </td>
              <td class="px-3">
                <span class="flex items-center gap-2 text-ink-gray-8">
                  <span
                    class="size-2.5 shrink-0 rounded-sm"
                    :style="{ background: colour(r.leave_type) }"
                    aria-hidden="true"
                  />
                  {{ r.leave_type ?? "—" }}
                </span>
              </td>
              <td class="px-3 tabular-nums text-ink-gray-8">
                {{ rangeText(r.from_date, r.to_date) }}
              </td>
              <td
                class="px-3 text-right font-mono font-semibold tabular-nums text-ink-gray-9"
              >
                {{ r.days }}
              </td>
              <td
                class="px-3 text-right font-mono tabular-nums text-ink-gray-7"
              >
                {{ balance(r) }}
              </td>
              <td class="cursor-default pl-3 pr-4" @click.stop>
                <HrRecordActions
                  doctype="Leave Application"
                  :name="r.name"
                  :actions="['reject', 'approve']"
                  @done="emit('changed')"
                />
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </HrPartState>
  </HrCard>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { __ } from "@/translation";
import { Button } from "frappe-ui";
import { computed, ref } from "vue";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideInbox from "~icons/lucide/inbox";
import HrCard from "./HrCard.vue";
import HrPartState from "./HrPartState.vue";
import HrRecordActions from "./HrRecordActions.vue";
import { daysText, rangeText, type LeaveRequests } from "./hrDashboard";
import { recordRoute } from "./hrRecord";
import { ROW_CLASS, useOpenRow } from "./rowClick";

type Row = LeaveRequests["rows"][number];

const PAGE = 5;

const props = defineProps<{
  requests: { loading: boolean; error: unknown; data: LeaveRequests | null };
  /** {employee: {leave type: days left}} */
  balances: Record<string, Record<string, number>>;
  colour: (leaveType: string | null) => string;
}>();
const emit = defineEmits<{ (e: "retry"): void; (e: "changed"): void }>();

const openRow = useOpenRow();
const all = ref(false);
const rows = computed(() => props.requests.data?.rows ?? []);
const shown = computed(() =>
  all.value ? rows.value : rows.value.slice(0, PAGE)
);
const oldest = computed(() =>
  Math.max(-1, ...rows.value.map((r) => r.waiting_days ?? -1))
);
const subtitle = computed(() => {
  const n = rows.value.length;
  const count =
    n === 1
      ? __("1 leave application")
      : __("{0} leave applications", String(n));
  return oldest.value > 0
    ? `${count} · ${__("oldest applied {0} ago", daysText(oldest.value))}`
    : count;
});

function applied(days: number | null) {
  if (days == null) return null;
  return days === 0
    ? __("applied today")
    : __("applied {0} ago", daysText(days));
}

function balance(r: Row) {
  const left = props.balances[r.employee]?.[r.leave_type ?? ""];
  return left == null ? "—" : left;
}
</script>
