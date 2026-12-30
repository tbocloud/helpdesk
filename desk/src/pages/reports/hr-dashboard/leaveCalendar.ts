/** The Leave calendar (docs/hr-dashboard.md): its data, colours and week layout. */
import { dayjs } from "frappe-ui";
import type { LeaveDay } from "./hrDashboard";

export type CalendarLeave = {
  name: string;
  employee: string;
  employee_name: string;
  department: string | null;
  leave_type: string | null;
  from_date: string;
  to_date: string;
  days: number;
  /** the one day that is a half, if any */
  half_day_on: string | null;
  waiting: boolean;
  applied_on: string | null;
  approver: string | null;
  /** the day they are back at work; null for a half day alone */
  returns_on: string | null;
  /** it falls only on days the hub counts as off */
  on_days_off: boolean;
  /** the rest of the department on leave on any of its dates */
  others: { name: string; waiting: boolean }[];
};

export type CalendarDay = Omit<LeaveDay, "people">;

/** helpdesk.api.hr_leave.get_leave_calendar */
export type LeaveCalendar = {
  /** "2026-12" */
  month: string;
  today: string;
  erp: { available: boolean; reason: string | null };
  days: CalendarDay[];
  leaves: CalendarLeave[];
};

/** helpdesk.api.hr_leave.get_leave_balances: {employee: {leave type: days}} */
export type LeaveBalances = Record<
  string,
  Record<string, { left: number; allocated: number | null }>
>;

export type LeaveTone = { ink: string; soft: string };

const tone = (n: number): LeaveTone => ({
  ink: `var(--leave-${n})`,
  soft: `var(--leave-${n}-soft)`,
});
const TONES = [1, 2, 3, 4, 5, 6].map(tone);
// the common types keep their colour whatever else the ERP site has; unpaid comes first, as
// "Casual Leave Without Pay" is unpaid leave
const KNOWN: [RegExp, number][] = [
  [/without pay|unpaid|lwp/i, 4],
  [/casual/i, 1],
  [/sick|medical/i, 2],
  [/privilege|earned|annual/i, 3],
];

/** A colour per leave type; the others take turns, in the order given. */
export function leaveTones(types: string[]): Record<string, LeaveTone> {
  const out: Record<string, LeaveTone> = {};
  const others: string[] = [];
  for (const type of types) {
    const known = KNOWN.find(([pattern]) => pattern.test(type));
    if (known) out[type] = tone(known[1]);
    else others.push(type);
  }
  const used = new Set(Object.values(out).map((t) => t.ink));
  const free = TONES.filter((t) => !used.has(t.ink));
  const turns = free.length ? free : TONES;
  others.forEach((type, i) => (out[type] = turns[i % turns.length]));
  return out;
}

const covers = (leave: CalendarLeave, date: string) =>
  leave.from_date <= date && date <= leave.to_date;

/** A leave of a single half day. */
export const halfDayOnly = (leave: CalendarLeave) =>
  leave.half_day_on === leave.from_date && leave.from_date === leave.to_date;

/** Who is on leave on a day. A leave doesn't count days off, unless it has no other day. */
export const awayOn = (leaves: CalendarLeave[], day: CalendarDay) =>
  leaves.filter(
    (leave) => covers(leave, day.date) && (!day.off || leave.on_days_off)
  );

export type WeekBar = {
  leave: CalendarLeave;
  column: string;
  row: number;
};
export type Week = {
  key: string;
  /** Monday first; null outside the month */
  days: (CalendarDay | null)[];
  bars: WeekBar[];
  /** people beyond the lines shown, per day */
  hidden: number[];
};

/** Lines of leave a week shows before "+N more". */
export const LINES = 3;

/**
 * The month as weeks. A leave is one bar per unbroken run of working days in a week, on the
 * first line that is free there.
 */
export function monthWeeks(
  days: CalendarDay[],
  leaves: CalendarLeave[]
): Week[] {
  if (!days.length) return [];
  const lead = (dayjs(days[0].date).day() + 6) % 7;
  const cells: (CalendarDay | null)[] = [...Array(lead).fill(null), ...days];
  while (cells.length % 7) cells.push(null);

  const weeks: Week[] = [];
  for (let at = 0; at < cells.length; at += 7) {
    const week = cells.slice(at, at + 7);
    const away = week.map((day) => (day ? awayOn(leaves, day) : []));
    const freeFrom: number[] = [];
    const bars: WeekBar[] = [];
    const hidden = week.map(() => 0);
    away.forEach((people, start) => {
      for (const leave of people) {
        if (start && away[start - 1].includes(leave)) continue;
        let end = start;
        while (end < 6 && away[end + 1].includes(leave)) end++;
        let line = 0;
        while ((freeFrom[line] ?? 0) > start) line++;
        freeFrom[line] = end + 1;
        if (line < LINES)
          bars.push({
            leave,
            column: `${start + 1} / ${end + 2}`,
            row: line + 1,
          });
        else for (let i = start; i <= end; i++) hidden[i]++;
      }
    });
    weeks.push({ key: `week-${at}`, days: week, bars, hidden });
  }
  return weeks;
}
