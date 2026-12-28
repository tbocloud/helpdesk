# Recruitment emails (Settings → Recruitment emails)

Emails to HR about new applications, and to applicants and interviewers about interviews
(owner, 2026-12-26). Off until switched on. Code: `helpdesk/recruitment_emails.py`; settings API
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
- **Send from**: one of the hub's email accounts that send (Settings → Email Accounts), for all
  the emails; empty is the default one. Only those are offered, as any other address would be
  refused or land in spam. If the chosen account stops sending, the default one is used and the
  page marks the choice "(no longer sends)".
- **Wording**: nine emails: the new application to HR, and scheduled, moved, cancelled and
  reminder to the applicant and to the interviewers. Each has its subject, message, what can be
  filled in, **Send me a test** (made-up details, to the person asking) and **Use the standard
  text**. The standard wording is stored as empty, so it follows later improvements. A
  placeholder that email can't fill is refused on save.
- **A text per round**: an interview email can have its own text for a round (HD Recruitment Round
  Email rows); the others use the one for all rounds. **Use the text for all rounds** drops it.

## How it works

- `run` (every 5 minutes) **reads the ERP site** with the hub's own connection (HD CRM Settings).
  Applications and interviews come from the careers page, the hub and the ERP desk, so reading
  covers all three. The API user must be able to read Job Applicant, Job Opening, Interview and
  Interview Type (Interview Round before HRMS 16).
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
