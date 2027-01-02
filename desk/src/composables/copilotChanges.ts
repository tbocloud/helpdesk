import { useCopilotChatStore } from "@/stores/copilotChat";
import { watch } from "vue";

/**
 * Calls `reload` when something was decided in the Copilot panel beside the page (a Yes that
 * made or changed a record): the page shows it at once, without a refresh.
 */
export function useCopilotChanges(reload: () => unknown) {
  const store = useCopilotChatStore();
  watch(
    () => store.changed,
    () => reload()
  );
}
