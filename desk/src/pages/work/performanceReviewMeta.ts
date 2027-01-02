import type { Tone } from "@/components/tone";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";

/** helpdesk.performance_review: the states of a week */
export type ReviewState =
  | "Good"
  | "Watch"
  | "Weak"
  | "Too few records"
  | "No work given"
  | "Away";

export type PartKey = "finished" | "on_time" | "pace" | "hours" | "quality";

export interface ReviewNumbers {
  score: number | null;
  state: ReviewState;
  parts: Record<PartKey, number | null>;
  done: number;
  tasks: number;
  tickets: number;
  posts: number;
  sales: number;
  late: number;
  on_time: number;
  dated: number;
  pace: number | null;
  team_pace: number | null;
  over: number;
  timed: number;
  expected: number;
  taken: number;
  hours_available: number;
  hours_recorded: number;
  hours_missing: number;
  needs_hours: boolean;
  quality: number | null;
  sent_back: number;
  open: number;
}

export interface ReviewPerson extends ReviewNumbers {
  user: string;
  name: string;
  image: string | null;
  designation: string | null;
  department: string | null;
  weak_weeks: number;
  answer_kind: string | null;
  decision: string | null;
  still: number;
  held: number;
  empty_days: number;
}

export interface HeldUpProject {
  project: string;
  project_name: string;
  late: number;
  still: number;
  end_date: string | null;
  people: string[];
}

/** helpdesk.api.performance_review.get_reviews */
export interface ReviewPage {
  week_start: string;
  week_end: string;
  this_week: string;
  kept: boolean;
  sees_team: boolean;
  enabled: boolean;
  people: ReviewPerson[];
  projects: HeldUpProject[];
}

export interface ReviewTask {
  task: string;
  subject: string;
  project_name?: string | null;
  days?: number;
  reason?: string | null;
  note?: string | null;
  expected?: number;
  taken?: number;
  outside?: boolean;
}

/** helpdesk.api.performance_review.get_person */
export interface PersonReview {
  user: string;
  name: string;
  week_start: string;
  week_end: string;
  figures:
    | (ReviewNumbers & {
        empty_days: string[];
        overtime: number;
        late_tasks: ReviewTask[];
        still_tasks: ReviewTask[];
        held_tasks: ReviewTask[];
        slow_tasks: ReviewTask[];
      })
    | null;
  reading: { summary: string; cause: string; do: string[]; ai: boolean } | null;
  review: {
    name: string;
    weak_weeks: number;
    answer_kind: string | null;
    answer: string | null;
    decision: string | null;
    decision_note: string | null;
    decided_by: string | null;
  } | null;
  history: {
    week_start: string;
    score: number | null;
    state: ReviewState;
    decision: string | null;
  }[];
  is_me: boolean;
  can_decide: boolean;
  weights: Record<PartKey, number>;
}

export const STATES: Record<ReviewState, { label: string; tone: Tone }> = {
  Good: { label: __("Good"), tone: "success" },
  Watch: { label: __("Watch"), tone: "warning" },
  Weak: { label: __("Weak"), tone: "danger" },
  "Too few records": { label: __("Too few records"), tone: "danger" },
  "No work given": { label: __("No work given"), tone: "neutral" },
  Away: { label: __("Away"), tone: "neutral" },
};

export const PARTS: { key: PartKey; label: string; about: string }[] = [
  {
    key: "finished",
    label: __("Finished"),
    about: __("Work done beside work that is late now"),
  },
  {
    key: "on_time",
    label: __("On time"),
    about: __(
      "Tasks and posts by their date, tickets within their agreed time"
    ),
  },
  {
    key: "pace",
    label: __("Time taken"),
    about: __(
      "Hours taken beside the hours the work should take with AI tools, and beside the team's own pace"
    ),
  },
  {
    key: "hours",
    label: __("Hours recorded"),
    about: __("Timesheets and meetings beside the working hours, less leave"),
  },
  {
    key: "quality",
    label: __("Quality"),
    about: __("The lead's ratings, work sent back or reopened"),
  },
];

export const DECISIONS: { value: string; label: string }[] = [
  { value: "Talk planned", label: __("Plan a talk") },
  { value: "Blocker being removed", label: __("Remove the blocker") },
  { value: "Training given", label: __("Give training") },
  { value: "Counted as fair", label: __("Count as fair") },
];

export function partTone(value: number | null): Tone {
  if (value === null) return "neutral";
  return value >= 70 ? "success" : value >= 50 ? "warning" : "danger";
}

/** What a measure says in figures, e.g. "6 of 9" or "2.1× plan". */
export function partText(p: ReviewNumbers, key: PartKey): string {
  if (key === "finished")
    return p.done || p.late ? __("{0} done, {1} late", p.done, p.late) : "–";
  if (key === "on_time")
    return p.dated ? __("{0} of {1}", p.on_time, p.dated) : "–";
  if (key === "pace") return p.pace ? __("{0}× plan", p.pace) : "–";
  if (key === "hours")
    return p.needs_hours && p.hours_available
      ? __("{0} of {1} h", p.hours_recorded, p.hours_available)
      : "–";
  return p.parts.quality === null ? __("Not rated") : `${p.parts.quality}%`;
}

export function hoursText(hours: number): string {
  const minutes = Math.round(hours * 60);
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (!h) return __("{0} min", m);
  return m ? __("{0} h {1} min", h, m) : __("{0} h", h);
}

export function weekText(start: string, end: string): string {
  const [a, b] = [dayjs(start), dayjs(end)];
  return `${a.format(a.month() === b.month() ? "D" : "D MMM")} – ${b.format(
    "D MMM YYYY"
  )}`;
}
