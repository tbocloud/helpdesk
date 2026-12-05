import { __ } from "@/translation";

/** A lead's discovery checklists (docs/lead-checklists.md): the shapes the server sends
 * (helpdesk/lead_checklists.py) and what the dialog and the list share. */

export interface ChecklistItem {
  id: string;
  label: string;
  multiline?: boolean;
}

export interface ChecklistColumn {
  id: string;
  label: string;
}

export type ChecklistPart =
  | { kind: "fields" | "checks"; items: ChecklistItem[] }
  | {
      kind: "table";
      id: string;
      columns: ChecklistColumn[];
      /** fixed rows: each one's label is the first column */
      rows: string[];
      /** an open table starts with this many empty rows and takes more */
      blank_rows: number;
      /** each row has a box to tick */
      ticks: boolean;
    };

export type TablePart = Extract<ChecklistPart, { kind: "table" }>;

export interface ChecklistSection {
  id: string;
  title: string;
  intro: string;
  notice: string;
  parts: ChecklistPart[];
}

export interface Check {
  done: boolean;
  notes: string;
  /** the meeting it was ticked in (1 for the first); the server sets it on save */
  round?: number;
}

export type TableRow = { done?: boolean; round?: number } & Record<
  string,
  string | boolean | number | undefined
>;

/** One meeting the checklist was filled in at. */
export interface ChecklistMeeting {
  no: number;
  label: string;
  notes: string;
  meeting?: string | null;
  saved_on: string;
  saved_by_name: string;
}

/** keyed by item id: a field's text, a check, or a table's rows */
export type ChecklistAnswers = Record<string, string | Check | TableRow[]>;

export interface LeadChecklist {
  name: string;
  title: string;
  purpose: string;
  reminder: string;
  /** has its items (a checklist not shared yet has none) */
  ready: boolean;
  sections: ChecklistSection[];
  answers: ChecklistAnswers;
  meetings: ChecklistMeeting[];
  saved_on: string | null;
  ticked: number;
  total?: number;
}

export interface LeadChecklists {
  lead: string;
  lead_name: string;
  lead_type: string | null;
  checklists: LeadChecklist[];
}

/** One row of Leads → Checklists. */
export interface ChecklistRow {
  name: string;
  lead: string;
  lead_name: string;
  lead_type: string | null;
  checklist: string;
  ticked: number;
  total: number;
  meetings: { no: number; label: string }[];
  owner_name: string;
  modified: string;
  modified_by_name: string;
}

// moving a lead to one of these opens its checklist for that meeting: the first always, a
// later one while something is left (starting a meeting with the lead does the same)
export const MEETING_STAGES: Record<string, number> = {
  "First Meeting Completed": 1,
  "Second Meeting Completed": 2,
  "Third Meeting Completed": 3,
};

// the meetings a checklist is carried through (helpdesk/lead_checklists.py)
export const MAX_MEETINGS = 10;

/** "1st meeting", "2nd meeting", … */
export function meetingLabel(no: number) {
  if (no === 1) return __("1st meeting");
  if (no === 2) return __("2nd meeting");
  if (no === 3) return __("3rd meeting");
  return __("Meeting {0}", no);
}

export const MAX_TABLE_ROWS = 30;

/** The PDF of the checklist: for `lead` in full, or one meeting's summary with
 * `meetingNo`; without a lead the blank form to print. */
export function checklistPdfUrl(
  checklist: string,
  lead?: string | null,
  meetingNo?: number
) {
  const params = new URLSearchParams({ checklist });
  if (lead) params.set("lead", lead);
  if (lead && meetingNo) params.set("meeting_no", String(meetingNo));
  return `/api/method/helpdesk.api.lead_checklists.download_lead_checklist?${params}`;
}

/** Every item of the checklist in its shape, filled from what was saved, for the form to bind. */
export function formAnswers(
  checklist: LeadChecklist,
  saved: ChecklistAnswers = {}
): ChecklistAnswers {
  const answers: ChecklistAnswers = {};
  for (const section of checklist.sections) {
    for (const part of section.parts) {
      if (part.kind === "table") {
        answers[part.id] = tableRows(part, saved[part.id] as TableRow[]);
        continue;
      }
      for (const item of part.items) {
        const value = saved[item.id];
        answers[item.id] =
          part.kind === "checks"
            ? {
                done: !!(value as Check)?.done,
                notes: (value as Check)?.notes ?? "",
                ...((value as Check)?.round
                  ? { round: (value as Check).round }
                  : {}),
              }
            : typeof value === "string"
            ? value
            : "";
      }
    }
  }
  return answers;
}

function tableRows(part: TablePart, saved: TableRow[] | undefined) {
  const given = Array.isArray(saved) ? saved : [];
  const count = part.rows.length || Math.max(part.blank_rows, given.length);
  return Array.from({ length: count }, (_, i) => emptyRow(part, given[i]));
}

/** A table row with every column it stores (a fixed table's first column is its label). */
export function emptyRow(part: TablePart, from: TableRow = {}): TableRow {
  const row: TableRow = {};
  if (part.ticks) row.done = !!from.done;
  if (part.ticks && from.round) row.round = from.round;
  for (const column of storedColumns(part))
    row[column.id] = String(from[column.id] ?? "");
  return row;
}

export function storedColumns(part: TablePart) {
  return part.rows.length ? part.columns.slice(1) : part.columns;
}

/** Ticked boxes out of all of them (checks and the rows of fixed tables with boxes), and
 * how many of them at meeting `meetingNo` (a box ticked and not saved yet counts there). */
export function tickCount(
  checklist: LeadChecklist,
  answers: ChecklistAnswers,
  meetingNo = 0
) {
  let ticked = 0;
  let total = 0;
  let atMeeting = 0;
  for (const section of checklist.sections) {
    for (const part of section.parts) {
      let boxes: { done?: boolean }[] = [];
      if (part.kind === "checks")
        boxes = part.items.map((item) => answers[item.id] as Check);
      else if (part.kind === "table" && part.rows.length && part.ticks)
        boxes = answers[part.id] as TableRow[];
      total += boxes.length;
      const done = boxes.filter((box) => box?.done);
      ticked += done.length;
      atMeeting += done.filter(
        (box) => !(box as Check).round || (box as Check).round === meetingNo
      ).length;
    }
  }
  return { ticked, total, atMeeting };
}

/** The meeting each ticked item was saved as covered in, by item id ("<table>:<row>" for a
 * table row): what the form puts below the items still to go through. */
export function savedRounds(answers: ChecklistAnswers) {
  const rounds: Record<string, number> = {};
  for (const [id, value] of Object.entries(answers)) {
    if (Array.isArray(value))
      value.forEach((row, index) => {
        if (row.done && row.round) rounds[`${id}:${index}`] = row.round;
      });
    else if (typeof value === "object" && value.done && value.round)
      rounds[id] = value.round;
  }
  return rounds;
}
