import { __ } from "@/translation";
import type { ReplyWindow } from "./replyWindow";

/** Messages → Waiting for a reply, as helpdesk.api.messages_waiting gives it. */
export const WAITING_API = "helpdesk.api.messages_waiting";

export type WaitingRow = {
  /** its place in Messages' address (`?c=`) */
  key: string;
  /** a customer's ERP chat: opened there, not given or closed from here */
  erp: boolean;
  name: string;
  title: string;
  channel: string;
  channel_key: string;
  about: string;
  text: string;
  ticket: string;
  team: string;
  assignees: { user: string; name: string }[];
  since: string | null;
  minutes: number;
  /** over the response target */
  late: boolean;
  /** WhatsApp, Instagram or Facebook takes no free reply any more */
  over: boolean;
  window: ReplyWindow | null;
};

export type LateNotices = {
  target: number;
  person: string;
  person_name: string;
  person_after: number;
  can_change: boolean;
};

export type Waiting = {
  rows: WaitingRow[];
  more: boolean;
  outcomes: string[];
  notices: LateNotices | null;
};

export type ManyResult = {
  done: string[];
  failed: { name: string; why: string }[];
};

/** "42 min", "3 h 20 min", "5 days" */
export function waitedLabel(minutes: number): string {
  if (minutes < 60) return __("{0} min", String(minutes));
  const hours = Math.floor(minutes / 60);
  if (hours < 24) {
    const rest = minutes % 60;
    return rest
      ? __("{0} h {1} min", String(hours), String(rest))
      : __("{0} h", String(hours));
  }
  if (hours < 48) return __("1 day");
  return __("{0} days", String(Math.floor(hours / 24)));
}

/** After half an hour a wait is worth a look, after two hours it is long; a response target
 * decides instead where one is set. */
export function waitTone(row: WaitingRow): string {
  if (row.late || row.minutes >= 120) return "bg-danger-soft text-danger";
  if (row.minutes >= 30) return "bg-warning-soft text-warning";
  return "bg-surface-gray-2 text-ink-gray-7";
}
