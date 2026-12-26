# Careers site (`/careers`)

A public website for the ERP site's job openings. Anyone can read them and apply without an
account.

- `/careers` lists the open jobs, newest first; `/careers/<Job Opening name>` is one job with
  its application form. Page: `helpdesk/www/careers.py` and `careers.html` (on
  `portal_base.html`, light and dark, phone first). API: `helpdesk/api/careers.py`.
- **Look**: teambackoffice.com's, not the hub's, as visitors come from that website: black page
  with an orange glow, two guide lines, Marcellus capitals, Outfit text, `#fb991c`, its header
  and footer links, and its contact form's underlined fields and round Send button. This is on
  purpose outside `ui-guidelines.md` §8 (owner, 2026-12-26). It is dark only. The logo is a
  copy from the website, in `helpdesk/public/careers/`; its menu is repeated in `careers.html`,
  so a page renamed there needs changing here.
- **The list is plain on purpose** (owner, 2026-12-26): a "Job openings" heading and the jobs
  right under it, without a photo or a large headline.
- **The website's Career links** (About → Career, the footer and `/career`) open this page. They
  are in the website's own repository, `teambackoffice/teambackoffice-website`; this page's
  menu repeats About → Career, so the two read as one site.
- On a wide screen the form sits beside the description; on a phone it is below, with an Apply
  button at the top. The CV box takes a click or a dropped file. What the browser checks (name,
  email, CV) is said beside its field, the server's answers beside the Send button.
- **HR decides what shows** on the Job Opening itself (HR → Recruitment → Job Opening):
  "Publish on website" with status Open puts it on the site, and "Publish Salary Range" adds
  its salary. Closing it, unticking the box or passing "Closes On" takes it off. There is
  nothing to set in the hub. A published opening's page in the hub shows its address
  here as "Website link", in place of the ERP site's own Route, and its ⋯ menu has "View on the
  careers site" (`hrRecord.ts` `careersUrl`; owner, 2026-12-26).
- **Only public fields leave the hub** (`public_opening`): title, company, department (without
  the company's abbreviation), location, employment type, description (sanitized), salary when
  published, and the two dates. Never vacancies, staffing plans or applicants.
- **ERP access**: visitors aren't signed in, so the hub uses its own connection (HD CRM
  Settings). Its API user needs to read Job Opening and Job Applicant Source, and to create and
  write Job Applicant. No TBO Smart change is needed.
- **Kept for 5 minutes** in Redis, and read again after any HR change made in the hub
  (`hr_dashboard.forget_parts`). A change made on the ERP desk shows within 5 minutes. A failed
  read is kept for 30 seconds, so visitors can't queue up on an ERP site that is down.
- **Applying** creates a Job Applicant (status Open, source "Website Listing" when the ERP site
  has it), then attaches the CV privately to its Resume field. The CV is required: PDF, DOC or
  DOCX by its content, up to 5 MB. If only the CV fails, the application stands and the visitor
  is told. HRMS 16's "prevent duplicate applicant" is respected.
- **Abuse**: a honeypot field, and 10 tries an hour per IP address. Error logs hold the ERP
  site's words only, never the applicant's details.
- **Search engines** may index the list and open jobs, which carry schema.org `JobPosting`
  data. A closed job's address says so and isn't indexed. The other portal pages stay noindex.

HRMS has its own `/jobs` page on the ERP site, which shows the same published openings; this
site is the one to share, as it carries the brand and keeps visitors off the ERP site.
