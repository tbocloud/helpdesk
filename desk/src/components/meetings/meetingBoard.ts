import { __ } from "@/translation";
import { call, dayjs } from "frappe-ui";

// what the Meetings page and its dialogs share (docs/meetings.md)

export type MeetingStatus =
  | "Scheduled"
  | "In Progress"
  | "Completed"
  | "Cancelled";
export type MeetingRole = "Assigned" | "Requested";

export interface MeetingPerson {
  email: string;
  full_name: string;
  role: MeetingRole;
  /** a requested person's answer: Accepted (approved), Declined (rejected) or No reply */
  response: string | null;
  /** a Meetings Admin approved or rejected for them */
  answered_by_admin: boolean;
  image: string | null;
  /** the organizer let them view the minutes (the people in the meeting see them anyway) */
  can_view_minutes: boolean;
}

export interface MeetingRow {
  name: string;
  /** set for a meeting about a ticket or task */
  reference_doctype?: string | null;
  subject: string;
  meeting_type: string | null;
  starts_on: string;
  ends_on: string;
  status: MeetingStatus;
  client: string | null;
  scheduled_by: string | null;
  organizer_name: string | null;
  join_url: string | null;
  attendees: MeetingPerson[];
  has_minutes: boolean;
  /** held, running or past its start, and no minutes yet: shown in red */
  needs_minutes: boolean;
  /** a Teams meeting's MOM drafted by AI from its transcript, waiting to be checked and saved */
  ai_minutes_ready: boolean;
  /** the requested people who haven't approved or rejected: it can't start till they do */
  waiting_for: string[];
  /** views and downloads its minutes: whoever writes them, the people in it, and the people let in */
  can_see_minutes: boolean;
  /** whoever scheduled it, and Meetings Admins: write the minutes, say who views them */
  can_write_minutes: boolean;
  my_role: MeetingRole | null;
  my_response: string | null;
  can_manage: boolean;
  /** before it starts or while it runs; never once completed */
  can_cancel: boolean;
  /** whoever scheduled it, before it starts; a Meetings Admin, any meeting */
  can_delete: boolean;
  can_start: boolean;
}

export interface MeetingLink {
  name: string;
  subject: string;
  starts_on: string;
  status: MeetingStatus;
}

export interface MeetingDetail extends MeetingRow {
  agenda: string | null;
  customer: string | null;
  lead: string | null;
  /** which meeting with its lead this is, 1 for the first (docs/lead-checklists.md) */
  lead_meeting_no: number | null;
  /** the lead's discovery checklists are saved with every box ticked */
  lead_checklist_complete: boolean;
  started_at: string | null;
  completed_at: string | null;
  cancel_reason: string | null;
  reference_doctype: string | null;
  reference_name: string | null;
  parent: MeetingLink | null;
  follow_ups: MeetingLink[];
  /** the link is Teams' (Outlook keeps it); otherwise it is the one typed in */
  is_teams: boolean;
  /** a Meetings Admin, while it is scheduled: approves or rejects for whoever hasn't */
  can_answer_for_others: boolean;
  /** for whoever writes the minutes: when the AI drafted them, or why it couldn't */
  ai_minutes_note: string | null;
}

/** the status as a label and its tone; colour only beside the words */
export function statusBadge(status: MeetingStatus) {
  return {
    Scheduled: { label: __("Scheduled"), tone: "neutral" },
    "In Progress": { label: __("In progress"), tone: "info" },
    Completed: { label: __("Completed"), tone: "success" },
    Cancelled: { label: __("Cancelled"), tone: "neutral" },
  }[status] as { label: string; tone: "neutral" | "info" | "success" };
}

export const BADGE_CLASSES = {
  neutral: "bg-surface-gray-2 text-ink-gray-7",
  info: "bg-info-soft text-info",
  success: "bg-success-soft text-success",
  warning: "bg-warning-soft text-warning",
  danger: "bg-danger-soft text-danger",
};

/** Whether a person is coming, as a colour: assigned or a request accepted is green, a
 * request still waiting yellow, a request declined red (the owner's ask, 2026-11-30). */
export function personTone(
  person: MeetingPerson
): "success" | "warning" | "danger" {
  if (person.role !== "Requested" || person.response === "Accepted")
    return "success";
  return person.response === "Declined" ? "danger" : "warning";
}

export function timeRange(m: { starts_on: string; ends_on: string }) {
  return `${dayjs(m.starts_on).format("HH:mm")}–${dayjs(m.ends_on).format(
    "HH:mm"
  )}`;
}

export function dayLabel(date: string) {
  return dayjs(date).format("ddd D MMM YYYY");
}

/** a requested person's answer, in words; "as admin" when a Meetings Admin gave it */
export function responseLabel(person: MeetingPerson) {
  if (person.role !== "Requested") return "";
  if (person.response === "Accepted")
    return person.answered_by_admin ? __("Approved as admin") : __("Approved");
  if (person.response === "Declined")
    return person.answered_by_admin ? __("Rejected as admin") : __("Rejected");
  return __("Waiting for approval");
}

/** a requested person who has neither approved nor rejected */
export function isUnanswered(person: MeetingPerson) {
  return (
    person.role === "Requested" &&
    person.response !== "Accepted" &&
    person.response !== "Declined"
  );
}

/** in the meeting, so they see its minutes: assigned, or requested and approved */
export function isAttending(person: MeetingPerson) {
  return person.role !== "Requested" || person.response === "Accepted";
}

/** the organizer changes a team meeting (not one about a ticket or task) until it starts */
export function canEdit(
  m: Pick<MeetingRow, "status" | "can_manage"> & {
    reference_doctype?: string | null;
  }
) {
  return m.status === "Scheduled" && m.can_manage && !m.reference_doctype;
}

export function needsMyReply(m: MeetingRow) {
  return (
    m.status === "Scheduled" &&
    m.my_role === "Requested" &&
    m.my_response !== "Accepted" &&
    m.my_response !== "Declined"
  );
}

/** the minutes PDF: `view` opens it in the browser, else it downloads */
export function minutesUrl(meeting: string, view: boolean) {
  const params = new URLSearchParams({ meeting, view: view ? "1" : "0" });
  return `/api/method/helpdesk.api.meetings.download_minutes?${params}`;
}

export function download(meeting: string) {
  window.location.href = minutesUrl(meeting, false);
}

/** start_meeting, stop_meeting, respond_to_meeting or respond_as_admin: answers with the meeting's details */
export function meetingAction(method: string, params: object) {
  return call(
    `helpdesk.api.meetings.${method}`,
    params
  ) as Promise<MeetingDetail>;
}
