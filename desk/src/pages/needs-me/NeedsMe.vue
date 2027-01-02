<template>
  <div class="flex h-full flex-col">
    <LayoutHeader :title="__('Needs me')" :subtitle="subtitle">
      <template #right-header>
        <Button
          class="hidden md:inline-flex"
          variant="ghost"
          :label="__('All notices')"
          @click="router.push({ name: 'Notifications' })"
        />
        <Button
          v-if="notices?.can_change"
          class="hidden md:inline-flex"
          :label="__('Who watches the chats')"
          @click="editing = true"
        />
      </template>
    </LayoutHeader>
    <div
      class="grid min-h-0 flex-1 content-start items-start gap-5 overflow-y-auto p-4"
      :class="notices && 'lg:grid-cols-[minmax(0,1fr)_300px]'"
    >
      <div class="min-w-0">
        <NeedsMeTabs />
      </div>
      <aside
        v-if="notices"
        class="rounded-xl border border-outline-gray-2 bg-surface-base p-4"
      >
        <h2 class="mb-1.5 text-base font-semibold text-ink-gray-9">
          {{ __("When nobody answers") }}
        </h2>
        <dl>
          <div
            v-for="step in steps"
            :key="step.when"
            class="grid grid-cols-[4rem_minmax(0,1fr)] gap-2.5 border-t border-outline-gray-1 py-2.5 text-p-sm first:border-t-0"
          >
            <dt class="font-semibold text-ink-gray-9">{{ step.when }}</dt>
            <dd class="text-ink-gray-7">{{ step.what }}</dd>
          </div>
        </dl>
      </aside>
      <!-- a phone's header has no room for them -->
      <div class="flex flex-wrap gap-2 md:hidden">
        <Button
          v-if="notices?.can_change"
          :label="__('Who watches the chats')"
          @click="editing = true"
        />
        <Button
          variant="ghost"
          :label="__('All notices')"
          @click="router.push({ name: 'Notifications' })"
        />
      </div>
    </div>
    <WatchDialog
      v-if="notices"
      v-model:open="editing"
      :notices="notices"
      @saved="store.load()"
    />
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import NeedsMeTabs from "@/components/notifications/NeedsMeTabs.vue";
import WatchDialog from "@/pages/messages/WatchDialog.vue";
import { waitedLabel } from "@/pages/messages/waiting";
import { globalStore } from "@/stores/globalStore";
import { useNeedsMeStore } from "@/stores/needsMe";
import { __ } from "@/translation";
import { Button, usePageMeta } from "frappe-ui";
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useRouter } from "vue-router";

const store = useNeedsMeStore();
const router = useRouter();
const editing = ref(false);
const notices = computed(() => store.data?.notices);

const subtitle = computed(() => {
  const counts = store.data?.counts;
  if (!counts) return "";
  if (!counts.all) return __("Nothing waits for you.");
  const all =
    counts.all === 1
      ? __("1 thing waits for you")
      : __("{0} things wait for you", String(counts.all));
  return counts.late
    ? `${all}, ${__("{0} past the time", String(counts.late))}.`
    : `${all}.`;
});

const steps = computed(() => {
  const n = notices.value;
  if (!n) return [];
  return [
    {
      when: __("At once"),
      what: n.today_name
        ? __("{0} has every chat and ticket nobody has taken.", n.today_name)
        : __("The chat's team has it. Nobody is named to watch the chats."),
    },
    {
      when: n.target ? waitedLabel(n.target) : __("Late"),
      what: n.target
        ? __("The person who has it is reminded.")
        : __("No reminder is set."),
    },
    n.person && n.person_after
      ? {
          when: waitedLabel(n.person_after),
          what: __("{0} is told.", n.person_name),
        }
      : null,
    n.watcher
      ? {
          when: __("Away"),
          what: n.deputy
            ? __(
                "{0} watches when {1} is on leave.",
                n.deputy_name,
                n.watcher_name
              )
            : __("Nobody is named for {0}'s leave days.", n.watcher_name),
        }
      : null,
  ].filter((step): step is { when: string; what: string } => !!step);
});

// live while the page is open
const { $socket } = globalStore();
onMounted(() => {
  store.load();
  $socket?.emit("doctype_subscribe", "HD Chat Conversation");
  $socket?.on("helpdesk:chat-message", store.loadSoon);
  $socket?.on("helpdesk:customer-chat", store.loadSoon);
});
onBeforeUnmount(() => {
  $socket?.off("helpdesk:chat-message", store.loadSoon);
  $socket?.off("helpdesk:customer-chat", store.loadSoon);
  $socket?.emit("doctype_unsubscribe", "HD Chat Conversation");
});

usePageMeta(() => ({ title: __("Needs me") }));
</script>
