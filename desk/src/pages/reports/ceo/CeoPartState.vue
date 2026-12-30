<template>
  <!-- a part's figures once they are in; until then, why they are not -->
  <div
    v-if="request.error"
    class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-[13px] text-danger"
    role="alert"
  >
    {{ errorText(request.error, __("Couldn't load this part.")) }}
    <Button size="sm" :label="__('Retry')" @click="request.reload()" />
  </div>
  <div
    v-else-if="!request.data"
    class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4"
    aria-busy="true"
  >
    <div
      v-for="i in 4"
      :key="i"
      class="h-28 animate-pulse rounded-xl bg-surface-gray-5"
    />
  </div>
  <div
    v-else-if="request.data.available === false"
    class="flex items-start gap-3 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3.5 text-sm text-ink-gray-7"
    role="status"
  >
    <LucideInfo
      class="mt-0.5 size-4 shrink-0 text-ink-gray-6"
      aria-hidden="true"
    />
    {{ request.data.reason }}
  </div>
  <div
    v-else
    class="flex flex-col gap-4 transition-opacity"
    :class="request.loading ? 'opacity-60' : ''"
    :aria-busy="request.loading"
  >
    <slot :data="request.data" />
  </div>
</template>

<script
  setup
  lang="ts"
  generic="T extends { available?: boolean; reason?: string | null }"
>
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button } from "frappe-ui";
import LucideInfo from "~icons/lucide/info";
import type { PartRequest } from "./ceoReport";

defineProps<{ request: PartRequest<T> }>();
</script>
