/** Follow-ups (docs/follow-ups.md): the ladder's words and the banner's parts. */
import { __ } from "@/translation";

/** helpdesk.follow_ups.summary_for */
export interface FollowUpSummary {
  overdue: number;
  escalated: number;
  breached: number;
  waiting_on_you: number;
  total: number;
  /** helpdesk.meeting_attention: what the person's meetings ask of them now */
  meetings?: MeetingAttention;
}

export interface MeetingAttention {
  requests: number;
  today: number;
  to_close: number;
  minutes_due: number;
  total: number;
}

export interface MeetingPart {
  key: Exclude<keyof MeetingAttention, "total">;
  label: string;
  danger: boolean;
}

/** "1 meeting request · 2 meetings today · 1 meeting to close · 1 minutes to write",
 * only the non-zero parts. */
export function meetingParts(
  m: MeetingAttention | null | undefined
): MeetingPart[] {
  if (!m) return [];
  const parts: MeetingPart[] = [
    {
      key: "to_close",
      label:
        m.to_close === 1
          ? __("1 meeting to close")
          : __("{0} meetings to close", String(m.to_close)),
      danger: true,
    },
    {
      key: "requests",
      label:
        m.requests === 1
          ? __("1 meeting request to answer")
          : __("{0} meeting requests to answer", String(m.requests)),
      danger: false,
    },
    {
      key: "today",
      label:
        m.today === 1
          ? __("1 meeting today")
          : __("{0} meetings today", String(m.today)),
      danger: false,
    },
    {
      key: "minutes_due",
      label:
        m.minutes_due === 1
          ? __("1 meeting's minutes to write")
          : __("{0} meetings' minutes to write", String(m.minutes_due)),
      danger: false,
    },
  ];
  return parts.filter((p) => m[p.key] > 0);
}

export function escalationLabel(level: number): string {
  if (level >= 3) return __("Escalated to managers");
  if (level === 2) return __("Escalated to head");
  if (level === 1) return __("Escalated to lead");
  return "";
}

export interface SummaryPart {
  key: keyof FollowUpSummary;
  label: string;
  danger: boolean;
}

/** "3 overdue · 1 escalated to your head · 2 waiting on you", only the non-zero parts. */
export function summaryParts(
  s: FollowUpSummary | null | undefined
): SummaryPart[] {
  if (!s) return [];
  const parts: SummaryPart[] = [
    {
      key: "breached",
      label: __("{0} SLA breached", String(s.breached)),
      danger: true,
    },
    {
      key: "overdue",
      label: __("{0} overdue", String(s.overdue)),
      danger: true,
    },
    {
      key: "escalated",
      label: __("{0} escalated to your head", String(s.escalated)),
      danger: true,
    },
    {
      key: "waiting_on_you",
      label: __("{0} waiting on you", String(s.waiting_on_you)),
      danger: false,
    },
  ];
  return parts.filter((p) => s[p.key] > 0);
}

/** helpdesk.escalations.answer_card: why escalated work isn't done, from whose work it is */
export interface EscalationAnswer {
  reason: string;
  note: string;
  until: string;
  by: string;
  /** the promised day has passed */
  missed: boolean;
}

/** helpdesk.follow_ups._row: one item in the managers' Follow-ups section */
export interface FollowUpRow {
  doctype: string;
  name: string;
  title: string;
  level: number;
  days: number;
  /** a path inside /helpdesk */
  link: string;
  owners: { user: string; full_name: string }[];
  /** helpdesk.follow_ups.attention_for only: why it is on the person's list */
  rule?: string;
  rule_label?: string;
  /** false: someone else's work that waits on this person */
  yours?: boolean;
  answer?: EscalationAnswer | null;
}
