<template>
  <div v-for="part in parts" :key="part.id">
    <h2
      class="px-4 pb-1.5 pt-3 text-sm font-semibold"
      :class="part.id === 'late' ? 'text-danger' : 'text-ink-gray-6'"
    >
      {{ part.title }}
    </h2>
    <ul role="list">
      <li
        v-for="item in part.items"
        :key="item.id"
        class="flex items-start gap-3 border-t border-outline-gray-1 px-4 py-3 first:border-t-0"
        :class="!compact && 'md:items-center'"
      >
        <span
          class="grid size-[34px] shrink-0 place-items-center rounded-[10px] bg-surface-gray-2 text-ink-gray-7"
          aria-hidden="true"
        >
          <component :is="ICONS[item.kind]" class="size-[17px]" />
        </span>
        <div
          class="flex min-w-0 flex-1 flex-col gap-2"
          :class="!compact && 'md:flex-row md:items-center md:gap-4'"
        >
          <div class="min-w-0 flex-1">
            <p
              class="line-clamp-2 text-base font-medium text-ink-gray-9"
              :class="!compact && 'md:line-clamp-1'"
            >
              {{ item.title }}
            </p>
            <p v-if="item.text" class="truncate text-p-sm text-ink-gray-7">
              {{ item.text }}
            </p>
            <p
              class="mt-0.5 flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-p-sm text-ink-gray-6"
            >
              <span class="truncate">{{ about(item) }}</span>
              <span
                v-if="item.holders.length"
                class="shrink-0 rounded bg-[color:var(--human-soft,var(--surface-gray-3))] px-1.5 text-xs font-medium leading-5 text-[color:var(--human,var(--ink-gray-8))]"
                >{{ item.holders.map((h) => h.name).join(", ") }}</span
              >
              <span
                v-else-if="item.free"
                class="shrink-0 rounded px-1.5 text-xs font-medium leading-5 text-danger ring-1 ring-inset ring-danger"
                >{{ __("Nobody yet") }}</span
              >
            </p>
          </div>
          <div class="flex shrink-0 items-center justify-between gap-3">
            <span
              class="whitespace-nowrap text-p-sm font-medium tabular-nums"
              :class="
                item.late
                  ? 'text-danger'
                  : isToday(item)
                  ? 'text-warning'
                  : 'text-ink-gray-6'
              "
              >{{ when(item) }}</span
            >
            <Button
              :variant="item.late && !compact ? 'solid' : 'subtle'"
              :label="action(item)"
              :aria-label="`${action(item)}: ${item.title}`"
              :loading="taking === item.id"
              @click="act(item)"
            />
          </div>
        </div>
      </li>
    </ul>
  </div>
  <p
    v-if="store.data && store.data.counts.all > store.data.items.length"
    class="border-t border-outline-gray-1 px-4 py-3 text-p-sm text-ink-gray-6"
  >
    {{
      __(
        "{0} more. They show here as you finish some.",
        String(store.data.counts.all - store.data.items.length)
      )
    }}
  </p>
</template>

<script setup lang="ts">
import { waitedLabel } from "@/pages/messages/waiting";
import { useNeedsMeStore, type NeedsItem } from "@/stores/needsMe";
import { __ } from "@/translation";
import { Button, dayjs } from "frappe-ui";
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import LucideAtSign from "~icons/lucide/at-sign";
import LucideListTodo from "~icons/lucide/list-todo";
import LucideMessageSquare from "~icons/lucide/message-square";
import LucideShieldCheck from "~icons/lucide/shield-check";
import LucideTicket from "~icons/lucide/ticket";

defineProps<{
  /** in the bell's panel: one narrow column */
  compact?: boolean;
}>();
const emit = defineEmits<{ opened: [] }>();

const ICONS = {
  chat: LucideMessageSquare,
  ticket: LucideTicket,
  mention: LucideAtSign,
  approval: LucideShieldCheck,
  task: LucideListTodo,
};

const store = useNeedsMeStore();
const router = useRouter();
const taking = ref("");

const parts = computed(() => {
  const items = store.data?.items || [];
  return [
    {
      id: "late",
      title: __("Past the time"),
      items: items.filter((i) => i.late),
    },
    { id: "today", title: __("Today"), items: items.filter((i) => !i.late) },
  ].filter((p) => p.items.length);
});

function about(item: NeedsItem): string {
  const what = {
    chat: item.detail,
    ticket: __("Ticket {0}", item.name),
    mention: item.detail,
    approval: __("Waits for your yes"),
    task: __("Task"),
  }[item.kind];
  const rest = ["ticket", "approval", "task"].includes(item.kind)
    ? item.detail
    : item.told
    ? __("Waits too long")
    : "";
  return [what, rest].filter(Boolean).join(" · ");
}

const today = () => dayjs().format("YYYY-MM-DD");
const isToday = (item: NeedsItem) => item.due === today();

function when(item: NeedsItem): string {
  if (item.over) return __("Reply time is over");
  if (item.since) {
    const minutes = Math.max(dayjs().diff(dayjs.tz(item.since), "minute"), 0);
    return item.kind === "mention"
      ? dayjs.tz(item.since).fromNow()
      : __("Waiting {0}", waitedLabel(minutes));
  }
  if (!item.due) return "";
  if (isToday(item)) return __("Due today");
  const days = dayjs(today()).diff(dayjs(item.due), "day");
  if (days === 1) return __("Due yesterday");
  return days > 0
    ? __("{0} days late", String(days))
    : __("By {0}", dayjs(item.due).format("D MMM"));
}

function action(item: NeedsItem): string {
  if (item.free) return __("Take it");
  if (item.kind === "approval") return __("Decide");
  if (item.kind === "chat" && !item.over && !item.told) return __("Reply");
  return __("Open");
}

async function act(item: NeedsItem) {
  if (item.free) {
    taking.value = item.id;
    const taken = await store.take(item);
    taking.value = "";
    if (!taken) return;
  }
  if (item.notices?.length) store.looked(item.notices);
  emit("opened");
  if (item.link.startsWith("https://"))
    window.open(item.link, "_blank", "noopener,noreferrer");
  else if (item.link) router.push(item.link);
}
</script>
