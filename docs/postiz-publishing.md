# Publish through Postiz (LinkedIn, YouTube, X, Threads, TikTok, Pinterest)

**Status: design note (Step 1), for agreement with Sammish. Not built yet.** In Step 2 this
file becomes the spec for what is actually implemented.

In the content calendar, an **Approved** or **Scheduled** post already has **Publish to Meta**.
This adds a second publisher, so the same post can go to LinkedIn, YouTube, X, Threads, TikTok
and Pinterest through our self-hosted Postiz. The hub keeps the calendar, the approvals and
the delivery report. Postiz only posts.

Facebook and Instagram never go through Postiz: the [Meta module](meta-publishing.md) owns
them, and the hub refuses them as Postiz targets.

**Out of scope:** ads, Postiz analytics, creating Postiz customers by API (there is no such
API), changing Postiz's code.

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
| X | Needs a paid API plan: waiting for Sammish |
| Threads | **Connected in TBO Postiz test** (19 Dec, the test account). The Meta app is in development mode, so only that test account can connect. Clients' accounts work only after Meta's App Review, which isn't submitted yet. Posts text, images or video; the account must be public. Connect only through Postiz's screen or the hub's connect link, never the Meta developer portal's token generator |
| Pinterest | Only if Sammish says yes |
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
- **Approvals can't be bypassed.** The existing guards stay the only way into Approved:
  `HDContentPost.guard_client_approval` (a post that went to the client needs the client's
  yes) and the Digital Marketing Head's Manager Approved step. Postiz adds no new way in.
- The doctypes are System Manager only. The API acts as the system after the check above.
  The API key is never sent to the browser.
- **Proposed:** Settings → Postiz can also be edited by the Digital Marketing Head, who makes
  the live key and pastes it in. A pasted key is write-only: it can be replaced, never read
  back.

## Data

| Doctype | Fields |
| --- | --- |
| **HD Postiz Settings** (single) | `enabled`, `base_url` (`https://social.teambackoffice.com/api/public/v1`), `api_key` (Password), `webhook_secret` (Password), `webhook_url` (read-only, to paste into Postiz) |
| **HD Postiz Channel** | `customer`, `branch`, `project`, `platform` (LinkedIn, LinkedIn Page, YouTube, X, Threads, TikTok, Pinterest, Bluesky), `postiz_integration_id` (unique), `display_name`, `profile_url` (built from the channel's `profile` on Refresh; the post's link when a platform returns none), `status` (Connected / Expired / Error), `last_error`, `connected_by`, `connected_on`. **Proposed addition:** `defaults` (JSON) for the settings a person picks once per channel: Pinterest board, YouTube visibility, TikTok privacy level |
| **HD Content Publish** (existing child, `meta_publishes`) | New `provider` (Meta / Postiz; a patch sets Meta on existing rows), `external_id` (Postiz post id), `postiz_channel` (Link). `target` gains the six platforms. Status gains **Sent** (Postiz accepted it, not yet live). `permalink` holds the live link |

**Which project a channel belongs to.** This reuses the Meta logic:
`content_project_for(customer, branch)` finds the post's project. The fallback copies
`connection_for`: any channel of the same customer, but never one whose project belongs to a
branch. So a branch's channels only ever get that branch's posts.

## Connecting a client (Project → Social tab)

The tab sits next to Meta, with the same visibility rule.

1. **Add channel**: pick the platform. The hub calls `POST /integrations/connect` with
   `redirectUrl` back to `/projects/<project>/social`, and shows the link with **Copy** (to
   send to the client) and **Open** (if the person has the client's login). The link works
   for one hour and needs no Postiz login.
2. **Refresh**: reads `GET /integrations` and lists the channels no project has claimed yet.
   It uses `?group=` when the client's Postiz customer is known. The person ticks this
   client's channels, and the hub creates HD Postiz Channel rows with `connected_by` and
   `connected_on`.
3. Postiz customers (groups) are set up in the Postiz UI. The API can't create them, so the
   hub's own `project` link is what it relies on.
4. **Status** follows Postiz:
   - **Expired**, with **Reconnect** (the link again, same platform): a post to the channel
     ended `ERROR` with `Refresh channel needed`. `GET /integrations` has no expiry flag, so
     this error is the only sign. YouTube in testing mode expires every 7 days.
   - **Error**, with "Disabled in Postiz": `disabled` is true on Refresh (someone switched it
     off in Postiz).
   - **Error**, with "Removed in Postiz": the channel has gone from `/integrations`.
   - Back to **Connected** when Refresh finds it enabled again.
5. **Platforms connected by a form** (Bluesky: handle and app password) can't use connect
   links; Postiz answers 400. The organisation's owner connects them in the Postiz screen,
   then presses **Refresh** in the hub. **Add channel** offers only sign-in platforms.
6. **Remove** asks first, then deletes the hub's row. It leaves the channel in Postiz (an
   admin removes it there), and is refused while the channel has Queued or Sent rows.

## Publishing (the dialog)

The card footer's publish action opens one **Publish** dialog. Its targets are grouped by
provider:

- **Meta**: the existing `MetaPublishPanel.vue`, unchanged.
- **Social (Postiz)**: one tick per connected channel. The defaults come from the post's
  `platforms`.

Each target that can't take this post shows why. The dialog also shows the caption and media
that will go out, plus the per-platform fields: YouTube title and made-for-kids, Pinterest
board, TikTok privacy. Then **Now** or **Schedule** with date and time, defaulting to the
post's planned time.

Each target has a status chip: Queued, Publishing, Sent, Published with a link, Failed with
the reason. The dialog looks again every 5 seconds while anything is in progress.

**Caption:** `caption_for(post)`, the same text Meta gets: the sub copy as plain text (the
title when it is empty) plus the hashtags. Malayalam is already repaired when the post is
saved (`join_malayalam_signs`), so the sender sends the stored text unchanged.

### Early refusals

These are checked in the dialog and again on the server, before anything is sent. A refusal
says what to change.

| Platform | Refused when |
| --- | --- |
| Facebook, Instagram | Always: "Use Publish to Meta" |
| Any | An image over 10 MB or a video over 1 GB (Postiz's upload limits); no text and no media; text over the channel's limit from `GET /integration-settings/{id}`; images mixed with video; a file type Postiz won't take (JPEG, PNG, GIF, WebP, AVIF, BMP, TIFF, MP4 only; documents and design files never) |
| X | Text over 280 characters; more than 4 images or more than one video |
| YouTube | Not exactly one video; title missing or outside 2 to 100 characters; made-for-kids not answered |
| TikTok | Client's country is India (see [TikTok and India](#tiktok-and-india)); no video (photo posts: see open questions); privacy level not set; title over 90 characters |
| LinkedIn | Video over LinkedIn's size or length limit; more than one video |
| Pinterest | No image; no board; title over 100 characters |
| Threads | Text over 500 characters |
| Bluesky | Text over 300 characters; more than 4 images |

Required settings are read from `integration-settings`. The fixed numbers in this table go
into one constant, checked against each platform's current documentation at build time.

TikTok is always sent with `content_posting_method: DIRECT_POST`. With UPLOAD, Postiz reports
"published" while TikTok has only saved a draft.

## Sending

`publish_due` (already every 5 minutes) also sends due Postiz rows. **Publish now** enqueues
the same job at once.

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

- A `429` is not an attempt: the row stays Queued with `next_try_on` at the next window, so a
  busy hour delays posts but never fails them.
- The poll and other reads stay at one call every 5 minutes.

### Retries

The same as Meta: three tries, 5 then 15 minutes apart, for network errors and 5xx. Any other
4xx fails the row at once.

**Never retried blindly after a timeout or a 5xx on `POST /posts`**, because Postiz may
already have taken the post. The hub first looks for it with `GET /posts` (same channels,
last 30 minutes, same text):

- found → it takes those ids
- not found → the rows fail with "Check Postiz before trying again"

A row left Publishing for 30 minutes is freed as Failed (`free_stale_rows`).

**After the final failure**, the post's owner, its digital marketer and the Digital Marketing
Head(s) are notified (`tell_failure`).

### Cancel

- A **Queued** target is simply taken off.
- A **Sent** target is cancelled with `DELETE /posts/{external_id}`. Each target is its own
  group, so this cancels only that one.
- A target that is already live can't be cancelled from the hub.

**Retrying** one failed target sends it again on its own.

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
    - Two links aren't the post itself: an X article gives `https://x.com/i/articles`, and
      Threads gives the profile page when Postiz can't fetch the post's link. Both are
      stored as they come.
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
  the post **Published**, with `published_url` (Meta's link first, else the first Postiz
  link) and `published_on`, and adds a timeline line. This is the existing Meta code moved to
  the shared module.
- **A Published post needs a link** (`HDContentPost.validate_published`). When no target
  returned one, `published_url` falls back to the first channel's `profile_url`. Meta does
  the same, falling back to the Instagram profile.
- **`profile_url`** is built on Refresh from the channel's `profile`: its username, which
  Postiz sets at connect time and doesn't change on token refreshes.

  | Platform | `profile_url` |
  | --- | --- |
  | LinkedIn | `https://www.linkedin.com/in/<profile>` |
  | LinkedIn Page | `https://www.linkedin.com/company/<profile>` |
  | YouTube | `https://www.youtube.com/<profile>` (the handle includes its `@`) |
  | X | `https://x.com/<profile>` |
  | Threads | `https://www.threads.net/@<profile>` |
  | Pinterest | `https://www.pinterest.com/<profile>/` |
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
- Every Postiz error passes through a `redact` helper before it reaches a log, a row's
  `error`, a notification or the UI. It works like `ai_engine.redact`: it removes the key and
  anything that looks like a secret, and cuts long errors short.
- Postiz never fetches from the hub, and hub files are never made public. The copy uploaded
  to Postiz is public by link and never deleted, so only an approved post's media is
  uploaded, and only when it is being sent.

## Code layout (Step 2)

- **Shared module.** The provider-neutral parts of `helpdesk/integrations/meta/publisher.py`
  move to `helpdesk/integrations/publishing.py`: claim, retries, stale rows,
  `refresh_post`, `tell_failure`. Meta then uses them from there, and its tests must stay
  green.
  This avoids a second copy of the queue logic.
- `helpdesk/integrations/postiz/`:
  - `client.py`: the HTTP calls, with redacted errors
  - `rules.py`: the early refusals
  - `publisher.py`: sending
  - `poll.py`: completion
- `helpdesk/api/postiz.py`: test connection (`GET /is-connected`), add / refresh / remove
  channel, queue, cancel, state, webhook.
- UI:
  - `components/Settings/Postiz/PostizSettings.vue`
  - `pages/tasky/ProjectSocial.vue`
  - `pages/content/components/PostizPublishPanel.vue`, inside the Publish dialog next to
    `MetaPublishPanel.vue`

## Tests

`helpdesk/tests/test_postiz_publishing.py`, in the style of `test_meta_publishing.py`, with
Postiz mocked by a `FakePostiz` in `helpdesk/test_utils.py`, like `FakeGraph`. No real Postiz
call. They cover:

- **Sending:** claim and no double send; one call per target
- **Outcomes:**
  - success, with the live link written back
  - temporary error, then retry
  - final failure, with notifications
  - a 429 that doesn't use an attempt
- **The "may have posted" timeout:** found in Postiz → ids taken; not found → failed with
  "check Postiz"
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
- **Refusals:** each early refusal, Facebook and Instagram included
- **Captions:** a Malayalam caption goes out unchanged
- **Cancel:** a Queued target; a Sent target, leaving the others
- **Delivery report:** a Postiz-published post is counted

## Setup

1. **Postiz** (task 01-DEVOPS-PRESS/06): done by Arun. The developer apps per platform
   follow; see [Platform status](#platform-status).
2. **Organisation**: the live one is made by the Digital Marketing Head. Development uses
   *TBO Postiz test*. Registration is closed: Arun opens it on request.
3. **Key**: Postiz → Settings → copy the API key into that hub's Settings → Postiz, with
   **Enabled** on, then **Test connection**. The test key goes only into a test hub.
4. **Webhook**: Postiz → Settings → Webhooks → the hub's `webhook_url` (it carries the
   token), all channels, then **Send Test**.
5. **Per client**: project → **Social** → **Add channel** for each platform, send the link,
   **Refresh**, then tick the channels. While an app is in testing mode, Arun first adds
   the client's account as a tester.

The build is tested on a test hub on tbocloud, against the test organisation. The Threads test
channel is connected there and is the first real platform to test with. Its login comes from
Arun in person or through the password manager, never in chat. A Bluesky test account can
cover the other paths until more platforms' apps are ready.

## Later phase (not built now)

Postiz analytics (`GET /analytics/{integration}`, `GET /analytics/post/{postId}`) could feed
reach and engagement for these platforms into the Client report, the way Meta insights do
(see meta-insights.md).

## Pilot

LinkedIn first, then YouTube and X. Done when a client's approved post publishes from the
calendar and its live link is written back, and CI is green on the PR.

**Risk:** no LinkedIn account can connect until LinkedIn approves the Community Management
API, and the LinkedIn app isn't created yet. The build can be finished and proven end to end
with Bluesky by 8 Jan. A real LinkedIn post depends on LinkedIn's approval date.

## For Sammish to agree

1. **One Publish dialog with both providers.** I'm proposing one dialog with a Meta section
   (unchanged) and a Social section, rather than a second footer button.
2. **One Postiz call per platform** instead of the task's one call per post. Our limit is 300
   an hour, not 30, so each platform can be cancelled and retried on its own.
3. **`defaults` on HD Postiz Channel**, so the Pinterest board, YouTube visibility and TikTok
   privacy are chosen once per channel, not on every post.
4. **TikTok:** banned in India since 2020. Leave it out of the pilot, and later add it only for
   clients outside India (such as UAE clients), if our Postiz server can reach TikTok? If
   yes: video only, or photo posts too?
5. **The pilot-ready date of Fri 8 Jan 2027**, which the task asks me to confirm. The build
   can be ready and proven with Bluesky by then. A real LinkedIn post waits for LinkedIn's
   approval.
6. **The Digital Marketing Head may edit Settings → Postiz**, to paste the live key.
7. **Your decisions, which Arun is waiting on:** who creates and owns the platform test accounts (Arun then adds them as testers); the X paid
   API plan; Pinterest yes or no.
8. **Bluesky as a test channel only.** It can't use connect links: a client would have to
   give their Bluesky app password to someone with a Postiz login. Arun and I suggest keeping
   it for testing. Do you agree?
9. **A failed Postiz target may still be live**: Postiz also reports ERROR when it can't
   confirm the outcome. The hub never resends one by itself, and Retry asks the person to
   check the channel first. OK?
