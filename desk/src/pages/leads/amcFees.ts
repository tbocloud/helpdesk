// The AMC section's yearly fees, kept in its text: the plan table's last row ("Yearly fee | …")
// and, when the fees are a percentage of the project, a line a plan saying so. The ERP site
// draws the client's page and PDF from that text and drops scoping keys it doesn't know, so
// the text is the only place the choice survives a save (docs/proposals.md §AMC fees).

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

export function percentNote(
  plan: string,
  percent: number,
  fee: string,
  words: string
) {
  return `${plan}: ${percent}% of the project price before tax, ${fee} a year (${words})`;
}

/** The amount a fee cell holds ("₹1,50,000" → 150000), or null when it isn't one. */
export function feeAmount(cell: string): number | null {
  const digits = cell.replace(/[^\d.]/g, "");
  if (!/\d/.test(digits)) return null;
  const n = Number(digits);
  return Number.isFinite(n) ? n : null;
}

/** The fee for `percent` of `base`, to the whole unit. */
export function percentOf(base: number, percent: number) {
  return Math.round((base * percent) / 100);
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
