<template>
  <!-- the content plan's columns: No, Date, Content type, Status, Concept, Copy -->
  <div
    class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base"
  >
    <table class="w-full min-w-[1000px] text-left text-sm">
      <thead>
        <tr
          class="h-11 border-b border-outline-gray-2 bg-surface-gray-1 text-left text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
        >
          <th scope="col" class="w-12 pl-4 pr-3 text-right">{{ __("No") }}</th>
          <th scope="col" class="px-3">{{ __("Date") }}</th>
          <th v-if="!filtersCustomer" scope="col" class="px-3">
            {{ __("Customer") }}
          </th>
          <th scope="col" class="px-3">{{ __("Content type") }}</th>
          <th scope="col" class="px-3">{{ __("Status") }}</th>
          <th scope="col" class="px-3">{{ __("Concept") }}</th>
          <th scope="col" class="px-3 pr-4 md:pr-5">{{ __("Copy") }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-if="!rows.length">
          <td
            :colspan="filtersCustomer ? 6 : 7"
            class="px-4 py-14 text-center text-p-sm text-ink-gray-6"
          >
            {{
              loading
                ? __("Loading…")
                : {
                    day: __("Nothing planned for this day."),
                    week: __("Nothing planned for this week."),
                    month: __("Nothing planned for this month yet."),
                  }[period || "month"]
            }}
          </td>
        </tr>
        <tr
          v-for="(post, index) in rows"
          :id="post.name === startRow ? 'sheet-from-today' : undefined"
          :key="post.name"
          class="scroll-mt-2 cursor-pointer border-b border-outline-gray-1 align-top last:border-b-0 hover:bg-surface-gray-1 focus-within:bg-surface-gray-1"
          @click="emit('open', post.name)"
        >
          <td
            class="py-3 pl-4 pr-3 text-right font-mono text-sm tabular-nums text-ink-gray-5"
          >
            {{ index + 1 }}
          </td>
          <td class="whitespace-nowrap px-3 py-3">
            <button
              type="button"
              class="block text-left font-mono text-sm tabular-nums text-ink-gray-9 hover:underline"
              :aria-label="
                __(
                  'Open the post of {0}',
                  dayjs(post.publish_on).format('D MMM')
                )
              "
              @click.stop="emit('open', post.name)"
            >
              {{ dayjs(post.publish_on).format("DD/MM/YY") }}
            </button>
            <span class="block text-sm text-ink-gray-5">
              {{ dayjs(post.publish_on).format("ddd, h:mm A") }}
            </span>
            <SpecialDayBadge
              v-if="post.special_day"
              :name="post.special_day"
              class="mt-1"
            />
          </td>
          <td
            v-if="!filtersCustomer"
            class="max-w-[11rem] px-3 py-3 text-ink-gray-7"
          >
            <span class="line-clamp-2">{{ clientOf(post) }}</span>
          </td>
          <td class="whitespace-nowrap px-3 py-3">
            <span
              v-if="post.format"
              class="inline-flex h-7 items-center gap-1.5 rounded-full bg-brand-soft px-2.5 text-sm font-medium text-brand-ink"
            >
              <PostTypeIcon :post-type="post.format" class="size-3.5" />
              {{ __(post.format) }}
            </span>
          </td>
          <td class="px-3 py-3">
            <StatusPill :post="post" />
          </td>
          <td class="min-w-[12rem] max-w-[18rem] px-3 py-3 text-ink-gray-7">
            <p
              v-if="post.concept?.trim()"
              class="line-clamp-6 whitespace-pre-line text-p-base"
              :title="post.concept"
            >
              {{ post.concept.trim() }}
            </p>
            <span v-else class="text-ink-gray-5">—</span>
          </td>
          <td class="min-w-[16rem] max-w-[26rem] px-3 py-3 pr-4 md:pr-5">
            <p
              v-if="post.title?.trim()"
              class="line-clamp-6 whitespace-pre-line text-p-base font-medium text-ink-gray-9"
            >
              {{ copyPoints(post.title.trim()) }}
            </p>
            <p
              v-if="subCopy(post)"
              class="mt-1.5 line-clamp-4 whitespace-pre-line text-p-sm text-ink-gray-6"
              :title="subCopy(post)"
            >
              {{ subCopy(post) }}
            </p>
            <span
              v-if="!post.title?.trim() && !subCopy(post)"
              class="text-ink-gray-5"
              >—</span
            >
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import { computed, nextTick, watch } from "vue";
import {
  type ContentPost,
  clientOf,
  copyPoints,
  htmlToText,
} from "../constants";
import { firstFromToday, revealIfLow } from "../dayFocus";
import PostTypeIcon from "./PostTypeIcon.vue";
import SpecialDayBadge from "./SpecialDayBadge.vue";
import StatusPill from "./StatusPill.vue";

const props = defineProps<{
  posts: ContentPost[];
  loading?: boolean;
  filtersCustomer?: string;
  period?: "day" | "week" | "month";
  /** The period on screen, so the sheet opens on today once per period. */
  month?: string;
}>();

// the caption is the Text Editor's HTML; the sheet shows its text, line breaks kept
const subCopies = computed(
  () => new Map(props.posts.map((p) => [p.name, htmlToText(p.caption)]))
);
const subCopy = (post: ContentPost) => subCopies.value.get(post.name) || "";
const emit = defineEmits<{ (e: "open", name: string): void }>();

const rows = computed(() =>
  props.posts
    .filter((p) => p.publish_on)
    .sort((a, b) => (a.publish_on! < b.publish_on! ? -1 : 1))
);

// like the board, open on the first post from today on instead of the 1st of the month
const today = dayjs().format("YYYY-MM-DD");
const dayOf = (post: ContentPost) =>
  dayjs(post.publish_on).format("YYYY-MM-DD");
const startRow = computed(() => {
  const start = firstFromToday(rows.value.map(dayOf), today);
  return start ? rows.value.find((p) => dayOf(p) === start)?.name : undefined;
});
let openedOn: string | undefined;
watch(
  () => [props.month, props.loading, startRow.value] as const,
  async ([month, loading, row]) => {
    if (loading || !row || openedOn === month) return;
    openedOn = month;
    await nextTick();
    revealIfLow(document.getElementById("sheet-from-today"));
  },
  { immediate: true }
);
</script>
