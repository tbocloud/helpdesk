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
  /** whoever answers for a chat or ticket nobody has, and who does on their leave days */
  watcher: string;
  watcher_name: string;
  deputy: string;
  deputy_name: string;
  /** who watches today */
  today: string;
  today_name: string;
  target: number;
  person: string;
  person_name: string;
  person_after: number;
  /** "09:30"; empty: the support desk's own hours */
  opens: string;
  closes: string;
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

type Late = Pick<LateNotices, "target" | "person_name" | "person_after"> & {
  person: string;
};

/** nobody is told of a late reply */
export function lateOff({ target, person, person_after }: Late): boolean {
  return !target && !(person && person_after > 0);
}

/** who is told of a late reply, and when */
export function lateSentence(late: Late): string {
  const { target, person, person_name, person_after } = late;
  if (lateOff(late))
    return __("Nobody is told when a customer waits too long.");
  if (!person || !person_after)
    return __(
      "After {0} the people who have the chat are told.",
      waitedLabel(target)
    );
  if (!target)
    return __("After {0} {1} is told.", waitedLabel(person_after), person_name);
  return __(
    "After {0} the people who have the chat are told, after {1} {2} too.",
    waitedLabel(target),
    waitedLabel(person_after),
    person_name
  );
}
