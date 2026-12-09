# Client report

One report per client for the Digital Marketing team: how the client's social accounts did
and what the content calendar delivered, for a week, a month or any period, compared with
the period before, with a one-click PDF to send to the client. A period still running is
compared over the days that have numbers (they end yesterday): "This week" on a Wednesday
is Monday and Tuesday against the two days before, not against a whole week. It replaces the Reach report
(the page and its PDF); the reach numbers themselves are still synced as
[meta-insights.md](meta-insights.md) says.

Requirement: "Social Media Integration & Client Performance Report" (owner, 2026-12-08).
This is **phase 1**: Facebook and Instagram (Meta) plus the content calendar, for the
content team. Later phases: the report in the client portal (each client sees only their
own), YouTube, Google Business Profile.

Code: `helpdesk/api/client_report.py` (the report, the PDF), the social numbers in
`helpdesk/api/meta_insights.py` (`build_report`), the calendar numbers in
`helpdesk/api/content_performance.py` (`client_delivery`), the PDF template
`helpdesk/templates/client_report_pdf.html`, the page
`desk/src/pages/content/ContentClientReport.vue` (route `ContentClientReport`,
`/content/client-report`; the old `/content/reach` redirects there).
Tests: `helpdesk/tests/test_client_report.py`, `helpdesk/tests/test_meta_insights.py`.

## Who sees it

The same people as the Reach report did: the content team. Its leads (project managers, DM
Coordinators, the Digital Marketing Head, System Managers) see every client; the rest of
the team the clients whose projects they are on (`member_customers`). Anyone else gets an
empty client list, and asking for a client they can't see is refused. The PDF uses the same
check. **Sync now** still follows `can_handle_credentials(project)`.

## The client list

Every customer the viewer can see that has a content calendar post or a Meta connection.
A client with no Meta connection still gets the calendar part of the report; the social part
says no account is connected. A customer with several connections (branches with their own
Page) gets them added together, and the header names every account.

## The period

**This week**, **Last week** (Monday to Sunday), **This month**, **Last month**, or
**Custom** (From and To, at most a year); the link keeps the period (`?period=`, with
`from` and `to` for Custom). Every social number is compared with the period of the same
length just before (`change` on each tile, the growth percentage), over the platforms that
have numbers in that period: an account connected since would otherwise read as growth.
Days up to yesterday are drawn, since Meta's numbers for today aren't in yet.

## What it shows

### Account (Facebook and Instagram added up, the split underneath)

| Tile | From | Not available when |
| --- | --- | --- |
| Followers | the last follower total synced in the period | never synced |
| New followers | follows minus unfollows | Instagram under 100 followers: Meta gives no follows |
| Reach | the daily reach, added up | |
| Views | the daily views, added up. **Impressions**: Meta retired them (Instagram April 2025, Pages November 2025) and Views replace them, which the tile says | |
| Engagements | the daily engagements, with the engagement rate of the period's posts | |
| Profile visits | Instagram `profile_views` per day | Facebook Pages (not read); Instagram when Meta refuses the metric |
| Video views | the views of the period's videos and Reels | no video or Reel posted |
| Link clicks | Instagram `website_clicks` per day (taps on the profile's website link) | Facebook Pages (not read); Instagram when Meta refuses the metric |

A number that isn't available shows **N/A** and the reason, never a 0. Which metrics Meta
refused in the last sync is kept on the connection (`insights_unavailable`, a JSON list of
Meta's metric names), so the report can tell a refused metric from a real zero.
`build_report` returns `unavailable`: `{metric: reason}` for the whole report.

Profile visits and link clicks are new fields on `HD Meta Daily Insight`; days synced before
they existed hold 0 until the next **Sync now** (90 days) reads them again.

### Highlights

Up to six lines worked out on the server (`client_report.highlights`), each with a tone
(good, attention, info) and always in words:
- Reach and Engagements: up or down 10% or more on the period before; new followers (or
  more unfollows than follows) where Meta counts them.
- The best post of the period and what it reached.
- Posts that missed their planned day; posts waiting on the client's approval; overdue tasks.
- The on-time rate when posts were due.

### Content

Posts published (from Meta, both platforms), Reels and videos among them, likes (reactions
on Facebook), comments, shares and saves (Instagram only) added up; the day-by-day chart
(Reach, Views, Engagements); **Top posts** (the 10 with most reach on the page, 15 in the
PDF); **Lowest posts** (the 5 with least reach, only when more than 5 were posted, leaving
out posts Meta has no numbers for); **What works best** (average reach per kind).

### Content calendar

From the client's calendar posts due in the period (`content_performance.client_delivery`,
built on `scored_posts` and `summarise`, the same rules as the Delivery report):

- **Deliverables**: posts due; **Published**, **On time**, **Missed**, **Upcoming**.
- **Approvals**: posts by stage: in production (Idea to Manager Approved), waiting on the
  client (Client Review), changes requested, approved or scheduled, published.
- **Tasks** of those posts: pending (not Completed or Cancelled) and overdue (pending, past
  their expected end date).

## The PDF

**Download PDF** sends `client_report.export_pdf(customer, from_date, to_date)` through
`helpdesk.utils.send_report_pdf` (a print-ready page where wkhtmltopdf isn't installed): the
client, the period and the accounts; the account numbers with the change on the period
before (N/A with its reason where not available); the highlights; daily reach as bars per
platform (the PDF can't run the chart); by kind; the top 15 and the lowest 5 posts; the
calendar's deliverables, approvals and tasks.

## Not done yet

- The report in the client portal, each client seeing only their own (phase 2).
- YouTube and Google Business Profile (phases 3 and 4).
- Facebook Page visits and Facebook link clicks.
- A branch's own report: a customer's branches are added together.
