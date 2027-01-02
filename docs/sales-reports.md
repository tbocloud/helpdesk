# Sales reports

**Status:** built 2026-12-14. This document is the living source of truth for the feature;
update it with every change.

Two monthly reports from the owner's sample sheet (a salesperson's 73 leads: number cards,
leads by stage with a chart, active clients by stage, a meeting and proposal tracker, key
observations):

- **Sales report** (the Sales Employee report): Sales → Sales report, `/helpdesk/reports/sales`,
  `SalesEmployeeReport`. One salesperson's month, or everyone's (*All* in a manager's picker).
- **Sales Head report**: Sales → Sales Head report, `/helpdesk/reports/sales-head`,
  `SalesHeadReport`. The team's month, with its sales and each person's targets, or one
  salesperson's part of it from the same picker.

Each downloads as a **slide deck** (a 16:9 PDF, "Download slides"), as the owner asked for
every report's download (2026-12-14): see *The download*.

## Where the figures come from

Everything is read live from the ERP site through the Leads proxies (`helpdesk/api/leads.py`),
as the signed-in person, so the site's sales scope decides whose leads they see. Nothing is
stored on the hub, and the ERP site needed no change: the reports use `get_overview`,
`list_leads`, `get_lead` and `get_proposal_money` (TBO Smart `hub-leads-api.md` §2.1, §2.4,
§2.8).

- **Stage figures stand at the month's end**: total leads, active pipeline, interested, the lost
  stages and Leads by stage count where the leads stood on a past month's last day, and where
  they stand today for the month that runs (the overview's `pipeline`). A past month sends
  `stages_on` (its last day, `stages_asked`) to `get_overview` (TBO Smart `hub-leads-api.md`
  §2.4), which counts each lead's stage from its stage log, owners being today's; the report's
  `stages_on` is the day the ERP site says it counted, null for today. The owner found the
  figures not changing with the month confusing (2026-12-15). An older TBO Smart drops the
  argument and counts them now: the page says so ("The ERP site can't count a past month's
  stages yet"). On a past month the stage cards open their stages and the rows link nowhere, because the Leads list
  is today's; the texts and the slides say "on 30 Apr 2026" or "today" (`stagesWhen`,
  `stages_when`).
- **Activity is the month's**: meetings, proposals sent, won, lost and new leads are the overview's
  `totals` for the month (the 1st to today while it runs; the whole month once over), and last
  month's whole month beside them.
- **Active pipeline** is the leads in an Open or Ongoing stage. The **Closed / lost** card's
  number is the month's lost (`lost_month`, the overview's `totals.lost`, against last month),
  because the card lists the Leads list's `lost` metric for the month and the owner found 30 on
  the card but 2 in the list confusing (2026-12-15); under it, the leads in a Lost stage now
  (`lost`: Closed – Lost, Not Interested, Wrong Number, Small Business), which the Leads list
  cannot open in one list (its stage filter takes one stage).
- **Every number card explains itself** (2026-12-15, the owner asked what each card counts):
  `StatTile`'s `hint` prop puts a sentence in a tooltip on hover and keyboard focus, marks the
  label with an info icon and gives screen readers the same text. Total leads reads "assigned to
  <name>" for one salesperson, "in the lead database" for everyone. Interested is
  the stage today, so it can differ from a target's interested count, which is the month's; On
  Hold and leads won before this month are counted only in Total leads. The slides' cards use
  the same wording.
- **Every number card opens its details** (2026-12-24, the owner asked for it) in a panel from
  the right (`SalesCardPanel`, on the shared `SlideOver`), never by leaving the report. On both
  reports the At a glance cards list the leads they count: the client, the contact and number,
  the *Lead owner* and who it is *Assigned to* (everyone with an open assignment or follow-up on
  it: the row's `assigned_to`, TBO Smart hub leads API v1.53; left out while the ERP site is
  older), the stage and the next follow-up, red with "Overdue"
  once its day has passed (not on won or lost leads). The rows are the Leads list's own
  (`helpdesk.api.leads.list_leads`, the same `metric` or stage the card counts, `leadsQuery`),
  50 at a time with Load more; a row opens its lead and *Open in Leads* opens the whole list
  there, to filter it. *Proposals value* lists the month's proposals with each lead's latest
  quotation. The Sales section's other cards list what the number adds up: *Invoiced* the
  month's invoices, *Collected* its receipts (`invoices`, `receipts` of `get_proposal_money`,
  TBO Smart v1.51 or later; an older one: the panel asks for the update), *Still to collect*
  and *Overdue* the payment splits outstanding now. The ERP site sends at most 300 rows of
  each. On a past month Total leads, Active pipeline and Interested open their stages as they
  stood then, since the Leads list is today's. A name under Invoiced by salesperson opens
  that person's Sales report.
- **Follow-ups overdue card** (2026-12-23, the owner asked for it on the page and in the
  slides): `summary.overdue`, the overview's `totals.overdue`, red with an alarm clock. It is
  the count now, whichever month is picked, and lists the Leads list's `overdue` metric. The
  eight cards stand four to a row: the leads now, then the month. In the slides it is on the
  cover and at a glance (`overdue_card`). Both sales reports share the cards.
- **No "Active clients by stage" section** (removed 2026-12-21 at the owner's request): neither
  report, in the hub or the slides, lists the leads in each active stage. Leads by stage
  already counts them, and its rows open the Leads list for a stage.
- **Meeting & proposal tracker**: the leads behind the month's `meetings` and `quotations`
  metrics, each once. *1st meeting* is yes when it was met this month or stands at First
  Meeting Completed or later; *Proposal sent* when it was sent one this month, stands at
  Proposal Sent, Negotiation or Closed – Won, or its latest quotation or proposal was sent.
  **Remarks** are the lead's newest note, else its newest meeting's text, without markup and
  cut at 200 characters, for the first 15 rows only (`REMARKS`): each is one more read of a
  lead, and the hub and the ERP site share a worker pool. The remark is read from the site
  directly (`call("get_lead")`), not through the hub's lead page, whose BD check has nothing to
  add for a lead the site itself listed.
- **Sales targets** (the Sales report): the salesperson's own targets for the month, read as
  the Sales Head report reads everyone's (`people_targets`, the same figures and *behind*
  rule as below), with who set them ("Set by …", `assigned_by_name`); none set says so. They
  sit under the number cards, and a manager sees the picked person's. Anyone may read only
  the targets of the month they may read (`report_person`).
- **Key observations** are written from the numbers (`employee_observations`,
  `head_observations`): what was won, meetings against proposals naming up to five clients met
  with no proposal yet, the largest stage, not responding at 20% or more of the leads, follow-ups
  needed and overdue, lost at 30% or more with the month's commonest lost reason, stale leads, and
  last month. The Sales Head report adds the top seller (most invoiced), who held no meeting, who is behind the
  month's pace on a target and what is overdue from won deals. A tone (good, watch, act now) only
  where it says how it went.

A part the ERP site refuses (`list_leads`, `get_proposal_money`, a target's figures) is left
out with its message in `errors`, shown in its section; the rest still shows
(`sales_dashboard.read_parts`).

## Loading

Every figure is a read of the ERP site, so the page loads in steps (2026-12-24, the owner found
the reports slow and the page blank meanwhile):

- **Two steps** (`useSalesReport`): first `brief=1`, the number cards, the money and Leads by
  stage in three reads; then the whole report, with placeholders in the place of the rest.
  The CEO report's Sales part asks for the brief one only.
- **A few reads at once** (`call_many`, `READS_AT_ONCE` 4, because the hub and the ERP site share
  a worker pool): the targets' figures (`warm_figures`), the tracker's remarks and the overdue
  counts. A read that fails there is asked again on its own where the page says why.
- **One answer instead of one per person**: what each salesperson invoiced is added up from the
  money's `invoices` (TBO Smart v1.51), and the overdue leads per owner come with the overview
  (`by_owner[].overdue`, `totals.overdue_leads`, v1.52). An older TBO Smart is asked per person.
- **Kept 5 minutes** (`kept_report`, `REPORT_TTL`), per person, company and month, unless a part
  failed: opening it again, or its slides, reads nothing. The person's own change to a lead or
  to someone's targets drops it.

## Sales Head report: the rest

- **The Salesperson picker** (2026-12-30, the owner asked for it, as on the Sales report;
  `employee`, kept in the address): *All*, the whole team, is the default; a name narrows every
  section and the slides to that person's leads, money, targets and tracker
  (`build_head(first, employee, …)`). It offers the people the Sales report's picker does
  (`person_fields`). What only compares people is left out for one person: Follow-ups overdue
  by lead owner, Invoiced by salesperson, and the top seller and most meetings notes and badges.

- **Sales**: what was **invoiced** in the month (Sales Invoices posted on the leads, TBO
  Smart's `invoiced`; "—" from an older TBO Smart), proposals value (`get_proposal_money`),
  collected (`advances`), still to collect and overdue (now), and each salesperson's invoiced
  value (`sales_dashboard.invoiced_by_person`). Revenue is what was invoiced, never the won
  value typed at Closed – Won (2026-12-21, as on the Sales dashboards,
  [sales-dashboard.md](sales-dashboard.md)). A won deal is worth **what was invoiced and
  paid**: the Won tile and the "Won this month" note, in both reports and their PDFs, give
  the month's `invoiced` (left out by an older TBO Smart) and `advances` (for the Sales Employee report, that person's leads: `sales_money(owner=…)`),
  never the won value (2026-12-21).
- **Follow-ups overdue by lead owner** (2026-12-24, the owner asked who has the overdue
  follow-ups; `SalesOverdueSection`, under the number cards, on the page only): the leads past
  their follow-up day now, per lead owner, most first, beside that person's open leads. A name
  opens the Leads list's `overdue` metric for them, and each count is that list's own total
  (`overdue_by_owner`; how it is read: *Loading*). It is not cut to the sales team, and leads
  nobody owns are the last row, "No owner", which opens nothing (the list has no such filter).
  A lead counts once here; the card counts follow-ups (TBO Smart's `overdue_follow_ups`), so
  the rows can add up to less than the card. The Scoreboard's `follow_ups_overdue` goes by whom
  a follow-up is allocated to, not the lead's owner. The section is left out when none is overdue.
- **Team performance**: the overview's `by_owner` cut to the sales team (`only_sales_team`,
  the Sales Employee role), with what was invoiced on their leads and how many of their
  counted targets they reached; most invoiced first, then most won. A name opens that person's Sales report.
- **Sales targets**: each person with targets this month (`target_people`, `targets_for`, through
  `people_targets`, which also names who set them), every
  target that counts something against what they reached (`sales_targets.progress_for`, the
  same figures as Sales targets), KPIs with their state; information-only targets are left out.
  A target is **behind** when its percent is below the share of the month gone
  (`month_elapsed`, 100 once the month is over).

## Who sees what

And whoever's company role ticks it, for the company they are working in
([companies.md](companies.md#roles--permissions-owner-2026-12-22)); the ERP site still decides
its own figures by the person's roles there.

| Who | Sales report | Sales Head report |
| --- | --- | --- |
| Anyone with Leads (`can_use_leads`) | their own month | — |
| Sales Heads, Sales Managers, whoever sets targets (`can_see_head_report`: `manages_sales` or `can_give_targets`) | anyone's, from a picker of the sales team | yes |

**All** in the picker (2026-12-29, the owner asked for it; `employee=all`) is the same report
for everyone in the manager's scope, on the page and in the slides: the ERP site is asked with
no owner, so it counts what the Sales Head report counts, leads nobody owns included. The
targets are the whole team's, and the tracker and the deal board name each lead's salesperson.
It needs what the Sales Head report needs (`require_head`).

Someone else's month is refused unless the person may see the Sales Head report
(`report_person`); the ERP site still refuses a salesperson outside their sales scope. The
Sales Head report also refuses BDs and Company Sales Users (`leads.refuse_team`). `get_user`
sends `can_see_sales_head_report`; the menu item and the route follow it. Both routes are on
the Sales Employee wall's list (`SALES_EMPLOYEE_ROUTES`).

## The download

`export_employee_pdf(month, employee, pages, outline)` and `export_head_pdf(…)`, with the same
arguments, send a slide deck:
`helpdesk/templates/sales_report_pdf.html`, built on the shared slide templates
(`helpdesk/templates/slides/base.html` and `macros.html`) and `helpdesk/report_slides.py`.

- **16:9 pages** of 338.7 × 190.5 mm, one 1280 × 720 px slide each (`SLIDE_OPTIONS`). The page
  margins are zero in the template's `.print-format` rule: Frappe's `get_pdf` reads margins
  from there and otherwise adds 15 mm above and below, which pushed each slide's footer onto a
  page of its own.
- **The company letterhead** (the site's default Letter Head, `report_brand`): its header and
  footer across the cover, and on no other slide, in every report's deck (the owner asked,
  2026-12-21; until then the header sat small in every slide's top-right corner, asked for
  2026-12-14), so each slide has its whole width. Without a Letter Head the cover
  is plain teal. The sales decks are the exception (2026-12-22, see *The sales decks'
  design*): the Letter Head's header on the cover only, and its footer on a closing slide
  at the end only.
  `send_report_pdf` puts `brand` in every report's context, so the A4
  company overview prints it too, through `helpdesk/templates/report_letterhead.html`.
- **Any report's deck**: `report_slides.Deck` collects slides (`cover`, `tiles` (number
  cards, `per_row` to a row, each with an optional change chip and a split by part),
  `charts` with up to three cards of a ring, bars or day-by-day columns, `table` split over
  slides, `review`, `notes`, `heat` (a weekday by time-of-day grid)) worded by the caller
  (a table row's `_tone_<key>` colours a cell, `_sub_<key>` adds a small grey line under
  it, such as a client's ID under its name), and `send_deck` renders them with
  `helpdesk/templates/slides/deck.html`. `Deck(large=True)` sets the type at presentation
  size (18px body, 48px figures) with eight table rows to a slide: the Client report, shown
  to clients, uses it. `Deck.section(eyebrow, foot)` changes the running head and foot
  for the slides added after it (each slide keeps its own), so the Digital Marketing deck
  can carry a client's Client report slides under that report's head. The HR, Finance,
  Digital Marketing, Project Head and Client report downloads use the deck.
- **The sales decks' design** (the owner's "Sales Head Report — Design C", 2026-12-22): light
  slides with white rounded cards, an orange running head, and a colour key and the
  page number in the foot. The cover is white: the Letter Head's header across the top (without a Letter Head, the
  brand logo, `brand.logo`, else the brand name), "Monthly sales review", the title
  with its last word in orange, the month, who prepared it, and four staggered cards (what
  the month's wins are worth in short money such as ₹6.45L, leads in progress, meetings held against last
  month, follow-ups overdue). The deck ends on a "Thank you" slide over the Letter Head's
  footer (`brand.letter_head_footer`) when the site has one (the owner asked, 2026-12-22:
  the footer on the last page, not the cover; the notes slide is full, so it gets a page
  of its own). The Sales Employee report shares the template, so it has the same
  look without the head-only slides. What the wins are worth (`won_worth`) is what was
  invoiced, else what was paid (an older TBO Smart), else the number of deals when the ERP
  site counts no money: never the won value. The icons are Lucide's, inlined as SVG
  (`slides/icons.html`, generated from `desk/node_modules/lucide-static`), since
  wkhtmltopdf can't load an icon font.
- **Slides**, each worded and laid out by `sales_report.deck` (one function per slide):
  1. **Cover** (`cover_slide`).
  2. **<Month> at a glance** (`glance_slide`): won this month (`won_worth`, "invoiced, paid" under it,
     and up to two clients won, from the tracker, a line each), Total leads, Interested, Active pipeline, Closed / lost and Follow-ups overdue cards, an
     All leads ring (active, lost, won, on hold: the `On Hold` stage type, `summary.hold`),
     and the month's funnel (new leads → meetings → proposals → won), each step's share of
     the new leads and, between steps, how much of the step before carried on (green from
     50%, amber from 20%, red under).
  3. **Leads by stage** (`stages_slide`): the working stages as bars coloured by what they
     say: fresh (New Lead, Contacted, Email Sent; teal), stuck (Not Responding, Follow-up
     Required, Old Follow-up; amber), moving towards a deal (the rest; green); the lost
     stages in red; Won and On hold cards.
  4. **Sales value** (Sales Head report, `sales_slide`): what was invoiced, proposals,
     collected, to collect and overdue as columns (none while the ERP site has no
     `get_proposal_money`; "—" for invoiced from an older TBO Smart), the top seller by what
     was invoiced on their leads, and each salesperson's meetings · proposals. The design's
     "Won value" column is Invoiced: revenue is never the won value (see *Sales Head report:
     the rest*).
  5. **Team performance** (Sales Head report, `team_cards`): four cards a slide, most
     invoiced first, each with a badge (top seller, most meetings, behind targets, no
     meetings), the month's counts, what was invoiced and targets reached.
  6. **Sales targets, head to head** (`targets_slide`): two people a slide (the Sales
     report's one person alone), every target as a bar of its percent from the middle out,
     the month's pace as a dashed line ("21 of 31 days ≈ 68%"); green reached, teal on pace,
     red behind. A pair with more than 9 targets goes on in a second slide.
  7. **Deal board** (`board_slide`): the tracker's leads in three columns, met with no
     proposal yet, proposal sent and won, each with its stage, salesperson and latest
     remark; a lead lost since stays where it got to, its stage in red. Under the won cards,
     what the month's wins are worth and what is next to convert. More than 3 leads in a column go on
     in another slide.
  8. **Key observations & next moves** (`notes_slide`): the observations in Act now (danger),
     Watch (warning) and Good & notes (the rest), four a column, and a Next moves line from
     the numbers (`next_moves`: overdue follow-ups, met leads to send proposals to, money to
     collect or chase, untouched leads).
  9. **Thank you**, over the Letter Head's footer, only when the site has a Letter Head
     footer.
- **Colours carry meaning only** (the owner asked, 2026-12-21; the tones `GOOD`, `PLAIN`,
  `WATCH`, `BAD`, `MUTED` in `sales_report.py`, drawn by the template's classes): green is
  won, reached or collected; teal a figure in progress; amber needs attention; red lost,
  behind or overdue; gray on hold or nothing yet. Amber and gray figures use darker shades
  than their bars, and small text sits on its tone's soft background, for contrast. A
  stage's bar never takes the ERP site's colour for it, which was decorative.
- **Long text stays in its box**: company names on the deal board, and names beside a bar or
  a figure, take one line and end in "…" (`.clip`, in a `table.fixed`); a team card's name
  wraps to three lines at most in a header of fixed height, so the four cards' rows line up.
  The Meetings chip says "↑ from 9", as on the cover: a longer one doesn't fit its card.
- **Charts are inline SVG worked out in Python**: wkhtmltopdf's WebKit has no flexbox, grid or
  canvas, and it drops a dashed circle's dashes after the first, so ring slices are SVG paths
  (`report_slides.donut`, `ring_slice`) and bars are widths (`bars`). Amounts on slides are in
  whole units (`whole`).

### Choosing the pages

The PDF button of the Sales, Sales Head, CEO, Finance, HR monthly, Digital Marketing and Project
reports opens **Choose pages** (`desk/src/pages/reports/ChoosePagesDialog.vue`; the owner picked
it from two designs, 2027-01-02). Sections stand on the left with a tick box each (a dash when
only some of their pages are in), the PDF's pages on the right with a sketch (`PageSketch.vue`)
and a Remove or Add button each. On a phone the sections are a list that opens. It opens with
the sections on the page ticked, and downloads the pages left, or shows their sections on the
page under a **Picked** tab.

- **The pages are the download's own.** The dialog calls the export with `outline=1` and the
  page's filters, and gets its slides instead of the PDF (`report_slides.outline`: id, section,
  title, and the layout its sketch draws). So the list follows the data: 30 clients are three
  table pages.
- The download then takes `pages`, the ids kept (`report_slides.pick`); none is all of them. The
  report is built whole both times and the slides left out are dropped, so every deck works the
  same way whatever template it has.
- **An id** is the section and a short code of the title (`slide_ids`), so it holds while the
  figures move. When a picked page is gone by the time of the download, it is refused with the
  reason ("The report has changed…") rather than sent short.
- **Every page can go**, the cover and the closing page too. The cover's headline figures belong
  to a section (`hero_of`) and go when none of its pages is left, so a removed section's figures
  don't stay on the cover.
- `useReportSections` (`desk/src/pages/reports/reportSections.ts`) holds a page's tabs, what it
  shows and the address (`section`, and `sections` when picked). Each report lists its sections
  with a label; the keys are those its deck gives its slides (`Deck.part`, `deck_pages`,
  `Slides.part`).
- Sales has Summary (number cards, observations), Targets and Pipeline (stages, tracker, deal
  board), as tabs on the page too; Sales Head also has Sales and Team.

**Choose sections** (`ChooseSectionsDialog.vue`) stays for the Monthly leave and Recruitment
reports and for Excel files, which have no pages. Those exports take `sections`
("summary,targets"): none is all, an unknown one is refused (`report_slides.read_sections`), and
`Deck(sections=…)` skips the slides of a section left out.

## Files

- `helpdesk/api/sales_report.py`: endpoints, the reports, observations, the deck.
- `helpdesk/report_slides.py`, `helpdesk/templates/slides/` (`base.html`, `macros.html`,
  `deck.html`): the shared slide deck; `helpdesk/templates/report_letterhead.html`: the
  letterhead on the A4 company overview (`division_report_pdf.html`).
- `helpdesk/templates/sales_report_pdf.html`: the sales decks (their look in its `style`
  block, which `slides/base.html` leaves for a deck's own CSS);
  `helpdesk/templates/slides/icons.html`: the Lucide icons as inline SVG.
  `report_slides.short_money` (₹6.45L, ₹1.25Cr; K/M elsewhere) and `number` format the
  slides' figures.
- `desk/src/pages/reports/SalesEmployeeReport.vue`, `SalesHeadReport.vue`, and
  `desk/src/pages/reports/sales/`: the pages and their sections (`SalesTiles`,
  `SalesStagesSection`, `SalesTrackerSection`, `SalesObservations`,
  `SalesMoneySection`, `SalesTeamSection`, `SalesTargetsSection`, `salesReport.ts`).
- `helpdesk/tests/test_sales_report.py`; fixtures `make_sales_overview` and `make_lead_row` in
  `helpdesk/test_utils.py`. FakeCRM's `lead_answers` may hold a function of the call's
  parameters, for an answer that depends on what was asked.

## Not done yet

- Remarks beyond the first 15 tracker rows aren't read.
