// A chat's messages as helpdesk.api.messages gives them (get_conversation, get_ticket_chat)

/** What the AI read of a file (phase 35). */
export type Reading = {
  status: "Waiting" | "Read" | "Skipped" | "Failed";
  note: string;
  language: string;
  transcript: string;
  english: string;
  kind: string;
  reading: string;
  cv: Record<string, string>;
  cv_hidden: boolean;
};

export type FileItem = {
  type: string;
  url: string;
  name: string;
  size: number;
  note: string;
  link: string;
  ai: Reading | null;
};

export type ChatMessage = {
  name: string;
  direction: "In" | "Out";
  from: "Customer" | "AI" | "Staff" | "System";
  author: string;
  kind: "Text" | "Template" | "Note" | "Activity";
  text: string;
  sent_at: string;
  status: string;
  error: string;
  files: FileItem[];
  shared: { name: string; title: string }[];
  // copied from Chatwoot's history, not received live (phase 36.6)
  copied?: boolean;
  // the ticket it came in on (phase 39)
  ticket?: string;
  // a ticket comment shown as a note (phase 39, the ticket page)
  comment?: string;
  // a received mail: "Show the whole mail" opens it as it came (phase 44)
  mail?: boolean;
};

/** The ticket page's chat (helpdesk.api.messages.get_ticket_chat). */
export type TicketChat = {
  conversation: {
    name: string;
    channel: string;
    channel_key: string;
    contact_name: string;
    contact_phone: string;
    state: string;
    /** the 24-hour reply window of WhatsApp, Instagram and Facebook */
    window: import("@/pages/messages/replyWindow").ReplyWindow | null;
  };
  contact: { name: string; email: string; phone: string };
  messages: ChatMessage[];
  /** the message where this ticket starts; the chat before it is folded */
  starts_at: string;
  more_earlier: boolean;
  ticket: string;
  /** the chat's ticket now: another one when the chat has moved on */
  chat_ticket: string;
  messages_ticket: boolean;
  /** how a person replies from the ticket page: the Messages reply, the ticket's, or not */
  reply: "messages" | "ticket" | "";
  why_no_reply: string;
  open_in_messages: boolean;
};

export type TicketChatAnswer = {
  chat: TicketChat | null;
  /** a purpose only its team sees (phase 34) */
  hidden: boolean;
  /** the ticket this answer is for */
  for: string;
};
