<template>
  <!-- what needs the person now, without asking (helpdesk/copilot/today.py); no AI -->
  <section
    v-if="items"
    class="max-h-[60%] shrink-0 overflow-y-auto border-b border-outline-gray-2 bg-surface-base"
    :aria-label="__('Today')"
  >
    <header class="flex items-start gap-2 px-4 py-2.5">
      <button
        type="button"
        :disabled="!items.length"
        class="min-w-0 flex-1 rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
        :aria-expanded="items.length ? open : undefined"
        @click="open = !open"
      >
        <span v-if="open" class="block text-lg-medium text-ink-gray-9">
          {{ greeting }}
        </span>
        <span
          class="flex items-center gap-1 text-p-sm"
          :class="open ? 'text-ink-gray-6' : 'text-ink-gray-8'"
        >
          {{ summary }}
          <LucideChevronDown
            v-if="items.length"
            class="size-3.5 shrink-0"
            :class="{ 'rotate-180': open }"
            aria-hidden="true"
          />
        </span>
      </button>
      <Button
        v-if="open"
        variant="ghost"
        size="sm"
        :loading="store.today.loading"
        :tooltip="__('Refresh')"
        :aria-label="__('Refresh')"
        @click="store.today.reload()"
      >
        <template #icon><LucideRefreshCw class="size-3.5" /></template>
      </Button>
    </header>

    <ul v-if="open && items.length" class="border-t border-outline-gray-1">
      <li
        v-for="(item, index) in shown"
        :key="item.key"
        class="flex items-start gap-2.5 border-b border-outline-gray-1 px-4 py-2.5 last:border-b-0"
      >
        <div class="min-w-0 flex-1">
          <div class="flex items-center gap-1.5">
            <Badge
              :theme="LEVELS[item.level].theme"
              size="sm"
              :label="LEVELS[item.level].label"
            />
            <span class="text-xs text-ink-gray-5">
              {{ since(item.key, item.count) }}
            </span>
          </div>
          <p class="mt-1 text-base-medium text-ink-gray-9">{{ item.title }}</p>
          <p v-if="item.detail" class="mt-0.5 text-p-sm text-ink-gray-6">
            {{ item.detail }}
          </p>
          <button
            v-for="(line, i) in item.lines"
            :key="i"
            type="button"
            class="mt-0.5 block max-w-full truncate rounded text-left text-p-sm text-ink-gray-6 hover:text-ink-gray-9 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
            :title="line.text"
            :disabled="store.busy"
            @click="go(line)"
          >
            {{ line.text }}
          </button>
          <p v-if="item.more" class="mt-0.5 text-p-sm text-ink-gray-5">
            {{ __("and {0} more", String(item.more)) }}
          </p>
        </div>
        <Button
          class="mt-0.5 shrink-0"
          size="sm"
          :variant="index === 0 && item.level === 'urgent' ? 'solid' : 'subtle'"
          :label="item.action.label"
          :aria-label="`${item.action.label}: ${item.title}`"
          :disabled="store.busy"
          @click="go(item.action)"
        />
      </li>
    </ul>
    <button
      v-if="open && items.length > FIRST"
      type="button"
      class="w-full border-t border-outline-gray-1 px-4 py-2 text-left text-p-sm text-ink-gray-7 hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
      @click="all = !all"
    >
      {{
        all ? __("Show fewer") : __("{0} more", String(items.length - FIRST))
      }}
    </button>
  </section>
</template>

<script setup lang="ts">
import { useSinceEarlier } from "@/composables/sinceEarlier";
import { useAuthStore } from "@/stores/auth";
import {
  type TodayItem,
  type TodayTarget,
  useCopilotChatStore,
} from "@/stores/copilotChat";
import { __ } from "@/translation";
import { Badge, Button } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { useRouter } from "vue-router";
import LucideChevronDown from "~icons/lucide/chevron-down";
import LucideRefreshCw from "~icons/lucide/refresh-cw";

// the first ones show; the rest are one press away
const FIRST = 4;
const LEVELS = {
  urgent: { theme: "red", label: __("Urgent") },
  today: { theme: "orange", label: __("Today") },
  info: { theme: "gray", label: __("For information") },
} as const;

const store = useCopilotChatStore();
const auth = useAuthStore();
const router = useRouter();

const items = computed<TodayItem[] | null>(() => store.today.data ?? null);
const all = ref(false);
const shown = computed(() =>
  all.value ? items.value ?? [] : (items.value ?? []).slice(0, FIRST)
);

// open whenever the panel opens; it folds to one line once the person asks or presses something
const open = ref(true);
watch(
  () => store.busy,
  (busy) => {
    if (busy) open.value = false;
  }
);

const since = useSinceEarlier(
  computed(() => `copilot_today:${auth.userId || "guest"}`),
  computed(() =>
    items.value
      ? Object.fromEntries(items.value.map((i) => [i.key, i.count]))
      : null
  )
);

const greeting = computed(() => {
  const hour = new Date().getHours();
  const name = auth.userFirstName || auth.userName;
  if (hour < 12) return __("Good morning, {0}", name);
  if (hour < 17) return __("Good afternoon, {0}", name);
  return __("Good evening, {0}", name);
});

const summary = computed(() => {
  const count = items.value?.length ?? 0;
  if (!count) return __("You are clear. Nothing is waiting for you.");
  const urgent = items.value!.filter((i) => i.level === "urgent").length;
  if (urgent)
    return count === 1
      ? __("1 thing needs you today, and it is urgent")
      : __(
          "{0} things need you today, {1} urgent",
          String(count),
          String(urgent)
        );
  return count === 1
    ? __("1 thing needs you today")
    : __("{0} things need you today", String(count));
});

function go(target: TodayTarget) {
  if (target.show) store.showDecision(target.show);
  else if (target.to) router.push(target.to);
}
</script>
