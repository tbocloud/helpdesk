<template>
  <HrCard
    accent="amber"
    :icon="LucidePlane"
    :title="__('Leave')"
    :subtitle="
      __(
        '{0} this month across {1}; {2} starting in the next 30 days.',
        daysText(leave.days),
        leave.people === 1
          ? __('1 person')
          : __('{0} people', String(leave.people)),
        String(leave.upcoming.length)
      )
    "
  >
    <template #actions>
      <Button
        size="sm"
        :label="__('All employees')"
        :tooltip="__('Every employee\'s balances and leave this year')"
        :route="{ name: 'HrLeave' }"
      />
    </template>
    <div class="flex flex-col gap-4">
      <div class="max-w-full overflow-x-auto">
        <TabButtons
          v-model="view"
          :options="tabs"
          :aria-label="__('Which leave to show')"
        />
      </div>

      <!-- upcoming: a date block per leave, soonest first -->
      <template v-if="view === 'upcoming'">
        <p
          v-if="!leave.upcoming.length"
          class="py-6 text-center text-p-sm text-ink-gray-6"
        >
          {{ __("No leave starts in the next 30 days.") }}
        </p>
        <ul
          v-else
          class="flex flex-col divide-y divide-outline-gray-1"
          role="list"
        >
          <li
            v-for="l in leave.upcoming"
            :key="l.user + l.from_date"
            class="flex items-center gap-3 py-2.5"
          >
            <span
              class="flex w-12 shrink-0 flex-col items-center rounded-lg border border-outline-gray-2 py-1"
              aria-hidden="true"
            >
              <span
                class="text-[10px] font-semibold uppercase text-ink-gray-6"
                >{{ dayjs(l.from_date).format("MMM") }}</span
              >
              <span
                class="font-mono text-base font-semibold tabular-nums text-ink-gray-9"
                >{{ dayjs(l.from_date).format("D") }}</span
              >
            </span>
            <PersonAvatar :name="l.name" size="sm" />
            <span class="flex min-w-0 flex-1 flex-col">
              <span class="truncate font-medium text-ink-gray-9">{{
                l.name
              }}</span>
              <span class="truncate text-xs text-ink-gray-6">
                {{
                  [l.leave_type, rangeText(l.from_date, l.to_date)]
                    .filter(Boolean)
                    .join(" · ")
                }}
              </span>
            </span>
            <span class="flex shrink-0 flex-col items-end gap-0.5 text-xs">
              <span class="font-medium text-ink-gray-8">{{
                daysText(l.days)
              }}</span>
              <span class="text-ink-gray-6">{{ inDays(l.starts_in) }}</span>
            </span>
          </li>
        </ul>
      </template>

      <!-- this month: days by type and by department -->
      <div
        v-else-if="view === 'month'"
        class="grid grid-cols-1 gap-5 md:grid-cols-2"
      >
        <div
          v-for="group in monthGroups"
          :key="group.title"
          class="flex flex-col gap-2.5"
        >
          <h3
            class="text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
          >
            {{ group.title }}
          </h3>
          <p v-if="!group.rows.length" class="text-p-sm text-ink-gray-6">
            {{ __("No leave this month.") }}
          </p>
          <ul v-else class="flex flex-col gap-2.5" role="list">
            <li
              v-for="row in group.rows"
              :key="row.label"
              class="flex flex-col gap-1"
            >
              <span class="flex items-baseline justify-between gap-2 text-sm">
                <span class="truncate text-ink-gray-8">{{ row.label }}</span>
                <span class="shrink-0 font-mono tabular-nums text-ink-gray-9">{{
                  daysText(row.days)
                }}</span>
              </span>
              <span
                class="block h-2 overflow-hidden rounded-full bg-surface-gray-2"
                aria-hidden="true"
              >
                <span
                  class="block h-full rounded-full"
                  :style="{
                    width: `${barWidth(row.days, group.largest)}%`,
                    background: 'var(--cc-amber)',
                  }"
                />
              </span>
            </li>
          </ul>
        </div>
      </div>

      <!-- waiting for approval on the ERP site -->
      <HrPartState
        v-else-if="view === 'requests'"
        :loading="requests.loading"
        :error="requests.error"
        :data="requests.data"
        @retry="emit('retry')"
      >
        <p
          v-if="!requests.data?.rows?.length"
          class="flex items-center justify-center gap-2 py-6 text-p-sm text-ink-gray-6"
        >
          <LucideCircleCheck class="size-4 text-success" aria-hidden="true" />
          {{ __("No leave is waiting for approval.") }}
        </p>
        <ul
          v-else
          class="flex flex-col divide-y divide-outline-gray-1"
          role="list"
        >
          <li
            v-for="r in requests.data.rows"
            :key="r.name"
            class="flex flex-wrap items-center gap-3 py-2.5"
          >
            <PersonAvatar :name="r.employee_name" size="sm" />
            <span class="flex min-w-0 flex-1 flex-col">
              <span class="truncate font-medium text-ink-gray-9">{{
                r.employee_name
              }}</span>
              <span class="truncate text-xs text-ink-gray-6">
                {{
                  [
                    r.department,
                    r.leave_type,
                    rangeText(r.from_date, r.to_date),
                  ]
                    .filter(Boolean)
                    .join(" · ")
                }}
              </span>
            </span>
            <span class="flex shrink-0 flex-col items-end gap-0.5 text-xs">
              <span class="font-medium text-ink-gray-8">{{
                daysText(r.days)
              }}</span>
              <span
                v-if="r.waiting_days != null"
                :class="
                  r.waiting_days >= 3 ? 'text-warning' : 'text-ink-gray-6'
                "
              >
                {{
                  r.waiting_days === 0
                    ? __("Asked today")
                    : __("Waiting {0}", daysText(r.waiting_days))
                }}
              </span>
            </span>
            <HrRecordActions
              doctype="Leave Application"
              :name="r.name"
              :actions="['approve', 'reject']"
              @done="emit('changed')"
            />
          </li>
        </ul>
      </HrPartState>

      <!-- everyone's leave this month, and what they have left -->
      <template v-else>
        <p
          v-if="!leave.balances_from_erp"
          class="flex items-start gap-2 rounded-lg bg-surface-gray-1 px-3 py-2.5 text-p-sm text-ink-gray-7"
        >
          <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {{ __("Balances come from the ERP site, which didn't send them.") }}
        </p>
        <p
          v-if="!leave.per_person.length"
          class="py-6 text-center text-p-sm text-ink-gray-6"
        >
          {{ __("No one to show yet.") }}
        </p>
        <ul
          v-else
          class="flex max-h-[28rem] flex-col divide-y divide-outline-gray-1 overflow-y-auto"
          role="list"
          tabindex="0"
          :aria-label="__('Leave per person')"
        >
          <li
            v-for="p in leave.per_person"
            :key="p.user"
            class="flex flex-wrap items-center gap-x-3 gap-y-2 py-2.5"
          >
            <PersonAvatar :name="p.name" size="sm" />
            <span class="flex min-w-[8rem] flex-1 flex-col">
              <span class="truncate font-medium text-ink-gray-9">{{
                p.name
              }}</span>
              <span class="truncate text-xs text-ink-gray-6">
                {{
                  [p.department, __("{0} taken", daysText(p.days))]
                    .filter(Boolean)
                    .join(" · ")
                }}
              </span>
            </span>
            <span v-if="p.balance" class="flex flex-wrap justify-end gap-1.5">
              <span
                v-for="(left, type) in p.balance"
                :key="type"
                class="rounded-full border border-outline-gray-2 px-2 py-0.5 text-xs text-ink-gray-7"
              >
                {{ type }}:
                <span
                  class="font-mono font-semibold tabular-nums text-ink-gray-9"
                  >{{ left }}</span
                >
                {{ __("left") }}
              </span>
            </span>
          </li>
        </ul>
      </template>
    </div>
  </HrCard>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { __ } from "@/translation";
import { Button, dayjs, TabButtons } from "frappe-ui";
import { computed, ref, watch } from "vue";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideInfo from "~icons/lucide/info";
import LucidePlane from "~icons/lucide/plane";
import HrCard from "./HrCard.vue";
import HrPartState from "./HrPartState.vue";
import HrRecordActions from "./HrRecordActions.vue";
import {
  barWidth,
  daysText,
  inDays,
  rangeText,
  type Dashboard,
  type LeaveRequests,
} from "./hrDashboard";

type LeaveView = "upcoming" | "month" | "requests" | "balances";

const props = defineProps<{
  leave: Dashboard["leave"];
  requests: { loading: boolean; error: unknown; data: LeaveRequests | null };
  /** the tab a figure on the Leave page asked for */
  show?: string;
}>();
const emit = defineEmits<{ (e: "retry"): void; (e: "changed"): void }>();

const view = ref<LeaveView>("upcoming");
watch(
  () => props.show,
  (tab) => {
    if (tab) view.value = tab as LeaveView;
  },
  { immediate: true }
);

const waiting = computed(() => props.requests.data?.rows?.length ?? null);
const tabs = computed(() => [
  { label: __("Upcoming"), value: "upcoming" },
  { label: __("This month"), value: "month" },
  {
    label:
      waiting.value == null
        ? __("Waiting approval")
        : __("Waiting approval ({0})", String(waiting.value)),
    value: "requests",
  },
  { label: __("Per person"), value: "balances" },
]);

const monthGroups = computed(() =>
  [
    { title: __("By leave type"), rows: props.leave.by_type },
    { title: __("By department"), rows: props.leave.by_department },
  ].map((g) => ({ ...g, largest: Math.max(0, ...g.rows.map((r) => r.days)) }))
);
</script>
