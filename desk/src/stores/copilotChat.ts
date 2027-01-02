import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { useIntervalFn, useStorage } from "@vueuse/core";
import { createResource, toast } from "frappe-ui";
import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { globalStore } from "./globalStore";

/** One thing Copilot looked at for an answer: its words while it runs and after. */
export interface CopilotStep {
  now: string;
  done?: string;
}

export interface CopilotItem {
  title: string;
  facts?: [string, string][];
  text?: string;
  /** its due date, to be changed before Yes; suggested: Copilot's own */
  input?: { id: string; label: string; value: string; suggested?: boolean };
}

export type CopilotRating = "Good" | "Wrong" | "";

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
  /** what Copilot looked at for this answer */
  steps?: CopilotStep[];
  /** several things on one card: the new tasks a Yes makes */
  items?: CopilotItem[];
  /** the work goes on in the background; the answer takes this message's place */
  working?: boolean;
}

export interface CopilotMessage {
  name: string;
  direction: "In" | "Out";
  text: string;
  card: CopilotCard | null;
  status: string | null;
  rating?: CopilotRating | null;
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
  /** the message just sent, shown at once, and what Copilot is doing about it */
  const pending = ref<{
    text: string;
    files: string[];
    ticket: string;
    page: string;
    failed: boolean;
  } | null>(null);
  const steps = ref<CopilotStep[]>([]);
  /** an answer still being worked on in the background */
  const working = computed(() => messages.value.some((m) => m.card?.working));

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

  /** goes up when a button pressed in the panel was carried out: the page beside it loads again
   * (composables/copilotChanges.ts) */
  const changed = ref(0);

  async function call(url: string, params: Record<string, unknown>) {
    busy.value = true;
    try {
      // what goes wrong is said below, once
      const data = await createResource({ url, onError: () => {} }).submit(
        params
      );
      apply(data);
      pending.value = null;
      return true;
    } catch (error: any) {
      // a message says so under itself, with Try again; a pressed button has only the toast
      if (pending.value) pending.value.failed = true;
      if (!pending.value || error?.messages?.[0])
        toast.error(error?.messages?.[0] || __("TBO Copilot could not answer"));
    } finally {
      busy.value = false;
      // a decision or a new ticket changes what is waiting
      today.reload();
    }
  }

  /** `ticket`: the one open on the page, for a message that names none; `page`: its address,
   * so that "this page" and "here" have a meaning */
  function send(message: string, files: string[], ticket = "", page = "") {
    pending.value = { text: message, files, ticket, page, failed: false };
    steps.value = [{ now: __("Reading your message") }];
    return call("helpdesk.api.copilot_chat.send", {
      message,
      files: JSON.stringify(files),
      ticket,
      page,
    });
  }

  function retry() {
    const last = pending.value;
    if (last) return send(last.text, last.files, last.ticket, last.page);
  }

  async function rate(message: string, rating: CopilotRating, note = "") {
    const row = messages.value.find((m) => m.name === message);
    const before = row?.rating;
    if (row) row.rating = rating;
    try {
      await createResource({
        url: "helpdesk.api.copilot_chat.rate",
        onError: () => {},
      }).submit({ message, rating, note });
      return true;
    } catch {
      if (row) row.rating = before;
      toast.error(__("Your rating could not be saved"));
      return false;
    }
  }

  async function press(
    cardMessage: string,
    verb: string,
    data: Record<string, unknown>,
    inputs: Record<string, string>
  ) {
    const done = await call("helpdesk.api.copilot_chat.press", {
      verb,
      data: JSON.stringify(data),
      inputs: JSON.stringify(inputs),
      card_message: cardMessage,
    });
    if (done) changed.value++;
  }

  function showDecision(decision: { kind: string; name: string }) {
    return call("helpdesk.api.copilot_chat.show_decision", decision);
  }

  /** words put in the message box from elsewhere (a chat's message); the panel takes them */
  const composed = ref("");
  function compose(text: string) {
    composed.value = text;
    visible.value = true;
  }

  function toggle() {
    visible.value = !visible.value;
  }

  $socket.on("helpdesk:copilot-step", (step: CopilotStep) => {
    if (working.value || (pending.value && !pending.value.failed))
      steps.value.push(step);
  });

  // the answer is announced; asked for too, in case the announcement is missed
  useIntervalFn(() => {
    if (working.value && visible.value && !busy.value) history.reload();
  }, 15000);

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
    pending,
    steps,
    working,
    changed,
    composed,
    compose,
    toggle,
    send,
    retry,
    rate,
    press,
    showDecision,
    history,
    today,
  };
});
