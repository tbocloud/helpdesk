/** Answering and closing escalations (docs/follow-ups.md, "Answering an escalation"). */
import type { EscalationAnswer, FollowUpRow } from "@/components/followUps";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import { ref } from "vue";

export interface EscalationQuestion extends FollowUpRow {
  text: string;
  /** an earlier answer whose day has passed */
  answer: EscalationAnswer | null;
}

/** HD Escalation Answer's reasons */
export const ESCALATION_REASONS = [
  "Waiting for the customer",
  "Waiting for someone in the team",
  "More work than expected",
  "Other work came first",
  "Not my work",
  "I missed it",
  "Other",
];
export const REASONS_WITH_NOTE = ["Other", "Not my work"];

/** helpdesk.escalations.OUTCOMES */
export const CLOSE_OUTCOMES = [
  "Answered by phone or elsewhere",
  "No request in it",
  "Duplicate",
  "The customer went quiet",
  "Not for us",
  "Other",
];

/** goes up when an escalation is answered or closed, so every list of them reads again */
export const escalationsChanged = ref(0);

/** an escalated ticket can be closed from a list */
export function canClose(row: FollowUpRow): boolean {
  return row.doctype === "HD Ticket" && row.level >= 2;
}

export function answerText(answer: EscalationAnswer): string {
  const day = dayjs(answer.until).format("D MMM");
  return answer.missed
    ? __(
        "{0} said it would be done by {1}: {2}",
        answer.by,
        day,
        __(answer.reason)
      )
    : __(
        "{0} will have it done by {1}: {2}",
        answer.by,
        day,
        __(answer.reason)
      );
}

export function errorText(error: any, fallback: string): string {
  if (!error) return "";
  return error.messages?.length
    ? error.messages.join(" ")
    : error.message || fallback;
}
