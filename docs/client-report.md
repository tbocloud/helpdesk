# Client report

One report per client for the Digital Marketing team: how the client's social accounts did
and what the content calendar delivered, for a week, a month or any period, compared with
the period before, with a one-click PDF to send to the client. A period still running is
compared over the days that have numbers (they end yesterday): "This week" on a Wednesday
is Monday and Tuesday against the two days before, not against a whole week. It replaces the Reach report
(the page and its PDF); the reach numbers themselves are still synced as
[meta-insights.md](meta-insights.md) says. On 2026-12-11 the **Delivery report**
(`ContentReport`, `/content/report`) was merged into it (owner: the Delivery report's cards
and PDF look better, so they move here and the Delivery report goes): see
[The merge](#the-merge-with-the-delivery-report).

Requirement: "Social Media Integration & Client Performance Report" (owner, 2026-12-08).
This is **phase 1**: Facebook and Instagram (Meta) plus the content calendar, for the
content team. Later phases: the report in the client portal (each client sees only their
own), YouTube, Google Business Profile.

Code: `helpdesk/api/client_report.py` (the report, the PDF as a slide deck), the social
numbers in `helpdesk/api/meta_insights.py` (`build_report`), the calendar numbers in
`helpdesk/api/content_performance.py` (`client_delivery`), the shared slide deck
`helpdesk/report_slides.py` and `helpdesk/templates/slides/`, the page
`desk/src/pages/content/ContentClientReport.vue` (route `ContentClientReport`,
`/content/client-report`; the old `/content/reach` and `/content/report` redirect there),
with the types, periods and account notices in `pages/content/socialReport.ts`, the client,
period, report, **Sync now** and PDF in `pages/content/useSocialReport.ts`, and
`components/SocialReportFilters.vue` and `components/MetaAccountNotices.vue`. The Instagram
and Facebook part (summary, the five numbers, the charts, the audience, the top posts) is
`components/MetaInsights.vue` and its definitions `components/MetaDefinitions.vue`. The
report's body (notices, highlights, Meta, content calendar, definitions) is
`components/ClientReportBody.vue`, which the Digital Marketing monthly report also shows
for its picked client; its PDF carries the same slides (`client_slides`).
Tests: `helpdesk/tests/test_client_report.py`, `helpdesk/tests/test_meta_insights.py`.

The Digital Marketing Head's **Monthly report** ([dm-monthly-report.md](dm-monthly-report.md))
puts every client side by side for a month, with the same Meta numbers and calendar rules.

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

**Last 28 days** (the 28 days to yesterday), **This week**, **Last week** (Monday to
Sunday), **This month** (the default), **Last month**, or **Custom** (From and To, at most a
year); the link keeps the period (`?period=`, with
`from` and `to` for Custom). Every social number is compared with the period of the same
length just before (the change on each card, the growth percentage), over the platforms that
have numbers in that period: an account connected since would otherwise read as growth.
Days up to yesterday are drawn, since Meta's numbers for today aren't in yet.

## What it shows

Top to bottom. Each platform keeps its colour on every chart (`--channel-instagram`,
`--channel-facebook`) with a legend or its icon beside it. A number that isn't available
shows **N/A** and the reason, never a 0.

| Section | From |
| --- | --- |
| Account notices | `MetaAccountNotices`: a client with no Meta connection gets only Highlights and the Content calendar |
| Highlights | `client_report.highlights`, below |
| Summary | the period, what it is compared with, and one sentence: reach and its change, the platform that gave most of it, the top post |
| Total followers | `followers` per platform; new followers (`net_follows`, follows minus unfollows) and growth on `followers_before`. Instagram gives follows only from 100 followers |
| Reach, Views, Engagements | `current` per platform added up, the split bar, the change on the period before per platform |
| Engagement rate | the period's posts' interactions ÷ reach, overall and per platform (no change shown: the period before has no post rate to compare) |
| Daily reach by platform | `series[platform].reach` |
| Engagement rate by day | `series` engagements ÷ reach per day, only for days that reached at least 20 people (`MIN_RATE_REACH`); other days are a gap (`null` in `WeekLineChart`, "—" in the tooltip). Meta's daily engagements count every interaction on the account, older posts too, so a day that reached 1 person with 6 interactions read as 600% |
| Follower growth | `series` follows − unfollows, added up from the first day; platforms with `follows_counted` |
| New followers per week | `series` follows per Monday-to-Sunday week |
| Engagement rate by post format | `formats`: per platform and kind, interactions ÷ reach of the period's posts |
| What people did | each platform's `content`: likes (Facebook's reactions), comments, shares, saves and their share (Facebook has no saves: N/A) |
| Profile actions | `profile_visits` (Instagram `profile_views`, Facebook `page_views_total`), `link_clicks` (Instagram `website_clicks`, Facebook `page_total_actions`), `messages`, per platform; N/A with the platform's reason |
| Best time to post | `best_times`: posts of the 90 days to the period's end with reach, by weekday and 3-hour slot (site time), their average rate; four brand steps and the number in every cell |
| Audience by age, by gender, Top cities | `audience.Instagram` (follower demographics, this month); `audience_unavailable` says why when missing (under 100 followers, no account) and that Meta retired Facebook's |
| Top posts | `by_engagement`: the period's top 15 posts by interactions |
| Content calendar | below; shown for every client |
| Metric definitions and notes | a closed section with what each number means, the nightly sync and Meta's delay |

Which metrics Meta refused in the last sync is kept on the connection
(`insights_unavailable`, a JSON list of Meta's metric names), so the report can tell a
refused metric from a real zero. `build_report` returns `unavailable`: `{metric: reason}`
for the whole report (impressions: Meta retired them, Instagram April 2025, Pages November
2025, and Views replace them), and each platform's `unavailable` for its own N/A. Profile
visits and link clicks are fields on `HD Meta Daily Insight`; days synced before they
existed hold 0 until the next **Sync now** (90 days) reads them again.

**Messages** need the second Meta switch and permissions ([meta-insights.md](meta-insights.md#message-counts-a-second-switch));
until then they show N/A with the reason (`platform_unavailable`).

### Highlights

Up to six lines worked out on the server (`client_report.highlights`), each with a tone
(good, attention, info) and always in words:
- Reach and Engagements: up or down 10% or more on the period before; new followers (or
  more unfollows than follows) where Meta counts them.
- The best post of the period (most reach, `social.posts[0]`) and what it reached.
- Posts that missed their planned day; posts waiting on the client's approval; overdue tasks.
- The on-time rate when posts were due.

### Content calendar

From the client's calendar posts due in the period (`content_performance.client_delivery`,
built on `scored_posts` and `summarise`, the same rules as the Performance page):

- **Deliverables**: posts due; **Published**, **On time**, **Missed**, **Upcoming**.
- **Approvals**: posts by stage: in production (Idea to Manager Approved), waiting on the
  client (Client Review), changes requested, approved or scheduled, published.
- **Tasks** of those posts: pending (not completed by the period's end) and overdue (pending,
  past their expected end date by then).
- A past period stands **as it ended** (2026-12-15): a post published after it was not out
  then (missed, or upcoming when its day hadn't come), and a task completed after it was still
  pending. Approvals by stage, the audience and Meta's post numbers are still as they are now
  (the stage history isn't read; Meta's are as of the last sync).

## The PDF

**Download PDF** sends `client_report.export_pdf(customer, from_date, to_date)` (the same
check as the page): a 16:9 **slide deck** on the company letterhead (`client_deck`, which
adds `client_slides` to a deck with `client_heads`' running head and foot, through
`report_slides.send_deck`, as the other reports' downloads), at presentation size
(`Deck(large=True)`: 18px body, 48px figures). Owner's feedback, 2026-12-15: the A4 page's
type was hard to read and the client report should look like a presentation. Every word is
written in Python, so Prettier can't split a translated string in a template. Instagram is
pink and Facebook blue on every chart, always with the platform's name. Slides, in order:

1. **Cover**: the client, the period and what it is compared with, and four headline numbers
   (Total followers, Reach, Views, Engagements; without Meta: posts due, published, on their
   planned day, missed).
2. **Highlights**: the summary sentence, then each highlight with its tone (Going well,
   Needs attention, Worth knowing).
3. **The numbers**: the five number cards (`kpi_cards`), three to a row, each with its change
   chip (▲/▼ and the sign; the colour only adds to it) and each platform's part with its own
   chip, plus **Posts published** (published of due, the on-time rate, missed and still to
   come). The accounts are named under the title.
4. **Daily reach**: a column per day for each platform, every seventh day dated.
5. **Growth and formats**: new followers per Monday-to-Sunday week (the platforms Meta
   counts follows on, added together), and the engagement rate by post format.
6. **What people did**: a ring per platform of likes, comments, shares and saves (Facebook
   counts no saves).
7. **Profile actions**: profile visits, website clicks and messages per platform, N/A with
   the reason.
8. **Best time to post**: the weekday by 3-hour grid in four teal shades with the rate in
   each cell, and the best slot.
9. **Audience**: Instagram followers by age, gender and the 10 largest cities, as shares.
10. **Top posts**: the top 15 posts by engagements, eight to a slide.
11. **Content calendar**: deliverables as bars (missed posts and overdue tasks in red) and a
    ring of where the posts are in approval.
12. **Metric definitions and notes**.

The engagement rate by day and the follower growth line are left out (the weekly bars say
the same). A client with no Meta connection gets the cover, the highlights and the content
calendar.

## The merge with the Delivery report

On 2026-12-11 the Delivery report page (`ContentReport.vue`), its button on the content
calendar, its route (now a redirect), its endpoint `export_delivery_pdf` and its template
`delivery_report_pdf.html` were removed: its page became `ContentClientReport.vue` and its
template `client_report_pdf.html` (replaced by the slide deck on 2026-12-15), with the Client report's Highlights and Content calendar
added. Where both pages showed the same thing, the Delivery report's version stayed. The
Client report's own **Video views** tile, its day-by-day chart, its
**Lowest posts** and **What works best** (average reach per kind) were dropped with their
server fields (`lowest`, `post_count`, `kinds`). **Views** came back the same day as a
fifth number card, on the page and in the PDF, between Reach and Engagements. (The Delivery report had itself replaced the
on-time / late / overdue delivery page on 2026-12-10, whose numbers stay here and on the
Performance page; the Desk query report `Content Delivery` stays.)

## Not done yet

- The report in the client portal, each client seeing only their own (phase 2).
- YouTube and Google Business Profile (phases 3 and 4).
- A branch's own report: a customer's branches are added together.
