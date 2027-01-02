import { __ } from "@/translation";
import { dayjsLocal } from "frappe-ui";
import type { ReplyWindow } from "@/pages/messages/replyWindow";

/** One chat in the inbox list, whichever way it came in: Messages' channels and the customers'
 * ERP chats show with the same row. */
export type InboxRow = {
  /** unique in the list: an ERP chat and a message may not share a key */
  key: string;
  source: "messages" | "erp";
  name: string;
  title: string;
  /** Chatwoot's channel type, or "erp" */
  channelKey: string;
  channel: string;
  /** a mail's subject, or what an ERP chat is about */
  subject: string;
  preview: string;
  at: string | null;
  unread: boolean;
  window: ReplyWindow | null;
  group: "" | "soon" | "waiting" | "over";
  /** small words under the text: what it is about, who has it */
  about: string;
  people: string;
  /** whose turn it is, for the colour of `people`; empty when the words say something else */
  holder: "person" | "ai" | "nobody" | "";
  /** what needs a person's eye, at most a word or two */
  flag: string;
};

const DAY_MINUTES = 24 * 60;

/** Until when a person may still reply; null on a channel without a limit or past it. */
export function closesAt(window: ReplyWindow | null): string | null {
  if (!window) return null;
  if (window.open) return window.closes_at;
  return window.people ? window.people_until || null : null;
}

export function minutesLeft(window: ReplyWindow | null): number | null {
  const closes = closesAt(window);
  if (!closes) return null;
  return Math.max(dayjsLocal(closes).diff(dayjsLocal(), "minute"), 0);
}

/** "40 min left", "1 h 50 min left", "9 h left", "3 d left" */
export function leftLabel(minutes: number): string {
  if (minutes < 60) return __("{0} min left", String(minutes));
  const hours = Math.floor(minutes / 60);
  if (hours < 4)
    return __("{0} h {1} min left", String(hours), String(minutes % 60));
  if (hours < 48) return __("{0} h left", String(hours));
  return __("{0} d left", String(Math.floor(hours / 24)));
}

export type Urgency = "hot" | "soon" | "fine";

export function urgencyOf(minutes: number): Urgency {
  if (minutes < 60) return "hot";
  return minutes < 240 ? "soon" : "fine";
}

/** The part of the ring still filled: of a day, or of the days a person may still reply. */
export function shareLeft(window: ReplyWindow | null): number {
  const minutes = minutesLeft(window);
  if (minutes === null) return 0;
  const whole = window?.people ? 6 * DAY_MINUTES : DAY_MINUTES;
  return Math.min(Math.max(minutes / whole, 0.04), 1);
}

/** A stable hue for a name, so a person keeps their colour. */
export function hueOf(name: string): number {
  let hash = 0;
  for (const letter of name || "?")
    hash = (hash * 31 + (letter.codePointAt(0) || 0)) % 360;
  return hash;
}

const PLACE = { soon: 0, waiting: 1, over: 2, "": 1 };

function placeOf(row: InboxRow): number {
  const closes = closesAt(row.window);
  if (closes) return dayjsLocal(closes).valueOf();
  // no limit: as if it had a day from the last message (the server places them so too)
  return row.at ? dayjsLocal(row.at).add(1, "day").valueOf() : Infinity;
}

/** Messages and ERP chats in one order: in "To answer" the least time left first and those past
 * their time last; in every other view the newest first. */
export function sortRows(rows: InboxRow[], toAnswer: boolean): InboxRow[] {
  const when = (r: InboxRow) => (r.at ? dayjsLocal(r.at).valueOf() : 0);
  const newest = (a: InboxRow, b: InboxRow) => when(b) - when(a);
  return [...rows].sort((a, b) => {
    if (!toAnswer) return newest(a, b);
    const place = PLACE[a.group] - PLACE[b.group];
    if (place) return place;
    return a.group === "over" ? newest(a, b) : placeOf(a) - placeOf(b);
  });
}
