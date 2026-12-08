import { __ } from "@/translation";

/** A lead's discovery checklists (docs/lead-checklists.md): the shapes the server sends
 * (helpdesk/lead_checklists.py) and what the dialog and the list share. */

export interface ChecklistItem {
  id: string;
  label: string;
  multiline?: boolean;
  /** a Yes / No question: what to ask for on a Yes (a link, say), if anything */
  detail?: string;
  /** a Yes / No question: a file to attach on a Yes (the brochure), if any */
  attach?: string;
}

export interface ChecklistColumn {
  id: string;
  label: string;
  /** shown below the others (notes, say) */
  wide?: boolean;
}

export type ChecklistPart =
  | { kind: "fields" | "yesno"; items: ChecklistItem[] }
  | {
      kind: "picks";
      /** each box ticked has notes */
      notes: boolean;
      items: ChecklistItem[];
    }
  | {
      kind: "checks";
      /** where the rows the salesperson adds are kept: `AddedRow[]` */
      id: string;
      items: ChecklistItem[];
    }
  | {
      kind: "table";
      id: string;
      columns: ChecklistColumn[];
      /** fixed rows: each one's label is the first column */
      rows: string[];
      /** the empty rows of an open table on the printed blank form */
      blank_rows: number;
      /** each row is tracked as covered, and in which meeting */
      ticks: boolean;
    };

export type TablePart = Extract<ChecklistPart, { kind: "table" }>;
export type ChecksPart = Extract<ChecklistPart, { kind: "checks" }>;

export interface ChecklistSection {
  id: string;
  title: string;
  intro: string;
  notice: string;
  parts: ChecklistPart[];
}

/** `done` (covered) once its notes are written: the server sets it, and `round`, on save */
export interface Check {
  done: boolean;
  notes: string;
  /** the meeting it was covered in (1 for the first) */
  round?: number;
}

/** A box to tick (`picks`): `round` is the meeting it was ticked in */
export interface Pick {
  done: boolean;
  /** with the part's `notes`, while ticked */
  notes?: string;
  round?: number;
}

/** A Yes / No question's answer: `done` once answered (the server sets it, and `round`) */
export interface YesNo {
  done: boolean;
  answer: "Yes" | "No" | "";
  /** asked for on a Yes */
  detail: string;
  /** the File attached on a Yes (its name); the server fills in its link and file name */
  file?: string;
  file_url?: string;
  file_name?: string;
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

/** keyed by item id: a field's text, a check, or the rows of a table or added to checks */
export type ChecklistAnswers = Record<
  string,
  string | Check | Pick | YesNo | TableRow[]
>;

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
      if (part.kind === "checks")
        answers[part.id] = savedRows(saved[part.id]).map((row) =>
          addedRow(row)
        );
      for (const item of part.items) {
        const value = saved[item.id];
        if (part.kind === "picks") {
          answers[item.id] = {
            done: !!(value as Pick)?.done,
            ...(part.notes ? { notes: (value as Pick)?.notes ?? "" } : {}),
            ...((value as Pick)?.round ? { round: (value as Pick).round } : {}),
          };
          continue;
        }
        if (part.kind === "yesno") {
          const said = (value as YesNo)?.answer;
          answers[item.id] = {
            done: !!(value as YesNo)?.done,
            answer: said === "Yes" || said === "No" ? said : "",
            detail: (value as YesNo)?.detail ?? "",
            ...(item.attach
              ? {
                  file: (value as YesNo)?.file ?? "",
                  file_url: (value as YesNo)?.file_url ?? "",
                  file_name: (value as YesNo)?.file_name ?? "",
                }
              : {}),
            ...((value as YesNo)?.round
              ? { round: (value as YesNo).round }
              : {}),
          };
          continue;
        }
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

function savedRows(saved: ChecklistAnswers[string] | undefined) {
  return Array.isArray(saved) ? saved : [];
}

/** A fixed table's rows, or an open one's saved rows (one empty row to start with). */
function tableRows(part: TablePart, saved: TableRow[] | undefined) {
  const given = savedRows(saved);
  const count = part.rows.length || Math.max(1, given.length);
  return Array.from({ length: count }, (_, i) => emptyRow(part, given[i]));
}

/** A row added to a list of checks: a topic and its notes. */
export function addedRow(from: TableRow = {}): TableRow {
  return {
    ...(from.done ? { done: true } : {}),
    ...(from.done && from.round ? { round: from.round } : {}),
    topic: String(from.topic ?? ""),
    notes: String(from.notes ?? ""),
  };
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

/** Whether a box is ticked, or something is written in a check (its notes), a table row
 * (any column) or a Yes / No question (answered). */
export function isCovered(answer: Check | Pick | YesNo | TableRow | undefined) {
  const content = Object.entries(answer ?? {}).filter(
    ([key]) => key !== "done" && key !== "round"
  );
  if (!content.length) return !!answer?.done;
  return content.some(([, value]) => String(value ?? "").trim() !== "");
}

/** The tracked answers of one part: a list's checks (not the rows added), or a fixed table's
 * tracked rows. */
export function trackedAnswers(
  part: ChecklistPart,
  answers: ChecklistAnswers
): (Check | Pick | YesNo | TableRow)[] {
  // a box counts by its tick, not its notes
  if (part.kind === "picks")
    return part.items.map((item) => {
      const { done, round } = answers[item.id] as Pick;
      return { done, round };
    });
  if (part.kind === "checks" || part.kind === "yesno")
    return part.items.map((item) => answers[item.id] as Check | YesNo);
  if (part.kind === "table" && part.rows.length && part.ticks)
    return answers[part.id] as TableRow[];
  return [];
}

/** Items written in out of all the tracked ones (checks and tracked fixed rows), and how
 * many of them at meeting `meetingNo` (one written in and not saved yet counts there). */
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
      const boxes = trackedAnswers(part, answers);
      total += boxes.length;
      const done = boxes.filter(isCovered);
      ticked += done.length;
      atMeeting += done.filter(
        (box) => !box.round || box.round === meetingNo
      ).length;
    }
  }
  return { ticked, total, atMeeting };
}

/** The meeting each item was saved as covered in, by item id ("<list>:<row>" for a table
 * row or an added row): what the form puts below the items still to go through. */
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
