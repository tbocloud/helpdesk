// The AMC section's plan table, kept in its text: what each plan gets (a row a point), the
// yearly fees (its last row, "Yearly fee | …") and, when the fees are a percentage of the
// project, a line a plan saying so. The ERP site draws the client's page and PDF from that text
// and drops scoping keys it doesn't know, so the text is the only place the choice survives a
// save (docs/proposals.md §AMC fees, §AMC points).

import { money } from "@/components/invoicing/invoices";

/** What a percentage-priced plan starts at, by the plans' usual names (the owner's AMC card). */
const PLAN_PERCENTS: Record<string, number> = {
  basic: 10,
  premium: 12,
  enterprise: 15,
};
/** A plan by any other name starts here. */
const OTHER_PERCENT = 15;

export function defaultPercent(plan: string) {
  return PLAN_PERCENTS[plan.trim().toLowerCase()] ?? OTHER_PERCENT;
}

const FEE_ROW = "yearly fee";
/** "Basic: 15% of the project price before tax, ₹1,50,000 a year (Rupees … only)" */
const PERCENT_NOTE =
  /^(.+?): (\d+(?:\.\d+)?)% of the project price before tax, /;

export interface AmcTable {
  /** the plan columns, after "What you get" */
  plans: string[];
  /** each plan's yearly fee cell as written ("" when the table has no fee row) */
  fees: string[];
}

function chunks(body: string) {
  return body
    .trim()
    .split(/\n\s*\n/)
    .map((c) => c.trim())
    .filter(Boolean);
}

function lines(chunk: string) {
  return chunk.split("\n").filter((l) => l.trim());
}

function cells(line: string | undefined) {
  return (line ?? "").split(" | ").map((c) => c.trim());
}

/** The table's last row is its yearly fees (as ProposalPreview's amcPlans reads it). */
function hasFeeRow(rows: string[]) {
  return (
    rows.length > 2 &&
    cells(rows[rows.length - 1])[0]?.toLowerCase() === FEE_ROW
  );
}

/** As textParts reads a table: two or more lines, each with " | ". */
function isTable(chunk: string) {
  const rows = lines(chunk);
  return rows.length > 1 && rows.every((l) => l.includes(" | "));
}

function isPercentNote(chunk: string) {
  return lines(chunk).every((l) => PERCENT_NOTE.test(l.trim()));
}

function planTableIndex(list: string[]) {
  return list.findIndex((c) => isTable(c) && cells(lines(c)[0]).length > 1);
}

/** The plan table in the AMC text, or null when it has none. */
export function amcTable(body?: string | null): AmcTable | null {
  const list = chunks(body || "");
  const at = planTableIndex(list);
  if (at < 0) return null;
  const rows = lines(list[at] ?? "");
  const plans = cells(rows[0]).slice(1);
  const last = hasFeeRow(rows) ? cells(rows[rows.length - 1]) : [];
  return { plans, fees: plans.map((_, i) => last[i + 1] ?? "") };
}

/** Each plan's percentage, from its line; none when the fees are typed by hand. */
export function amcPercents(body?: string | null): Record<string, number> {
  const out: Record<string, number> = {};
  for (const chunk of chunks(body || ""))
    for (const line of lines(chunk)) {
      const m = PERCENT_NOTE.exec(line.trim());
      if (m?.[1] && m[2]) out[m[1].trim()] = Number(m[2]);
    }
  return out;
}

/**
 * The text with its fee row set to `fees` (added under the table when it has none) and the
 * percentage lines replaced by `notes`, a paragraph each after everything else.
 */
export function withAmcFees(
  body: string,
  fees: string[],
  notes: string[]
): string {
  const list = chunks(body).filter((c) => !isPercentNote(c));
  const at = planTableIndex(list);
  if (at < 0) return body;
  const rows = lines(list[at] ?? "");
  // an empty cell would end up "a | | b", which no longer splits on " | "
  const row = ["Yearly fee", ...fees.map((f) => f.trim() || "–")].join(" | ");
  if (hasFeeRow(rows)) rows[rows.length - 1] = row;
  else rows.push(row);
  list[at] = rows.join("\n");
  return [...list, ...notes].join("\n\n");
}

/** A row of the plan table above its fee row: what a plan gets, and each plan's cell. */
export interface AmcPoint {
  label: string;
  /** a cell a plan, in the table's order: a detail, "Yes", or "–" not included */
  cells: string[];
}

/** The plan table's points (every row but the header and the fee row), or null with no table. */
export function amcPoints(body?: string | null): AmcPoint[] | null {
  const list = chunks(body || "");
  const at = planTableIndex(list);
  if (at < 0) return null;
  const rows = lines(list[at] ?? "");
  const plans = cells(rows[0]).length - 1;
  const end = hasFeeRow(rows) ? rows.length - 1 : rows.length;
  return rows.slice(1, end).map((row) => {
    const [label = "", ...rest] = cells(row);
    return {
      label,
      cells: Array.from({ length: plans }, (_, i) => rest[i] ?? "–"),
    };
  });
}

/** A cell as the table can hold it: one line, no " | ", "–" when empty. */
function tableCell(text: string, empty = "–") {
  const one = text
    .replace(/\s*\n\s*/g, " ")
    .replace(/\s*\|\s*/g, " / ")
    .trim();
  return one || empty;
}

/** The text with the plan table's points replaced by `points`; its header and fee row kept. */
export function withAmcPoints(body: string, points: AmcPoint[]): string {
  const list = chunks(body);
  const at = planTableIndex(list);
  if (at < 0 || !points.length) return body;
  const rows = lines(list[at] ?? "");
  const plans = cells(rows[0]).length - 1;
  const fee = hasFeeRow(rows) ? [rows[rows.length - 1] ?? ""] : [];
  const pointRows = points.map((p) =>
    [
      tableCell(p.label, "Untitled"),
      ...Array.from({ length: plans }, (_, i) => tableCell(p.cells[i] ?? "")),
    ].join(" | ")
  );
  list[at] = [rows[0] ?? "", ...pointRows, ...fee].join("\n");
  return list.join("\n\n");
}

/**
 * The owner's AMC card of 2026-12-16: what each plan gets, by the plans' usual names. A plan by
 * any other name gets "–", for the salesperson to fill in.
 */
export const STANDARD_POINTS: {
  label: string;
  plans: Record<string, string>;
}[] = [
  {
    label: "Bug fixes",
    plans: { basic: "Yes", premium: "Yes", enterprise: "Yes" },
  },
  {
    label: "Support",
    plans: {
      basic: "Ticketing system, business hours",
      premium: "Ticketing and email, business hours",
      enterprise:
        "Ticketing, email and a dedicated contact person, extended hours",
    },
  },
  {
    label: "Health checks",
    plans: {
      basic: "Quarterly",
      premium: "Monthly",
      enterprise: "Monthly, with a report",
    },
  },
  {
    label: "Response",
    plans: {
      basic: "Next business day",
      premium: "4 business hours",
      enterprise: "2 hours for critical issues",
    },
  },
  {
    label: "New features",
    plans: {
      basic: "Quoted separately",
      premium: "2 days a year included",
      enterprise: "6 days a year included",
    },
  },
  {
    label: "Version upgrades",
    plans: {
      basic: "Minor updates and patches",
      premium: "Minor updates, 1 major upgrade a year",
      enterprise: "All minor and major upgrades",
    },
  },
  {
    label: "User training",
    plans: {
      basic: "–",
      premium: "4 hours a year",
      enterprise: "8 hours a year",
    },
  },
  {
    label: "Indian compliance updates",
    plans: {
      basic: "GST rule changes",
      premium: "GST, e-invoicing and e-way bill",
      enterprise: "GST, e-invoicing and e-way bill, priority rollout",
    },
  },
];

function sameLabel(a: string, b: string) {
  return a.trim().toLowerCase() === b.trim().toLowerCase();
}

/** The standard point as a row for `plans`. */
function standardRow(
  point: typeof STANDARD_POINTS[number],
  plans: string[]
): AmcPoint {
  return {
    label: point.label,
    cells: plans.map((p) => point.plans[p.trim().toLowerCase()] ?? "–"),
  };
}

/** The standard points the table differs from: missing, or written another way. */
export function standardChanges(points: AmcPoint[], plans: string[]) {
  let missing = 0;
  let changed = 0;
  for (const point of STANDARD_POINTS) {
    const have = points.find((p) => sameLabel(p.label, point.label));
    const want = standardRow(point, plans).cells;
    if (!have) missing++;
    else if (want.some((c, i) => c !== (have.cells[i] ?? "").trim())) changed++;
  }
  return { missing, changed };
}

/**
 * The standard points in their order, each as the owner's card writes it, then the table's own
 * points the card doesn't have (kept as they are).
 */
export function withStandardPoints(
  points: AmcPoint[],
  plans: string[]
): AmcPoint[] {
  const extra = points.filter(
    (p) => !STANDARD_POINTS.some((s) => sameLabel(s.label, p.label))
  );
  return [...STANDARD_POINTS.map((s) => standardRow(s, plans)), ...extra];
}

/**
 * "Basic: 10% of the project price before tax, ₹7,000 a year (Rupees Seven Thousand only)"; with
 * GST, "…, ₹7,000 a year + GST ₹1,260 = ₹8,260 (Rupees Eight Thousand Two Hundred Sixty only)",
 * the words then the amount with GST.
 */
export function percentNote(
  plan: string,
  percent: number,
  fee: string,
  words: string,
  gst?: { tax: string; total: string }
) {
  const withGst = gst ? ` + GST ${gst.tax} = ${gst.total}` : "";
  return `${plan}: ${percent}% of the project price before tax, ${fee} a year${withGst} (${words})`;
}

/** A fee cell's ending when the fee includes GST ("₹8,260 incl. GST"). */
export const GST_SUFFIX = " incl. GST";

/** Whether the plan table's fees include GST: every written fee ends "incl. GST". */
export function feesIncludeGst(table: AmcTable | null): boolean {
  const written = (table?.fees ?? []).filter((f) => feeAmount(f) !== null);
  return written.length > 0 && written.every((f) => f.endsWith(GST_SUFFIX));
}

/** A fee cell: the amount, and "incl. GST" when the fees include it. */
export function feeCell(amount: string, gst: boolean) {
  return gst ? `${amount}${GST_SUFFIX}` : amount;
}

/** `amount` with GST at `rate` % added, to the whole unit. */
export function withGstAmount(amount: number, rate: number) {
  return Math.round(amount * (1 + rate / 100));
}

/** The amount before GST of a whole amount that includes GST at `rate` %. */
export function beforeGstAmount(amount: number, rate: number) {
  return Math.round(amount / (1 + rate / 100));
}

/** The amount a fee cell holds ("₹1,50,000" → 150000), or null when it isn't one. */
export function feeAmount(cell: string): number | null {
  // from the first digit: a symbol can hold a dot of its own ("د.إ 5,000.00")
  const digits = /\d[\d,]*(?:\.\d+)?/.exec(cell);
  return digits ? Number(digits[0].replace(/,/g, "")) : null;
}

/** The fee for `percent` of `base`, to the whole unit. */
export function percentOf(base: number, percent: number) {
  return Math.round((base * percent) / 100);
}

/** What the fees are worked out from: the project's price. */
export interface AmcPrice {
  /** before tax; null until the proposal is priced */
  base: number | null;
  /** the GST % it charges; null when it has none */
  taxRate: number | null;
  currency: string;
}

function shownFee(amount: number, price: AmcPrice, gst: boolean) {
  return gst && price.taxRate ? withGstAmount(amount, price.taxRate) : null;
}

/** The fee row and a line a plan ("Basic: 15% of the project price before tax, …"). */
export function withPercentFees(
  body: string,
  percents: Record<string, number>,
  price: AmcPrice,
  gst: boolean
): string {
  const plans = amcTable(body)?.plans;
  const base = price.base;
  if (!plans || base === null) return body;
  const cash = (amount: number) => money(amount, price.currency, true);
  const rows = plans.map((plan) => {
    const percent = percents[plan] ?? defaultPercent(plan);
    const amount = percentOf(base, percent);
    return { plan, percent, amount, shown: shownFee(amount, price, gst) };
  });
  return withAmcFees(
    body,
    rows.map((r) => feeCell(cash(r.shown ?? r.amount), r.shown !== null)),
    rows.map((r) =>
      percentNote(
        r.plan,
        r.percent,
        cash(r.amount),
        amountInWords(r.shown ?? r.amount, price.currency),
        r.shown === null
          ? undefined
          : { tax: cash(r.shown - r.amount), total: cash(r.shown) }
      )
    )
  );
}

/** The fees typed by hand (before GST, a plan each) as cells, with GST when it is on. */
export function withManualFees(
  body: string,
  fees: (number | null)[],
  price: AmcPrice,
  gst: boolean
): string {
  const plans = amcTable(body)?.plans;
  if (!plans) return body;
  const cells = plans.map((_, i) => {
    const amount = fees[i] ?? null;
    if (amount === null) return "";
    const shown = shownFee(amount, price, gst);
    return feeCell(
      money(shown ?? amount, price.currency, true),
      shown !== null
    );
  });
  return withAmcFees(body, cells, []);
}

/** Each plan's fee before GST; one that includes it is worked back at `rate`, which it was
 * written at. */
export function feesBeforeGst(
  table: AmcTable,
  rate: number | null
): (number | null)[] {
  const gst = feesIncludeGst(table);
  return table.fees.map((cell) => {
    const amount = feeAmount(cell);
    return amount !== null && gst && rate
      ? beforeGstAmount(amount, rate)
      : amount;
  });
}

/**
 * The AMC text after the project's price changed: percentage fees follow it, fees typed by hand
 * are converted by `factor` to its currency, and GST follows its rate (off when it has none).
 */
export function repriceAmc(
  body: string,
  from: AmcPrice,
  to: AmcPrice,
  factor: number
): string {
  const table = amcTable(body);
  if (!table) return body;
  const gst = feesIncludeGst(table);
  const percents = amcPercents(body);
  if (Object.keys(percents).length)
    return withPercentFees(body, percents, to, gst);
  const sameTax = !gst || from.taxRate === to.taxRate;
  if (from.currency === to.currency && sameTax) return body;
  const fees = feesBeforeGst(table, from.taxRate);
  if (fees.every((fee) => fee === null)) return body;
  return withManualFees(
    body,
    fees.map((fee) => (fee === null ? null : Math.round(fee * factor))),
    to,
    gst
  );
}

const ONES = [
  "",
  "One",
  "Two",
  "Three",
  "Four",
  "Five",
  "Six",
  "Seven",
  "Eight",
  "Nine",
  "Ten",
  "Eleven",
  "Twelve",
  "Thirteen",
  "Fourteen",
  "Fifteen",
  "Sixteen",
  "Seventeen",
  "Eighteen",
  "Nineteen",
];
const TENS = [
  "",
  "",
  "Twenty",
  "Thirty",
  "Forty",
  "Fifty",
  "Sixty",
  "Seventy",
  "Eighty",
  "Ninety",
];

function belowThousand(n: number): string {
  const hundreds = Math.floor(n / 100);
  const rest = n % 100;
  const tail =
    rest < 20
      ? ONES[rest]
      : [TENS[Math.floor(rest / 10)], ONES[rest % 10]]
          .filter(Boolean)
          .join(" ");
  return [hundreds ? `${ONES[hundreds]} Hundred` : "", tail]
    .filter(Boolean)
    .join(" ");
}

/** Crore, lakh, thousand, as an Indian amount is said. */
function indian(n: number): string {
  const crore = Math.floor(n / 1e7);
  const lakh = Math.floor(n / 1e5) % 100;
  const thousand = Math.floor(n / 1e3) % 100;
  return [
    crore ? `${indian(crore)} Crore` : "",
    lakh ? `${belowThousand(lakh)} Lakh` : "",
    thousand ? `${belowThousand(thousand)} Thousand` : "",
    belowThousand(n % 1000),
  ]
    .filter(Boolean)
    .join(" ");
}

function international(n: number): string {
  const scales = ["", "Thousand", "Million", "Billion", "Trillion"];
  const groups: string[] = [];
  for (let i = 0; n > 0 && i < scales.length; i++, n = Math.floor(n / 1000)) {
    const group = n % 1000;
    if (group)
      groups.unshift(
        [belowThousand(group), scales[i]].filter(Boolean).join(" ")
      );
  }
  return groups.join(" ");
}

/**
 * A whole amount in words: rupees the Indian way ("Rupees One Lakh Fifty Thousand only"),
 * other currencies in thousands and millions after their code ("AED Fifteen Thousand only").
 */
export function amountInWords(amount: number, currency: string): string {
  const n = Math.round(Math.abs(amount || 0));
  if (currency === "INR") return `Rupees ${n ? indian(n) : "Zero"} only`;
  return `${currency} ${n ? international(n) : "Zero"} only`;
}
