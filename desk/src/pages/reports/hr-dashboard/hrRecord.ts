/**
 * A HR record's own page (docs/hr-dashboard.md, "A record's own page"): the record as TBO
 * Smart's get_hr_doc lays it out, the desk form's conditions, and how its values read.
 */
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import type { RouteLocationRaw } from "vue-router";

/** A field of a record or of a table's rows, as TBO Smart's get_hr_doc describes it. */
export type RecordField = {
  fieldname: string;
  label: string | null;
  fieldtype: string;
  options: string | null;
  reqd: number;
  read_only: number;
  allow_on_submit: number;
  depends_on: string | null;
  mandatory_depends_on: string | null;
  read_only_depends_on: string | null;
  fetch_from: string | null;
  fetch_if_empty: number;
  description: string | null;
  in_list_view: number;
  bold: number;
  can_create: boolean;
  /** {field: value or {field: a field of this record}} the linked record must have */
  link_filters: Record<string, unknown> | null;
  /** a table row's field: what a new row starts with */
  default?: unknown;
};

export type RecordSection = {
  label: string | null;
  collapsible: number;
  depends_on: string | null;
  columns: RecordField[][];
};

export type RecordTab = {
  label: string;
  depends_on: string | null;
  sections: RecordSection[];
};

export type Doc = Record<string, any>;

export type RecordAnswer = {
  doctype: string;
  doc: Doc;
  tabs: RecordTab[];
  /** each table's row fields, by row doctype */
  children: Record<string, RecordField[]>;
  submittable: boolean;
  named_by_hand: boolean;
  title_field: string | null;
  permissions: {
    save: boolean;
    submit: boolean;
    update: boolean;
    cancel: boolean;
    amend: boolean;
    delete: boolean;
  };
  workflow: { state: string | null; actions: string[] } | null;
  /** the desk form's buttons open now (a payroll entry's Get Employees) */
  methods: { method: string; label: string }[];
  /** what HRMS said as a button ran */
  message?: string | null;
  erp_url: string;
  deleted?: boolean;
};

/** What deleting an applicant or an opening takes with it (TBO Smart's get_hr_delete_plan). */
export type DeletePlan = {
  title: string;
  groups: { doctype: string; rows: { name: string; label: string }[] }[];
  /** why nothing can be deleted: someone was hired, or it is too much at once */
  blocked: string | null;
  key: string;
};

export const TABLE_TYPES = new Set(["Table", "Table MultiSelect"]);
export const WIDE_TYPES = new Set([
  "Small Text",
  "Text",
  "Long Text",
  "Text Editor",
  "HTML Editor",
  "Markdown Editor",
  "Code",
  "JSON",
]);
export const NUMBER_TYPES = new Set(["Int", "Float", "Currency", "Percent"]);
export const ATTACH_TYPES = new Set(["Attach", "Attach Image"]);

/** The desk's own Vue components that the hub draws its own version of; others don't show. */
const COMPONENTS = new Set(["hrms.employee_profile"]);

/** A Job Offer the applicant accepted, or HR marked so. */
export function isAccepted(offer: Doc) {
  return Number(offer.docstatus) === 1 && offer.status === "Accepted";
}

/** The record page's route: `name` "new" for a record not saved yet. */
export function recordRoute(
  doctype: string,
  name: string,
  query?: Record<string, string>
): RouteLocationRaw {
  return { name: "HrRecord", params: { doctype, name }, query };
}

/**
 * A Job Opening's page on the public careers site, or null while visitors can't see it: the
 * rule of `published_openings` (docs/careers-site.md), over the record as last saved.
 */
export function careersUrl({ doctype, doc }: RecordAnswer): string | null {
  const shown =
    doctype === "Job Opening" &&
    !doc.__islocal &&
    doc.status === "Open" &&
    !!Number(doc.publish) &&
    (!doc.closes_on || !dayjs(doc.closes_on).isBefore(dayjs(), "day"));
  return shown
    ? `${window.location.origin}/careers/${encodeURIComponent(doc.name)}`
    : null;
}

/** A file's own name, from its address on the ERP site. */
export function fileNameOf(url: string) {
  return decodeURIComponent(url.split("/").pop() ?? "");
}

/** A record's file, from the ERP site, for those who may read it there. */
export function fileLink(url: string, filename = fileNameOf(url)) {
  return `/api/method/helpdesk.api.hr_actions.hr_file?${new URLSearchParams({
    file_url: url,
    filename,
  })}`;
}

/** The records from an application to a job offer, whose pages lead to each other. */
export const HIRING_DOCTYPES = new Set([
  "Job Applicant",
  "Interview",
  "Job Offer",
]);

/** An applicant's interview, as get_applicant_hiring gives it. */
export type ApplicantInterview = {
  name: string;
  round: string;
  status: string;
  scheduled_on: string;
  from_time: string | null;
};

/** When an interview is: what scheduling asks and rescheduling changes. */
export const INTERVIEW_TIMES = ["scheduled_on", "from_time", "to_time"];

/**
 * How it is held: online with a link, or offline at a place. TBO Smart's own fields on the
 * Interview; an ERP site on an older TBO Smart hasn't them, and nothing asks for them.
 */
export const INTERVIEW_PLACE = [
  "tbo_interview_mode",
  "tbo_meeting_link",
  "tbo_interview_place",
];

/** Why an interview's times can't stand, or "" when they can (or aren't both set). */
export function timesProblem(from: unknown, to: unknown) {
  const minutes = (time: unknown) => {
    const [hours, mins] = String(time).split(":").map(Number);
    return hours * 60 + mins;
  };
  if (isEmpty(from) || isEmpty(to) || minutes(to) > minutes(from)) return "";
  return __("The interview must end after it starts.");
}

const compiled = new Map<string, Function>();

/**
 * Whether a desk condition holds: "eval:<expression>" evaluated over `doc` (and a row's
 * `parent`) as the desk's form evaluates it, else a field that must have a value. The
 * expressions come from the ERP site's own doctypes, as on the desk; one that can't be
 * evaluated here (it reads something only the desk has) shows the field.
 */
export function holds(
  condition: string | null,
  doc: Doc,
  parent?: Doc
): boolean {
  if (!condition) return true;
  const expression = condition.trim();
  if (!expression.startsWith("eval:")) {
    const value = doc[expression] ?? parent?.[expression];
    return Array.isArray(value) ? value.length > 0 : !!value;
  }
  try {
    let run = compiled.get(expression);
    if (!run) {
      run = new Function(
        "doc",
        "parent",
        "frappe",
        "in_list",
        `return (${expression.slice(5)});`
      );
      compiled.set(expression, run);
    }
    return !!run(doc, parent ?? doc, deskGlobals(), inList);
  } catch {
    return true;
  }
}

function inList(list: unknown[], item: unknown) {
  return Array.isArray(list) && list.includes(item);
}

/**
 * The desk's globals a condition may read that the hub knows: the user. Their roles on the
 * ERP site aren't known here, so a condition on them can't be evaluated and shows the field.
 */
function deskGlobals() {
  return { session: { user: useAuthStore().userId } };
}

export function isEmpty(value: unknown) {
  return (
    value == null ||
    value === "" ||
    (Array.isArray(value) && value.length === 0)
  );
}

/**
 * Fields of the ERP site's own jobs page that the hub has no use for: a Job Opening's web form
 * route and its count of applications, as people apply on the hub's careers site
 * (docs/careers-site.md).
 */
const UNUSED_FIELDS = new Set([
  "job_application_route",
  "publish_applications_received",
]);

/** Whether a field shows: the hub uses it, can draw it and its own condition holds. */
export function isShown(field: RecordField, doc: Doc, parent?: Doc) {
  if (UNUSED_FIELDS.has(field.fieldname)) return false;
  if (
    field.fieldtype === "Vue Component" &&
    !COMPONENTS.has(field.options ?? "")
  )
    return false;
  return holds(field.depends_on, doc, parent);
}

/** Whether a section is only the hub's own drawing (an employee's profile), in its own cards. */
export function drawsOwnCards(section: RecordSection, doc: Doc) {
  const shown = section.columns.flat().filter((f) => isShown(f, doc));
  return (
    shown.length > 0 && shown.every((f) => f.fieldtype === "Vue Component")
  );
}

/** Whether a field must have a value: required, or its mandatory condition holds. */
export function isRequired(field: RecordField, doc: Doc, parent?: Doc) {
  return (
    !!field.reqd ||
    (!!field.mandatory_depends_on &&
      holds(field.mandatory_depends_on, doc, parent))
  );
}

/**
 * Whether a field can be changed: never once cancelled, and once submitted only where it
 * is allowed on submit; not when read-only, its read-only condition holds, or it is copied
 * from a linked record (fetch_from), which the ERP site does again on every save.
 */
export function isLocked(
  field: RecordField,
  doc: Doc,
  docstatus: number,
  parent?: Doc
) {
  if (field.read_only || docstatus === 2) return true;
  if (docstatus === 1 && !field.allow_on_submit) return true;
  const link = field.fetch_from?.split(".")[0];
  if (link && !field.fetch_if_empty && !isEmpty(doc[link])) return true;
  return (
    !!field.read_only_depends_on &&
    holds(field.read_only_depends_on, doc, parent)
  );
}

/**
 * The labels of the fields still to fill before the record is saved: required ones that
 * show and can be changed, and each table row's (as "Expenses row 2: Amount").
 */
export function missingFields(answer: RecordAnswer, doc: Doc): string[] {
  const docstatus = Number(doc.docstatus ?? 0);
  const out: string[] = [];
  for (const tab of answer.tabs) {
    if (!holds(tab.depends_on, doc)) continue;
    for (const section of tab.sections) {
      if (!holds(section.depends_on, doc)) continue;
      for (const field of section.columns.flat()) {
        if (!isShown(field, doc) || isLocked(field, doc, docstatus)) continue;
        const label = field.label ?? field.fieldname;
        if (TABLE_TYPES.has(field.fieldtype)) {
          const rows: Doc[] = doc[field.fieldname] ?? [];
          if (isRequired(field, doc) && !rows.length) out.push(label);
          const rowFields = answer.children[field.options ?? ""] ?? [];
          rows.forEach((row, i) => {
            for (const f of rowFields) {
              if (
                f.fieldtype !== "Check" &&
                isShown(f, row, doc) &&
                !isLocked(f, row, docstatus, doc) &&
                isRequired(f, row, doc) &&
                isEmpty(row[f.fieldname])
              )
                out.push(
                  __("{0} row {1}: {2}", label, String(i + 1), f.label ?? "")
                );
            }
          });
        } else if (
          field.fieldtype !== "Check" &&
          isRequired(field, doc) &&
          isEmpty(doc[field.fieldname])
        )
          out.push(label);
      }
    }
  }
  if (answer.named_by_hand && isEmpty(doc.__newname))
    out.unshift(__("{0} name", answer.doctype));
  return out;
}

/** How times of day read and are typed: "2:30 PM". */
export const TIME_FORMAT = "h:mm A";

/** A Time value ("14:30:00", or "9:00:00" for an early hour) as "2:30 PM". */
export function timeText(value: string) {
  const [hours, minutes] = value.split(":").map(Number);
  return dayjs().hour(hours).minute(minutes).format(TIME_FORMAT);
}

/** A value as the page reads it when it can't be changed. */
export function valueText(field: RecordField, value: unknown): string {
  if (field.fieldtype === "Check") return value ? __("Yes") : __("No");
  if (isEmpty(value)) return "—";
  switch (field.fieldtype) {
    case "Date":
      return dayjs(value as string).format("D MMM YYYY");
    case "Datetime":
      return dayjs(value as string).format("D MMM YYYY, HH:mm");
    case "Time":
      return timeText(String(value));
    case "Currency":
    case "Float":
      return Number(value).toLocaleString(undefined, {
        maximumFractionDigits: 2,
      });
    case "Percent":
      return `${Number(value).toLocaleString()}%`;
    case "Rating":
      return `${Math.round(Number(value) * Number(field.options || 5))} / ${
        field.options || 5
      }`;
    case "Duration":
      return durationText(Number(value));
  }
  return String(value);
}

function durationText(seconds: number) {
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return (
    [
      days && __("{0}d", String(days)),
      hours && __("{0}h", String(hours)),
      minutes && __("{0}m", String(minutes)),
    ]
      .filter(Boolean)
      .join(" ") || __("0m")
  );
}

/** The record's state as the desk shows it: its workflow's, else draft, submitted, cancelled. */
export function stateOf(answer: RecordAnswer, doc: Doc) {
  if (doc.__islocal) return { label: __("Not saved"), theme: "gray" as const };
  if (answer.workflow?.state)
    return { label: answer.workflow.state, theme: "blue" as const };
  const docstatus = Number(doc.docstatus ?? 0);
  if (docstatus === 2) return { label: __("Cancelled"), theme: "red" as const };
  if (docstatus === 1)
    return { label: __("Submitted"), theme: "blue" as const };
  return answer.submittable
    ? { label: __("Draft"), theme: "orange" as const }
    : null;
}

/** A table row's own key, kept off the row so it isn't sent to the ERP site. */
const rowKeys = new WeakMap<object, number>();
let lastKey = 0;
export function rowKey(row: object) {
  if (!rowKeys.has(row)) rowKeys.set(row, ++lastKey);
  return rowKeys.get(row)!;
}

/** A new row of a table, with what the desk's grid starts it with. */
export function newRow(fields: RecordField[]): Doc {
  return Object.fromEntries(
    fields
      .filter((f) => !TABLE_TYPES.has(f.fieldtype))
      .map((f) => [
        f.fieldname,
        f.default ?? (f.fieldtype === "Check" ? 0 : null),
      ])
  );
}

/** A Link field's filters with the record's values put in: none for one not chosen yet. */
export function linkFilters(field: RecordField, doc: Doc) {
  if (!field.link_filters) return null;
  const out: Record<string, unknown> = {};
  for (const [key, want] of Object.entries(field.link_filters)) {
    const value =
      want && typeof want === "object" && "field" in want
        ? doc[(want as { field: string }).field]
        : want;
    if (!isEmpty(value)) out[key] = value;
  }
  return out;
}
