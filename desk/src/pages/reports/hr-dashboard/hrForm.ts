/** A field of an HR form, as TBO Smart's get_hr_form describes it. */
export type FormField = {
  fieldname: string;
  label: string;
  fieldtype: string;
  options: string | null;
  reqd: number;
  default: string | null;
  description: string | null;
  /** a Link field whose record may be made on the spot */
  can_create?: boolean;
  /** {field: value or {field: a field of this form}} the linked record must have */
  link_filters?: Record<string, unknown> | null;
};

/** Rows the form fills in, such as an expense claim's expenses. */
export type FormTable = {
  fieldname: string;
  label: string;
  reqd: number;
  fields: FormField[];
};

export const WIDE_TYPES = new Set(["Small Text", "Text", "Long Text"]);
export const NUMBER_TYPES = new Set(["Int", "Float", "Currency", "Percent"]);

/** What a field starts with: its default, a checkbox 0 or 1. */
export function startValue(field: FormField) {
  return field.fieldtype === "Check"
    ? Number(field.default ?? 0)
    : field.default ?? "";
}

/** Whether a required field has a value: a checkbox always has one. */
export function isFilled(field: FormField, value: unknown) {
  return (
    !field.reqd || field.fieldtype === "Check" || `${value ?? ""}`.trim() !== ""
  );
}
