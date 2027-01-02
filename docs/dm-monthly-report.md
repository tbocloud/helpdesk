# Digital Marketing monthly report

The Digital Marketing Head's monthly report: the Digital department as a whole, each client
and each person on the team, for one month (or a custom date range) against the period
before, with a PDF. Requirement:
"Digital Marketing Head Monthly Performance Report" (owner, 2026-12-14), a 60-item template
in three sections (department, client-wise, team), with a mockup of the page.

Every number is worked out from what the hub already keeps; nobody types it in. A number
the hub has no source for shows **N/A** with the reason (`UNAVAILABLE`), never a 0.

- Page: `desk/src/pages/content/ContentDmReport.vue` (route `ContentDmReport`,
  `/content/monthly-report`, sidebar Reports → **Digital Marketing report**, next to the HR and Finance reports), with its sections in
  `desk/src/pages/content/components/dm-report/` (`DmDepartmentSection`,
  `DmClientsSection`, `DmClientReport`, `DmTeamSection`) and its types and formatting in
  `desk/src/pages/content/dmReport.ts`. The link keeps
  `?month=2026-12&section=team&client=…`. The three monthly reports are separate sidebar
  items, with no switcher on the pages.
- API: `helpdesk/api/dm_report.py`: `get_report(month, from_date, to_date)`,
  `get_client_report(customer, month, from_date, to_date)`,
  `export_pdf(month, customer=None, from_date, to_date)`.
- Download: a slide deck (`dm_deck`), on the shared slide templates (`docs/sales-reports.md`).
- Tests: `helpdesk/tests/test_dm_report.py` (factory `make_spent_boost` in `test_utils.py`).

## Who sees it

And whoever's company role ticks it, for the company they are working in
([companies.md](companies.md#roles--permissions-owner-2026-12-22)).

The Digital Marketing Head (and System Managers, through `is_dm_head`) and the Digital
department's heads (`department_heads("Digital")`, Settings → Departments), as long as they
are in the content team: `dm_report.can_see_report`, sent to the desk as
`can_see_dm_report` (`authStore.canSeeDmReport`), which shows the menu item and guards the
route. The report rates every person, so DM Coordinators, DM Employees and project managers
don't see it. Everyone else gets a permission error from the API and the PDF.

## The month

Any month of the last 12 (`months`), this month by default; a month that hasn't started is
refused. Everything is compared with the month before (`department.previous`,
`team[].previous_performance`). This month's report counts what is due in the whole month,
so its pending numbers include work that isn't late yet.

### Custom date range (2026-12-20)

The month picker ends with **Custom dates**, which shows *From* and *To* fields, as on the
HR, Finance and Project reports (query `?month=custom&from=YYYY-MM-DD&to=YYYY-MM-DD`). The
period helpers are shared with those reports (`report_period`, `previous_period`,
`period_label`, here in `dm_report.py`): a half, reversed, not-yet-started or over-a-year
range is refused, and the page says so beside the fields rather than asking.

- Posts, tasks, boosts, leads and Meta insights are counted over the range's own days (they
  were already read by date; a boost's spend is still shared by the days it ran inside the
  range). The comparison is the **same number of days just before**.
- A client's target is posts a month from its packages: for a range it is scaled by days
  (`scale_targets`, at least 1), and the column reads *Target* instead of *Monthly target*.
- The picked client's Client report follows the range (`get_client_report` takes the dates;
  the component gets the report's `first` and `last`).
- `label` / `previous_label` name the periods. In a range the cards say "… in the previous
  period", the score line "Up 4 on the previous period (70)", and the panels name the
  earlier dates (`tileMetric` gains `previousLine`'s `label`; Finance's card panels use it
  too). Fixed wording says "in this period". The PDF is named
  `digital-marketing-report-<from>-to-<to>[-client].pdf`.

## What counts

**Posts** are the content calendar's posts due in the month (`publish_on`), cancelled ones
left out (`content_performance.scored_posts`, the Performance page's rules). A post is
*planned* when it is due in the month and *delivered* when it is published (on time or
late). Its timing and score come from `content_performance`: on time 100, late 60, missed
0, less 10 for each change the client asked for.

**Post kinds.** The team adds its own post types, so `kind_of` reads the type's name: a name
with "reel" is a reel, "video" a video (Video, Ai video, presentation video), "article",
"newsletter", "blog", "caption" or "copy" written content, and anything else a poster (Post,
Carousel, Story, Grid Poster).

**Tasks** are the tasks of Digital department projects and every content post's task, due
in the month (or made in it, when they have no due date), cancelled ones left out
(`MonthData.load_tasks`). *Completed* is status Completed; *on time* is completed on or
before the due date, *delayed* after it; *pending* is not completed; *overdue* is pending
and past its due date by the work calendar (`period_cutoff`).

A past month stands **as it ended** (2026-12-15, the owner: "in every report the month should
show its correct value"): a task counts as completed only when it was completed by the month's
last day (`work_calendar.done_by`), and overdue is judged the day after it
(`work_calendar.period_cutoff`), so a task finished later was still open, and overdue, then.
A post counts as published only when it went out by then (`content_performance.timing`'s
`upto`). The month that runs counts to today, as before.
Still read as they are now (no history kept, or not done yet): active campaigns, the monthly
target (enabled packages), clients connected to Meta, engagement (Meta's lifetime numbers as of
the last sync), leads, revisions and who is on a task.

## Client picker and drill-downs

**Client**: All clients, or one of the month's clients (`?client=`). It narrows section 2
to that client; sections 1 and 3 stay department-wide (section 1 says so), because the
department score and the team's ratings are about everyone's work. The PDF is the whole
department, followed by the picked client's Client report (see *The download*).

### The picked client

With one client picked, section 2 ends with that client's **Client report** for the month,
the same as the Client report page shows for the first to the last day of the month
(`DmClientReport.vue`, which shows the shared `components/ClientReportBody.vue`; see
`docs/client-report.md`): the Meta account notices, the highlights, the Instagram and
Facebook numbers (summary, followers, reach, views, engagements and engagement rate against
the days just before, the daily charts, follower growth, post formats, interactions,
profile actions, best time to post, the Instagram audience and the top posts), the content
calendar (posts due, published, on time, missed, still to come, open and overdue tasks, and
where the posts are in approval) and the definitions. Owner's ask, 2026-12-18: "need full
details in the same like client report based on the selected client", on the page and in
the PDF. `get_client_report(customer, month | from_date, to_date)` builds it with `client_report.build`, after
the report's own check (`require_access`); only the client's Meta connections the viewer
may see are read (`visible_connections`), so a Digital department head sees it without
being able to open the Client report. **Open the Client report** opens it on the same
client and month.

**Drill-downs**: a number card (StatTile `action`), a person's name, a client card's Posts
/ Tasks / Boosts buttons and a campaign's name open a side panel (`SlideOver`) listing what
lies behind the number: tasks with client, assignees, due and done dates and whether they
were on time, late, overdue or pending; posts with client, kind, date, campaign and timing;
boosts with their post, dates, status and this month's share of the spend; campaigns;
clients by leads or spend. The page builds the list (`buildDrill` in `dmReport.ts`) from
`details` in the report.

Every figure in a person's row of the team table (all but Campaigns, which counts posts,
not their tasks) is a button too: it opens that person's tasks behind the figure — done,
on time, delayed, pending, overdue, sent back, or the finished tasks that made a poster,
reel, video or written piece — with the figure and what it counts in one plain sentence
(`tasks` and `rule` on the column in `DmTeamSection.vue`). Whether a task made a poster,
reel, video or written piece is `made` on the task row, from `dm_report.made_kind` — the
same rule the person's Posters / Reels / Videos / Content counts use (`made_by`), so the
list and the figure never disagree. The fields:

- `details.tasks`, `details.posts`, `details.boosts`: the month's rows in short form, at
  most `DETAIL_LIMIT` (500) of each; `details.truncated` names a list that was cut, and
  the panel then says the page's counts include more than it lists.
- `details.campaigns`: the active campaigns counted in section 1, under their first
  spelling (`MonthData.campaigns` keeps it).

Department expenses (N/A) opens nothing.

## 1. Overall department performance

| Item | From |
| --- | --- |
| Active clients | Customers with a post or task in the month, a boost that spent, a lead or a connected Meta account (its followers and reach still belong in the report); each has a row in section 2 |
| Active campaigns | Each client's campaign names on its posts (case and spaces ignored), plus HD Content Campaigns not Completed that run in the month. The post's Campaign is free text ([content-calendar.md](content-calendar.md#campaign-is-free-text)); the team often writes the post's topic there, so this count can be high |
| Tasks assigned, completed, delayed, pending, overdue | The month's tasks, above; delayed is completed after its due date |
| Team productivity % | Tasks completed ÷ tasks assigned |
| Posters, reels, videos delivered | Published posts of each kind, with the planned number |
| Monthly ad spend | Meta boosts that spent (Active, Paused, Completed). Meta gives a boost's spend for its whole run, so one that ran over two months has its spend shared by the days in each. Per currency |
| Department expenses | **N/A**: expense claims live on the ERP site per person, not per department ([expenses.md](expenses.md)) |
| Leads generated | Meta lead-ad leads (`HD Meta Lead`) submitted in the month, Ignored ones left out |
| Department performance score | The average of the parts that have numbers: tasks completed %, tasks on time %, the content delivery score and the client approval rate. Each part is shown with it |

Each card shows last month's number and an arrow for the change.

## 2. Client-wise monthly performance

A table of every client to scan (published / planned, monthly target, on time, approval
rate, reach, leads, ad spend, pending, score); a client's name opens its card, which holds
the rest. The busiest client's card is open.

| Item | From |
| --- | --- |
| Instagram and Facebook followers, opening and closing, growth | `HD Meta Daily Insight.followers` (all the client's accounts added up): opening is the last count recorded before the month (up to 62 days back), closing the last in it. Meta only gives followers for "now", so a month without a sync has none (—) |
| YouTube subscribers | **N/A**: not connected yet |
| Total reach, Views, Profile visits, Link clicks | The month's daily insights added up (`meta_insights.totals`) |
| Impressions | **N/A**: Meta retired them; Views replace them |
| Engagement rate; likes, comments and shares | The month's posts (`meta_insights.engagement_rate`, `content_totals`) |
| Leads generated | Lead-ad leads of the client's projects |
| Monthly target vs achievement | Posts a month in the client's enabled content packages ([content-calendar.md](content-calendar.md)), against posts published. No package: — |
| Posters, reels, videos planned vs delivered | The client's posts due in the month, by kind |
| Google Business Profile | **N/A**: not connected yet |
| Ad spend, cost per lead | The client's boost spend; spend ÷ leads, per currency |
| Campaign-wise performance | Each campaign on the client's posts: posts planned, published, on time, and its posts' boost spend |
| Client approval rate | Of the posts the client decided on (`client_decided_on`, or asked for changes), the share approved without asking for changes |
| Pending deliverables | Posts due and not published (missed ones in red), and the client's open tasks |
| Account performance score | The client's content delivery score |

A client with no Meta connection says so; one whose numbers haven't come yet, or with reach
reports switched off, says that instead of showing zeros.

**The card's layout** (redesigned 2026-12-14, when the owner found the text-and-lines card
unattractive): four number cards first (published against the target with a meter, the account
score with a meter in its tone, pending deliverables in red when any were missed, leads
generated with the cost per lead); then side by side a **Deliverables** card (a ring of
published against the monthly target, or against what was planned without one, and a bar per
kind in the palette's blue, violet and cyan) and a **Social media** card (each platform with
its mark in its channel colour, opening → closing and the growth as a green or red chip, the
month's figures as small tiles); then small cards for ad spend, cost per lead, approval rate and
Google Business Profile. The ring is `DonutChart` from the sales dashboard.

## 3. Team performance

Everyone assigned a task of the month or on a post of the month, best performance first. A
table on wider screens (the name stays in view while scrolling), a card per person on
phones.

| Item | From |
| --- | --- |
| Designation / role | Their Employee designation where the site keeps one, else Digital Marketing Head, DM Coordinator or DM Employee |
| Clients handled | Customers of their tasks and posts |
| Tasks assigned, completed, on time, delayed, pending, overdue; completion and on-time % | Their tasks of the month (a shared task counts for each person) |
| Posters designed, reels and videos edited, content written | Their completed content tasks: a Designer task on a poster, a Video Editor task on a reel or video, any Writer task; a one-task-for-the-post task (role All) counts for its post's kind |
| Campaigns managed | Campaigns on the month's posts where they are the marketer |
| Revisions / rework | Times their tasks were sent back on review or reopened |
| Average task completion time | Days from a task's start date (or its creation) to its completion |
| Individual productivity score | Their Scoreboard score for the month (`team_dashboard.score`), so the two never disagree ([team-dashboard.md](team-dashboard.md)) |
| Performance %, rating | The average of their completion and on-time %; Excellent from 90, Good from 75, Average from 60, else Needs improvement |
| Previous month vs current | Last month's performance % and this month's |

## The download

**Download PDF** (`export_pdf(month | from_date, to_date, customer, pages, outline)`, the same check as the page) sends a 16:9 slide deck
(`dm_deck`, on the shared slide templates; see *The download* in `docs/sales-reports.md`).
Slides: the cover; the department's work (clients, campaigns, tasks, productivity, with
last month); content, ads and leads (posters, reels and videos delivered of planned, leads,
ad spend, the expenses N/A with its reason, the score); how the month's tasks ended (a ring)
beside the score's four parts; delivered of planned and leads by client (bars); the clients
table (published of planned in red under the monthly target); social media (followers from
the start to the end of the month, reach, engagement) when a client has Meta connected; the
team (performance and content made, bars); the team table. Every sentence is worded in
Python.

With a client picked, the page sends it as `customer` and the deck goes on with that
client's Client report for the month: the Client report PDF's slides (`client_report.client_slides`, its
cover first), at the deck's normal size, under the Client report's own running head and
foot (`Deck.section`, so a slide always says which report it belongs to). The file is
named `digital-marketing-report-<month>-<client>`.

`pages` keeps to the slides picked in *Choose pages* (`docs/sales-reports.md`), under Department,
Clients (with social media and the picked client's Client report) and Team.

## Not done yet

- YouTube and Google Business Profile: no connection exists (the Client report's later
  phases).
- Department expenses: the ERP site's expense claims aren't tagged with a department.
- Sync now for every client at once: each client's Meta numbers are read again from the
  Client report.


## The drill-down panel

Every number that opens `SlideOver` shows the same plain panel (shared by the three monthly
reports: `desk/src/components/drill.ts`, `DrillSummary.vue`, `DrillList.vue`): the title and
month; the number with a few words beside it; one sentence on what it counts; "Last month: X
(up/down Y)"; for a person or a project a short list of their figures; then the rows behind
the number under a plain heading ("The overdue tasks", "Hours per person"). The footer has
Copy (the panel as text) and Close. No badges, bars or "metric / calculation rule" tables:
people found those hard to read.
