# Careers site (`/careers`)

A public website for the ERP site's job openings. Anyone can read them and apply without an
account.

- `/careers` lists the open jobs, newest first; `/careers/<Job Opening name>` is one job with
  its application form. Page: `helpdesk/www/careers.py` and `careers.html` (on
  `portal_base.html`, light and dark, phone first). API: `helpdesk/api/careers.py`.
- **Look**: teambackoffice.com's, not the hub's, as visitors come from that website: black page
  with an orange glow, two guide lines, Marcellus capitals, Outfit text, `#fb991c` and its
  header menu. This is on purpose outside `ui-guidelines.md` §8 (owner, 2026-12-26). It is dark
  only. The logo is a copy from the website, in `helpdesk/public/careers/`; its menu is repeated
  in `careers.html`, so a page renamed there needs changing here. The footer is one line: the
  company, terms and privacy.
- **The list** (owner's mockup, 2026-12-27, replacing the plain list): a headline with a drawing,
  the open roles, "How to apply" in three steps, and a link to the website's contact page. With
  no open roles only the headline shows, saying so. "Full-time roles" shows only while every
  open role is Full-time.
- **Each role** shows an icon picked from its title (`ICONS` in `api/careers.py`, a briefcase
  when no word matches), the first real paragraph of its description cut to 160 characters
  (`summary_text`), its facts, and "Closes in N days" in its last week. "Apply now" opens the
  role at its form; "View details" opens it at the top.
- **The website has its own career page** (owner, 2026-12-31): teambackoffice.com/career.html
  lists the same openings in the website's design, and `career.html?job=<Job Opening name>` is
  one with its form. All the website's Career links open it. It is in the website's repository,
  `teambackoffice/teambackoffice-website` (`career.html`, `assets/js/career.js`, `career.css`).
  It reads `helpdesk.api.careers.openings` and sends to `apply` from the browser. The
  `allow_website` after_request hook sets Access-Control-Allow-Origin on those two calls only,
  for `WEBSITE_ORIGINS` only, errors and preflights included; Frappe Cloud's proxy keeps an
  app's own header. The site's `allow_cors` setting isn't used, as it would open every call.
  Deploy the hub before the website. This page stays, so links already shared keep working;
  in its menu Career is an item of its own beside About (owner, 2026-12-30).
- On a wide screen the form sits beside the description; on a phone it is below, and an Apply
  bar stays at the bottom until the form is on screen. The CV box takes a click or a dropped
  file, and says at once when it isn't a PDF or Word file or is over 5 MB. What the browser
  checks (name, email, phone, CV) is said beside its field, the server's answers under
  the Send button.
- **HR decides what shows** on the Job Opening itself (HR → Recruitment → Job Opening):
  "Publish on website" with status Open puts it on the site, and "Publish Salary Range" adds
  its salary. Closing it, unticking the box or passing "Closes On" takes it off. There is
  nothing to set in the hub. A published opening's page in the hub shows its address
  here as "Website link", in place of the ERP site's own Route, and its ⋯ menu has "View on the
  careers site" (`hrRecord.ts` `careersUrl`; owner, 2026-12-26).
- **Only public fields leave the hub** (`public_opening`): title, company, department (without
  the company's abbreviation), location, employment type, description (sanitized) and its
  summary, salary when published, and the two dates. Never vacancies, staffing plans or applicants.
- **ERP access**: visitors aren't signed in, so the hub uses its own connection (HD CRM
  Settings). Its API user needs to read Job Opening and Job Applicant Source, and to create and
  write Job Applicant. No TBO Smart change is needed.
- **Kept for 5 minutes** in Redis, and read again after any HR change made in the hub
  (`hr_dashboard.forget_parts`). A change made on the ERP desk shows within 5 minutes. A failed
  read is kept for 30 seconds, so visitors can't queue up on an ERP site that is down.
- **Applying** creates a Job Applicant (status Open, source "Website Listing" when the ERP site
  has it), then attaches the CV privately to its Resume field. Name, email, phone (owner,
  2026-12-28) and CV are required; the CV is a PDF, DOC or DOCX by its content, up to 5 MB.
  If only the CV fails, the application stands and the visitor is told. HRMS 16's "prevent duplicate applicant" is respected.
- **Abuse**: a honeypot field, and 10 tries an hour per IP address. Error logs hold the ERP
  site's words only, never the applicant's details.
- **Search engines** may index the list and open jobs, which carry schema.org `JobPosting`
  data. A closed job's address says so and isn't indexed. The other portal pages stay noindex.

HRMS has its own `/jobs` page on the ERP site, which shows the same published openings; this
site is the one to share, as it carries the brand and keeps visitors off the ERP site.
