/** A task's expected time and why it takes longer (docs/task-time.md). */
import { __ } from "@/translation";

export interface TimeQuestion {
  name: string;
  task: string;
  subject: string;
  project: string | null;
  project_name: string | null;
  expected: number;
  taken: number;
  over: number;
  /** where the hub's own expectation comes from; none when it is the task's estimate */
  basis: string | null;
}

export interface TimeAnswer {
  name: string;
  by: string;
  reason: string;
  note: string | null;
  expected_hours: number;
  taken_hours: number;
  proposed_hours: number;
  agreed_by: string | null;
  can_agree: boolean;
}

export interface TaskTime {
  expected: number;
  /** someone gave the estimate; else the hub works it out */
  estimated: boolean;
  taken: number;
  basis: string | null;
  answers: TimeAnswer[];
}

export const TOO_SHORT = "The expected time is too short";
export const LEFT_RUNNING = "I left the timer running";
export const NO_AI_YET = "I haven't used Claude for it yet";

/** HD Task Time Warning's reasons */
export const TIME_REASONS = [
  "I'm stuck on something",
  "The client changed what they want",
  "More work than it looked",
  LEFT_RUNNING,
  NO_AI_YET,
  TOO_SHORT,
  "Other",
];

/** what helps, said as soon as the reason is chosen */
export const REASON_HINTS: Record<string, string> = {
  "I'm stuck on something": __(
    "Ask for help hands a teammate the part you're stuck on."
  ),
  [LEFT_RUNNING]: __("Correct the hours when you complete the task."),
  [NO_AI_YET]: __(
    "Give it the task's text and what you have so far; a first draft often takes minutes."
  ),
  [TOO_SHORT]: __("The project's lead or manager is asked to agree it."),
};
