<template>
  <!-- the two lists and their states: the same in the bell's panel and on the page -->
  <div :class="compact ? 'px-4 pt-3' : 'mb-3.5'">
    <ViewTabs v-model="tab" :aria-label="__('Which list')" :options="tabs" />
  </div>
  <section
    :class="
      !compact &&
      'overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base'
    "
  >
    <TaskyState
      v-if="!store.data && store.error"
      error
      :icon="LucideCircleAlert"
      :title="__('Couldn\'t load your list')"
      :message="store.error"
    >
      <Button :label="__('Retry')" @click="store.load()" />
    </TaskyState>
    <div
      v-else-if="!store.data"
      class="m-4 h-40 animate-pulse rounded-lg bg-surface-gray-3"
      role="status"
      :aria-label="__('Loading')"
    />
    <template v-else-if="tab === 'me'">
      <NeedsMeList
        v-if="store.data.items.length"
        :compact="compact"
        @opened="emit('opened')"
      />
      <TaskyState
        v-else
        :icon="LucideCheckCheck"
        :title="__('Nothing waits for you')"
        :message="__('New ones appear here by themselves.')"
      />
    </template>
    <NewsList v-else-if="store.data.news.length" @opened="emit('opened')" />
    <TaskyState v-else :icon="LucideNewspaper" :title="__('No news')" />
  </section>
</template>

<script setup lang="ts">
import TaskyState from "@/components/TaskyState.vue";
import ViewTabs from "@/components/ViewTabs.vue";
import { useNeedsMeStore } from "@/stores/needsMe";
import { __ } from "@/translation";
import { Button } from "frappe-ui";
import { computed, ref } from "vue";
import LucideCheckCheck from "~icons/lucide/check-check";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideNewspaper from "~icons/lucide/newspaper";
import NeedsMeList from "./NeedsMeList.vue";
import NewsList from "./NewsList.vue";

defineProps<{ compact?: boolean }>();
const emit = defineEmits<{ opened: [] }>();

const store = useNeedsMeStore();
const tab = ref("me");
const tabs = computed(() => [
  {
    value: "me",
    label: __("Needs me"),
    count: store.data?.counts.all || undefined,
  },
  {
    value: "news",
    label: __("News"),
    count: store.data?.counts.news || undefined,
  },
]);
</script>
