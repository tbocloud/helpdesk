<template>
  <div class="flex flex-col gap-4">
    <ViewTabs
      v-if="data?.sees_team"
      v-model="whose"
      class="self-start"
      :aria-label="__('Whose overtime')"
      :options="[
        { value: 'mine', label: __('Mine') },
        {
          value: 'team',
          label: __('To decide'),
          count: data.waiting || undefined,
        },
      ]"
    />
    <TaskyState
      v-if="sheets.error && !sheets.data"
      class="rounded-xl border border-outline-gray-2 bg-surface-base py-14"
      error
      :icon="LucideCircleAlert"
      :title="__('Couldn\'t load the overtime sheets')"
      :message="
        errorText(sheets.error, __('Check your connection and try again.'))
      "
    >
      <Button :label="__('Retry')" @click="sheets.reload()" />
    </TaskyState>
    <div
      v-else-if="!data"
      class="h-64 animate-pulse rounded-xl bg-surface-gray-3"
      role="status"
      :aria-label="__('Loading')"
    />
    <TaskyState
      v-else-if="!data.sheets.length"
      class="rounded-xl border border-outline-gray-2 bg-surface-base py-14"
      :icon="LucideMoon"
      :title="
        whose === 'team'
          ? __('No overtime to decide')
          : __('No overtime sheets yet')
      "
      :message="
        __(
          'A normal day holds 8 hours. Time worked before or after it, or on a day off, goes on an overtime sheet and counts once it is approved.'
        )
      "
    >
      <Button
        v-if="whose === 'mine'"
        variant="solid"
        :label="__('Overtime sheet')"
        @click="emit('ask')"
      />
    </TaskyState>
    <div v-else class="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
      <OvertimeSheetCard
        v-for="sheet in data.sheets"
        :key="sheet.name"
        :sheet="sheet"
        :team="whose === 'team'"
        :highlighted="sheet.name === opened"
        @changed="sheets.reload()"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import TaskyState from "@/components/TaskyState.vue";
import ViewTabs from "@/components/ViewTabs.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource } from "frappe-ui";
import { computed, nextTick, ref, watch } from "vue";
import { useRoute } from "vue-router";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideMoon from "~icons/lucide/moon";
import type { OvertimeSheet } from "../overtime";
import OvertimeSheetCard from "./OvertimeSheetCard.vue";

const emit = defineEmits<{ ask: [] }>();

const route = useRoute();
// a notice's link names the sheet
const opened = computed(() => String(route.query.sheet || ""));
const whose = ref<"mine" | "team">("mine");

const sheets = createResource({
  url: "helpdesk.api.task_time.get_overtime_sheets",
  makeParams: () => ({ team: whose.value === "team" ? 1 : 0 }),
  auto: true,
  onError() {},
});
const data = computed(
  () =>
    sheets.data as
      | { sheets: OvertimeSheet[]; waiting: number; sees_team: boolean }
      | undefined
);

let looked = false;
watch(data, async (value) => {
  if (!value || looked) return;
  looked = true;
  // whoever has something to decide sees that first
  const mine = value.sheets.some((s) => s.name === opened.value);
  if (value.waiting && !mine) whose.value = "team";
  else scrollToOpened();
});
watch(whose, async () => {
  await sheets.reload();
  scrollToOpened();
});
async function scrollToOpened() {
  if (!opened.value) return;
  await nextTick();
  document
    .getElementById(`overtime-${opened.value}`)
    ?.scrollIntoView({ block: "start" });
}

defineExpose({ reload: () => sheets.reload() });
</script>
