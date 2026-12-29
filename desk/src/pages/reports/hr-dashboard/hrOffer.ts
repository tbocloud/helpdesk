/**
 * What the hub keeps of a job offer's letter (docs/hr-dashboard.md, "Sending the offer"):
 * whether it is ready to send, the emails it went in, the applicant's answer and personal
 * details, and the employee made from it.
 */
import type { TemplateSection } from "@/pages/leads/proposals";
import { __ } from "@/translation";
import { createResource } from "frappe-ui";

export type OfferEmail = {
  sent_on: string;
  sent_by: string;
  sent_to: string;
  subject: string;
  message: string;
  file_url: string;
};

export type EmailDraft = { to: string; subject: string; message: string };

/** A section of the letter's text; `key` names the hub's own one it came from. */
export type LetterSection = TemplateSection & { key?: string };

export type OfferLetter = {
  ready: boolean;
  letter: string | null;
  /** HR's own text, by letter; none for one in the hub's own words */
  texts: Record<string, LetterSection[]>;
  /** the latest first */
  emails: OfferEmail[];
  employee: string | null;
  /** `on` and `by` only when the hub knows them; `by`: who marked it, none when the applicant
   * answered on their page */
  answer: { status: string; on: string | null; by: string | null };
  /** the link to fill in their personal details, and when they did */
  details: {
    sent_on: string | null;
    sent_to: string | null;
    received_on: string | null;
  };
  draft: EmailDraft;
  details_draft: EmailDraft;
};

/** The appointment letter of an accepted offer, as OfferLetter has the offer's own. */
export type AppointmentLetter = Pick<
  OfferLetter,
  "letter" | "texts" | "emails" | "draft"
> & {
  /** the one HR gave the letter, else the offer's */
  joining_date: string;
};

/** Shared by whatever shows the same offer, so one read serves the page. */
export function offerLetter(name: string) {
  return createResource({
    url: "helpdesk.api.hr_offer_email.get_offer_letter",
    params: { name },
    cache: ["HrOfferLetter", name],
    auto: true,
  });
}

/** A letter offers can go in: a built-in one ("standard", "accounts", "sales") or one HR wrote. */
export type LetterTemplate = {
  name: string;
  label: string;
  built_in: boolean;
  /** words of the designations and departments that start on it, separated by commas */
  used_for: string | null;
  enabled: 0 | 1;
  modified: string | null;
};

/** Every letter, the built-in ones first, and what the person may do with them. */
export function offerLetters() {
  return createResource({
    url: "helpdesk.api.hr_offer_letters.get_letters",
    auto: true,
  }) as ReturnType<typeof createResource> & {
    data: {
      letters: LetterTemplate[];
      can: { create: boolean; edit: boolean; delete: boolean };
    } | null;
  };
}

/** The letter as a page shows it: the PDF's margins come from its page, so it gets its own here. */
export function letterPage(html: string) {
  return html.replace(
    "</head>",
    "<style>body{padding:32px 28px;overflow-wrap:anywhere}.editing{background:#fff3c4}</style></head>"
  );
}

/** How a letter's text is typed, and what fills in from the offer. */
export function letterTextHint(placeholders: string[] = []) {
  return __(
    "A blank line starts a paragraph; “- ” a list item; “## ” a subheading; **two stars** bold. These fill in from the offer: {0}.",
    placeholders.map((p) => `{${p}}`).join(", ")
  );
}
