export type SortMode = "Off" | "Try" | "On";

/** One row of Sort new mail (HD Sorted Mailbox). */
export interface SortedMailbox {
  email_account: string;
  mode: SortMode;
}

/** An Email Account whose new mail opens tickets. */
export interface Mailbox {
  name: string;
  email_id: string;
}

export type LogAction = "Ignored" | "Grouped" | "Resolved" | "Tried";

/** A line of the intake log (HD Intake Log). */
export interface LogEntry {
  name: string;
  action: LogAction;
  rule: string;
  sender: string;
  subject: string;
  ticket: string | null;
  creation: string;
  reason: string | null;
  mail_text: string;
  /** The AI ignored it and it is kept whole: it can still be made a ticket. */
  can_open: boolean;
}
