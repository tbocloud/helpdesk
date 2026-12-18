import { __ } from "@/translation";
import { useLocalStorage } from "@vueuse/core";
import { createResource } from "frappe-ui";
import { defineStore } from "pinia";
import { ref } from "vue";
import { globalStore } from "./globalStore";

export interface CopilotCard {
  title: string;
  lines: string[];
  facts: [string, string][];
  links: [string, string][];
  actions: {
    label: string;
    verb: string;
    style: string;
    data: Record<string, unknown>;
  }[];
  inputs: { id: string; label: string; multiline?: boolean }[];
  tone: string;
}

export interface CopilotMessage {
  name: string;
  direction: "In" | "Out";
  text: string;
  card: CopilotCard | null;
  status: string | null;
  at: string;
  /** "Teams": said in the person's Teams chat with the bot, shown here too (Phase 11) */
  via?: string;
}

/** The Copilot panel: the staff assistant's chat on the web (helpdesk.api.copilot_chat). */
/** What the person just sent, shown at once while Copilot answers (the web call waits for it). */
export interface CopilotPending {
  text: string;
  fileNames: string[];
}

export const useCopilotChatStore = defineStore("copilotChat", () => {
  const { $socket } = globalStore();
  // open or closed, kept across reloads like the app sidebar's pin
  const visible = useLocalStorage("tbo-copilot-open", false);
  const chat = ref("");
  const messages = ref<CopilotMessage[]>([]);
  const busy = ref(false);
  const pending = ref<CopilotPending | null>(null);
  // shown in the panel until dismissed: a toast vanished before people read why
  const error = ref("");

  function apply(data: { chat: string; messages: CopilotMessage[] }) {
    chat.value = data.chat;
    messages.value = data.messages;
  }

  // The panel shows these errors itself; without an onError, frappe-ui also raises the app's
  // fallback toast, so each failure was reported twice.
  const quiet = () => {};

  const history = createResource({
    url: "helpdesk.api.copilot_chat.history",
    onSuccess: apply,
    onError: quiet,
  });

  /** True when Copilot answered; false leaves `error` set for the panel. */
  async function call(
    url: string,
    params: Record<string, unknown>
  ): Promise<boolean> {
    busy.value = true;
    error.value = "";
    try {
      const data = await createResource({ url, onError: quiet }).submit(params);
      apply(data);
      return true;
    } catch (e: any) {
      error.value = e?.messages?.[0] || __("TBO Copilot could not answer.");
      return false;
    } finally {
      busy.value = false;
    }
  }

  async function send(message: string, files: string[], fileNames: string[]) {
    pending.value = { text: message, fileNames };
    try {
      return await call("helpdesk.api.copilot_chat.send", {
        message,
        files: JSON.stringify(files),
      });
    } finally {
      pending.value = null;
    }
  }

  function press(
    cardMessage: string,
    verb: string,
    data: Record<string, unknown>,
    inputs: Record<string, string>
  ) {
    return call("helpdesk.api.copilot_chat.press", {
      verb,
      data: JSON.stringify(data),
      inputs: JSON.stringify(inputs),
      card_message: cardMessage,
    });
  }

  function toggle() {
    visible.value = !visible.value;
    if (visible.value) history.reload();
  }

  // a card sent from the hub (a fix to approve, news, the digest) shows at once
  $socket.on("helpdesk:copilot-chat", () => {
    if (visible.value) history.reload();
  });

  return {
    visible,
    chat,
    messages,
    busy,
    pending,
    error,
    toggle,
    send,
    press,
    history,
  };
});
