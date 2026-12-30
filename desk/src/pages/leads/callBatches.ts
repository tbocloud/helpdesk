// Today's calls: the batch of leads a salesperson must call in the current slot.
// helpdesk.api.call_batches proxies TBO Smart's hub leads API (docs/leads.md).
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { createResource, toast } from "frappe-ui";
import type { Component } from "vue";
import LucideCalendarClock from "~icons/lucide/calendar-clock";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucidePhoneMissed from "~icons/lucide/phone-missed";
import LucidePhoneOff from "~icons/lucide/phone-off";
import LucideThumbsDown from "~icons/lucide/thumbs-down";
import LucideX from "~icons/lucide/x";
import type { Tone } from "@/components/tone";
import type { LeadOptions } from "./leads";

export type CallOutcome =
  | "Connected"
  | "Not answered"
  | "Busy"
  | "Call back"
  | "Not interested"
  | "Wrong number";

/** The six answers, in the order the chips show them. `flow` outcomes ask for more first.
 * Each is labelled with the lead stage it moves the lead to, so people see one word for both
 * (Busy keeps its own: like Not answered it makes the lead Not Responding). `value` is what
 * the ERP site takes and stays as it is. */
export const OUTCOMES: { value: CallOutcome; label: string; flow: boolean }[] =
  [
    { value: "Connected", label: __("Contacted"), flow: true },
    { value: "Not answered", label: __("Not Responding"), flow: false },
    { value: "Busy", label: __("Busy"), flow: false },
    { value: "Call back", label: __("Follow-up Required"), flow: true },
    { value: "Not interested", label: __("Not Interested"), flow: true },
    { value: "Wrong number", label: __("Wrong Number"), flow: false },
  ];

/** What people see for an outcome (its stage's name). */
export const outcomeLabel = (value: CallOutcome) =>
  OUTCOMES.find((o) => o.value === value)?.label ?? value;

/** An outcome's icon, and the tone it shows in on a lead's row: colour only where it says
 * something (a call that got through, one to repeat, a no), never for the plain ones. */
export const OUTCOME_LOOK: Record<
  CallOutcome,
  { icon: Component; tone: Tone }
> = {
  Connected: { icon: LucideCircleCheck, tone: "success" },
  "Not answered": { icon: LucidePhoneMissed, tone: "warning" },
  Busy: { icon: LucidePhoneOff, tone: "warning" },
  "Call back": { icon: LucideCalendarClock, tone: "info" },
  "Not interested": { icon: LucideThumbsDown, tone: "danger" },
  "Wrong number": { icon: LucideX, tone: "neutral" },
};

export interface QueueLead {
  name: string;
  lead_name?: string;
  company_name?: string;
  industry?: string;
  district?: string;
  phone?: string;
  stage?: string;
  temperature?: string | null;
  last_note?: string | null;
  next_step?: string | null;
  wrong_number?: number;
  /** the other numbers still in use besides `phone` (absent from an older TBO Smart) */
  other_numbers?: {
    id: string;
    number: string;
    label: string;
    person: string;
  }[];
}

/** What the caller says they are calling under: the lead's product, else its department. */
export interface CallingFor {
  product?: string | null;
  intro_line?: string | null;
  calling_for?: string | null;
}

/** One call in the queue; `item` is what an outcome is recorded against. */
export interface QueueCall extends CallingFor {
  item: string;
  batch: string;
  slot: string;
  lead: string;
  priority: number;
  reason: string;
  is_repeat: number;
  retry_at?: string | null;
  attempts: number;
  batch_ends_at: string;
  summary: QueueLead;
}

/** How many of the called leads stand at one stage now. */
export interface StageCount {
  stage: string;
  count: number;
}

/** One slot of the day ("Morning" with its "Morning +2"): the plan's calls, those handed out,
 * called and contacted, and where the called leads stand now, in pipeline order. */
export interface SlotTotals {
  slot: string;
  department: string;
  planned: number;
  handed: number;
  called: number;
  connected: number;
  stages: StageCount[];
}

export interface CallCounts {
  size: number;
  called: number;
  connected: number;
  pending: number;
  scheduled: number;
  overdue: number;
}

/** What a salesperson is calling for: one of their departments, optionally a product and a district. */
export interface CallFocus {
  department: string;
  product: string | null;
  district: string | null;
}

/** What they may pick under one department. A department's campaign product or district (a
 * manager's limit) is the only choice and says so in `locked_*`. */
export interface FocusOption {
  department: string;
  products: { product_name: string; intro_line?: string }[];
  districts: string[];
  locked_product: string | null;
  locked_district: string | null;
}

/** One line of the "Calling for" picker: a department, or one of its products. */
export interface FocusChoice {
  key: string;
  department: string;
  product: string;
  label: string;
  hint: string;
  option: FocusOption;
}

export interface MyCalls {
  available: boolean;
  enabled: boolean;
  /** why it is off, when the ERP site says */
  reason?: string;
  date?: string;
  batch?: {
    name: string;
    slot: string;
    department: string;
    starts_at: string;
    ends_at: string;
    seconds_left: number;
    batches: string[];
    /** the product the department's batches call for (null: any) */
    campaign_product?: string | null;
  } | null;
  counts?: CallCounts;
  /** where the day's called leads stand now (an older TBO Smart leaves `stages` out) */
  today?: {
    size: number;
    called: number;
    connected: number;
    stages?: StageCount[];
  };
  /** the day by slot (an older TBO Smart leaves it out) */
  slots?: SlotTotals[];
  pending: QueueCall[];
  scheduled: QueueCall[];
  overdue: QueueCall[];
  can_call?: boolean;
  next_batch?: { allowed: boolean; reason?: string | null };
  next_slot?: { label: string; starts_at: string } | null;
  /** what the person calls for now (null: every department of theirs) */
  focus?: CallFocus | null;
  focus_options?: FocusOption[];
  /** someone else's calls, read-only (get_member_calls): whose, and what they called today */
  member?: { user: string; full_name: string };
  called?: CalledCall[];
}

/** A call as a watcher sees it; `outcome` null: a past day's lead nobody called. */
export interface CalledCall extends QueueCall {
  outcome: CallOutcome | null;
  called_at: string | null;
  note?: string | null;
}

/** The leads handed out, how many were called and how many answered. */
export interface HandedCounts {
  size: number;
  called: number;
  connected: number;
}

/** What a member was handed on past days (get_member_call_history). */
export interface CallHistory {
  available: boolean;
  totals: HandedCounts;
  /** newest first, only the days with leads */
  days: (HandedCounts & { date: string })[];
  /** each lead handed out, when asked for */
  calls?: CalledCall[];
}

export interface BatchReportPerson {
  user: string;
  user_name: string;
  department: string;
  size: number;
  called: number;
  connected: number;
  overdue: number;
  batches: {
    name: string;
    slot: string;
    status: string;
    size: number;
    called: number;
    connected: number;
    overdue: number;
  }[];
}

export interface BatchReport {
  available: boolean;
  date?: string;
  people: BatchReportPerson[];
  totals: Partial<Record<"size" | "called" | "connected" | "overdue", number>>;
}

// where called leads went: the call stages keep their meaning (contacted green, not
// interested red); any other stage takes the next colour in the order it first shows, so a
// stage looks the same everywhere on one page. A legend always names it beside the colour.
const CALL_STAGE_COLORS: Record<string, string> = {
  Contacted: "--success",
  "Not Responding": "--warm-fill",
  "Not Interested": "--danger",
  "Wrong Number": "--violet",
};
const OTHER_STAGE_COLORS = [
  "--info",
  "--brand",
  "--hot-fill",
  "--person-4",
  "--person-6",
];

/** A stage's colour as a theme CSS variable ("--success"), for the stages a page shows. */
export function stageColors(stages: string[]) {
  const others = [...new Set(stages)].filter(
    (stage) => !(stage in CALL_STAGE_COLORS)
  );
  return (stage: string) =>
    CALL_STAGE_COLORS[stage] ??
    OTHER_STAGE_COLORS[
      Math.max(others.indexOf(stage), 0) % OTHER_STAGE_COLORS.length
    ];
}

/** "1 h 42 min left", "12 min left", "Under a minute left", "Time is up". */
export function timeLeftText(seconds: number) {
  if (seconds <= 0) return __("Time is up");
  const minutes = Math.floor(seconds / 60);
  if (minutes < 1) return __("Under a minute left");
  const hours = Math.floor(minutes / 60);
  if (hours < 1) return __("{0} min left", String(minutes));
  return __("{0} h {1} min left", String(hours), String(minutes % 60));
}

/** One per screen, so a queue read earlier never shows before the fresh one. */
export function useMyCalls() {
  return createResource({
    url: "helpdesk.api.call_batches.get_my_calls",
  });
}

/** Someone else's Today's calls, read-only, for a manager, head or viewer of their department. */
export function useMemberCalls(user: string) {
  return createResource({
    url: "helpdesk.api.call_batches.get_member_calls",
    params: { user },
  });
}

/** What someone was handed on past days, and what they called. */
export function useCallHistory() {
  return createResource<CallHistory>({
    url: "helpdesk.api.call_batches.get_member_call_history",
  });
}

/** The picker's lines: each department that hands out calls, and each of its products. */
export function focusChoices(options: FocusOption[]): FocusChoice[] {
  return options.flatMap((option) => {
    if (!option.products.length)
      return [
        {
          key: option.department,
          department: option.department,
          product: "",
          label: option.department,
          hint: "",
          option,
        },
      ];
    const each = option.products.map((product) => ({
      key: `${option.department}|${product.product_name}`,
      department: option.department,
      product: product.product_name,
      label: product.product_name,
      hint: option.department,
      option,
    }));
    // a manager's limit leaves one product: no "all" line to pick
    return option.locked_product
      ? each
      : [
          ...each,
          {
            key: option.department,
            department: option.department,
            product: "",
            label: __("All of {0}", option.department),
            hint: "",
            option,
          },
        ];
  });
}

/** "PhoebiX (GrowthX) in Kochi", "StayVeX", or "All my departments". */
export function focusLabel(focus?: CallFocus | null) {
  if (!focus) return __("All my departments");
  const what = focus.product
    ? `${focus.product} (${focus.department})`
    : focus.department;
  return focus.district ? __("{0} in {1}", what, focus.district) : what;
}

/** Whether there is anything to switch: more than one line, or a district to narrow to. */
export function canSwitch(options: FocusOption[]) {
  return (
    focusChoices(options).length > 1 ||
    options.some((o) => o.districts.length > 1 && !o.locked_district)
  );
}

export function useSetFocus() {
  return createResource({
    url: "helpdesk.api.call_batches.set_calling_focus",
    method: "POST",
  });
}

export function useNextBatch() {
  return createResource({
    url: "helpdesk.api.call_batches.get_next_batch",
    method: "POST",
    onError(e: unknown) {
      toast.error(errorText(e, __("Couldn't get the next batch. Try again.")));
    },
  });
}

/** The person is a member of a department that hands out call batches: Today's calls
 * replaces Call today for them. */
export function batchesOn(options: LeadOptions | undefined) {
  return !!options?.departments?.some(
    (d) => d.is_member && d.call_batches_enabled
  );
}

export interface CallSlot {
  label: string;
  /** "HH:mm" */
  start_time: string;
  end_time: string;
  size: number | string;
}

/** A department's call-batch rules, as `get_lead_departments` carries them. */
export interface CallRules {
  call_batches_enabled: boolean;
  daily_call_cap: number | string;
  pull_unassigned: boolean;
  overdue_block_limit: number | string;
  campaign_industry: string;
  campaign_state: string;
  campaign_district: string;
  /** "Calls for product": new leads in a batch are only of this product ("" for any) */
  campaign_product: string;
  call_slots: CallSlot[];
  /** a member's own cap, replacing the department's */
  member_caps: Record<string, number | string>;
  /** at `auto_assign_at` ("HH:mm"), planned members nobody handed leads to today are topped up */
  auto_assign: boolean;
  auto_assign_at: string;
  auto_assign_skip_sunday: boolean;
  /** Saturdays of the month without it */
  auto_assign_skip_saturdays: AutoAssignSaturdays;
}

export type AutoAssignSaturdays = "None" | "2nd" | "2nd and 4th" | "All";

export const AUTO_ASSIGN_SATURDAYS: {
  label: string;
  value: AutoAssignSaturdays;
}[] = [
  { label: __("Every Saturday is a work day"), value: "None" },
  { label: __("Not on the 2nd Saturday"), value: "2nd" },
  { label: __("Not on the 2nd and 4th Saturdays"), value: "2nd and 4th" },
  { label: __("Not on Saturdays"), value: "All" },
];

export const DEFAULT_RULES: CallRules = {
  call_batches_enabled: false,
  daily_call_cap: 100,
  pull_unassigned: true,
  overdue_block_limit: 10,
  campaign_industry: "",
  campaign_state: "",
  campaign_district: "",
  campaign_product: "",
  call_slots: [
    { label: "Morning", start_time: "10:00", end_time: "13:00", size: 40 },
    { label: "Afternoon", start_time: "14:00", end_time: "16:00", size: 30 },
    { label: "Evening", start_time: "16:00", end_time: "18:00", size: 30 },
  ],
  member_caps: {},
  auto_assign: true,
  auto_assign_at: "11:00",
  auto_assign_skip_sunday: true,
  auto_assign_skip_saturdays: "2nd",
};

/** A department's rules as the form edits them (a copy): the defaults for a new one. */
export function rulesFrom(saved?: Partial<CallRules> | null): CallRules {
  const rules = JSON.parse(JSON.stringify(DEFAULT_RULES)) as CallRules;
  if (!saved?.call_slots) return rules;
  for (const key of Object.keys(rules) as (keyof CallRules)[])
    if (saved[key] !== undefined)
      (rules as Record<string, unknown>)[key] = JSON.parse(
        JSON.stringify(saved[key])
      );
  rules.call_batches_enabled = !!saved.call_batches_enabled;
  rules.pull_unassigned = !!saved.pull_unassigned;
  if (saved.auto_assign !== undefined) {
    rules.auto_assign = !!saved.auto_assign;
    rules.auto_assign_skip_sunday = !!saved.auto_assign_skip_sunday;
  }
  return rules;
}

/** What is wrong with the rules, in words, or "" when they can be saved. */
export function rulesProblem(rules: CallRules) {
  if (!rules.call_batches_enabled) return "";
  if (!rules.call_slots.length) return __("Add at least one call slot.");
  const slots = [...rules.call_slots].sort((a, b) =>
    a.start_time.localeCompare(b.start_time)
  );
  for (const slot of slots) {
    if (!slot.label.trim() || !(Math.floor(Number(slot.size)) >= 1))
      return __("Each slot needs a name and a number of calls, 1 or more.");
    if (!slot.start_time || !slot.end_time || slot.end_time <= slot.start_time)
      return __("The {0} slot has to end after it starts.", slot.label);
  }
  for (let i = 1; i < slots.length; i++)
    if (slots[i].start_time < slots[i - 1].end_time)
      return __(
        "The {0} and {1} slots overlap.",
        slots[i - 1].label,
        slots[i].label
      );
  if (!(Math.floor(Number(rules.daily_call_cap)) >= 1))
    return __("Give the daily limit a number, 1 or more.");
  if (rules.auto_assign && !/^\d{2}:\d{2}/.test(rules.auto_assign_at || ""))
    return __("Give the auto-assign time, e.g. 11:00.");
  return "";
}

/** The rules as the ERP site takes them. */
export function rulesPayload(
  rules: CallRules,
  withProduct = false,
  withAutoAssign = false
) {
  const caps: Record<string, number> = {};
  for (const [user, cap] of Object.entries(rules.member_caps))
    if (Math.floor(Number(cap)) >= 1) caps[user] = Math.floor(Number(cap));
  return {
    call_batches_enabled: rules.call_batches_enabled ? 1 : 0,
    daily_call_cap: Math.floor(Number(rules.daily_call_cap)) || 100,
    pull_unassigned: rules.pull_unassigned ? 1 : 0,
    overdue_block_limit: Math.max(
      Math.floor(Number(rules.overdue_block_limit)) || 0,
      0
    ),
    campaign_industry: rules.campaign_industry.trim(),
    campaign_state: rules.campaign_state.trim(),
    campaign_district: rules.campaign_district.trim(),
    // an older TBO Smart refuses a field it doesn't know
    ...(withProduct ? { campaign_product: rules.campaign_product.trim() } : {}),
    call_slots: rules.call_slots.map((s) => ({
      label: s.label.trim(),
      start_time: s.start_time,
      end_time: s.end_time,
      size: Math.floor(Number(s.size)),
    })),
    member_caps: caps,
    // an older TBO Smart refuses fields it doesn't know
    ...(withAutoAssign
      ? {
          auto_assign: rules.auto_assign ? 1 : 0,
          auto_assign_at: rules.auto_assign_at,
          auto_assign_skip_sunday: rules.auto_assign_skip_sunday ? 1 : 0,
          auto_assign_skip_saturdays: rules.auto_assign_skip_saturdays,
        }
      : {}),
  };
}
