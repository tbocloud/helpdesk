# Meta insights

How far each client's Facebook Page and Instagram account reached: reach, views,
engagements, followers, profile visits, link clicks, and how each post did. It is built on
the Meta connection from [meta-publishing.md](meta-publishing.md): the same app, the same
Page token, one connection per project. The numbers are shown in the **Client report**
([client-report.md](client-report.md)), which replaced the Reach report on 2026-12-08 and
adds the content calendar's delivery.

Code: `helpdesk/integrations/meta/insights.py` (the sync), `helpdesk/api/meta_insights.py`
(a client's numbers for the report, `build_report`; Sync now). The page, the PDF and who
sees them: [client-report.md](client-report.md).
Tests: `helpdesk/tests/test_meta_insights.py` (the sync),
`helpdesk/tests/test_client_report.py` (the numbers).

## Switching it on

1. Meta App Review approves `read_insights`, `instagram_manage_insights` and
   `pages_read_user_content` (Meta lists a Page's posts only with it), with a screen
   recording of the Client report (the hub showing a Page's and an account's numbers).
2. A System Manager turns on **Settings → Meta → Enable reach reports**
   (`HD Meta Settings.insights_enabled`). Until then nobody is asked for the permissions:
   asking for unapproved ones would only work for the app's testers.
3. Each client connects Meta again (project → Meta → **Connect again**) and allows them.
   Clients connected before the switch have `insights_allowed` off and the report says so.

The insights permissions are asked for like the ads ones (`connect.INSIGHTS_SCOPES`,
`connect.scopes()`) but are **not required**: a client who declines them still connects
and publishes; `HD Meta Connection.insights_allowed` stays off. `pages_read_user_content`
(`connect.POST_LIST_SCOPES`) is asked for with them but doesn't count for
`insights_allowed`: without it only the Facebook posts are missing (Meta answers the post
list with "(#10) This endpoint requires the 'pages_read_user_content' permission").

### Message counts (a second switch)

The Client report counts the messages people sent each account. Meta gives them only
through the Conversations API, which needs more: `pages_messaging`,
`pages_manage_metadata` and `instagram_manage_messages` (`connect.MESSAGING_SCOPES`)
approved in App Review, a verified business, and the client's Page role with the
Messaging task.

1. A System Manager turns on **Settings → Meta → Count messages**
   (`HD Meta Settings.messages_enabled`; it needs reach reports on).
2. Clients connect Meta again and allow the messaging permissions;
   `HD Meta Connection.messages_allowed` records that they did.

Without either, the report shows N/A for messages with the reason (switched off, or the
client hasn't allowed it). Like the insights ones, these permissions are not required.

## Data

| Doctype | What |
| --- | --- |
| **HD Meta Daily Insight** | One row per project, platform and day, named `<project>-<platform>-<day>` so a re-sync updates it. `reach`, `views`, `engagements`, `engaged_accounts` (Instagram only), `profile_visits`, `link_clicks`, `messages`, `follows`, `unfollows`, `followers` |
| **HD Meta Post Insight** | One row per post, named `<platform>-<Meta id>`. `kind` (Image, Carousel, Video, Reel, Story, Text, Other), `posted_on`, `caption`, `permalink`, `thumbnail_url`, `reach`, `views`, `reactions`, `comments`, `shares`, `saves` (Instagram), `clicks` (Facebook), `interactions`, `content_post` (the calendar post the hub published it from), `insights_note`, `last_synced` |
| **HD Meta Connection** (new fields) | `insights_allowed`, `insights_synced_on`, `insights_error`, `insights_unavailable` (a JSON list of Meta's names of the metrics it refused in the last sync, so the report shows "N/A" instead of a 0), `messages_allowed`, `audience` (JSON: the Instagram followers by age, gender and city, `{"Instagram": {"age": {"18-24": n}, "gender": {"F": n}, "city": {"Kochi, Kerala": n}}}`) |

Both doctypes are System Manager only and read-only in the desk; the API reads them after
its own check. Rows stay when Meta is disconnected and show again once the project
reconnects.

`followers` is only known for "now" (Meta gives no history), so each sync writes it on the
last day it read; days filled in later have 0 and the report ignores them.

## The sync

| When | What |
| --- | --- |
| Nightly (`daily`, `insights.sync_all`) | The last 3 days (Meta can be 48 hours late) and the numbers of posts from the last 30 days, for every Connected project with `insights_allowed` |
| Hourly (`insights.sync_stories`) | Instagram Stories still up: their numbers are gone 24 hours after posting |
| Picking the Page, **Sync now** | The last 90 days, in the `long` queue (`insights.queue_sync`, deduplicated per project) |

Nothing runs while the switch is off. An expired token marks the connection Expired, as
publishing does. Errors go to `insights_error`, which the report shows.

A sync runs in parts: followers, Facebook days, Facebook posts, Instagram days, Instagram
posts, the Instagram audience, and the messages of each platform when `messages_allowed`
(`InsightsSync.run_step`). A part Meta refuses (a missing permission) is named in
`insights_error` and the other parts still run; an expired token or Meta being down stops
the sync, since every part would fail the same way. Followers come first: they are one
cheap call and the report's headline number.

### What is asked of Meta

The names are maps at the top of `insights.py`, the one place to change when Meta renames
a metric.

| Level | Call | Metrics |
| --- | --- | --- |
| Page, per day | `GET <page>/insights?period=day&since&until` (90 days a call) | `page_total_media_view_unique` (reach), `page_media_view` (views), `page_post_engagements`, `page_daily_follows_unique`, `page_daily_unfollows_unique`, `page_views_total` (profile visits), `page_total_actions` (taps on the Page's contact details and action button, the report's "website clicks") |
| Instagram, per day | `GET <ig>/insights?metric_type=total_value&period=day`, one call per day | `reach`, `views`, `accounts_engaged`, `total_interactions`, `profile_views` (profile visits), `website_clicks` (taps on the profile's website link, "link clicks"); `follows_and_unfollows` by `follow_type` asked alone (a breakdown fails a call with other metrics; none under 100 followers) |
| Followers | `GET <page>?fields=followers_count`, `GET <ig>?fields=followers_count` | total now |
| Instagram audience | `GET <ig>/insights?metric=follower_demographics&period=lifetime&metric_type=total_value&timeframe=this_month&breakdown=age` (then `gender`, `city`) | followers per value; nothing under 100 followers, the top 45 cities only. Each sync replaces `audience` |
| Messages | `GET <page>/conversations?platform=MESSENGER` (or `INSTAGRAM`), newest first, with `messages.limit(100){created_time,from}`, stopping at the first conversation older than the range | the messages not sent by the Page or the account, per day; every day of the range is written, zeros too |
| Facebook posts | `GET <page>/published_posts` (with `shares`, `comments.summary(true)`), then `GET <post>/insights` | `post_total_media_view_unique`, `post_media_view`, `post_clicks`, `post_reactions_by_type_total` (added up) |
| Instagram posts | `GET <ig>/media`, `GET <ig>/stories`, then `GET <media>/insights` | `reach`, `views`, `likes`, `comments`, `shares`, `saved`, `total_interactions`; Stories only `reach`, `views`, `shares`, `total_interactions` |

Decisions:

- **Retired metrics don't stop the sync.** Meta retired `impressions` (April 2025 on
  Instagram, November 2025 on Pages) and more Page metrics in June 2026. When a request is
  refused with "(#100) … valid insights metric", each metric is asked alone and the refused
  ones are skipped, named in `insights_error` ("Meta no longer gives these numbers: …") and
  kept in `insights_unavailable`.
  Code 100 without "metric" in the message (an object without insights) is a real error.
- **A Story with fewer than 5 viewers** (Meta's code 10) is kept with a note instead of
  numbers.
- **Facebook videos** are kept by the publisher under their video id; Meta lists them as
  `<page>_<video id>`, so `content_post` is matched on either.
- **Reach is added up day by day.** Meta has no unique reach for an arbitrary period; the
  page and the PDF say a person reached on two days counts twice.
- **Thumbnails are Meta's links**, which expire; the page shows a kind icon when one breaks.

## Who sees it, the pages and the PDF

The Client report, in [client-report.md](client-report.md) (the Delivery report was merged
into it on 2026-12-11). **Sync now** follows
`can_handle_credentials(project)`, like connecting Meta.

## Not done

- Facebook audience: Meta retired the Page demographics (age and gender in March 2024,
  city in November 2025), so the report says so instead.
- Messages from before the client allowed the messaging permissions: the first sync after
  reads the last 90 days, but conversations Meta no longer lists are gone.
- Paid reach: boosts keep their own numbers on `HD Meta Boost` (meta-publishing.md, Phase 2).
- A client-facing view in the portal (client-report.md, phase 2); the PDF is what clients
  get.
