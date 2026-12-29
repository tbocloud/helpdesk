/**
 * What the hub keeps of a job offer's letter (docs/hr-dashboard.md, "Sending the offer"):
 * whether it is ready to send, the emails it went in, the applicant's answer and personal
 * details, and the employee made from it.
 */
import type { TemplateSection } from "@/pages/leads/proposals";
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
