import { __ } from "@/translation";
import { useStorage } from "@vueuse/core";
import { computed, watch, type Ref } from "vue";

type Counts = Record<string, number>;
interface Kept {
  day: string;
  counts: Counts;
  /** the newest earlier day this browser saw, which today is compared with */
  before?: { day: string; counts: Counts };
}

const dayKey = (date: Date) =>
  [date.getFullYear(), date.getMonth() + 1, date.getDate()]
    .map((n) => String(n).padStart(2, "0"))
    .join("-");

/**
 * What changed since the last earlier day: "New", or how many more. The counts are kept in this
 * browser, one set per person, so the first day says nothing.
 */
export function useSinceEarlier(
  storageKey: Ref<string>,
  counts: Ref<Counts | null>
) {
  const kept = useStorage<Kept | null>(storageKey, null, undefined, {
    serializer: {
      read: (text) => {
        try {
          return JSON.parse(text);
        } catch {
          return null;
        }
      },
      write: (value) => JSON.stringify(value),
    },
  });

  watch(
    counts,
    (now) => {
      if (!now) return;
      const day = dayKey(new Date());
      const last = kept.value;
      kept.value = {
        day,
        counts: now,
        before:
          last && last.day !== day
            ? { day: last.day, counts: last.counts }
            : last?.before,
      };
    },
    { immediate: true }
  );

  const wasYesterday = computed(() => {
    const yesterday = new Date();
    yesterday.setDate(yesterday.getDate() - 1);
    return kept.value?.before?.day === dayKey(yesterday);
  });

  return (key: string, count: number) => {
    const before = kept.value?.before;
    if (!before) return "";
    if (!(key in before.counts)) return __("New");
    const more = count - before.counts[key];
    if (more <= 0) return "";
    return wasYesterday.value
      ? __("{0} more than yesterday", String(more))
      : __("{0} more than last time", String(more));
  };
}
