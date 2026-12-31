/** Overtime sheets (docs/overtime.md). */
import type { Tone } from "@/components/tone";

export type OvertimeStatus =
  | "Waiting"
  | "Approved"
  | "Partly approved"
  | "Declined"
  | "Withdrawn";

export interface OvertimeTask {
  row: string;
  task: string;
  subject: string;
  project_name: string | null;
  expected: number;
  taken: number;
  hours: number;
  approved_hours: number;
  work_done: string;
}

export interface OvertimeSheet {
  name: string;
  user: string;
  full_name: string;
  date: string;
  from_time: string;
  to_time: string;
  status: OvertimeStatus;
  hours: number;
  approved_hours: number;
  normal_hours: number;
  reason: string;
  tasks: OvertimeTask[];
  /** the hub's suggestion, only for whoever decides */
  verdict: "Fair" | "Mostly fair" | "Check" | null;
  verdict_note: string | null;
  points: { mark: "fair" | "check" | "note"; text: string }[];
  decided_by: string | null;
  decision_note: string | null;
  can_decide: boolean;
  can_withdraw: boolean;
}

export const STATUS_TONES: Record<OvertimeStatus, Tone> = {
  Waiting: "warning",
  Approved: "success",
  "Partly approved": "success",
  Declined: "danger",
  Withdrawn: "neutral",
};

export const VERDICT_TONES: Record<string, Tone> = {
  Fair: "success",
  "Mostly fair": "success",
  Check: "warning",
};
