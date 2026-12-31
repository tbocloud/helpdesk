import { computed, ref, watch, type Ref } from "vue";

const line = ref<string[]>([]);

/** The hub asks one thing at a time: of the questions that want to be shown, the first that
 * asked is; the others wait for it to be answered or put away. */
export function useTurn(name: string, wants: Ref<boolean>) {
  watch(
    wants,
    (value) => {
      line.value = line.value.filter((n) => n !== name);
      if (value) line.value.push(name);
    },
    { immediate: true }
  );
  return computed(() => wants.value && line.value[0] === name);
}
