<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("3. Leave & attendance") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{ note }}
      </p>
    </div>

    <p
      v-if="!rows.length"
      class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-14 text-center text-p-sm text-ink-gray-6"
    >
      {{ __("No leave or attendance this month.") }}
    </p>

    <ul v-else class="grid grid-cols-1 gap-3 lg:grid-cols-2">
      <li
        v-for="row in rows"
        :key="row.user"
        class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
      >
        <div class="flex items-start justify-between gap-3">
          <span class="flex min-w-0 items-center gap-2">
            <PersonAvatar :name="row.name" size="sm" />
            <span class="flex min-w-0 flex-col">
              <span class="truncate font-medium text-ink-gray-9">{{
                row.name
              }}</span>
              <span class="truncate text-xs text-ink-gray-6">{{
                row.department || __("No department")
              }}</span>
            </span>
          </span>
          <dl class="flex shrink-0 gap-4 text-right text-xs">
            <div>
              <dt class="text-ink-gray-6">{{ __("Days") }}</dt>
              <dd class="font-mono text-sm tabular-nums text-ink-gray-9">
                {{ numberText(row.days) }}
              </dd>
            </div>
            <div>
              <dt class="text-ink-gray-6">{{ __("Times") }}</dt>
              <dd class="font-mono text-sm tabular-nums text-ink-gray-9">
                {{ row.instances }}
              </dd>
            </div>
            <div>
              <dt class="text-ink-gray-6">{{ __("Present") }}</dt>
              <dd class="font-mono text-sm tabular-nums text-ink-gray-9">
                {{ numberText(row.present) }}
              </dd>
            </div>
            <div>
              <dt class="text-ink-gray-6">{{ __("Absent") }}</dt>
              <dd
                class="font-mono text-sm tabular-nums"
                :class="row.absent ? 'text-danger' : 'text-ink-gray-9'"
              >
                {{ numberText(row.absent) }}
              </dd>
            </div>
          </dl>
        </div>

        <table v-if="row.leaves.length" class="w-full text-left text-sm">
          <thead class="text-xs text-ink-gray-6">
            <tr>
              <th scope="col" class="pb-1 font-medium">{{ __("Type") }}</th>
              <th scope="col" class="pb-1 font-medium">{{ __("Dates") }}</th>
              <th scope="col" class="pb-1 text-right font-medium">
                {{ __("Days") }}
              </th>
              <th scope="col" class="pb-1 pl-3 font-medium">
                {{ __("Reason") }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="(leave, i) in row.leaves"
              :key="i"
              class="border-t border-outline-gray-1"
            >
              <td class="py-1.5 text-ink-gray-8">
                {{ leave.leave_type || __("Leave") }}
              </td>
              <td class="whitespace-nowrap py-1.5 text-ink-gray-7">
                {{ rangeText(leave.from_date, leave.to_date) }}
              </td>
              <td class="py-1.5 text-right font-mono tabular-nums">
                {{ leave.days }}
              </td>
              <td class="py-1.5 pl-3 text-ink-gray-7">
                <span v-if="leave.reason">{{ leave.reason }}</span>
                <span v-else-if="!erp.leave_reasons" class="text-ink-gray-5">{{
                  __("HR only")
                }}</span>
                <span v-else class="text-ink-gray-5">—</span>
              </td>
            </tr>
          </tbody>
        </table>

        <p v-if="row.balance" class="text-xs text-ink-gray-6">
          {{ __("Balance:") }}
          {{
            Object.entries(row.balance)
              .map(([type, days]) => `${type} ${days}`)
              .join(" · ") || "—"
          }}
        </p>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { __ } from "@/translation";
import { computed, useId } from "vue";
import { dateText, numberText, type HrReport, type LeaveRow } from "./hrReport";

const props = defineProps<{ rows: LeaveRow[]; erp: HrReport["erp"] }>();
const headingId = useId();

const note = computed(() =>
  props.erp.available
    ? props.erp.leave_reasons
      ? __(
          "Approved leave from the ERP site, on working days, with balances and attendance. Leave reasons are for HR only."
        )
      : __(
          "Approved leave from the ERP site, on working days. Leave reasons are for HR only."
        )
    : __(
        "Approved leave mirrored from the ERP site, on working days. Balances, reasons and attendance need the ERP site."
      )
);

const rangeText = (from: string, to: string) =>
  from === to ? dateText(from) : `${dateText(from)} – ${dateText(to)}`;
</script>
