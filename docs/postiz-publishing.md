# Publish through Postiz (LinkedIn, YouTube, Threads)

**Status: built (Step 2, TASK-2026-02716).** This is the spec for what is implemented. The
Step 1 design was agreed with DevOps (Arun) and Sammish; where the build differs, this file
says so.

In the content calendar, an **Approved** or **Scheduled** post has a **Publish** button (it
was **Publish to Meta**). It opens one dialog with two publishers, so the same post can go
to Facebook and Instagram through Meta, and to LinkedIn, YouTube and Threads through our
self-hosted Postiz (TikTok later, for clients outside India). The hub keeps the calendar, the
approvals and the delivery report. Postiz only posts.

Facebook and Instagram never go through Postiz: the [Meta module](meta-publishing.md) owns
them, and the hub refuses them as Postiz targets.

**Out of scope:** ads, Postiz analytics, creating Postiz customers by API (there is no such
API), changing Postiz's code. **X and Pinterest** are out too: Sammish decided on 1 Jan 2027
not to buy X's paid API plan and not to use Pinterest.

## Our Postiz server

These are the facts Arun gave on 15 Dec 2026, from his "Postiz for developers" reference
(Postiz source, v2.26.4). Most API errors come back as `{"msg": "..."}`; the hub shows the
`msg`, redacted.

**Address and version**
- Postiz is at `https://social.teambackoffice.com`, version v2.26.4. The version is fixed;
  Arun announces any upgrade.
- The API base is `https://social.teambackoffice.com/api/public/v1`. The header is
  `Authorization: <key>`.

**Who can reach the API**
- The API answers only the tbocloud server (every tbocloud site: the live hub and the test
  hubs). Everything else gets 403. The office address was removed on 19 Dec, because the
  office Wi-Fi's address changes whenever its router restarts.
- So a bench on a laptop can't reach it, in the office or not. Development uses a test hub
  on tbocloud, Postiz Cloud, or a local Postiz.
- Clients aren't affected: their browser only opens connect links, never the API.

**Organisations and keys**
- Each organisation has its own key, webhook and channels.
- Development uses its own organisation, *TBO Postiz test*, with test channels only, so
  tests can never reach a client's page.
- The live key is made by the Digital Marketing Head and pasted straight into the live hub's
  Settings → Postiz. Keys never go in chat, tickets or code.

**Rate limit**
- 300 posts an hour per organisation.
- Only `POST /posts` counts. Polling, uploads, `GET /integrations` and connect links don't.
- Over the limit, Postiz answers 429 until the hour rolls over.

**Webhook**
- Sent only after a successful publish: `POST`, JSON, from the Postiz server. The body is an
  array with one element per post: `id`, `content`, `publishDate`, `releaseURL`,
  `state: "PUBLISHED"`, and `integration` (`id`, `name`, `providerIdentifier`, `picture`). The
  hub reads none of it; a valid call only triggers the poll.
- Failures aren't sent, nothing is retried, and it isn't signed. Hence the token in the URL
  and `GET /posts` as the source of truth.
- **Send Test** posts a fixed sample (Facebook and Instagram examples with made-up IDs), not
  one of our posts.
- The URL must be public.

**Uploads**
- Images (JPEG, PNG, GIF, WebP, AVIF, BMP, TIFF) up to 10 MB; MP4 up to 1 GB.
- An uploaded file is open to anyone with its link, and Postiz never deletes it. So the hub
  uploads only at send time, and only the media of an approved post that is about to go
  public.

**Connect links**
- `POST /integrations/connect` with `{"integration": "linkedin-page", "redirectUrl": …,
  "allowMultiple": false}` returns `{"url": …}`.
- A link is valid for an hour and can be retried within it.
- While a platform's app is in testing mode, only accounts added as testers can connect,
  the pilot client included.

### Platform status

| Platform | Status (15 Dec; Threads 19 Dec) |
| --- | --- |
| LinkedIn (profile and Page) | App not created yet. Page posting needs LinkedIn's Community Management API approval; until then no LinkedIn account can connect at all |
| YouTube | App not created yet. Video only. Uploads stay private until Google's YouTube audit passes; in testing mode a channel must reconnect every 7 days (the hub shows it as Expired, with Reconnect) |
| X | Out: no paid API plan (Sammish, 1 Jan 2027) |
| Threads | **Connected in TBO Postiz test** (19 Dec, the test account). The Meta app is in development mode, so only that test account can connect. Clients' accounts work only after Meta's App Review, which isn't submitted yet. Posts text, images or video; the account must be public. Connect only through Postiz's screen or the hub's connect link, never the Meta developer portal's token generator |
| Pinterest | Out (Sammish, 1 Jan 2027) |
| TikTok | On hold: blocked in India. Kept in the design; it just won't connect |
| Facebook, Instagram | Never in Postiz |
| Bluesky | No developer app needed, so it is how the whole path (post, poll, webhook) is tested until the other apps are ready. Connected in the Postiz screen (it can't use connect links), then found by Refresh. Proposed as a test channel only |

### TikTok and India

TikTok is blocked in India by the Section 69A order of June 2020, and still is (confirmed by
Arun, 15 Dec). This has four consequences:

- An Indian client can't have or connect a TikTok account. TikTok only makes sense for
  clients outside India, such as our UAE clients.
- If our Postiz server is in India, its calls to TikTok's API may be blocked. Where the server
  is hosted decides whether TikTok can work at all.
- Postiz's TikTok developer app must pass TikTok's audit, which is harder to get from India.
  Until it passes, posts can only be private.
- **Proposal:** leave TikTok out of the pilot. Add it later for clients outside India only,
  and only if the Postiz server can reach TikTok. When it is added, the hub refuses TikTok
  for a client whose country is India.

## Who may, and approvals

- **Connect, remove, publish, schedule, cancel**: `can_handle_credentials(project)`, the same
  rule as Meta and the client's logins: System Managers, the project's managers and lead, the
  Digital Marketing Head. Never project members, coordinators or Sales Employees. The server
  checks every call; the UI only hides what you can't use.
- **Only Approved or Scheduled posts** (`PUBLISHABLE`) can be queued. The sender checks the
  status again when the post is due, and a post that is no longer approved fails with that
  reason.
- **A post already live through the hub can still be queued** (`can_go_out`). Publishing to
  Meta first marks the post Published, and that must not shut out the other networks. It
  stays Published while they go out, also when they are scheduled. A post someone marked
  published by hand can't be queued: it may be on those networks already.
- **Approvals can't be bypassed.** The existing guards stay the only way into Approved:
  `HDContentPost.guard_client_approval` (a post that went to the client needs the client's
  yes) and the Digital Marketing Head's Manager Approved step. Postiz adds no new way in.
- The doctypes are System Manager only. The API acts as the system after the check above.
  The API key is never sent to the browser.
- **Settings → Postiz** is for System Managers only (`check_admin`), like Settings → Meta.
  The key is write-only: it can be replaced or removed, never read back. The Step 1 proposal
  to let the Digital Marketing Head edit it is **not built**; until Sammish agrees, a System
  Manager pastes the key the Digital Marketing Head makes.

## Data

| Doctype | Fields |
| --- | --- |
| **HD Postiz Settings** (single, System Manager) | `enabled`, `base_url` (default `https://social.teambackoffice.com/api/public/v1`, trailing `/` dropped), `api_key` (Password), `webhook_secret` (Password, made on first save). The webhook URL isn't stored: `webhook_url()` builds it from the secret, and Settings → Postiz shows it with **Copy** |
| **HD Postiz Channel** | `project` (required), `customer` and `branch` (set from the project on save), `platform` (LinkedIn, LinkedIn Page, YouTube, Threads, TikTok, Bluesky), `status` (Connected / Expired / Error), `last_error`, `postiz_integration_id` (unique), `display_name`, `profile`, `profile_url` (built from `profile` on save), `picture`, `max_length` (the channel's text limit from `GET /integration-settings/{id}`, read when added), `connected_by`, `connected_on`, `defaults` (JSON: YouTube `visibility` and `made_for_kids`, TikTok `privacy_level`; only the values Postiz takes are kept) |
| **HD Content Publish** (existing child, `meta_publishes`) | New `provider` (Meta / Postiz, default Meta; adding the column fills existing rows with Meta, so no patch is needed), `postiz_channel` (Link), `external_id` (Postiz post id), `sent_on` (when Postiz took it; the poll's range starts from the oldest), `postiz_settings` (JSON: the answers the post goes out with). `target` gains the Postiz platforms. Status gains **Sent** (Postiz accepted it, not yet live). `permalink` holds the live link |

**Which project a channel belongs to.** This reuses the Meta logic:
`content_project_for(customer, branch)` finds the post's project. The fallback copies
`connection_for`: any channel of the same customer, but never one whose project belongs to a
branch. So a branch's channels only ever get that branch's posts.

## Connecting a client (Project → Social tab)

The tab sits next to Meta, with the same visibility rule.

1. **Connect an account**: pick the platform and press **Get link**. The hub calls
   `POST /integrations/connect` with `redirectUrl` back to `/helpdesk/projects/<project>/social`,
   and shows the link with **Copy** (to send to the client) and **Open** (if the person has
   the client's login). The link works for one hour and needs no Postiz login.
2. **Refresh** (page header): reads `GET /integrations` once, brings every hub channel's
   status in step with it (below), and lists under **New in Postiz** the channels no project
   has claimed yet, leaving out switched-off ones and any platform the hub doesn't publish to
   (Facebook and Instagram included). The person ticks this client's channels and presses
   **Add to this project**; the hub creates HD Postiz Channel rows with `connected_by`,
   `connected_on` and the channel's text limit. (Step 1 said `?group=` would narrow the
   list to the client's Postiz customer. It isn't used: the hub doesn't know a client's
   Postiz customer, and the ticks decide.)
3. Postiz customers (groups) are set up in the Postiz UI. The API can't create them, so the
   hub's own `project` link is what it relies on.
4. **Status** follows Postiz:
   - **Expired**, with **Reconnect** (the link again, same platform): a post to the channel
     ended `ERROR` with `Refresh channel needed`. `GET /integrations` has no expiry flag, so
     this error is the only sign. YouTube in testing mode expires every 7 days.
   - **Error**, with "Disabled in Postiz": `disabled` is true on Refresh (someone switched it
     off in Postiz).
   - **Error**, with "Removed in Postiz": the channel has gone from `/integrations`.
   - Back to **Connected** when Refresh finds it enabled again. This includes **Expired**:
     Postiz can't tell the hub whether a sign-in has been renewed, so Refresh after a
     **Reconnect** clears it. A channel nobody reconnected also shows Connected again until
     its next post fails the same way.
5. **Platforms connected by a form** (Bluesky: handle and app password) can't use connect
   links; Postiz answers 400. The organisation's owner connects them in the Postiz screen,
   then presses **Refresh** in the hub. **Add channel** offers only sign-in platforms.
6. **Remove** asks first, then deletes the hub's row. It leaves the channel in Postiz (an
   admin removes it there), and is refused while the channel has Queued or Sent rows.
7. **Defaults**: a YouTube channel has *Default visibility* (Public, Unlisted, Private) and
   *Made for kids* (or *Ask each time*); a TikTok channel has *Who can see videos* (or *Ask
   each time*). Each saves as soon as it is picked, and the dialog starts from it.

## Publishing (the dialog)

The card footer's **Publish** button (shown for Approved and Scheduled posts, to whoever
could use Publish to Meta before) opens one **Publish** dialog with two sections, each with
its own **Publish now** / **Schedule** button:

- **Meta**: the existing `MetaPublishPanel.vue`, unchanged.
- **LinkedIn, YouTube and more** (`PostizPublishPanel.vue`): one tick per channel of the
  post's project (`channels_for`). The channels matching the post's `platforms` start
  ticked. The section is left out when Postiz is switched off and the post has no Postiz
  rows. A post already live through the hub has it in its **Boost this post** dialog; a post
  marked published by hand doesn't.

A channel that can't take this post shows why, and can't be ticked. Whoever may not publish
sees who can; a post that can't go at all (Postiz off, no channels, not approved) shows the
reason, with a link to the Social tab when there are no channels. The section also shows the
caption and media that will go out. Ticking YouTube asks for the video title (the post's
title to start with), visibility and made-for-kids; ticking TikTok asks who can see it and
an optional title. Both start from the channel's defaults, and the titles are checked as they
are typed. Then **Publish now** or **Schedule** with date and time, defaulting to the post's
planned time.

Each channel sent to has a row with a status chip: Queued (with its time), Sending, **Sent to
Postiz** (Postiz has it; the link shows once the network has posted it), Published with
**View post**, Failed with the reason. A Queued or Sent row has **Take off**; a Failed row
has **Retry** (see [Cancel](#cancel)). A channel with a row isn't offered again in the ticks.
The section looks again every 5 seconds while anything is Queued, Sending or Sent.

**Caption:** `caption_for(post)`, the same text Meta gets: the sub copy as plain text (the
title when it is empty) plus the hashtags. Malayalam is already repaired when the post is
saved (`join_malayalam_signs`), so the sender sends the stored text unchanged.

### Early refusals

These are checked in the dialog and again on the server, before anything is sent. A refusal
says what to change.

| Platform | Refused when |
| --- | --- |
| Facebook, Instagram | Always: "Use Publish to Meta" |
| Any | An image over 10 MB or a video over 1 GB (Postiz's upload limits); no text and no media; images mixed with video; more than one video; a MOV, AVI, MKV or other non-MP4 video attached ("Convert it to .mp4"); text over the channel's limit (`max_length` from `GET /integration-settings/{id}`, else the table below). Only JPEG, PNG, GIF, WebP, AVIF, BMP, TIFF and MP4 go out; other attachments (documents, design files) are never sent |
| YouTube | Not exactly one video; title outside 2 to 100 characters; made-for-kids not answered; a visibility other than public, unlisted or private |
| TikTok | Client's country is India (see [TikTok and India](#tiktok-and-india)); no video; privacy level not one of Postiz's four; title over 90 characters |
| LinkedIn, LinkedIn Page | Text over 3,000 characters; more than 20 images |
| Threads | Text over 500 characters; more than 20 images |
| Bluesky | Text over 300 characters; more than 4 images |

The fixed numbers are constants in `helpdesk/integrations/postiz/rules.py` (`TEXT_MAX`,
`MEDIA_MAX`, the title limits). LinkedIn's own video size and length limits aren't checked
by the hub: a video LinkedIn refuses comes back as a Postiz ERROR.

Facebook and Instagram can't be chosen at all: they are never offered on Refresh, and HD
Postiz Channel has no such platform.

TikTok is always sent with `content_posting_method: DIRECT_POST`. With UPLOAD, Postiz reports
"published" while TikTok has only saved a draft.

## Sending

`helpdesk.integrations.publishing.publish_due` (every scheduler tick, as Meta's was) sends due
rows of both providers. **Publish now** enqueues the same job (`process_post`) at once.

1. **Claim**: rows go Queued → Publishing under the post lock, as for Meta, so nothing is
   sent twice.
2. **Media**: the hub sends each file itself with multipart `POST /upload` (field `file`),
   waits for `GET /media/{id}/status` to be ready, and puts the returned `id` and `path` in
   `POST /posts`. Postiz never fetches anything from the hub, so no signed link is needed and
   the Meta media endpoint stays as it is. On our server the status is always ready at once:
   Postiz only processes media with Cloudflare storage and RunPod, which we don't use. The
   check stays as a guard.
   (The task said `upload-from-url` with the signed link. Postiz v2.26.4 refuses any URL
   whose path doesn't end in `.png`, `.jpg`, `.jpeg`, `.gif`, `.webp` or `.mp4`, so
   `…/api/method/…media?token=…` gets 400 "File must have a valid extension". Uploading the
   file also allows AVIF, BMP and TIFF.)
3. **Post**: one `POST /posts` per target, each its own group. With 300 posts an hour this
   costs nothing that matters, and each target can then be cancelled or retried on its own.
   (The task said one call per post because of the 30-an-hour limit; our limit is 300.)
   The target is sent with `type: "now"` when it is due. The hub
   keeps the schedule, so Postpone, a calendar drag and Cancel work exactly as for Meta
   (`move_scheduled_publishing`, `cancel_queued`). Each returned `postId` is stored in its
   row's `external_id`, and the row becomes **Sent**.

### Rate limit

Creating posts is limited by Postiz's `API_LIMIT`: 300 an hour per organisation on our
server. Only `POST /posts` counts.

- A `429` is not an attempt: the row goes back to Queued with `next_try_on` an hour later
  and the note "Postiz's hourly limit is used up; it goes out next hour", so a busy hour
  delays posts but never fails them.
- The poll and other reads stay at one call every 5 minutes.

### Retries

The same as Meta: three tries, 5 then 15 minutes apart, for network errors and 5xx. Any other
4xx fails the row at once.

**Never retried blindly after a timeout, a dropped connection or a 5xx on `POST /posts`**
(`PostizError.answer_lost`), because Postiz may already have taken the post. The hub first
looks for it with `GET /posts` (from 5 minutes before the send, the same channel, the same
words of the caption):

- found → it takes that id, and the row is Sent
- not found, or the look-up fails too → the row fails with "Postiz didn't confirm the post.
  Check Postiz before trying again."

When no connection was made at all (`never_connected`), Postiz can't have the post, so the
row is tried again as usual.

A row left Publishing for 30 minutes is freed as Failed (`free_stale_rows`), with "The post
was interrupted. Check Postiz before trying again."

**After the final failure**, the post's owner, its digital marketer and the Digital Marketing
Head(s) are notified (`tell_failure`).

### Cancel

- **Take off** on a **Queued** row simply drops it.
- **Take off** on a **Sent** row calls `DELETE /posts/{external_id}` (a 404, already gone, is
  fine) and drops the row. Each target is its own group, so this cancels only that one.
- Meta's **Cancel scheduled posts** only takes Meta rows off, and Postiz's only Postiz rows.
- A target that is already live can't be cancelled from the hub.

**Retry** on a failed row first asks "Postiz may have published this. Check <channel> before
sending it again." **Send again now** queues that channel again on its own, now, with the
answers in the dialog (empty answers leave the channel's defaults).

## Completion

- **The poll is the source of truth.** Every 5 minutes, if any row is Sent, the hub makes one
  `GET /posts` call and matches on `external_id`.
  - **Range:** from 5 minutes before the oldest Sent row's send time, to now. The range filters
    on `publishDate`, which for `type: "now"` is the minute the post was created with the
    seconds dropped. Starting at the exact send time could miss a post sent in that minute.
  - `PUBLISHED`: the row becomes Published, with `published_on` and `permalink` =
    `releaseURL`. PUBLISHED is final: Postiz keeps a post QUEUE while the platform processes
    media (checking every 20 seconds for up to 30 minutes), then sets PUBLISHED together with
    the final link, which doesn't change later.
    - `releaseURL` is empty only on TikTok. The row is then Published without a link, and the
      post goes straight to the profile link.
    - One link isn't the post itself: Threads gives the profile page when Postiz can't
      fetch the post's link. It is stored as it comes.
  - `ERROR`: the row becomes Failed with Postiz's `error`, and the failure is notified. The
    error `Refresh channel needed` also marks the channel **Expired** (see
    [Connecting a client](#connecting-a-client-project--social-tab)).
    - **An ERROR post may still be live.** Postiz also uses ERROR when it can't confirm the
      outcome: its 30 minutes of checks ran out ("Could not confirm the post status"), the
      publish call timed out, its retries ran out ("Could not publish after several
      attempts"), or the token failed during the checks.
    - Only two of these have fixed texts, so the hub treats every ERROR alike. The row's
      reason and the failure notification add "Postiz may have published this: check
      <channel>".
    - The hub never resends a Postiz ERROR by itself. **Retry** on a failed Postiz target asks
      first: "Postiz may have published this. Check <channel> before sending it again."
      This is the same rule as "Check Postiz before trying again" after a timeout.
  - **Missing from the answer:** `GET /posts` leaves out deleted posts and posts of deleted
    channels. A Sent row whose post isn't returned fails at once with "Removed in Postiz".
  - Still `QUEUE` after 2 hours: Failed with "Postiz hasn't posted it: check Postiz". Postiz
    settles within about 30 minutes of starting, so 2 hours leaves room.
- **The webhook only makes it faster.** The guest endpoint `helpdesk.api.postiz.webhook`
  checks `webhook_secret`; a wrong or missing secret gets 403. Postiz doesn't document or sign
  the payload, so it is never trusted: a valid call only enqueues the same poll at once.
- **When every target of the post is Published** (Meta and Postiz alike), `refresh_post` sets
  the post **Published**, with `published_url` (Facebook's link, else Instagram's, else the
  first other link) and `published_on`, and adds a timeline line. This is the existing Meta
  code moved to the shared module.
- **A Published post needs a link** (`HDContentPost.validate_published`). When no target
  returned one, each provider offers its fallback, Meta first: the Facebook post, else the
  Instagram profile; then the first Postiz channel's `profile_url`.
- **`profile_url`** is built whenever the channel is saved (so on Add and Refresh) from its
  `profile`: the username, which Postiz sets at connect time and doesn't change on token
  refreshes. A leading `@` is dropped, except on YouTube, whose handle keeps it.

  | Platform | `profile_url` |
  | --- | --- |
  | LinkedIn | `https://www.linkedin.com/in/<profile>` |
  | LinkedIn Page | `https://www.linkedin.com/company/<profile>` |
  | YouTube | `https://www.youtube.com/<profile>` (the handle includes its `@`) |
  | Threads | `https://www.threads.net/@<profile>` |
  | Bluesky | `https://bsky.app/profile/<profile>` |
  | TikTok | `https://www.tiktok.com/@<profile>` |

  An empty `profile` (a YouTube channel without a handle, for example) leaves `profile_url`
  empty. That only matters on TikTok, the one platform that can publish without a link (a
  YouTube post always gets its watch link). So a post with neither a link nor a profile URL
  can only happen on TikTok, and is decided when TikTok is added.

## Delivery report

`content_delivery` counts posts by status and `published_on`. A post completed through Postiz
gets both, so it counts as on time, late or missed like any other post, with no change to the
report. A test proves it.

## Safety

- The API key and webhook secret are Password fields. They are never returned to the
  browser.
- Every Postiz error passes through `ai_engine.redact` (with the key) in the client, before
  it reaches a log, a row's `error`, a notification or the UI: the key and anything that
  looks like a secret are removed, and long errors are cut short. 401 and 403 get the hub's
  own message (the key, or a site Postiz doesn't answer), never Postiz's text.
- Postiz never fetches from the hub, and hub files are never made public. The copy uploaded
  to Postiz is public by link and never deleted, so only an approved post's media is
  uploaded, and only when it is being sent.

## Code layout

- **Shared module** `helpdesk/integrations/publishing.py`: the provider-neutral parts moved out
  of `helpdesk/integrations/meta/publisher.py`: `publish_due`, `process_post`, the claim,
  retries, stale rows, `record_failure`, `record_published`, `refresh_post`, `tell_failure`,
  `caption_for` and `post_media`. It hands each claimed row to its provider's module
  (`PROVIDERS`), which has `publish_row`, `stale_error` and `fallback_url`. Meta uses it from
  there, and its tests stay green.
- `helpdesk/integrations/postiz/`:
  - `client.py`: `PostizClient`, the HTTP calls, with redacted errors (`PostizError`)
  - `rules.py`: the early refusals and the values Postiz takes
  - `publisher.py`: who and which channels, queueing, sending, cancelling, the dialog's state
  - `poll.py`: completion (`poll_sent`, in the scheduler next to `publish_due`)
  - `channels.py`: connect links, Refresh, add, remove, defaults
- Doctypes: `HD Postiz Settings`, `HD Postiz Channel`; new fields on `HD Content Publish`.
- `helpdesk/api/postiz.py`: settings (get, save, test the key with `GET /is-connected`),
  channels (list, connect link, refresh, add, remove, defaults), publishing (state, publish,
  unschedule) and the webhook.
- UI (`desk/src/`):
  - `components/Settings/Postiz/PostizSettings.vue` (Settings → Postiz, System Managers)
  - `pages/tasky/ProjectSocial.vue` (route `TaskySocial`, `/projects/:projectId/social`;
    the **Social** tab after Meta, for `can_handle_credentials`)
  - `pages/content/components/PostizPublishPanel.vue`, in `EntryActionDialog.vue` under
    `MetaPublishPanel.vue`
  - `pages/tasky/postizMeta.ts`: the option lists and status chips both share

## Tests

`helpdesk/tests/test_postiz_publishing.py`, in the style of `test_meta_publishing.py`, with
Postiz mocked by a `FakePostiz` in `helpdesk/test_utils.py`, like `FakeGraph` (with
`enable_postiz` and `make_postiz_channel`). No real Postiz call. They cover:

- **Sending:** claim and no double send; one call per target
- **Outcomes:**
  - success, with the live link written back
  - temporary error, then retry
  - final failure, with notifications
  - a 429 that doesn't use an attempt
- **The "may have posted" timeout, 5xx or dropped connection:** found in Postiz → ids taken;
  not found, or the look-up fails → failed with "check Postiz"; never connected → tried again
- **Already live through Meta:** the other networks can still be sent to or scheduled, and the
  post stays Published; one marked published by hand can't
- **Completion:**
  - poll to Published, with `releaseURL`, and without it (the post goes straight to the
    channel's profile link)
  - `profile_url` built for each platform, and left empty with an empty `profile`
  - an ERROR row says Postiz may have published it, is never resent automatically, and
    Retry needs the confirm
  - poll to Failed
  - a post sent in the same minute as the poll range starts is still found
  - a post missing from the answer fails with "Removed in Postiz"
  - `Refresh channel needed` marks the channel Expired
- **Media:** files go up through multipart `/upload`; an image over 10 MB is refused early
- **The webhook secret:** a wrong secret is refused; a right one only triggers the poll
- **Who may:** a project member and a Sales Employee can't connect, remove or publish
- **Branches:** a branch's channel never gets another branch's post
- **Approvals:** a post that isn't approved, or that went to the client without its yes,
  can't be queued or sent
- **Refusals:** each early refusal, Facebook and Instagram included; a long copy line still
  offers YouTube, to retitle in the dialog
- **Settings and channels:** the key is write-only and the webhook URL carries the secret;
  only System Managers change settings; Refresh lists free channels and marks removed or
  disabled ones; the connect link comes back to the Social tab; Bluesky has none; a channel
  with waiting posts can't be removed; defaults keep only values Postiz takes
- **Captions:** a Malayalam caption goes out unchanged
- **Cancel:** a Queued target; a Sent target, leaving the others
- **Delivery report:** a Postiz-published post is counted

## Setup

1. **Postiz** (task 01-DEVOPS-PRESS/06): done by Arun. The developer apps per platform
   follow; see [Platform status](#platform-status).
2. **Organisation**: the live one is made by the Digital Marketing Head. Development uses
   *TBO Postiz test*. Registration is closed: Arun opens it on request.
3. **Key**: Postiz → Settings → Public API: copy the key into that hub's Settings → Postiz,
   turn **Enabled** on, save, then **Test the key**. The test key goes only into a test hub.
4. **Webhook**: after the first save, Settings → Postiz shows the webhook URL (it carries the
   secret) with **Copy**. Add it in Postiz → Settings → Webhooks for all channels, then
   **Send Test**.
5. **Per client**: project → **Social** → **Get link** for each platform, send the link,
   **Refresh**, then tick the channels and **Add to this project**. While an app is in
   testing mode, Arun first adds the client's account as a tester.

The build is tested on a test hub on tbocloud, against the test organisation. The Threads test
channel is connected there and is the first real platform to test with. Its login comes from
Arun in person or through the password manager, never in chat. A Bluesky test account can
cover the other paths until more platforms' apps are ready.

## Later phase (not built now)

Postiz analytics (`GET /analytics/{integration}`, `GET /analytics/post/{postId}`) could feed
reach and engagement for these platforms into the Client report, the way Meta insights do
(see meta-insights.md).

## Pilot

LinkedIn first, then YouTube. Done when a client's approved post publishes from the
calendar and its live link is written back, and CI is green on the PR.

**Risk:** no LinkedIn account can connect until LinkedIn approves the Community Management
API, and the LinkedIn app isn't created yet. The build can be finished and proven end to end
with the Threads test channel by 8 Jan. A real LinkedIn post depends on LinkedIn's approval date.

## Decisions and what is still open

Built as proposed in Step 1:

1. **One Publish dialog with both providers**: a Meta section (unchanged) and a Postiz
   section, behind one **Publish** footer button.
2. **One Postiz call per platform** instead of the task's one call per post. Our limit is 300
   an hour, not 30, so each platform can be cancelled and retried on its own.
3. **`defaults` on HD Postiz Channel**, so YouTube visibility and made-for-kids and TikTok
   privacy are chosen once per channel, not on every post.

Still open:

4. **TikTok:** banned in India since 2020. Leave it out of the pilot, and later add it only for
   clients outside India (such as UAE clients), if our Postiz server can reach TikTok? If
   yes: video only, or photo posts too?
5. **The pilot-ready date of Fri 8 Jan 2027**, which the task asks me to confirm. The build
   can be ready and proven with the Threads test channel by then. A real LinkedIn post waits for LinkedIn's
   approval.
6. **The Digital Marketing Head may edit Settings → Postiz**, to paste the live key. Not
   built: System Managers only until this is agreed.
7. **Answered by Sammish (1 Jan 2027):** no X paid API plan, so X is out; no Pinterest; Arun
   adds the platform test accounts as testers.
8. **Bluesky as a test channel only.** It can't use connect links: a client would have to
   give their Bluesky app password to someone with a Postiz login. Arun and I suggest keeping
   it for testing. Do you agree?
9. **A failed Postiz target may still be live**: Postiz also reports ERROR when it can't
   confirm the outcome. The hub never resends one by itself, and Retry asks the person to
   check the channel first. OK?
