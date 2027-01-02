<template>
  <div class="flex items-center justify-between gap-3 px-4 pb-1.5 pt-3">
    <h2 class="text-sm font-semibold text-ink-gray-6">
      {{ __("Good to know, nothing to do") }}
    </h2>
    <Button
      size="sm"
      :label="__('Clear all')"
      :loading="clearing === 'all'"
      @click="clear()"
    />
  </div>
  <ul role="list">
    <li
      v-for="group in groups"
      :key="group.kind"
      class="border-t border-outline-gray-1 first:border-t-0"
    >
      <div class="flex items-start gap-3 px-4 py-3">
        <span
          class="grid size-[34px] shrink-0 place-items-center rounded-[10px] bg-surface-gray-2 text-ink-gray-7"
          aria-hidden="true"
        >
          <LucideNewspaper class="size-[17px]" />
        </span>
        <button
          v-if="group.count > 1"
          type="button"
          class="min-w-0 flex-1 rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
          :aria-expanded="open.has(group.kind)"
          @click="toggle(group.kind)"
        >
          <span class="line-clamp-2 text-base font-medium text-ink-gray-9">{{
            group.title
          }}</span>
          <span class="mt-0.5 block text-p-sm text-ink-gray-6">{{
            __("Latest {0}", ago(group.newest))
          }}</span>
        </button>
        <div v-else class="min-w-0 flex-1">
          <p class="line-clamp-2 text-base font-medium text-ink-gray-9">
            {{ group.title }}
          </p>
          <p class="mt-0.5 text-p-sm text-ink-gray-6">
            {{ ago(group.newest) }}
          </p>
        </div>
        <Button
          v-if="group.count === 1 && group.latest[0]?.link"
          size="sm"
          variant="ghost"
          :label="__('Open')"
          :aria-label="`${__('Open')}: ${group.title}`"
          @click="look(group.latest[0])"
        />
        <Button
          size="sm"
          variant="ghost"
          :aria-label="`${__('Clear')}: ${group.title}`"
          :title="__('Clear')"
          :loading="clearing === group.kind"
          @click="clear(group)"
        >
          <template #icon>
            <LucideCheck class="size-4" />
          </template>
        </Button>
      </div>
      <ul v-if="open.has(group.kind)" role="list" class="pb-2 pl-[62px] pr-4">
        <li v-for="notice in group.latest" :key="notice.name">
          <button
            type="button"
            class="w-full truncate rounded py-1.5 text-left text-p-sm text-ink-gray-7 hover:text-ink-gray-9 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
            @click="look(notice)"
          >
            {{ notice.text }}
          </button>
        </li>
        <li
          v-if="group.count > group.latest.length"
          class="py-1.5 text-p-sm text-ink-gray-6"
        >
          {{ __("and {0} more", String(group.count - group.latest.length)) }}
        </li>
      </ul>
    </li>
  </ul>
</template>

<script setup lang="ts">
import { useNeedsMeStore, type NewsGroup } from "@/stores/needsMe";
import { __ } from "@/translation";
import { Button, dayjs } from "frappe-ui";
import { computed, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import LucideCheck from "~icons/lucide/check";
import LucideNewspaper from "~icons/lucide/newspaper";

const emit = defineEmits<{ opened: [] }>();

const store = useNeedsMeStore();
const router = useRouter();
const groups = computed(() => store.data?.news || []);
const open = reactive(new Set<string>());
const clearing = ref("");

const ago = (when: string) => dayjs.tz(when).fromNow();

function toggle(kind: string) {
  if (!open.delete(kind)) open.add(kind);
}

async function clear(group?: NewsGroup) {
  clearing.value = group?.kind || "all";
  await store.clearNews(group);
  clearing.value = "";
}

function look(notice: NewsGroup["latest"][number]) {
  store.looked([notice.name]);
  if (!notice.link) return;
  emit("opened");
  if (notice.link.startsWith("https://"))
    window.open(notice.link, "_blank", "noopener,noreferrer");
  else router.push(notice.link);
}
</script>
