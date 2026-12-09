# Publish through Postiz (LinkedIn, YouTube, X, Threads, TikTok, Pinterest)

**Status: design (Step 1), not built yet.** In Step 2 this file becomes the spec for what is
actually implemented.

An **Approved** or **Scheduled** post on the content calendar can be published to LinkedIn,
YouTube, X, Threads, TikTok and Pinterest through our self-hosted Postiz. This works next to
[Publish to Meta](meta-publishing.md) and copies its rules: who may publish, approvals,
queueing, retries, failure alerts and the delivery report.

Postiz holds the platform logins and does the actual posting. The hub keeps only a Postiz API
key and the Postiz ID of each client channel. Facebook and Instagram never go through Postiz:
the Meta module owns them.

## Out of scope

Postiz analytics, creating Postiz customers by API (the API has none), changing Postiz's code.
Deleting a post that is already live from the hub is also out of scope.

## Rules kept from Meta

- **Who may**: `require_publisher()` → `can_handle_credentials(project)`: System Managers,
  the project's managers and lead, and the Digital Marketing Head. Never project members,
  coordinators or Sales Employees. The server checks this; the UI only hides what you can't use.
- **Approvals**: only `PUBLISHABLE` posts (Approved, Scheduled) can be queued or sent. The
  sender checks the status again when the time comes. A post that went to the client still
  can't reach Approved without the client's yes (`HDContentPost.guard_client_approval`). The
  Manager Approved step is unchanged. Postiz adds no new way into Approved.
- **Doctypes are System Manager only.** The API acts as the system after the check above. No
  endpoint ever returns the API key.

## Data

| Doctype | Fields |
| --- | --- |
| **HD Postiz Settings** (single) | `enabled`, `base_url` (e.g. `https://postiz.example/api/public/v1`), `api_key` (Password), `webhook_token` (Password, generated), `webhook_url` (read-only, to paste into Postiz) |
| **HD Postiz Channel** | One per client channel: `project`, `customer`, `provider` (LinkedIn, LinkedIn Page, YouTube, X, Threads, TikTok, Pinterest), `postiz_integration_id` (unique), `display_name`, `picture`, `status` (Connected / Disabled / Removed in Postiz), `defaults` (JSON: Pinterest `board`, YouTube `type`, TikTok `privacy_level`, X `who_can_reply_post`), `added_by`, `last_synced` |
| **HD Content Publish** (existing, `meta_publishes`) | New `provider` (Meta / Postiz, default Meta). `target` options extended with the six platforms. New `postiz_channel` (Link), `postiz_post_id`. New status **Sent** (Postiz accepted it and is posting). `permalink` holds Postiz's `releaseURL` |

A patch sets `provider = Meta` on existing rows. The rows keep their parent field name, so the
post's status logic (`refresh_post`) covers both providers. A post becomes **Published** only
when every target row is Published, whichever provider sent it.

A post finds its channels through its content project (`content_project_for(customer,
branch)`), the same way Meta finds its connection. A branch's channels only ever get that
branch's posts.

## Postiz API used

All calls go to the public API with the header `Authorization: <api key>` (no "Bearer").

| Call | Used for |
| --- | --- |
| `GET /integrations` | Settings **Test**, and **Refresh** on the Social tab |
| `POST /integrations/connect` `{integration, redirectUrl}` | **Connect** link for the client: valid one hour, works without a Postiz account |
| `GET /integration-settings/{id}` | A channel's `maxLength` and rules, used for the early refusals |
| `POST /upload` (multipart) and `GET /media/{id}/status` | Send the post's media to Postiz and wait until it is `ready` |
| `POST /posts` `type: "now"` | Send one target |
| `GET /posts?startDate&endDate` | Completion: `state` QUEUE / PUBLISHED / ERROR, `releaseURL`, `error` |
| `DELETE /posts/{id}` | Cancel a Sent row that Postiz hasn't published yet |

Decisions:

- **We upload the files ourselves** (`/upload`), not `/upload-from-url`. That way Postiz never
  has to reach the hub, signed media links aren't needed, and a local bench can publish.
- **One `POST /posts` per target.** `DELETE /posts/{id}` removes the post's whole group, so
  putting several targets in one group would make it impossible to cancel or retry just one.
- **The hub owns the schedule** and always sends `type: "now"` when the post is due. Moving
  the post (`move_scheduled_publishing`) and cancelling then work exactly as they do for Meta.
  Postiz's own calendar is not used.

## Project → Social tab

Same visibility rule as Credentials and Meta.

- **Connect** a provider: the hub asks Postiz for a connect link and opens it. The client signs
  in with that platform and returns to `/projects/<project>/social`.
- **Refresh**: reads `GET /integrations` and lists channels that no project has claimed yet. A
  person ticks the ones that belong to this project, which creates HD Postiz Channel rows.
  Postiz's own customer grouping is shown only as a hint: the API can't set it, so the hub's
  project link is the only one it relies on.
- **Remove**: deletes the hub's row only. The channel stays in Postiz (an admin removes it
  there). Refused while the channel has Queued or Sent rows.
- A channel that has gone from `GET /integrations`, or that Postiz marks `disabled`, shows
  **Reconnect in Postiz** and can't be ticked in the Publish dialog.
- Per-channel defaults: Pinterest board, YouTube visibility, TikTok privacy, X who can reply.

## Publish dialog

**Publish to social** sits next to **Publish to Meta** in the card footer
(`PostizPublishPanel.vue`, through `EntryActionDialog`, action `postiz`). It has the same
layout as the Meta panel:

- one tick per channel of the project, each with a short reason if it can't take this post
- the caption and media that will go out, plus the per-platform fields (YouTube title,
  Pinterest board)
- **Now / Schedule**, and a status chip per target: Queued, Sent, Published with a link,
  Failed with the reason

It looks again every 5 seconds while something is Queued or Sent.

### Early refusals

These are checked in the panel and again on the server, before anything is sent. A refusal
says what to change.

| Platform | Refused when |
| --- | --- |
| Facebook, Instagram | Always: "Use Publish to Meta" |
| Any | No text and no media; caption over the channel's `maxLength` from `/integration-settings`; images mixed with video; a file type Postiz won't take (only JPEG, PNG, GIF, WebP, AVIF, BMP, TIFF, MP4; documents never) |
| YouTube | Not exactly one video; title missing, or outside 2 to 100 characters (default: the post's copy line) |
| TikTok | No video and no photos; privacy level not set; title over 90 characters |
| Pinterest | No image; no board; title over 100 characters |
| X | More than 4 images or more than 1 video |
| Threads, LinkedIn | Over the channel's media count limit |

The X / Threads / LinkedIn media counts are taken from the platforms' documentation at
build time and listed in one constant. Text limits come from Postiz.

TikTok is always sent with `content_posting_method: DIRECT_POST`. With UPLOAD, Postiz reports
"published" while TikTok has only saved a draft.

## Sending

- `publish_due` (already every 5 minutes) also picks up due Postiz rows. **Publish now**
  enqueues the same job at once.
- A row is claimed under the post lock (Queued → Publishing), as for Meta, so nothing is sent
  twice.
- The job uploads the media, waits for `ready`, then calls `POST /posts`. It stores
  `postiz_post_id` and moves the row to **Sent**.

### Retries

The same as Meta: three tries, 5 then 15 minutes apart, for network errors, 5xx and 429.
Other 4xx errors fail the row at once.

`POST /posts` is never repeated blindly after a timeout or a 5xx: Postiz may already have
created the post. Before trying again the hub looks for it in `GET /posts` (same channel,
text, last 30 minutes). If found, it takes that ID; otherwise the row fails with "Check
Postiz before trying again".

A row stuck in Publishing for 30 minutes is freed as Failed (`free_stale_rows`).

## Completion

- **Polling decides.** Every 5 minutes, if any row is Sent, the hub makes one `GET /posts`
  call covering the oldest Sent row up to now. It is one call per run, not one per post.
  - PUBLISHED → the row becomes Published, with `permalink = releaseURL` (falling back to
    the channel's profile when that is empty) and `published_on`.
  - ERROR → the row becomes Failed with Postiz's `error`, and the alert goes to the post's
    owner, its marketer and the Digital Marketing Heads (`tell_failure`).
  - A Sent row still QUEUE after 2 hours is failed with "Postiz hasn't posted it: check
    Postiz".
- **The webhook only speeds this up.** Postiz's "post published" webhook calls
  `helpdesk.api.postiz.webhook?token=<webhook_token>`. Postiz doesn't sign its webhooks, so
  the body is never trusted: a matching token only enqueues the same poll at once. A wrong
  token gets 403.
- When every row is Published, `refresh_post` sets the post **Published**, `published_url`
  (Meta's link first, else the first Postiz link) and `published_on`, and adds a timeline
  line, exactly as for Meta.

## Delivery report

`content_delivery` counts posts whose status is Published, using `published_on`. A post
completed through Postiz therefore counts the same as any other post, with no change to the
report. A test covers this.

## Rate limit

Postiz rate-limits its public API. Its docs disagree on the number: the intro page says 90 an
hour on create-post (100 on Cloud), the OpenAPI file says 30 an hour. A self-hosted server
can raise it with `API_LIMIT`.

The hub spends at most 12 poll calls an hour, plus one create per target. A 429 is treated as
a temporary error: the row waits and is retried.

## Code layout (Step 2)

- Provider-neutral parts of `helpdesk/integrations/meta/publisher.py` move to a shared
  `helpdesk/integrations/publishing.py`: claim, retries, stale rows, `refresh_post`, the
  failure alert. Meta then uses them from there; its tests must stay green.
- `helpdesk/integrations/postiz/`: `client.py` (HTTP; the key never appears in errors),
  `rules.py` (early refusals), `publisher.py` (send), `poll.py` (completion).
- `helpdesk/api/postiz.py`: settings test, channels, connect link, queue, cancel, state,
  webhook.
- UI: `components/Settings/Postiz/PostizSettings.vue`, `pages/tasky/ProjectSocial.vue`,
  `pages/content/components/PostizPublishPanel.vue`.
- Tests: `helpdesk/tests/test_postiz_publishing.py` with a `FakePostiz` in
  `helpdesk/test_utils.py` (like `FakeGraph`; no real Postiz call), covering:
  - each permission refused (member, Sales Employee)
  - a post that isn't approved, or that skipped the client
  - each early refusal
  - a scheduled row sent once
  - poll to Published and to Failed with the alert
  - retry with backoff, and the duplicate check after a timeout
  - the webhook token
  - cancelling
  - the delivery report counting the post

## Setup checklist

1. **Postiz server**: HTTPS. On each platform, a developer app configured in Postiz's
   environment for X, LinkedIn, YouTube (Google Cloud), TikTok, Pinterest and Threads. Note
   these platform reviews: TikTok's audit is needed to post publicly; an unverified Google
   app has low quotas; Pinterest trial access is sandbox only; LinkedIn company pages need
   the Community Management API.
2. In Postiz: **Settings → Public API**, copy the key. **Settings → Webhooks**, add the
   hub's `webhook_url` for all channels.
3. In the hub: **Settings → Postiz**, paste the URL and key, switch Enabled on, **Test**.
4. Per client: project → **Social** → **Connect** for each platform, then **Refresh** and
   tick the channels. Set the Pinterest board and other defaults.

Until the production server is ready, build against a Postiz Cloud trial
(`https://api.postiz.com/public/v1`) or a local docker compose.

## Open questions

1. The real rate limit on our server, and whether it can be raised with `API_LIMIT`.
2. When `releaseURL` is empty for each platform. This decides what goes into
   `published_url`.
3. The webhook body, to be captured with Postiz's **Send Test** once the server is up (Postiz
   doesn't document it). Only used to speed up the poll.
4. Whether TikTok photo posts are needed in this release, or video only.
