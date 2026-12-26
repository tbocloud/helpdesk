import { useElementSize } from "@vueuse/core";
import { computed, ref } from "vue";

/** The least room for a chat with its information column beside it. */
const WITH_INFO = 720;

/** A chat page's root element, and whether it is too narrow for the information column: the window
 * can be wide while the TBO Copilot panel takes a part of it. */
export function useChatInfo() {
  const chatRoot = ref<HTMLElement | null>(null);
  const { width } = useElementSize(chatRoot);
  // 0 until it is measured
  const noInfo = computed(() => width.value > 0 && width.value < WITH_INFO);
  return { chatRoot, noInfo };
}
