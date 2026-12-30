import { __ } from "@/translation";

/**
 * Each channel's look (phase 39): a chat shows in the colours and bubble shapes its customer
 * sees, so staff know the channel at a glance. Like the apps, not copies: no logos, no copied
 * images. The colours themselves are in ChannelChat.vue's styles (light and dark), each pair
 * checked for contrast (text 4.5:1, ticks and icons 3:1).
 */
export type LookName =
  | "whatsapp"
  | "instagram"
  | "messenger"
  | "plain"
  | "calm";

export type Look = {
  name: LookName;
  /** the channel's name, for the ticket's tab and the chat's header */
  label: string;
  /** the time and the ticks sit inside the bubble (WhatsApp), else under the last of a run */
  timeInside: boolean;
  /** the customer's small round initials beside their last bubble of a run */
  avatars: boolean;
  /** what shows under our last message the customer has read */
  seen: "ticks" | "word" | "avatar";
  /** a day's first message: a chip (WhatsApp) or a quiet line with the time */
  dayChip: boolean;
  /** the send button: round with an arrow, or the word */
  send: "round" | "word";
};

const LOOKS: Record<LookName, Omit<Look, "label">> = {
  whatsapp: {
    name: "whatsapp",
    timeInside: true,
    avatars: false,
    seen: "ticks",
    dayChip: true,
    send: "round",
  },
  instagram: {
    name: "instagram",
    timeInside: false,
    avatars: true,
    seen: "word",
    dayChip: false,
    send: "word",
  },
  messenger: {
    name: "messenger",
    timeInside: false,
    avatars: true,
    seen: "avatar",
    dayChip: false,
    send: "round",
  },
  plain: {
    name: "plain",
    timeInside: false,
    avatars: false,
    seen: "ticks",
    dayChip: false,
    send: "word",
  },
  // mail in the inbox: a quiet look; the row and the header name the channel
  calm: {
    name: "calm",
    timeInside: false,
    avatars: false,
    seen: "word",
    dayChip: true,
    send: "word",
  },
};

// Chatwoot's channel types (helpdesk.chatwoot_bridge.CHANNEL_LABELS)
const BY_CHANNEL: Record<string, LookName> = {
  "Channel::Whatsapp": "whatsapp",
  "Channel::Instagram": "instagram",
  "Channel::FacebookPage": "messenger",
};

const LABELS: Record<string, string> = {
  "Channel::WebWidget": "Website chat",
  "Channel::Whatsapp": "WhatsApp",
  "Channel::Instagram": "Instagram",
  "Channel::FacebookPage": "Facebook",
  "Channel::Telegram": "Telegram",
  "Channel::Sms": "SMS",
  "Channel::TwilioSms": "SMS",
  "Channel::Api": "Chat",
  "Channel::Email": "Email",
};

export function lookOf(
  channelKey: string | null | undefined,
  inbox = false
): Look {
  const name = !inbox
    ? BY_CHANNEL[channelKey || ""] || "plain"
    : // the inbox: every chat as in WhatsApp, which everyone knows; a mail stays quiet
    channelKey === "Channel::Email"
    ? "calm"
    : "whatsapp";
  return { ...LOOKS[name], label: channelLabel(channelKey) };
}

export function channelLabel(channelKey: string | null | undefined): string {
  return __(LABELS[channelKey || ""] || "Chat");
}

/** Up to two initials, for the round avatar beside the customer's bubbles. */
export function initials(name: string | null | undefined): string {
  const words = (name || "").trim().split(/\s+/).filter(Boolean);
  if (!words.length) return "?";
  const first = Array.from(words[0])[0] || "";
  const last = words.length > 1 ? Array.from(words[words.length - 1])[0] : "";
  return (first + last).toUpperCase();
}
