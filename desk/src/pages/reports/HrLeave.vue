<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Employee leave')"
      :subtitle="
        __('Each employee\'s leave balance, leave this year and who is away.')
      "
    >
      <template #right-header>
        <Button
          size="md"
          :label="__('Monthly report')"
          :route="{ name: 'HrLeaveReport' }"
        >
          <template #prefix
            ><LucideFileText class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
        <Button
          size="md"
          variant="ghost"
          :label="__('Refresh')"
          :tooltip="__('Refresh')"
          :loading="leave.loading && !!data"
          @click="leave.reload()"
        >
          <template #icon
            ><LucideRefreshCw class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
      </template>
    </LayoutHeader>

    <div class="min-h-0 flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <TaskyState
          v-if="leave.error && !data"
          class="rounded-xl border border-outline-gray-2 bg-surface-base"
          error
          :icon="LucideCircleAlert"
          :title="__('Couldn\'t load the leave')"
          :message="
            errorText(leave.error, __('Check your connection and try again.'))
          "
        >
          <Button :label="__('Try again')" @click="leave.reload()" />
        </TaskyState>

        <div
          v-else-if="!data"
          class="h-96 animate-pulse rounded-xl bg-surface-gray-5"
          aria-busy="true"
          :aria-label="__('Loading')"
        />

        <template v-else>
          <p
            v-if="!data.erp.available"
            class="flex items-start gap-2 rounded-xl bg-info-soft px-4 py-3 text-p-sm text-info"
            role="status"
          >
            <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            {{
              __(
                "Balances and this year's leave come from the ERP site, which didn't answer: {0}",
                data.erp.reason ?? ""
              )
            }}
          </p>

          <ViewTabs
            :model-value="view"
            class="self-start"
            :options="views"
            :aria-label="__('Which employees to show')"
            @update:model-value="setView"
          />

          <section
            class="overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base"
            :aria-label="__('Employees')"
          >
            <div
              class="flex flex-wrap items-center gap-2 border-b border-outline-gray-2 px-4 py-4"
            >
              <FormControl
                v-model="search"
                class="w-full sm:w-72"
                size="md"
                type="text"
                :placeholder="__('Search employees')"
                :aria-label="__('Search employees')"
              >
                <template #prefix>
                  <LucideSearch
                    class="size-4 text-ink-gray-5"
                    aria-hidden="true"
                  />
                </template>
              </FormControl>
              <FormControl
                v-model="department"
                class="w-full sm:w-56"
                size="md"
                type="select"
                :options="departments"
                :aria-label="__('Department')"
              />
            </div>

            <p
              v-if="!shown.length"
              class="px-4 py-10 text-center text-p-sm text-ink-gray-6"
            >
              {{ emptyText }}
            </p>

            <!-- a phone: one block per employee -->
            <ul
              v-else-if="isMobileView"
              class="divide-y divide-outline-gray-1"
              role="list"
            >
              <li v-for="p in shown" :key="p.user">
                <button
                  type="button"
                  class="flex w-full flex-col gap-2 px-4 py-3 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-highlight"
                  :aria-expanded="open === p.user"
                  @click="toggle(p.user)"
                >
                  <span class="flex w-full items-center gap-3">
                    <PersonAvatar :name="p.name" size="md" />
                    <span class="flex min-w-0 flex-1 flex-col">
                      <span
                        class="truncate text-sm font-medium text-ink-gray-9"
                        >{{ p.name }}</span
                      >
                      <span class="truncate text-xs text-ink-gray-6">{{
                        p.department || __("No department")
                      }}</span>
                    </span>
                    <span class="shrink-0 text-xs text-ink-gray-7">{{
                      statusText(p)
                    }}</span>
                  </span>
                  <span class="flex flex-wrap gap-1.5 text-xs text-ink-gray-7">
                    <span
                      v-for="(left, type) in p.balance"
                      :key="type"
                      class="rounded-full border border-outline-gray-2 px-2 py-0.5"
                      >{{ type }}:
                      <span class="font-mono font-semibold tabular-nums">{{
                        numberText(left)
                      }}</span></span
                    >
                    <span v-if="p.taken != null" class="px-1 py-0.5">{{
                      __(
                        "{0} taken in {1}",
                        daysText(p.taken),
                        String(data.year)
                      )
                    }}</span>
                  </span>
                </button>
                <div v-if="open === p.user" class="px-4 pb-3">
                  <EmployeeLeaveHistory :person="p" />
                </div>
              </li>
            </ul>

            <div v-else class="overflow-x-auto">
              <table class="w-full text-sm">
                <thead>
                  <tr
                    class="h-11 bg-surface-gray-1 text-left text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
                  >
                    <th scope="col" class="pl-4 pr-3">{{ __("Employee") }}</th>
                    <th scope="col" class="px-3">{{ __("Today") }}</th>
                    <th
                      v-for="type in data.leave_types"
                      :key="type"
                      scope="col"
                      class="min-w-[6rem] px-3 text-right"
                    >
                      {{ __("{0} left", type) }}
                    </th>
                    <th scope="col" class="px-3 text-right">
                      {{ __("Taken in {0}", String(data.year)) }}
                    </th>
                    <th scope="col" class="pl-3 pr-4">
                      {{ __("Next leave") }}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  <template v-for="p in shown" :key="p.user">
                    <tr
                      class="h-14 border-b border-outline-gray-1"
                      :class="ROW_CLASS"
                      @click="isRowClick($event) && toggle(p.user)"
                    >
                      <th scope="row" class="pl-4 pr-3 text-left font-normal">
                        <button
                          type="button"
                          class="flex items-center gap-2.5 rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                          :aria-expanded="open === p.user"
                          @click="toggle(p.user)"
                        >
                          <LucideChevronRight
                            class="size-4 shrink-0 text-ink-gray-5 transition-transform"
                            :class="open === p.user ? 'rotate-90' : ''"
                            aria-hidden="true"
                          />
                          <PersonAvatar :name="p.name" size="md" />
                          <span class="flex flex-col whitespace-nowrap">
                            <span class="font-medium text-ink-gray-9">{{
                              p.name
                            }}</span>
                            <span class="text-xs text-ink-gray-6">{{
                              p.department || __("No department")
                            }}</span>
                          </span>
                        </button>
                      </th>
                      <td class="whitespace-nowrap px-3">
                        <span
                          v-if="p.away"
                          class="inline-flex items-center gap-1.5 rounded-full bg-info-soft px-2 py-0.5 text-xs font-medium text-info"
                        >
                          <LucidePlane class="size-3.5" aria-hidden="true" />
                          {{ statusText(p) }}
                        </span>
                        <span v-else class="text-ink-gray-6">{{
                          statusText(p)
                        }}</span>
                      </td>
                      <td
                        v-for="type in data.leave_types"
                        :key="type"
                        class="px-3 text-right font-mono tabular-nums"
                        :class="
                          p.balance[type] < 0
                            ? 'text-danger'
                            : p.balance[type]
                            ? 'text-ink-gray-9'
                            : 'text-ink-gray-6'
                        "
                      >
                        {{ numberText(p.balance[type]) }}
                      </td>
                      <td
                        class="px-3 text-right font-mono tabular-nums text-ink-gray-9"
                      >
                        {{ numberText(p.taken) }}
                      </td>
                      <td class="whitespace-nowrap pl-3 pr-4 text-ink-gray-7">
                        {{
                          p.upcoming.length
                            ? rangeText(
                                p.upcoming[0].from_date,
                                p.upcoming[0].to_date
                              )
                            : "—"
                        }}
                      </td>
                    </tr>
                    <tr
                      v-if="open === p.user"
                      class="border-b border-outline-gray-1 bg-surface-gray-1"
                    >
                      <td
                        :colspan="data.leave_types.length + 4"
                        class="px-4 py-2"
                      >
                        <EmployeeLeaveHistory class="max-w-2xl" :person="p" />
                      </td>
                    </tr>
                  </template>
                </tbody>
              </table>
            </div>

            <p
              v-if="shown.length"
              class="border-t border-outline-gray-2 px-4 py-3.5 text-xs text-ink-gray-6"
            >
              {{
                __(
                  "Showing {0} of {1} employees. Balances are in days, as of today.",
                  String(shown.length),
                  String(data.people.length)
                )
              }}
            </p>
          </section>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import PersonAvatar from "@/components/PersonAvatar.vue";
import TaskyState from "@/components/TaskyState.vue";
import ViewTabs from "@/components/ViewTabs.vue";
import { useScreenSize } from "@/composables/screen";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, FormControl } from "frappe-ui";
import { computed, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideFileText from "~icons/lucide/file-text";
import LucideInfo from "~icons/lucide/info";
import LucidePlane from "~icons/lucide/plane";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import LucideSearch from "~icons/lucide/search";
import EmployeeLeaveHistory from "./hr-dashboard/EmployeeLeaveHistory.vue";
import { isRowClick, ROW_CLASS } from "./hr-dashboard/rowClick";
import {
  daysText,
  numberText,
  rangeText,
  type EmployeeLeave,
  type EmployeeLeaveList,
} from "./hr-dashboard/hrDashboard";

const route = useRoute();
const router = useRouter();
const { isMobileView } = useScreenSize();

const leave = createResource({
  url: "helpdesk.api.hr_leave.get_employee_leave",
  auto: true,
});
const data = computed(() => leave.data as EmployeeLeaveList | undefined);
const people = computed(() => data.value?.people ?? []);

const isIn: Record<string, (p: EmployeeLeave) => boolean> = {
  all: () => true,
  today: (p) => !!p.away,
  upcoming: (p) => p.upcoming.length > 0,
};
const view = computed(() => {
  const asked = String(route.query.view ?? "");
  return asked in isIn ? asked : "all";
});
const views = computed(() =>
  [
    { value: "all", label: __("All employees") },
    { value: "today", label: __("On leave today") },
    { value: "upcoming", label: __("Leave in the next 30 days") },
  ].map((v) => ({ ...v, count: people.value.filter(isIn[v.value]).length }))
);
function setView(value: string) {
  router.replace({
    query: { ...route.query, view: value === "all" ? undefined : value },
  });
}

const search = ref("");
const department = ref("");
const departments = computed(() => [
  { label: __("All departments"), value: "" },
  ...[...new Set(people.value.map((p) => p.department))]
    .filter((d): d is string => !!d)
    .sort()
    .map((d) => ({ label: d, value: d })),
]);
const shown = computed(() => {
  const q = search.value.trim().toLowerCase();
  return people.value.filter(
    (p) =>
      isIn[view.value](p) &&
      (!department.value || p.department === department.value) &&
      (!q || p.name.toLowerCase().includes(q))
  );
});
const emptyText = computed(() => {
  if (search.value.trim() || department.value)
    return __("No employee matches. Clear the search or the department.");
  if (view.value === "today") return __("No one is on leave today.");
  if (view.value === "upcoming")
    return __("No leave starts in the next 30 days.");
  return __("No employees to show yet.");
});

const open = ref<string | null>(null);
function toggle(user: string) {
  open.value = open.value === user ? null : user;
}

function statusText(p: EmployeeLeave) {
  if (!p.away) return __("Not on leave");
  if (p.away.half_day) return __("Half day");
  return p.away.leave_type || __("On leave");
}
</script>
