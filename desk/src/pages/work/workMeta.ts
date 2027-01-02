import type { TaskPullRequest } from "@/pages/tasky/pullRequestMeta";
import { taskStatusMeta, type AssignmentState } from "@/pages/tasky/taskMeta";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";

export interface WorkItem {
  kind: "task" | "ticket";
  name: string;
  title: string;
  status: string;
  priority?: string;
  /** "YYYY-MM-DD" for tasks, a datetime string (SLA resolution) for tickets. */
  deadline: string | null;
  is_key: boolean;
  is_overdue: boolean;
  assignees: string[];
  project?: string | null;
  project_name?: string | null;
  hd_ticket?: string | null;
  customer?: string | null;
  /** Set only while a task is On Hold. */
  hold_reason?: string | null;
  hold_note?: string | null;
  hold_by_name?: string | null;
  /** Days since the hold began; null unless the task is On Hold. */
  hold_days?: number | null;
  /** Started tasks (Working, Pending Review, On Hold): when the task entered its
   * current status. */
  status_since?: string | null;
  is_milestone?: boolean;
  /** Times the task's due date was moved later. */
  slip_count?: number;
  /** follow-up ladder level, tasks and tickets (docs/follow-ups.md) */
  escalation_level?: number;
  /** Subject of the task's still-open dependency, if any. */
  waiting_on?: string | null;
  /** Plain-language, already translated reasons the item may slip. */
  risks?: string[];
  /** The task's GitHub pull requests: open ones first, then merged or closed. */
  pull_requests?: TaskPullRequest[];
  /** Set on tasks in Pending Review: whether this user may approve them. */
  can_approve?: boolean;
  /** My Work only: whether this user may plan the task (its project's manager or lead). */
  can_plan?: boolean;
  /** Tasks: who gave it to its assignee. */
  assigned_by?: string | null;
  assigned_by_name?: string | null;
  created_by?: string | null;
  created_by_name?: string | null;
  /** My Work's Assigned by me: the people the assigner gave the task to. */
  given_to?: string[];
  /** My Work, the viewer's own tasks: given to them since they last opened it. */
  assignment_state?: AssignmentState | null;
}

/** Recurring work that is theirs: its next task comes on `next_create_on`. */
export interface UpcomingWork {
  name: string;
  subject: string;
  project: string;
  project_name?: string | null;
  /** in words: "Every week on Monday" */
  schedule: string;
  next_create_on: string;
  next_due_date?: string | null;
  is_key: boolean;
}

export function isAtRisk(item: WorkItem) {
  return !!item.risks?.length;
}

export function isHeldTask(item: WorkItem) {
  return item.kind === "task" && item.status === "On Hold";
}

export interface DeadlineInfo {
  label: string;
  overdue: boolean;
}

function taskDeadline(item: WorkItem): DeadlineInfo {
  const days = dayjs(item.deadline)
    .startOf("day")
    .diff(dayjs().startOf("day"), "day");
  // not yet past its date but worked longer than its estimate (server: is_task_overdue)
  if (item.is_overdue && days >= 0)
    return { label: __("Overdue · past its estimate"), overdue: true };
  if (item.is_overdue || days < 0) {
    const late = Math.max(-days, 1);
    return {
      label:
        late === 1 ? __("1 day overdue") : __("{0} days overdue", String(late)),
      overdue: true,
    };
  }
  if (days === 0) return { label: __("Due today"), overdue: false };
  if (days === 1) return { label: __("Due tomorrow"), overdue: false };
  if (days < 14)
    return { label: __("Due in {0} days", String(days)), overdue: false };
  return {
    label: __("Due {0}", dayjs(item.deadline).format("D MMM")),
    overdue: false,
  };
}

function ticketDeadline(item: WorkItem): DeadlineInfo {
  if (item.is_overdue) return { label: __("SLA breached"), overdue: true };
  const minutes = dayjs(item.deadline).diff(dayjs(), "minute");
  // the SLA clock stops while a ticket is paused, so a past deadline isn't a breach
  if (minutes < 0) return { label: __("SLA paused"), overdue: false };
  if (minutes < 60)
    return {
      label: __("SLA in {0}m", String(Math.max(minutes, 1))),
      overdue: false,
    };
  const hours = Math.floor(minutes / 60);
  if (hours < 48)
    return { label: __("SLA in {0}h", String(hours)), overdue: false };
  return {
    label: __("SLA in {0}d", String(Math.floor(hours / 24))),
    overdue: false,
  };
}

/** Deadline in plain language: "Due tomorrow", "3 days overdue", "SLA in 4h". */
export function deadlineInfo(item: WorkItem): DeadlineInfo {
  if (!item.deadline)
    return item.is_overdue
      ? { label: __("Overdue · past its estimate"), overdue: true }
      : { label: __("No deadline"), overdue: false };
  return item.kind === "ticket" ? ticketDeadline(item) : taskDeadline(item);
}

export interface StatusAge {
  /** "9d", for the row. */
  short: string;
  /** "In progress for 9 days", for screen readers. */
  label: string;
  /** "In progress since Wed 14 Oct", for the tooltip. */
  title: string;
}

/** How long a started task has been in its status, in calendar days. */
export function statusAge(item: WorkItem): StatusAge | null {
  if (item.kind !== "task" || !item.status_since) return null;
  const since = dayjs(item.status_since);
  const days = Math.max(
    dayjs().startOf("day").diff(since.startOf("day"), "day"),
    0
  );
  const status = __(taskStatusMeta(item.status).label);
  return {
    short: `${days}d`,
    label:
      days === 0
        ? __("{0} since today", status)
        : days === 1
        ? __("{0} for 1 day", status)
        : __("{0} for {1} days", status, String(days)),
    title: __("{0} since {1}", status, since.format("ddd D MMM")),
  };
}

export function itemRoute(item: WorkItem) {
  if (item.kind === "ticket")
    return { name: "TicketAgent", params: { ticketId: item.name } };
  if (item.project)
    return { name: "TaskyProject", params: { projectId: item.project } };
  return null;
}

export function itemKey(item: WorkItem) {
  return `${item.kind}:${item.name}`;
}

/** My Work's groups, in the order the page shows them. */
export const DUE_GROUPS = [
  "overdue",
  "today",
  "week",
  "later",
  "on_hold",
  "review",
] as const;
export type DueGroup = typeof DUE_GROUPS[number];

/**
 * Where an open item sits on My Work. Held and in-review tasks wait on someone,
 * so they leave the date groups; "week" is the next 7 days, as on the Team page.
 */
export function dueGroup(item: WorkItem): DueGroup {
  if (isHeldTask(item)) return "on_hold";
  if (item.kind === "task" && item.status === "Pending Review") return "review";
  if (item.is_overdue) return "overdue";
  if (!item.deadline) return "later";
  const days = dayjs(item.deadline)
    .startOf("day")
    .diff(dayjs().startOf("day"), "day");
  // a ticket past its SLA but not overdue is paused, waiting on the customer
  if (days < 0) return "later";
  if (days === 0) return "today";
  return days <= 7 ? "week" : "later";
}
