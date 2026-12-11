import { __ } from "@/translation";
import { dayjs } from "frappe-ui";

// A chat's 24-hour reply window (WhatsApp, Instagram, Facebook), as helpdesk.api.messages gives it
export type ReplyWindow = {
  open: boolean;
  closes_at: string | null;
  // closed, but a person may still reply until people_until (Meta's Human Agent tag, phase 36.4)
  people?: boolean;
  people_until?: string | null;
  // TBO Support carries the chat (not one Chatwoot carried, kept as history)
  direct?: boolean;
};

// How long a person may still reply after the 24 hours
export function peopleLeft(until: string | null): string {
  const hours = Math.max(dayjs(until).diff(dayjs(), "hour"), 0);
  if (hours < 24) return __("People only: {0} h left", String(hours));
  return __("People only: {0} d left", String(Math.floor(hours / 24)));
}
