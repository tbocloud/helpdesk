import { useAuthStore } from "@/stores/auth";
import { useStorage } from "@vueuse/core";
import { createResource, toast } from "frappe-ui";
import { defineStore } from "pinia";
import { computed, ref } from "vue";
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
  inputs: {
    id: string;
    label: string;
    multiline?: boolean;
    type?: "text" | "choice" | "multi";
    choices?: [string, string][];
    value?: string;
  }[];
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

/** What a line or a button of the Today card opens: a page, or a decision's card in the chat. */
export interface TodayTarget {
  to?: string;
  show?: { kind: string; name: string };
}

/** One thing that needs the person now (helpdesk/copilot/today.py). */
export interface TodayItem {
  key: string;
  level: "urgent" | "today" | "info";
  title: string;
  detail?: string;
  count: number;
  lines: (TodayTarget & { text: string })[];
  more: number;
  action: TodayTarget & { label: string };
}

export const PANEL_DEFAULT_WIDTH = 400;
export const PANEL_MIN_WIDTH = 340;
export const PANEL_MAX_WIDTH = 720;

/** The Copilot panel: the staff assistant's chat on the web (helpdesk.api.copilot_chat). */
export const useCopilotChatStore = defineStore("copilotChat", () => {
  const { $socket } = globalStore();
  // open or closed, and how wide: each person's own, kept over a reload. The keys follow the
  // signed-in person, like the menu's (stores/sidebar.ts).
  const auth = useAuthStore();
  const who = computed(() => auth.userId || "guest");
  const visible = useStorage(
    computed(() => `copilot_panel_open:${who.value}`),
    false
  );
  const width = useStorage(
    computed(() => `copilot_panel_width:${who.value}`),
    PANEL_DEFAULT_WIDTH
  );
  const chat = ref("");
  const messages = ref<CopilotMessage[]>([]);
  const busy = ref(false);

  function apply(data: { chat: string; messages: CopilotMessage[] }) {
    chat.value = data.chat;
    messages.value = data.messages;
  }

  const history = createResource({
    url: "helpdesk.api.copilot_chat.history",
    onSuccess: apply,
  });

  const today = createResource({
    url: "helpdesk.api.copilot_chat.get_today",
    // the chat works without the card; the server logs what failed
    onError: () => {},
  });

  async function call(url: string, params: Record<string, unknown>) {
    busy.value = true;
    try {
      const data = await createResource({ url }).submit(params);
      apply(data);
    } catch (error: any) {
      toast.error(error?.messages?.[0] || "TBO Copilot could not answer");
    } finally {
      busy.value = false;
      // a decision or a new ticket changes what is waiting
      today.reload();
    }
  }

  /** `ticket`: the one open on the page, for a message that names none */
  function send(message: string, files: string[], ticket = "") {
    return call("helpdesk.api.copilot_chat.send", {
      message,
      files: JSON.stringify(files),
      ticket,
    });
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

  function showDecision(decision: { kind: string; name: string }) {
    return call("helpdesk.api.copilot_chat.show_decision", decision);
  }

  function toggle() {
    visible.value = !visible.value;
  }

  // a card sent from the hub (a fix to approve, news, the digest) shows at once
  $socket.on("helpdesk:copilot-chat", () => {
    if (!visible.value) return;
    history.reload();
    today.reload();
  });

  return {
    visible,
    width,
    chat,
    messages,
    busy,
    toggle,
    send,
    press,
    showDecision,
    history,
    today,
  };
});
