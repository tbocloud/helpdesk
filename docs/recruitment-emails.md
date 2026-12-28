# Recruitment emails (Settings → Recruitment emails)

Emails to HR about new applications, to applicants and interviewers about interviews
(owner, 2026-12-26), a welcome to each new employee and the work anniversary emails
(2026-12-27). The recruitment emails are off until switched on; the welcome and HR's anniversary
reminders are on. Code: `helpdesk/recruitment_emails.py`; settings API
`helpdesk/api/recruitment_emails.py`; page `desk/src/components/Settings/Recruitment/`.

## Settings

Admins, Agent Managers and HR Managers (`can_onboard`). HD Recruitment Email Settings (Single).

- **New applications**: a switch, and who it goes to (any addresses, a shared mailbox too).
- **Interviews**: a switch for the applicant and one for the interviewers (the ERP users listed
  on the Interview), then for both
  - which interviews: every one, the applicant's first only (no earlier interview of that Job
    Applicant that wasn't cancelled), or chosen rounds, read from the ERP site;
  - when: as it is scheduled, as it is moved or cancelled, and a reminder some hours before;
  - where replies go.
- **New employees** (asked for on 2026-12-27; both on by default, also on a site that saved these
  settings before, by the patch `hr_email_defaults`):
  - **Send the Welcome onboard email** when HR creates someone's hub account from their Employee
    record ([employee-onboarding.md](employee-onboarding.md), "From the Employee record"). It goes
    to their company (Microsoft 365) email: a celebratory heading with their company and
    their designation, both from their Employee record on the ERP site (owner, 2026-12-28; the hub's
    brand and their company role or team when the record has none or can't be read), the
    link to TBO Teams (the site's own address, `/helpdesk`) and three steps to sign in, with the
    link to set their password. It replaces Frappe's plain welcome email, so they get one email;
    off, or with nothing to send it from, Frappe's own goes instead.
  - **Celebrate their first sign-in**: the first time they open the hub, a welcome with confetti,
    the same company and designation, and their hub company (`WelcomeCelebration.vue`, in the desktop and mobile layouts). It shows
    until they close it (a user default, `hd_welcome_celebration`; `employee_onboarding.get_welcome`
    and `dismiss_welcome`). Confetti is left out for people who ask for reduced motion.
- **Work anniversaries** (asked for on 2026-12-27; the job is `hr_dashboard.notify_work_anniversaries`,
  [hr-dashboard.md](hr-dashboard.md), "Work anniversary notices"):
  - **Remind HR Managers before**: on the day only, or 1, 2, 3, 7 (the default, also set by
    `hr_email_defaults` on a site that saved these settings before), 14 or 30 days ahead
    (`remind_hr_days`; at most `MOST_DAYS_AHEAD`, 60, checked on save). HR Users hear on the day.
  - **Wish the employee on the day** (off by default): "Happy work anniversary" to their
    preferred email, else their company email, else their user's; once a day however often the
    job runs (a cache key `work-anniversary-wish:<employee>:<date>`).
- **Send from**: one of the hub's email accounts that send (Settings → Email Accounts), for all
  the emails; empty is the default one. Only those are offered, as any other address would be
  refused or land in spam. If the chosen account stops sending, the default one is used and the
  page marks the choice "(no longer sends)".
- **Wording**: thirteen emails: the new application to HR, scheduled, moved, cancelled and
  reminder to the applicant and to the interviewers, Welcome onboard to new employees (which
  fills in first_name, employee_name, job (their designation), company_name (the
  company on their Employee record), division (the hub
  company they join, if any), login_email, hub_link and set_password_link), Work anniversary
  coming up and Work anniversary today to HR, and Happy work anniversary to the employee (all
  three fill in employee_name, first_name, years, department, designation, joined_on,
  anniversary_date and company_name; HR's also days_left and dashboard_link). Each has its subject, message, what can be
  filled in, **Send me a test** (made-up details, to the person asking) and **Use the standard
  text**. The standard wording is stored as empty, so it follows later improvements. A
  placeholder that email can't fill is refused on save.
- **A text per round**: an interview email (only those) can have its own text for a round (HD Recruitment Round
  Email rows); the others use the one for all rounds. **Use the text for all rounds** drops it.

## How it works

- `run` (every 5 minutes) **reads the ERP site** with the hub's own connection (HD CRM Settings).
  Applications and interviews come from the careers page, the hub and the ERP desk, so reading
  covers all three. The API user must be able to read Job Applicant, Job Opening, Interview and
  Interview Type (Interview Round before HRMS 16).
- **An interview scheduled, moved or cancelled in the hub is emailed at once** (owner,
  2026-12-28): saving it or acting on it from the HR pages (`hr_actions`) queues a `run` straight
  away (`run_soon`). One made on the ERP desk waits for the 5 minutes. Runs take turns (a file
  lock), so two never send the same email. Interview emails are handed to the mail server as they
  are queued (`deliver`), not at the Email Queue's next turn; one that fails stays there and is
  tried again.
- **Nothing old is emailed**: switching on notes the newest application and every upcoming
  interview as already told. It also reads the ERP site then, so a missing permission shows at
  once. Those interviews still get their reminder, and an email if they change.
- **Nothing is sent twice**: `applicants_seen` holds the last application's creation time, and an
  **HD Interview Email** per interview holds the time its people know, whether it is cancelled,
  whether they were reminded and which interviewers were told. Rows go 30 days after the interview.
- **An interviewer added later** gets the scheduled email then, alone. The interview's interviewers
  are read again only when the ERP site says it changed. One taken off hears nothing.
- An email sent inside the reminder's time counts as the reminder. Past interviews, and
  applicants without a valid address, get nothing.
- Times are compared on the **ERP site's clock** (`frappe.client.get_time_zone`), as interviews are
  written in its time zone.
- While the ERP site or the sending account is down, emails wait for a later run; the Error Log
  gets one entry an hour.

## Limits

- HRMS has emails of its own that reach the applicant and the interviewers: **Send Interview Reminder** (HR
  Settings) and the desk's **Reschedule** button. Turn the first off, or they hear twice.
- `{{ interview_place }}` says where: the meeting link of an online interview or the place of an
  offline one, from TBO Smart's fields on the Interview (Online or offline, Meeting link, Place;
  an ERP site needs the TBO Smart that adds them). "to be confirmed" when neither is set. A text
  saved in the settings before 2026-12-26 hasn't it: add it there. A link or place changed
  without a new time sends no email.
- An interview deleted on the ERP site sends nothing. Cancel it instead.
