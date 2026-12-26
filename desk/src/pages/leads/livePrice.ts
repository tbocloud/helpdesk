// The price as it will be once saved, worked out while someone types, so the Price card, the
// preview, the Investment and the AMC fees show it at once (docs/proposals.md "Live price"). The
// ERP site prices the saved proposal; this follows its lines (TBO Smart's pricing_values).
import { __ } from "@/translation";
import {
  priceGroups,
  times,
  type ProposalQuotation,
  type QuotationLine,
  type Scoping,
  type TaxRow,
  type TaxTemplate,
} from "./proposals";

export type LivePrice = Pick<
  ProposalQuotation,
  | "currency"
  | "items"
  | "total"
  | "discount_amount"
  | "net_total"
  | "taxes"
  | "taxes_and_charges"
  | "total_taxes_and_charges"
  | "grand_total"
>;

function line(name: string, rate: number, qty = 1): QuotationLine {
  return {
    item_code: "",
    item_name: name,
    qty,
    price_list_rate: rate,
    discount_percentage: 0,
    amount: times(rate, qty),
  };
}

/** The quotation's lines from the scoping: the modules by the price basis, the customisations and
 * the branches. `rates` are the ERP site's, in the proposal's currency. */
export function priceLines(
  scoping: Scoping,
  modulePrice: (name: string) => number,
  rates: { day: number; branch: number }
): QuotationLine[] {
  const { modules, branches } = scoping;
  const added = (names: string[]) =>
    names.reduce((sum, name) => sum + modulePrice(name), 0);
  const lines =
    scoping.price_basis === "Module"
      ? modules.map((name) => line(name, modulePrice(name)))
      : scoping.price_basis === "App"
      ? priceGroups(modules).map((g) =>
          line(g.names.join(", "), scoping.app_prices[g.key] ?? added(g.names))
        )
      : modules.length
      ? [line(modules.join(", "), scoping.custom_price ?? added(modules))]
      : [];
  const customisations = scoping.customisations.filter((c) => c.item.trim());
  for (const c of customisations)
    if (c.price) lines.push(line(__("Customisation: {0}", c.item), c.price));
  const days = customisations.reduce(
    (sum, c) => sum + (c.price ? 0 : Number(c.days) || 0),
    0
  );
  if (days && rates.day)
    lines.push(
      line(__("Customisation ({0} person-days)", String(days)), rates.day, days)
    );
  const perBranch = scoping.branch_rate || rates.branch;
  if (branches && perBranch)
    lines.push(
      line(
        __("Additional branch rollout ({0} branches)", String(branches)),
        perBranch,
        branches
      )
    );
  return lines;
}

/** A quotation's tax lines; an older ERP site sends only the total, shown as one "Taxes" line. */
export function quotationTaxes(q: LivePrice) {
  if (q.taxes?.length) return q.taxes;
  return q.total_taxes_and_charges
    ? [{ label: __("Taxes"), amount: q.total_taxes_and_charges }]
    : [];
}

/** The tax lines a choice charges: the quotation's own when it is the one it has, else the
 * template's. */
export function taxRows(
  tax: string | null,
  templates: TaxTemplate[] = [],
  quotation?: ProposalQuotation | null
): TaxRow[] {
  const q = quotation;
  if (q?.net_total && tax === (q.taxes_and_charges ?? null))
    return quotationTaxes(q).map((t) => ({
      label: t.label,
      rate: Math.round((t.amount / q.net_total) * 1e5) / 1e3,
    }));
  return templates.find((t) => t.name === tax)?.rows ?? [];
}

export function priced(
  items: QuotationLine[],
  currency: string,
  tax: string | null,
  rows: TaxRow[],
  discountPercent = 0
): LivePrice {
  const total = items.reduce((sum, l) => sum + (l.amount ?? 0), 0);
  const discount = times(total, discountPercent / 100);
  const net = total - discount;
  const taxes = rows.map((r) => ({
    label: r.label,
    amount: times(net, r.rate / 100),
  }));
  const taxed = taxes.reduce((sum, t) => sum + t.amount, 0);
  return {
    currency,
    items,
    total,
    discount_amount: discount,
    net_total: net,
    taxes,
    taxes_and_charges: tax,
    total_taxes_and_charges: taxed,
    grand_total: net + taxed,
  };
}
