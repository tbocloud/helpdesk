/**
 * What the hub keeps of a job offer's letter (docs/hr-dashboard.md, "Sending the offer"):
 * whether it is ready to send, the emails it went in, and the employee made from it.
 */
import { createResource } from "frappe-ui";

export type OfferEmail = {
  sent_on: string;
  sent_by: string;
  sent_to: string;
  subject: string;
  message: string;
  file_url: string;
};

export type OfferLetter = {
  ready: boolean;
  letter: string | null;
  /** the latest first */
  emails: OfferEmail[];
  employee: string | null;
  draft: { to: string; subject: string; message: string };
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
