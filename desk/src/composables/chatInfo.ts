import { useElementSize, useStorage } from "@vueuse/core";
import { computed, ref } from "vue";

/** The least room for a chat with its information column beside it. */
const WITH_INFO = 720;

/** A chat page's root element, and its information column: beside the chat where there is room
 * (this browser remembers when the person puts it away), else over the chat only when asked for.
 * The window can be wide while the TBO Copilot panel takes a part of it. */
export function useChatInfo() {
  const chatRoot = ref<HTMLElement | null>(null);
  const { width } = useElementSize(chatRoot);
  // 0 until it is measured
  const noInfo = computed(() => width.value > 0 && width.value < WITH_INFO);
  const beside = useStorage("hd-chat-details", true);
  const over = ref(false);
  const infoOpen = computed(() => (noInfo.value ? over.value : beside.value));
  function toggleInfo() {
    if (noInfo.value) over.value = !over.value;
    else beside.value = !beside.value;
  }
  /** the column's place: in the row, or over the chat's right side */
  const infoPlace = computed(() =>
    noInfo.value
      ? "absolute inset-y-0 right-0 z-10 w-72 max-w-full bg-surface-base shadow-xl"
      : "hidden w-72 shrink-0 lg:block xl:w-80"
  );
  return { chatRoot, noInfo, infoOpen, infoPlace, toggleInfo };
}
