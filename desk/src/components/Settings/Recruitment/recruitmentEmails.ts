/** What helpdesk.api.recruitment_emails.get_settings answers (docs/recruitment-emails.md). */
export interface RecruitmentEmailData {
  settings: {
    email_hr: 0 | 1;
    hr_recipients: string;
    email_applicants: 0 | 1;
    email_interviewers: 0 | 1;
    which_interviews: string;
    rounds: string[];
    on_scheduled: 0 | 1;
    on_changed: 0 | 1;
    reminder_hours: number;
    reply_to: string;
    /** the Welcome onboard email when HR creates a new employee's hub account */
    welcome_new_employees: 0 | 1;
    /** the celebration at their first sign-in */
    celebrate_first_sign_in: 0 | 1;
    /** HR Managers hear of a work anniversary this many days before; 0: on the day only */
    remind_hr_days: number;
    /** the employee's own wish on their work anniversary */
    wish_employees: 0 | 1;
    /** an Email Account's name; empty: the default sending account */
    send_from: string;
  };
  /** the hub's email accounts that send, the default first */
  senders: { name: string; email_id: string; default_outgoing: 0 | 1 }[];
  wording: EmailWording[];
}

export interface EmailWording {
  kind: string;
  /** who gets it */
  to: "hr" | "applicant" | "interviewer" | "employee";
  label: string;
  when: string;
  placeholders: string[];
  subject: string;
  body: string;
  /** the interview rounds with their own text (emails about interviews only) */
  rounds: Record<string, { subject: string; body: string }>;
  standard: { subject: string; body: string };
}
