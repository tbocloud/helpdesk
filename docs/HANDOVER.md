# TBO Support hub (helpdesk): project handover

Written 2026-12-02 for the developer taking over this repo. It is the map: what the system is,
where everything lives, how work gets shipped, and what is unfinished. The detail of each feature
is in its own spec under `docs/`; this file links to them rather than repeating them.

Read these three first, in this order:

1. [AGENTS.md](../AGENTS.md): the coding standards (frontend, backend controller structure, test
   helpers, site-data rules). AI agents and CodeRabbit both review against it.
2. [engineering-guardrails.md](engineering-guardrails.md): the owner's "zero mess" rule for every
   change (search before you create, no duplicates, no dead code, honest verification).
3. [ui-guidelines.md](ui-guidelines.md): the rule for every screen, including the TBO theme (§8).

---

## 1. What this is

A heavily extended fork of [Frappe Helpdesk](https://github.com/frappe/helpdesk). Upstream is a
ticket tool; this fork has grown into TeamBackOffice's internal **hub**, called **TBO Support** in
the app. Besides tickets it runs projects and tasks, sales (leads, proposals, targets), the
content calendar for digital-marketing clients, meetings, expenses, and TBO Copilot, the AI
support engineer.

| | |
|---|---|
| Repo | `github.com/tbocloud/helpdesk` (git remote is named `upstream`) |
| Production hub | `https://teams.teambackoffice.com` |
| Backend | Frappe (Python), code in `helpdesk/` |
| Frontend | Vue 3 + TypeScript + Vite + frappe-ui, code in `desk/` |
| History | ~1,150 commits; the fork's own work runs from Sept 2026 to now |

### Systems around it

| System | What it is | Relationship to the hub |
|---|---|---|
| **TBO Smart** (`tbocloud/tbo_smart`) | The Frappe/ERPNext app on the ERP sites (India: `india.teambackoffice.com`; CRM/ERPNext: `tboindia.tbocloud.in`) | Leads, quotations, proposals, holidays/leave and invoices live there. The hub reads and writes them over REST ("hub leads API"). See [tbo-crm-integration.md](tbo-crm-integration.md). Use `tbocloud/tbo_smart`, **not** `teambackoffice/tbo_smart` (stale). |
| **TBO Smart mobile** (`tbocloud/tbo_smart_mobile`) | Expo / React Native app, shipped to iOS/Android via Codemagic | Builds against the hub API in [tbo-smart-api.md](tbo-smart-api.md) (JSON samples in `docs/tbo-smart-api/`). |
| **helpdesk_client** | App installed on each customer's ERP site | Customers raise `Support Ticket`s there; the hub pulls them every minute over MCP. See [customer-site-sync.md](customer-site-sync.md), [client-site-sync.md](client-site-sync.md). |
| **TBO Chat** | Self-hosted Chatwoot at `chat.teambackoffice.com` | WhatsApp outreach and chat; Microsoft sign-in. See [whatsapp-outreach.md](whatsapp-outreach.md), [chatwoot-sso.md](chatwoot-sso.md). |
| **TBO AI gateway** | The one route every AI call goes through | See [ai-providers.md](ai-providers.md), [ai-models.md](ai-models.md). |
| **Microsoft 365 / Teams** | Sign-in, notifications, meetings (Outlook sync) | Follow-ups and alerts post to Teams; leavers removed from Microsoft are disabled hourly. |
| **GitHub** | Webhook into the hub | Tasks ↔ PRs, Copilot fixes, merge bot. See [github-sync.md](github-sync.md). |
| **Meta (Facebook/Instagram)** | Graph API | Publishing posts from the content calendar and the reach report. See [meta-publishing.md](meta-publishing.md), [meta-insights.md](meta-insights.md). |
| **Frappe Press** | Hosting/deploys of customer benches | Copilot deploys through it. See [tbo-copilot.md](tbo-copilot.md). |
| **Business Diagnostic website** (`tbocloud/Business-Diagnostic`) | Public health-check form | Creates `Business Health Check` records here. See [business-health-check.md](business-health-check.md). |

Credentials for all of these are in each integration's **Settings** doctype on the site (list in
§6), never in the repo. Get access to the production site and the GitHub org from the owner.

---

## 2. Local setup

- Bench: `~/frappe-bench`. The hub app is `apps/helpdesk`.
- Sites used for this work:
  - `tbohelpdesk`: the local hub (default site, `http://127.0.0.1:8000`). **Its CRM settings
    point at the live ERP `india.teambackoffice.com`**, so features that need an undeployed TBO
    Smart change will not show locally until TBO Smart is deployed.
  - `hd-tests.localhost`: the test site. If tests fail en masse with `Unknown column …` or a
    missing Select option, the site is behind the code: run
    `bench --site hd-tests.localhost migrate`. It is not a bug.
  - Other sites on this bench (`tboindia`, customer sites, `helpdesk-*` folders in `apps/`) are
    older copies or experiments; don't treat them as the source of truth.
- Backend: `bench start` from `~/frappe-bench`.
- Frontend dev server: `cd desk && yarn dev` (port 8080).
- Frontend build: on an 8 GB machine Vite runs out of heap. Use
  `cd desk && NODE_OPTIONS=--max-old-space-size=8192 node_modules/.bin/vite build` (≈1.5 min).
  Run `pgrep -fl "vite build|frappe build"` first and **never run two builds at once**; it once
  hung the whole Mac. There is no `vue-tsc`, so Vue typechecking does not run locally.
- Tests: `bench --site hd-tests.localhost run-tests --app helpdesk [--module …]`. Test helpers
  live only in `helpdesk/test_utils.py` (rule in AGENTS.md §3).
- Debug scripts: `helpdesk/debug.py` with `def execute():`, run with
  `bench --site <site> execute helpdesk.debug.execute`. Read-only against real sites unless
  you've been asked to write.
- TBO Smart changes: make them in a separate clone on a feature branch, not in
  `apps/tbo_smart` (an old checkout). Its tests do not run on this bench (Frappe is older than it
  targets); check with ruff 0.8.1 + Frappe semgrep rules and let its CI run the tests.

---

## 3. How work ships

1. Every piece of work has a task in the hub (`TASK-YYYY-NNNNN`). Branch name:
   `feat/TASK-YYYY-NNNNN-<slug>` or `fix/…`.
2. Commit titles are semantic (`feat(leads): …`, `fix(copilot): …`), written as what the user
   now gets, and must reference the task. CI (`task-reference.yml`) **fails a PR without a
   `TASK-YYYY-NNNNN` reference**.
3. Open the PR into `main`. `gh` is not installed on this Mac; PRs were opened through the
   GitHub REST API with the token from `git credential fill`.
4. CI on every PR (`.github/workflows/`):
   - `lint.yml`: semantic commit titles, pre-commit (black, isort, prettier), Frappe semgrep
     rules. Formatting failures are the most common red cross: run pre-commit before pushing.
   - `server-tests.yml`: the Python unit tests.
   - `task-reference.yml`: the task reference.
   - CodeRabbit reviews the PR against AGENTS.md and the guardrails.
5. **`auto-merge.yml` merges the PR by itself** once CodeRabbit approves and all checks pass.
   To keep a PR open, add the `no-auto-merge` label. Only PRs into `main` auto-merge.
6. Update the feature's spec in `docs/` in the same PR (AGENTS.md §2). The specs describe what
   is built, not the plan.
7. A deploy to production follows the merge to `main`. The router reloads once when a deploy has
   renamed page chunks, so users with the app open don't get a broken page.

Working arrangement with the owner so far: nothing was committed or pushed until the owner had
looked at the change in the running app.

---

## 4. Code map

```
helpdesk/
  api/                 whitelisted endpoints, one file per area (leads.py, proposals.py, copilot*.py, …)
  helpdesk/doctype/    all DocTypes (HD …, HDS Copilot …, Business Health Check, …)
  copilot/             TBO Copilot, one module per concern (approvals, deploy, infra, people, watch, …)
  tasky/               projects, tasks, boards, time sessions
  integrations/        crm (TBO Smart/ERPNext), meta, …
  crm_dashboard/       lead reporting copy of the ERP site's leads
  *.py                 cross-cutting logic: follow_ups, standup, ticket_assignment, ai_engine,
                       ai_gateway, sales_targets, lead_mirror, divisions, …
  hooks.py             doc events, scheduler (§7), permissions
  patches.txt          migrations
  test_utils.py        every test factory/helper
  www/                 server-rendered pages (customer content portal, sign-off portal, …)
desk/src/
  pages/               one folder per area (leads, sales-targets, content, copilot, tasky, work, …)
  components/          shared pieces (LayoutHeader, ViewTabs, PersonAvatar, StatTile, Settings/…)
  theme.css            the TBO theme
  router/              routes
docs/                  one spec per feature (§5)
```

---

## 5. Everything that was built, by area

Each line links to the spec, which is the source of truth for that feature.

### Tickets and customer support
- Agent ticket page, tickets list and calendar: [ticket-agent-page.md](ticket-agent-page.md), [tickets-and-calendar-pages.md](tickets-and-calendar-pages.md)
- Which mail becomes a ticket, and noise filtering (Grafana etc.): [ticket-intake.md](ticket-intake.md)
- Ticket owner, backup and developer per customer; assignment chain while people are on leave: [ticket-owners.md](ticket-owners.md)
- Tickets raised on customers' ERP sites, kept in step both ways: [customer-site-sync.md](customer-site-sync.md), [client-site-sync.md](client-site-sync.md)
- Customer portal and knowledge base: [customer-portal-and-kb.md](customer-portal-and-kb.md)
- Support contracts (AMC / hours used and left): [support-contracts.md](support-contracts.md)
- Customer health (Healthy / Watch / At risk): [customer-health.md](customer-health.md)
- Customer report, customers and contacts pages: [customer-pages.md](customer-pages.md)
- Timesheet → draft Sales Invoice in ERPNext: [timesheet-invoicing.md](timesheet-invoicing.md)

### TBO Copilot (AI support engineer)
- Reference: [tbo-copilot.md](tbo-copilot.md); per-role guide: [tbo-copilot-guides.md](tbo-copilot-guides.md)
- Covers: customer chat, worker runs on a sandbox, fix approvals, Press deploys, infrastructure
  alerts routed to the right people, error watch, releases, Copilot People per customer.
- AI customization pipeline (phase 1 built, 2–4 planned): [ai-customization-pipeline.md](ai-customization-pipeline.md)
- AI gateway, providers and failover, model dashboard: [ai-providers.md](ai-providers.md), [ai-models.md](ai-models.md)

### Projects, tasks and the working day
- Home (each person's plan for today): [home.md](home.md)
- Overview, In progress, Team, Project status, Summaries, Projects, My Work, Timesheets: [workspace-pages.md](workspace-pages.md)
- Scoreboard / champions: [team-dashboard.md](team-dashboard.md)
- Follow-ups, escalation and delegates: [follow-ups.md](follow-ups.md)
- Needs me, the news and who watches the chats: [needs-me.md](needs-me.md)
- Async daily stand-up: [standup.md](standup.md)
- Recurring tasks: [recurring-tasks.md](recurring-tasks.md)
- AI-written task descriptions and estimates: [ai-task-descriptions.md](ai-task-descriptions.md)
- Extra hours over an estimate need the PM's approval: [extra-hours.md](extra-hours.md)
- Task attachments and project files: [task-attachments.md](task-attachments.md), [project-files.md](project-files.md)
- Project access (repos, URLs, logins) and the Handover page for leavers: [project-access.md](project-access.md)
- Client credentials (digital-marketing clients): [client-credentials.md](client-credentials.md)
- Project sign-off and its PDF/portal: [project-signoff.md](project-signoff.md)
- Project status report: [project-status-report.md](project-status-report.md)
- Departments and creative roles: [departments.md](departments.md)
- Adoption (who uses the system, what is stuck): [adoption.md](adoption.md)
- Meetings, minutes of meeting, Outlook sync: [meetings.md](meetings.md)
- Expenses (claim and approve): [expenses.md](expenses.md)

### Sales
- Leads (list, lead page, stages, call box, Today's calls, assign leads, daily report): [leads.md](leads.md)
- Local copy of the ERP's leads when the ERP is down: [lead-mirror.md](lead-mirror.md)
- Lead Bank (staff collect leads, referral commission): [lead-bank.md](lead-bank.md)
- Proposals (builder, templates, price, send, accept): [proposals.md](proposals.md)
- Sales targets, Team targets, Scoreboard: [sales-targets.md](sales-targets.md)
- Salesperson and team dashboards: [sales-dashboard.md](sales-dashboard.md)
- Sales team management: [sales-team.md](sales-team.md)
- Lead report (KSA weekly): [weekly-lead-report.md](weekly-lead-report.md)
- WhatsApp outreach: [whatsapp-outreach.md](whatsapp-outreach.md)
- Companies (India, KSA, UAE as ERPNext Companies on one ERP site; Company Admins): [companies.md](companies.md)
- Business Health Check leads from the website: [business-health-check.md](business-health-check.md)

### Digital marketing (content)
- Content calendar, packages, client approvals, portal, PDF of the sheet: [content-calendar.md](content-calendar.md)
- Publish to Facebook/Instagram: [meta-publishing.md](meta-publishing.md)
- Reach report: [meta-insights.md](meta-insights.md)

### Platform and UI
- Settings pages pattern: [settings-ui.md](settings-ui.md)
- TBO theme, page recipe, "command center" look: [ui-guidelines.md](ui-guidelines.md) §8
- Dark mode and mobile audit: [ui-audit-dark-mobile.md](ui-audit-dark-mobile.md)
- TBO Chat Microsoft sign-in: [chatwoot-sso.md](chatwoot-sso.md)
- GitHub sync and merge bot: [github-sync.md](github-sync.md)
- Mobile app API: [tbo-smart-api.md](tbo-smart-api.md)

For the history of any area, `git log --oneline -- <path>` or search commit titles by scope,
e.g. `git log --oneline --grep='(sales-targets)'`.

---

## 6. Settings doctypes (configuration on the site)

| Doctype | Controls |
|---|---|
| HD Settings | Core helpdesk |
| HDS Hub Settings | Hub-wide options |
| HD CRM Settings | Connection to the TBO Smart / ERPNext site |
| ERPNext HD Settings | ERPNext link |
| HDS Copilot Settings | Copilot, its People per role, Press, AI gateway |
| HD Chat Settings, HD Chatwoot Settings | TBO Chat |
| HD Content Settings | Content calendar |
| HD Meta Settings | Facebook/Instagram app and tokens |
| HD GitHub Settings | Webhook, merge bot |
| HD Intake Settings | Mail-to-ticket filtering |
| HD Follow Up Settings | Reminders, escalation, delegates |
| HD Standup Settings | Stand-up times |
| HD Work Settings | Work hours, lunch break, days off |
| HD Meeting Settings | Meetings / Outlook |
| HD File Storage Settings | File storage |

Several scheduled jobs are **off by default** and only run once their settings are filled in
(merge bot, Copilot releases and error watch, offboarding, AI gateway sync).

---

## 7. Background jobs

All in the `scheduler_events` block of [hooks.py](../helpdesk/hooks.py), each with a comment
saying what it does. The important ones:

| When | What |
|---|---|
| Every minute | Pull customer tickets; send queued WhatsApp; sync the lead mirror; meeting reminders |
| Every 5 min | Copilot deploys, infra checks, re-delivery to customer sites; stop timers after work hours; push ticket statuses; content approvals; Meta publishing; AI gateway watch |
| Every 10 min | Error digest to the team chat; Copilot fix/PR refresh; unassigned tickets to coordinators |
| Every 15 min | Follow-ups and escalation; stand-up; Outlook sync; approval reminders; ERP site syncs |
| 06:30 / 06:45 | Move tickets of people on leave → ask coordinators again |
| 09:00, 10:30, 11:00, 18:00 | Content plans; sign-off reminders; client content follow-ups; daily sales report |
| Hourly | Holidays and leave from the CRM (at :15, so 06:15 lands before the 06:30 ticket move); offboarding of Microsoft leavers; AI usage totals and model watch |

If something "stopped happening" in production, first check the Scheduled Job Log and Error Log
on the site, then the job's settings switch.

---

## 8. Unfinished and in-flight work

State on 2026-12-02. The working tree is clean and `main` has everything merged up to
`f836cc0d` (the board's Approve opens a task with extra hours waiting).

**Partly built features (see each spec's Status line):**
- [lead-mirror.md](lead-mirror.md): phase 1 and 2a built; rest of phase 2 and phases 3–4 not started.
- [ai-customization-pipeline.md](ai-customization-pipeline.md): phase 1 built; phases 2–4 are the plan.
- [project-signoff.md](project-signoff.md): templates for SRS, go-live, handover and monthly
  digital-marketing sign-offs still to come.

**Local branches not merged into `main`** (check each before deleting; most were superseded):

| Branch | Last commit | Pushed? |
|---|---|---|
| `feat/assign-leads-viewers` | 2026-11-12, watch a person's Today's calls read-only | yes |
| `feat/follow-up-cards` | 2026-11-11, Follow-up number cards | yes |
| `fix/bd-my-leads-created-called` | 2026-11-11, leads list takes `created_by_me` empty | yes |
| `fix/my-leads-contacted-count` | 2026-11-21, count contacted leads on My leads | yes |
| `fix/content-copy-optional` | 2026-10-25, name an untitled post by its ID | yes |
| `test/multi-division` | 2026-11-17, test branch for divisions | yes |
| `feat/content-calendar-portal` | 2026-10-06, old (42 commits behind the merged version) | yes |
| `feat/delivery-report-platforms` | 2026-10-06, delivery report per platform | **no, local only** |
| `backup/…`, `local/…` | backups and local previews | no |

There are also 10 git stashes (`git stash list`). They are mostly local copies kept while
switching branches; the only one that may hold unfinished work is `stash@{0}`/`{1}`
"leads stage counts" on `fix/list-leads-stage-counts-null`.

---

## 9. Gotchas worth knowing

- **Auto-merge is real.** A PR into `main` merges as soon as it is green and approved. Use the
  `no-auto-merge` label if you want it to wait.
- **Site data is the truth.** Query the site before assuming anything about records or settings;
  never write to a real site unless asked (AGENTS.md §1).
- **Frontend tokens are frappe-ui v2.** Old names like `bg-surface-white` compile to nothing and
  fail silently. See AGENTS.md "Styling Guidelines".
- **Controller structure is enforced in review.** Lifecycle hooks only call methods; one save per
  hook. Model: `helpdesk.doctype.hd_team.hd_team.HDTeam`.
- **Tasks due on a day off.** Due dates go through the day-off helpers; several tests once failed
  only on certain weekdays because of this. Use the helpers in `test_utils.py`.
- **Hub ↔ TBO Smart changes ship in two repos.** When a hub feature needs a new hub-leads-API
  method or field, the TBO Smart PR must be deployed first, and the hub should warn rather than
  fail when the ERP side is older.
- **Mobile app demo:** `EXPO_PUBLIC_USE_MOCKS=1 npx expo start --web` in the mobile repo, then
  "Explore demo". The web build is only for demos.

---

## 10. First week suggestions

1. Get access: GitHub org `tbocloud`, the production hub, the ERP sites, Microsoft/Teams channels.
2. Run the hub locally on `tbohelpdesk`, sign in, click through Home, Tickets, Leads, Content, Copilot.
3. Run the test suite on `hd-tests.localhost` (migrate it first).
4. Read AGENTS.md, the guardrails and the UI guidelines, then the spec of whichever area your
   first task is in.
5. Ship one small fix end to end (task → branch → PR → CI → auto-merge) to learn the pipeline.
