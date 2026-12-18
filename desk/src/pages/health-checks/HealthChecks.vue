<template>
  <div class="flex h-full flex-col">
    <LayoutHeader>
      <template #left-header>
        <h1 class="truncate text-lg-medium text-ink-gray-9">
          {{ __("Health checks") }}
        </h1>
      </template>
    </LayoutHeader>

    <div class="flex-1 overflow-y-auto overflow-x-hidden">
      <div class="mx-auto flex w-full max-w-4xl flex-col gap-4 px-4 py-5">
        <p class="text-p-sm text-ink-gray-6">
          {{
            list.data?.can_see_all
              ? __(
                  "Every Business Health Check from the TBO website. Open one to see the client's reports and notes, and to make its lead."
                )
              : __(
                  "The Business Health Checks of the leads you own: the client's reports and what they told us."
                )
          }}
        </p>

        <div class="flex flex-wrap items-center gap-2">
          <FormControl
            v-model="search"
            type="search"
            class="min-w-0 flex-1"
            :aria-label="__('Search')"
            :placeholder="__('Search business, contact, phone, email or lead')"
            autocomplete="off"
          >
            <template #prefix>
              <LucideSearch class="size-4 text-ink-gray-5" aria-hidden="true" />
            </template>
          </FormControl>
          <FormControl
            v-if="list.data?.can_see_all"
            v-model="leadFilter"
            type="select"
            class="w-44"
            :options="[
              { label: __('All checks'), value: 'all' },
              { label: __('No lead yet'), value: 'without' },
              { label: __('With a lead'), value: 'with' },
            ]"
            :aria-label="__('Lead')"
          />
        </div>

        <TaskyState
          v-if="list.error && !list.data"
          error
          :icon="LucideCircleAlert"
          :title="__('Couldn\'t load the health checks')"
          :message="
            errorText(list.error, __('Check your connection and try again.'))
          "
        >
          <Button :label="__('Try again')" @click="list.reload()" />
        </TaskyState>

        <div
          v-else-if="!list.data"
          class="flex flex-col gap-2"
          aria-busy="true"
          :aria-label="__('Loading')"
        >
          <div
            v-for="i in 4"
            :key="i"
            class="h-16 animate-pulse rounded-xl bg-surface-gray-2"
          />
        </div>

        <TaskyState
          v-else-if="!list.data.rows.length"
          :icon="LucideHeartPulse"
          :title="
            search || leadFilter !== 'all'
              ? __('No health check matches')
              : list.data.can_see_all
              ? __('No health checks yet')
              : __('No health checks for your leads yet')
          "
          :message="
            search || leadFilter !== 'all'
              ? __('Try another search.')
              : list.data.can_see_all
              ? __(
                  'They appear here when clients finish a check on the TBO website.'
                )
              : __(
                  'When a lead from a health check is given to you, the check appears here.'
                )
          "
        />

        <template v-else>
          <ul
            role="list"
            class="divide-y divide-outline-gray-1 rounded-xl border border-outline-gray-2 bg-surface-base"
          >
            <li v-for="check in list.data.rows" :key="check.name">
              <router-link
                :to="{ name: 'HealthCheck', params: { name: check.name } }"
                class="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 hover:bg-surface-gray-1 focus-visible:bg-surface-gray-1 focus-visible:outline-none"
              >
                <div class="flex min-w-0 flex-1 flex-col gap-0.5">
                  <span class="truncate text-base-medium text-ink-gray-9">{{
                    check.business_name
                  }}</span>
                  <span class="truncate text-p-xs text-ink-gray-6">
                    {{
                      [check.contact_name, check.phone, check.email]
                        .filter(Boolean)
                        .join(" · ") || check.name
                    }}
                  </span>
                  <span class="flex flex-wrap gap-1 pt-1">
                    <TaskyBadge
                      v-for="report in reportsOf(check)"
                      :key="report.label"
                      tone="info"
                      :label="report.label"
                    />
                  </span>
                </div>
                <div class="flex flex-col items-end gap-1 text-right">
                  <TaskyBadge
                    v-if="check.lead"
                    tone="success"
                    :label="check.lead_name || check.lead"
                  />
                  <TaskyBadge
                    v-else
                    tone="warning"
                    :label="__('No lead yet')"
                  />
                  <span
                    v-if="check.lead && list.data.can_see_all"
                    class="text-p-xs text-ink-gray-6"
                  >
                    {{ check.lead_owner_name || __("No owner") }}
                  </span>
                  <span class="text-p-xs text-ink-gray-5">{{
                    day(check.modified)
                  }}</span>
                </div>
              </router-link>
            </li>
          </ul>
          <div
            v-if="list.data.total > list.data.rows.length"
            class="flex items-center justify-between gap-2"
          >
            <p class="text-p-sm text-ink-gray-6">
              {{
                __(
                  "Showing {0} of {1}.",
                  String(list.data.rows.length),
                  String(list.data.total)
                )
              }}
            </p>
            <Button
              :label="__('Show more')"
              :loading="list.loading"
              @click="pageLength += PAGE"
            />
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import TaskyBadge from "@/components/TaskyBadge.vue";
import TaskyState from "@/components/TaskyState.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { watchDebounced } from "@vueuse/core";
import { Button, createResource, dayjs, FormControl } from "frappe-ui";
import { ref, watch } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideHeartPulse from "~icons/lucide/heart-pulse";
import LucideSearch from "~icons/lucide/search";
import {
  HEALTH_CHECKS_API,
  reportsOf,
  type HealthCheckList,
} from "./healthChecks";

const PAGE = 50;
const search = ref("");
const leadFilter = ref("all");
const pageLength = ref(PAGE);
// the search the list was last asked for: typing waits a moment first
const searchSoon = ref("");
watchDebounced(search, (q) => (searchSoon.value = q), { debounce: 300 });

const list = createResource<HealthCheckList>({
  url: HEALTH_CHECKS_API.list,
  makeParams: () => ({
    search: searchSoon.value,
    lead: leadFilter.value,
    page_length: pageLength.value,
  }),
  auto: true,
});

watch([searchSoon, leadFilter], () => {
  pageLength.value = PAGE;
  list.reload();
});
watch(pageLength, () => list.reload());

const day = (value: string | null) =>
  value ? dayjs(value).format("D MMM YYYY") : "";
</script>
