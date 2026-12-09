import { __ } from "@/translation";
import { errorText } from "@/utils";
import { call } from "frappe-ui";
import { ref, type InjectionKey } from "vue";
import type { TicketChatAnswer } from "./types";

/**
 * The chat a ticket came from, for the ticket page (phase 39): its views' tab and the Customer
 * panel share one copy. Only the latest request's answer is kept, so a slow answer for the
 * ticket before can't show on this one.
 */
export function makeTicketChat(ticket: () => string) {
  const answer = ref<TicketChatAnswer | null>(null);
  const loading = ref(false);
  const error = ref("");
  let asked = 0;
  let last = "";

  async function reload() {
    const name = ticket();
    if (!name) return;
    const mine = ++asked;
    if (answer.value && answer.value.for !== name) answer.value = null;
    // another ticket's failure isn't this one's
    if (name !== last) error.value = "";
    last = name;
    loading.value = true;
    try {
      const got = (await call("helpdesk.api.messages.get_ticket_chat", {
        ticket: name,
      })) as Omit<TicketChatAnswer, "for">;
      if (mine !== asked) return;
      answer.value = { ...got, for: name };
      error.value = "";
    } catch (err) {
      if (mine !== asked) return;
      error.value = errorText(err, __("Check your connection."));
    } finally {
      if (mine === asked) loading.value = false;
    }
  }

  return { answer, loading, error, reload };
}

export type TicketChatState = ReturnType<typeof makeTicketChat>;
export const TicketChatSymbol: InjectionKey<TicketChatState> =
  Symbol("ticketChat");
