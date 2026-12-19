# Phase 36.2: one message shape in, one sender out

**Status:** reviewed 3 Dec 2026, the open questions answered (section 7), and **built** (section 8 lists what changed
from this design while building). Plan: the design repo's `phases/phase-36.md`, step 36.2 (approved 1 Dec 2026).
Steps 36.1 (reliability) and 36.3 (WhatsApp, section 9) are built too. What is built, in short: `docs/messages.md`,
"Phase 36".

**The goal of 36.2:** prepare the code so that WhatsApp, Messenger, Instagram and the website chat can each be
connected straight to TBO Support (36.3 to 36.5), while Chatwoot keeps working exactly as today. **36.2 changes no
behaviour.** Chatwoot becomes one connection among others, behind the same two doors:

```
IN   Chatwoot webhook ─┐                                  ┌─ keep (HD Chat Message)
     WhatsApp webhook ─┤                                  ├─ ticket, purpose, AI receptionist
     Page webhook ─────┼─► adapter ─► one message shape ─►┤  (phases 32–35, unchanged)
     Instagram webhook ┤                                  │
     website bubble ───┘                                  │
OUT  staff reply, AI reply, template, files, status ─► sender_for(chat) ─► Chatwoot API | Meta API | bubble
```

## 1. The message shape

### Recommendation: keep today's shape (Chatwoot's) as the one shape

Everything after the webhook already reads one shape: the message as Chatwoot sends it. Adapters for the direct
channels turn their webhooks into that same shape.

**Why keep it:**
- **Every reader uses it already:** `chat_messages.keep`, `inbox_media.text_for_ai`, `chatwoot_bridge.transcript_lines`,
  `message_text`, the purpose reader, the AI receptionist and the prompts.
- **TBO Support already rebuilds it from its own rows:** `ai_receptionist.stored_messages` and `inbox_media.as_payload`
  turn kept HD Chat Message rows back into Chatwoot's shape for the prompts. So it is already our internal shape,
  not only Chatwoot's.
- **The tests are written in it:** about 350 tests in 8 modules build it through `make_chatwoot_payload`. Keeping it
  means they run unchanged, which is how we prove nothing changed.

**The alternative (a new, neutral shape)** would touch every reader and every test fixture at once, for no gain while
Chatwoot still carries most traffic. Once Chatwoot is off (36.6), the shape can be renamed in one commit, with no
change in its fields.

### What the shape holds

Written down once, in `helpdesk/channels/shape.py` (a `TypedDict` with comments), so each adapter fills the same
fields. These are the fields the pipeline reads today; nothing else is needed.

| Field | Meaning | Chatwoot | Direct channels |
|---|---|---|---|
| `id` | Our message number (an integer) | Chatwoot's message id | A number TBO Support gives it (section 2) |
| `channel_message_id` *(new)* | The channel's own id, for duplicates and delivery ticks | (empty) | WhatsApp `wamid…`, Messenger and Instagram `mid…`, the bubble's id |
| `content` | The text | `content` | The text, a caption, a button's title |
| `message_type` | incoming, outgoing, activity, template | as sent | incoming for the customer; outgoing for our own and echoes |
| `private` | An internal note | as sent | Always false from a channel; notes are only ever ours (section 4) |
| `created_at` | When it was sent (epoch seconds) | as sent | Meta's `timestamp` |
| `status` | sent, delivered, read, failed | as sent | From Meta's statuses (section 5) |
| `content_attributes` | `in_reply_to` (our `id`), `external_error` (in words); new: `referral` (an ad), `button_payload`, `is_reaction` | as sent | Mapped from Meta's `context`, `referral`, `button`, `reaction` |
| `sender` | `{type: contact/user/agent_bot, id, name, email, phone_number}` | as sent | The customer's name and phone from Meta's `contacts`/profile |
| `attachments` | `[{file_type, data_url, coordinates_lat/long, fallback_title}]` | as sent | Section 5 (Meta's media id, or a Meta link) |
| `conversation` | `{id, inbox_id, channel, status, meta.sender}` | as sent | Our conversation's values (section 2) |

`channel` keeps Chatwoot's names (`Channel::Whatsapp`, `Channel::FacebookPage`, `Channel::Instagram`,
`Channel::WebWidget`) whatever carries the chat. So the 24-hour window (`WINDOW_CHANNELS`), *Came In By*, the channel
badges and the template rules (`row.channel == "Channel::Whatsapp"`) keep working without a change.

## 2. The conversation's identity

**Today** HD Chat Conversation is found by `conversation_id` (unique Int, Chatwoot's conversation number), and HD
Chat Message by `chatwoot_message_id` (unique Int). About 100 lines of code use these numbers, and the code compares
them as integers: "a newer message is on its way" (`first_reply`), `last_synced_message_id`, the ticket's last synced
message, ordering by `sent_at, chatwoot_message_id`.

**Recommendation: keep the integer numbers, and add the channel's identity next to them.**

HD Chat Conversation gains:
- **Connection** (`connection`, Select: Chatwoot, WhatsApp, Messenger, Instagram, Website): what carries the chat.
  Empty means Chatwoot, so old rows need no data patch;
- **Messaging Account** (`messaging_account`, a link to the new **HD Messaging Account**, decision 6): our WhatsApp
  number, Page, Instagram account or website, which holds our id on the channel (`channel_account`: the phone
  number id, the Page id, the Instagram account id, or the website's key);
- **The customer's id on the channel** (`channel_customer_id`, Data): the WhatsApp number (`wa_id`), the Page-scoped
  id, the Instagram-scoped id, or the visitor id;
- **`channel_key`** (Data, unique): `connection:account:customer`, empty on Chatwoot rows. MariaDB lets many rows
  leave a unique column empty, so old rows are untouched.

A direct conversation still gets a `conversation_id`: a number from **1,000,000,000** on. Chatwoot's numbers are in
the hundreds and stop growing when it is switched off, so the two never meet. The same for messages: a direct
message's `id` (kept in `chatwoot_message_id`). The numbers come from one database sequence (`hd_chat_number_seq`,
section 8). Frappe's Int column holds up to 2,147,483,647, so that leaves over a billion.

**From 36.3 on**, for direct connections, the checks "a newer message has come" (`first_reply` and the others that
compare message numbers) compare `sent_at` (Meta's timestamp) first, with the number only as a tie-break: Meta may
deliver a retried older message after a newer one, which then has the higher number. 36.2 doesn't change this for
Chatwoot.

**One conversation per customer and account**, as Chatwoot does here ("messages after a conversation is resolved
reopen it", study 08 §2.3): a new message on a Resolved direct conversation reopens it. The ticket for each topic is
already separate (phase 32 step 2).

**When a channel moves from Chatwoot**, the customer's old row should go on, not a second one start. So, in 36.2, the
Chatwoot side fills `channel_customer_id` from Chatwoot's `contact_inbox.source_id` when a webhook carries it (for
WhatsApp it is the number; for Messenger and Instagram the scoped id). In 36.3, the first direct message from a
customer finds that row by channel and customer id, or on WhatsApp by the stored number, and takes it over (sets
*Connection*, *Messaging Account* and `channel_key`). Its ids grow from 1,000,000,000 on, so ordering within the
chat stays right. (Built in 36.2, `channels.direct.open_conversation`.)

**HD Chat Message** gains `channel_message_id` (Data, unique, empty on Chatwoot rows). Duplicates from Meta (it
retries for 7 days) and the delivery ticks find the message by it.

**The Channels table** (HD Chatwoot Settings → Channels: which inboxes feed Messages and where the AI answers) is
keyed by `inbox_id`. Each direct account (the number, the Page, the Instagram account, the website) gets a row in the
same table, linked to its HD Messaging Account, with a number from the same sequence. `inbox_id` on its conversations
is that row's number, so `in_messages_inbox` and `ai_replies_in` keep working.

**HD Chatwoot Event** stays the delivery log for every connection (renaming it costs a migration for nothing). Its
`source` (account, bot) gains whatsapp, messenger, instagram and website; event keys get a prefix per connection
(`wa:<wamid>`, `wa-status:<wamid>:<status>`, `ms:<mid>`, `ig:<mid>`, `web:<id>`). 36.1's queue, claim and 5-minute
check then cover every connection.

## 3. Every call to Chatwoot today, and what replaces it

All of them go through `ChatwootClient` (in `chatwoot_bridge.py`), except the file copy (a plain download).

| # | Where | What it does | Chatwoot call | Sender method |
|---|---|---|---|---|
| 1 | `ChatConversation.post_as_ai` (bridge) | The AI's replies, and every AI line of the receptionist (`ai_receptionist.take_turn`, `hand_to_support`, out-of-hours line) | `post_message(as_bot)` | `send_text(chat, text, as_ai=True)` |
| 2 | `ChatConversation.hand_off` | The chat leaves the bot: its last line, open, on the hand-off team | `post_message(as_bot)`, `toggle_status("open", as_bot)`, `assign_team(as_bot)` | `send_text(as_ai)`, `set_status("open", as_ai)`, `assign_team` |
| 3 | `ChatConversation.post_agent_reply` | A person's reply on a chat ticket (`post_agent_reply` job), **Copilot's progress lines** (`copilot/conversation._deliver_to_tbo_chat`), the resolve message, "Is it fixed? Reply YES or NO" and its answers (`ai_receptionist.ask_if_fixed`, `answer_if_fixed`) | `post_message` | `send_text(chat, text)` |
| 4 | `ChatConversation.announce_resolution` | The resolve message, then the chat resolved | `post_message`, `toggle_status("resolved")` | `send_text`, `set_status("resolved")` |
| 5 | `ChatConversation.deliver_after_window` | The ticket update template after WhatsApp's 24 hours | `post_template` | `send_template(chat, content, template)` |
| 6 | `ChatConversation.fetch_messages` | The chat's latest messages for the AI's prompt, the ticket's transcript and summary | `get_messages` | `history(chat)`; direct: `ai_receptionist.stored_messages` (our rows) |
| 7 | `ChatConversation.on_labels` | Staff added the label `ticket` in Chatwoot: a note "ticket #N created" | `post_message(private)` | `note(chat, text)` |
| 8 | `ChatConversation.release_closed_ticket` | A closed ticket: the label removed, a note | `set_labels`, `post_message(private)` | `set_labels`, `note` (Chatwoot only) |
| 9 | `ai_receptionist.hand_to_support` | Moved to Support: the AI's last line, the chat open | `toggle_status("open", as_bot)` | `set_status("open", as_ai)` |
| 10 | `ai_receptionist.answer_if_fixed` | "YES": the chat resolved | `toggle_status("resolved")` | `set_status("resolved")` |
| 11 | `api/messages.send_message` | A person's reply or **internal note** from the Messages screen, with files | `post_message(private)`, `post_files(private)` | `send_text`, `send_files`, `note` |
| 12 | `api/messages.send_template` | A template from the reply box | `post_template` | `send_template` |
| 13 | `api/messages._take_over` | "I'll answer": the chat open | `toggle_status("open")` | `set_status("open")` |
| 14 | `chat_messages.close_as_spam` | A chat without a ticket closed as spam | `toggle_status("resolved")` | `set_status("resolved")` |
| 15 | `chat_messages.load_inboxes` | *Load inboxes* (the Channels table) | `list_inboxes` | Chatwoot only; direct rows come from the channel's settings |
| 16 | `whatsapp_outreach.sync_templates` | Approved templates for outreach and the reply box | `get_inbox` (its `message_templates`) | `templates()`; WhatsApp: Meta's template list (36.3) |
| 17 | `whatsapp_outreach.contact_for`, `conversation_for` | Outreach: find or add the lead's contact, open a conversation | `search_contacts`, `create_contact`, `create_conversation` | `start_chat(phone, name)`; WhatsApp needs nothing remote: our row is made locally |
| 18 | `whatsapp_outreach.deliver` | Outreach: free text in the window, else a template | `post_message`, `post_template` | `send_text`, `send_template` |
| 19 | `chat_messages.copy_files` / `copy_one` | Customers' files copied privately (from Chatwoot's host, or Meta's for Instagram) | a download | a media fetcher per connection (section 5) |
| 20 | `chatwoot_sso` (+ `api/chatwoot_sso`) | Staff sign-in to Chatwoot: find agents, add users, one-time login link, remove leavers | `request("GET /agents")`, `platform_request` | **No replacement**: removed with Chatwoot (36.6) |

Labels, team assignment, the bot token and *Load inboxes* exist only in Chatwoot. Staff no longer work in Chatwoot's
screens, so the direct senders do nothing for `set_labels` and `assign_team` (the Messages ticket's team and
assignment already do that job), and `set_status` only changes our own row.

36.6b took Chatwoot out: `ChatwootSender`, `assign_team`, `set_labels` and rows 7, 8 (labels), 15, 17 and 20 are
gone. Section 13 says what replaced them.

### The sender

`helpdesk/channels/__init__.py`: `sender_for(chat)` gives the sender of the chat's connection.

```python
class Sender:
    def send_text(self, chat, text, as_ai=False) -> dict | None: ...
    def send_files(self, chat, text, files) -> dict | None: ...
    def send_template(self, chat, content, template) -> dict | None: ...
    def note(self, chat, text, files=None) -> dict | None: ... # internal: never reaches the customer
    def set_status(self, chat, status, as_ai=False): ...      # open, resolved
    def assign_team(self, chat, team_id, as_ai=False): ...
    def set_labels(self, chat, labels): ...
    def history(self, chat) -> list[dict]: ...                # the latest messages, in the shape
    def templates(self, settings) -> list[dict] | None: ...
    def start_chat(self, settings, to, name, contact_id=None, conversation_id=None) -> ChatRef: ...  # outreach
    can_answer_as_ai: bool                                    # today's `client.bot_token`
    last_error: str                                           # in words, for the screen
```

- **The same contract as today:** each send returns the posted message in the shape (with its `id` and, for direct
  channels, `channel_message_id` and `status: sent`), or **None** when it failed, logged and never raised. So
  `keep_posted`, `chat_messages.keep` and every `if posted is None` stay as they are.
- **`ChatwootSender`** wraps `ChatwootClient` one to one: the same URLs, tokens (bridge user or bot) and bodies. The
  existing tests check those calls exactly (`FakeChatwootAPI`), so any difference shows.
- **Notes never leave TBO Support on a direct channel:** `note()` sends nothing and returns the note in the shape,
  which the caller keeps as an HD Chat Message of kind Note. On Chatwoot it posts a private message, as today. This is the one place where a mistake would reach a
  customer, so it gets its own tests.
- **The direct senders** (36.3 to 36.5) use the Graph client we already have
  (`helpdesk/integrations/meta/graph.py`: versions, `MetaError`, the transient codes) with the channel's token, and
  turn Meta's error codes into words in `last_error`.

## 4. What comes in, per channel, and how it maps

Meta sends several messages and receipts in one delivery: the adapter splits them, one HD Chatwoot Event each.

| Comes in | Chatwoot (today) | WhatsApp (36.3) | Messenger (36.4) | Instagram (36.4) | Website (36.5) |
|---|---|---|---|---|---|
| A customer's message | `message_created`, incoming | `messages[]` (text, image, audio, video, document, sticker, location, contacts) | `messaging[].message` | `messaging[].message` | the bubble's send call |
| Our own message coming back | `message_created`, outgoing (kept already, `update_known` fills in) | (none: Meta sends no echo) | `is_echo`: kept at send, matched by `mid` | `is_echo`: same | (none) |
| Typed outside TBO Support | Chatwoot's screens: outgoing, Staff | Meta's WhatsApp app is not used with the Cloud API | Meta Business Suite: an echo we never sent, kept as Staff without a name | the Instagram app: same | (none) |
| Delivery ticks | `message_updated` with `status`, `external_error` | `statuses[]`: sent, delivered, read, failed with `errors[]` | `delivery.mids`, `read.watermark` | `read.mid` | read when the visitor's bubble fetches it (optional) |
| What it replies to | `content_attributes.in_reply_to` | `context.id` (a wamid) → our `id` by `channel_message_id` | `reply_to.mid` → our `id` | `reply_to.mid` → our `id`; a story reply: a note | (none) |
| An ad's details | not sent (the phase 35 gap) | `referral` (ad id, headline, body, link) | `referral` (`ads_context_data`) | `referral` | (none) |
| A button tapped | not sent | `button` / `interactive` (title, payload) | `postback`, `quick_reply` | `postback` | (none) |
| A reaction | as Chatwoot shows it | `reaction` (emoji, message) → `is_reaction`, `in_reply_to` | `reaction` | `reaction` | (none) |
| Shared posts, story mentions | attachments `share`, `ig_post`, `story_mention` | (none) | `share`, `fallback` | `share`, `ig_reel`, `story_mention` (a note only, as today) | (none) |
| The conversation opened, reopened, resolved | `conversation_created`, `conversation_status_changed` | (no such event: our own row decides) | same | same | same |
| Labels | `conversation_updated` | (none) | (none) | (none) | (none) |

**Reopening.** Chatwoot reopens a resolved chat on the customer's next message and tells us
(`conversation_status_changed`); `on_status_changed` then reopens the ticket. A direct adapter does the same itself:
a customer's message on a Resolved conversation first sets it back (Pending where the inbox's AI answers, else Open,
to confirm against what Chatwoot does today), runs `on_status_changed`, then the message goes on as usual.

### Files

- **Today:** Chatwoot sends `data_url`, a link on its own host (or Meta's for Instagram). `chat_messages.keep` writes
  one HD Chat Message File row per attachment with that link in `source_url`; `copy_files` downloads it (only from
  Chatwoot's host or Meta's media hosts, `may_fetch`) into a private File; then `inbox_media` reads the File.
- **WhatsApp:** Meta sends a **media id**, not a link. The row keeps `source_url = "whatsapp-media:<id>"`. The copy
  asks Graph for the link (good for 5 minutes), checks its host is Meta's, and downloads it with the token, within
  the same size limit. Meta keeps a received file for a limited time only (about 30 days), so the copy must not
  wait.
- **Messenger and Instagram:** Meta sends a link on its CDN, as Instagram does through Chatwoot today; `may_fetch`
  already allows those hosts.
- **The website bubble:** files are uploaded straight to TBO Support as private Files; nothing to fetch.
- `copy_one` gets one small fetcher per kind of `source_url`; everything after the File (`inbox_media`, the readings,
  CVs) is unchanged.
- **Files we send:** `send_files` uploads to Meta (WhatsApp: `/{phone-number-id}/media`, then a message with the
  media id; Messenger and Instagram: an attachment upload, or a public link the platform fetches). Our signed public
  media links (`integrations/meta/signing.py`) can serve the second way.

## 5. What changes, in which file, in what order

Each step is one or two small commits, and **after each one the 8 message modules run unchanged**:
`test_chatwoot_bridge`, `test_chat_messages`, `test_whatsapp_outreach`, `test_inbox_media`, `test_ai_receptionist`,
`test_inbox_purposes`, `test_messages_settings`, `test_message_jobs` (354 tests on 3 Dec). They assert the exact
Chatwoot calls (URL, token, body) and the rows kept, so a change in behaviour fails them.

1. **The shape and the Chatwoot sender** (new files only). `helpdesk/channels/__init__.py` (`sender_for`),
   `channels/shape.py`, `channels/chatwoot.py` (`ChatwootSender`). New `test_channels.py`: each sender method makes
   the same request as the `ChatwootClient` call it replaces.
2. **The bridge sends through the sender.** `ChatConversation.sender` (from `sender_for`); rows 1 to 8 of the table.
   `client` stays, for the Chatwoot-only parts, until step 4.
3. **The rest of the callers:** `ai_receptionist` (rows 9, 10 and `bot_token` → `can_answer_as_ai`), `api/messages`
   (11 to 13), `chat_messages.close_as_spam` (14).
4. **Outreach:** `whatsapp_outreach.deliver`, `contact_for`, `conversation_for` and `sync_templates` (16 to 18)
   through `start_chat`, `send_text`, `send_template` and `templates`. Nothing outside the sender calls
   `ChatwootClient` any more, apart from *Load inboxes* and sign-in.
5. **The Chatwoot adapter, in.** `receive_webhook` splits into the Chatwoot adapter (signature, event key, ignore
   rules, conversation number: `channels/chatwoot.py`) and the common part (store the event, queue it: 36.1). The
   endpoints in `api/chatwoot.py` stay as they are.
6. **Schema** (one migrate): HD Chat Conversation `connection`, `messaging_account`, `channel_customer_id`,
   `channel_key`; HD Chat Message `channel_message_id`; HD Chatwoot Event `source` options; the Channels table's
   link to HD Messaging Account (new); the number sequence (`channels.next_number`). The Chatwoot sync fills
   `channel_customer_id` from `contact_inbox.source_id`. Tests: an old row (empty *Connection*) works as Chatwoot.
7. **The proof for 36.3:** a test-only adapter (`FakeChannel` in `test_utils`) that feeds the pipeline in the shape,
   with a fake sender. The same customer message through it and through Chatwoot gives the same kept rows, the same
   ticket and the same AI answer (plan section 6, "the same results through the new adapters as through Chatwoot");
   a note never reaches its sender's `send_*`.
8. **Docs:** `docs/messages.md`, 36.2 section.

36.3 (WhatsApp) then adds only new files and settings: the webhook (`helpdesk.api.meta.webhook`; the module
`api/meta.py` exists for the marketing app, so the WhatsApp endpoint goes in a new module, for example
`api/meta_messages.py`), the WhatsApp adapter and sender, and the media fetcher.

## 6. Risks

- **Message numbers as order.** Code takes a higher `id` as a newer message (`first_reply` skips a message when a
  newer one has come). Chatwoot numbers messages as they reach it; direct ids are given as the webhook reaches us.
  Meta can deliver a retried older message after a newer one, which then gets a higher number. Decided: from 36.3,
  direct connections compare `sent_at` first (section 2).
- **A note reaching a customer.** On Chatwoot a note is a private message. On a direct channel there is no private
  message: `note()` must never call Meta. Own tests (step 7).
- **The ERP stores Chatwoot's ids.** Settled (decision 7): no change in the ERP.
- **Reopening.** Chatwoot's reopen rules (pending or open, with the bot or not) are reproduced in code, not observed.
  Recorded Chatwoot payloads of a reopen, on the website and on WhatsApp, decide the rule.
- **Two rows for one customer** if Chatwoot's webhooks don't carry `contact_inbox.source_id`, or for rows made before
  step 6. Fallback for WhatsApp: the stored phone number. For Messenger and Instagram: a read of Chatwoot's contact
  inboxes before the switch (a small one-off), or accept a second row.
- **Int columns.** The counters live in Frappe's Int columns (up to 2,147,483,647); starting at 1,000,000,000 leaves
  over a billion each. Changing the columns to BigInt later is a plain migrate.
- **The bot token as a switch.** Today "no bot token" means "people answer in Chatwoot" (`first_reply`,
  `answer_first`). `can_answer_as_ai` must give the same answer for Chatwoot, and a sensible one (the channel's
  token is set) for direct channels.
- **Load.** Meta's batches become one event each, so a burst of 200 is 200 events; 36.1's queue and check apply. The
  load test on demo-tbo (36.1, not yet run) also covers this.

## 7. Decisions (the reviewer, 3 Dec 2026)

1. **The shape:** Chatwoot's shape is the one shape.
2. **Numbers:** direct conversations and messages are numbered from 1,000,000,000 in the existing Int columns. From
   36.3 on, the "a newer message has come" checks compare `sent_at` first for direct connections, the number only as
   a tie-break (section 2); Chatwoot's stay as they are.
3. **One conversation per customer and account,** reopened as Chatwoot does today.
4. **Take over the old row** by `channel_customer_id`, with the stored phone number as the WhatsApp fallback.
5. **Field name:** `connection`.
6. **Settings home:** a new doctype, **HD Messaging Account**, one row per account (WhatsApp number, Facebook Page,
   Instagram account, website), its secrets in Password fields. It keeps HD Chatwoot Settings removable in 36.6 and
   allows several numbers. 36.2 builds only the doctype and its link from the Channels table; the WhatsApp fields come
   in 36.3.
7. **Outreach's ids in the ERP.** The ERP is tbo_smart (`tbo_smart/outreach/whatsapp.py`, not this repo; no change
   there). It stores `tbo_chat_contact_id` and `tbo_chat_conversation_id` on the Lead as strings and only sends them
   back as `known`. With the takeover of old rows, its stored conversation ids keep working. On direct WhatsApp a
   contact id has no meaning: the hub accepts a known Chatwoot contact id and ignores it there, and may return
   `contact_id` empty (`whatsapp_outreach.deliver` does when the sender's chat has no contact).

## 8. Built: what changed from this design

The 8 steps of section 5 are built, in that order (commits `5d7104df` to the docs commit). Where the building
changed the design:

- **Numbers come from a database sequence**, not two `tabSeries` counters. `tabSeries` hands out a number under a
  row lock held until the commit, and a direct message's number is taken inside the AI's job (minutes): every other
  job would wait. A MariaDB/Postgres sequence (`hd_chat_number_seq`, from 1,000,000,000 to 2,147,483,647) holds no
  lock. **One** sequence numbers conversations, messages and Channels rows, so a number is never used twice. It is
  made on install and on every migrate (`channels.ensure_numbers`). Numbers taken by tests or failed jobs are skipped,
  which is harmless.
- **The conversation links its HD Messaging Account** (`messaging_account`) instead of holding our account id
  (`channel_account` is on the account).
- **Senders don't keep messages; the code that sends does, as today.** The one place that relied on Chatwoot's webhook
  copy to keep a message, the AI's replies (`post_as_ai`), keeps it itself on a direct connection. A Chatwoot label
  note (`on_labels`, `release_closed_ticket`) has no meaning on a direct channel: it is neither sent nor kept there.
- **The Channels table:** a direct account's row never changes the rule for TBO Chat's inboxes (with none loaded,
  every inbox but email is in); *Load inboxes* keeps direct rows; a new account's row starts switched off.
- **Where things live:** the part every connection shares when a webhook arrives (`receive`, `store_delivery`) is in
  `chatwoot_bridge`, next to the event log, its queue and `process_event`; the module may be renamed in 36.6.
  Outreach's Chatwoot-only `contact_for` and `conversation_for` stay in `whatsapp_outreach`; the Chatwoot sender's
  `start_chat` calls them.
- **The inbound helpers for direct channels are built now** (`channels/direct.py`: `customer_message`, `receipt`,
  `open_conversation` with the takeover and the reopen), since the proof of step 7 needs them. Reopen rule: pending
  where the account's AI replies are on, else open.
- **A direct chat's ticket** says "Raised from a chat in Messages" instead of linking to a TBO Chat page.
- **Errors in words:** a sender has `last_error`; the Messages screen shows it when a send fails (Chatwoot's is empty,
  so the screen says what it said before).

## 9. 36.3 (WhatsApp) built: what changed from this design

WhatsApp is built on this design as it stands (`docs/messages.md`, "36.3"). Where the building chose or changed:

- **The webhook's address** is `helpdesk.api.meta_messages.whatsapp` (the plan named `helpdesk.api.meta.webhook`;
  that module is the marketing app's).
- **The Phone Number ID is the account's `channel_account`**, as section 2 said; the WhatsApp fields are on HD
  Messaging Account, and switching an account on checks them.
- **Outreach chooses its sender by the setting it has:** HD Chatwoot Settings → *WhatsApp inbox ID* equal to an
  enabled WhatsApp account's Channels row sends from that account; no new setting. Since nothing comes back from
  Meta, outreach keeps its own message on a direct chat (Chatwoot's copy came by webhook), so the ticks find it.
- **An ad's details** (`referral`) are kept on HD Chat Message (*From an Ad*), noted on the Messages ticket as a
  comment (no new ticket field) and read by the AI through `inbox_media.text_for_ai`.
- **Sending:** a text over 4,096 characters goes in parts; with files, the text is the caption of the first file
  that takes one. A send that got no answer from Meta is never repeated (only Meta's refusals with a busy code are).
- **Files:** `copy_one` asks a fetcher per kind of `source_url` (`whatsapp-media:`); the token is sent only to Meta's
  media hosts, and a redirect elsewhere is not read. A file Frappe won't keep (its own checks of a picture or PDF
  raise) is now noted instead of failing the copy job, for Chatwoot's files too.
- **Not logged:** WhatsApp's system notices (number changed) and a reaction taken back.

## 10. 36.5 (website chat) built: what changed from this design

The website chat is built on this design (`docs/messages.md`, "36.5"; the owner's decisions of 4 Dec 2026 in the
design repo's `phases/phase-36.md`). Where the building chose or changed:

- **No iframe, no socket.** The bubble is one script (`/assets/helpdesk/js/tbo-chat.js`) that draws itself in a
  shadow DOM on the website's own page and calls `helpdesk.api.website_chat` as simple cross-site requests (a POST of
  text, or of a form with the file), so the browser sends no preflight. It fetches new messages every 4 seconds while
  open and every 30 while closed; nothing is pushed to it.
- **The account's key is public**, and is the website account's `channel_account` (section 2): it names the account
  in each call, and the browser's *Origin* must be one of the account's *Website Addresses*. The answer's
  Access-Control-Allow-Origin names that address only.
- **A visitor is a new doctype, HD Website Visitor**: their random id (the chat's `channel_customer_id`), name, email,
  the page the chat started on, the hash of their secret token, when they were last seen and when they are forgotten
  (30 days later), and what has already been emailed. The chat itself is an HD Chat Conversation like any other
  (`direct.channel_key`).
- **In:** each visitor message is one HD Chatwoot Event (`web:<id>`, source `website`), queued like WhatsApp's;
  `WebsiteAdapter.to_shape` makes it the shape through `direct.customer_message`.
- **Out:** `WebsiteSender` sends nothing anywhere; it gives the kept reply an id (`web-out:<id>`) and refuses
  templates (a website has no template). The bubble reads the kept replies; notes never.
- **Files:** section 4 said a website upload needs no fetching. Built, the upload is a private File attached to the
  visitor, and its message points at it (`website-file:<file>`); the copy job copies it onto the message through a
  fetcher, like WhatsApp's, which checks the file belongs to the same visitor and chat. So one path keeps every
  message's files, and the daily clean-up drops the visitor's copy a day later. Our files reach the visitor as signed
  links that expire after an hour (`integrations.meta.signing`, purpose `website-file`).
- **Delivery ticks:** not built (the bubble doesn't report what it showed). "Seen" is only used for the email: a
  staff reply kept before the visitor's last fetch counts as seen.
- **The missed-reply email** (the owner's decision): a cron job every minute emails staff replies unseen for 2 minutes,
  once per reply, with a one-time link (7 days) that reopens the chat in the browser that uses it.

## 11. 36.4 (Messenger and Instagram) built: what changed from this design

Messenger and Instagram are built on this design (`docs/messages.md`, "36.4"; the owner's decisions of 4 Dec 2026 in
the design repo's `phases/phase-36.md`). Where the building chose or changed:

- **One module for both**, `helpdesk/channels/messenger_platform.py`: Instagram comes through the Facebook app with
  the Page's token (decision 1), so both read the same Messenger Platform webhook and send to `me/messages`. The
  adapters and senders differ only in names, text limits and files.
- **Two webhook addresses**, `helpdesk.api.meta_messages.messenger` and `.instagram`: Meta has one callback per app
  per object (`page`, `instagram`), and each address checks only its own channel's accounts.
- **Echoes:** Meta echoes every message the Page sends. Ours is skipped: each mid we send is marked in Redis for an
  hour before Meta can echo it (and found by its kept copy after that). Any other echo is a reply typed in Meta's own
  apps: `direct.outside_reply` keeps it as staff's and moves a Pending chat to Open, as a person taking the chat over
  does (decision 3). An echo to someone TBO Support has no chat with starts nothing.
- **Read ticks:** Messenger reads come as a time (a watermark) and Instagram's as a message; both mark our messages up
  to it Read (at most the 50 latest not read yet).
- **An ad clicked in a chat already open** comes as a referral of its own, just before the customer's message: it is
  kept for an hour and goes on their next message.
- **After the 24 hours** (decision 2): `chat_messages.people_until` is the one rule (7 days from the customer's last
  message, for a direct Messenger or Instagram chat whose account has *Human Agent tag approved*). The sender uses the
  tag only when the caller says a person is replying (`ChatConversation.person_replying`): the Messages reply box and
  a staff reply on the ticket set it; the AI and automatic messages never do. The Messages API's window gives
  `people`, `people_until` and `direct`, for the badge and the reply box.
- **Instagram's files** go by a link, since Instagram fetches files only from an address: a private File attached to
  the HD Messaging Account, a link signed for 15 minutes (`integrations.meta.signing`, purpose `meta-file`), removed
  by the daily clean-up a day later. Messenger's are uploaded with the message.
- **Customers' files** are fetched without a token from Meta's servers; `cdn.fbsbx.com` (Messenger's files) joined
  the hosts the copy job may read.
- **Names** come from Meta's profile API, once per chat; a refusal never holds the message up.
- **MetaError keeps Meta's `error_subcode`**, which tells Messenger's refusals apart.

## 12. 36.6a (Chatwoot's history) built: what changed from this design

The copy is built on the design repo's 36.6 design (`docs/messages.md`, "36.6a"; the owner's decisions of 5 Dec
2026). Where the building chose:

- **`helpdesk/chatwoot_history.py`**, a background job started from Settings → TBO Chat. It reads Chatwoot through
  `ChatwootClient` with three new reads: `list_conversations(page)` (oldest first), `get_messages(id, before)` and
  `get_contact(id)` (the customer's id on each inbox).
- **Rows are made as live ones are:** `chat_messages.new_message` builds a message row for both `keep` and the copy,
  and `chat_messages.copy_rows` copies files for both. Around them, the copy leaves out what a live message sets off:
  the AI's reading, a CV onto a ticket, the notification, and the unread mark and response time.
- **A new chat** goes through the bridge's own `apply_details` and `match_contact`, then is set Resolved before it is
  saved (decision 2).
- **Each conversation is saved on its own** (a savepoint, then a commit), so a failure undoes one conversation, and
  the report keeps counting.
- **What 36.6b removes:** the copy itself goes with the Chatwoot client, once Chatwoot is off. The *Copied from
  Chatwoot* tick stays on the messages.

## 13. 36.6b (Chatwoot out of the code) built: what changed from this design

Built on a held branch, deployed only after every channel has moved and the last history copy has run
(`docs/messages.md`, "36.6b"). Where the building chose:

- **Old Chatwoot chats get a sender too.** A row whose connection is empty or "Chatwoot" gets
  `direct.ChatwootHistorySender`: it sends nothing, says why in `last_error` (`channels.chatwoot_history_text`) and
  never lets the AI answer. A note still works, since notes never leave TBO Support. So `sender_for` always gives a
  sender, and no caller needed a "no sender" branch.
- **Only direct adapters read deliveries.** `adapter_for` knows WhatsApp, Messenger, Instagram and the website; any
  other source is refused in words.
- **The contract is smaller:** `assign_team` and `set_labels` are gone. `hand_off` sends the last line and opens
  the chat; `release_closed_ticket` unlinks the ticket and adds a note (`ChatConversation.add_note`).
- **The bridge keeps its name and its shape.** `chatwoot_bridge.py` lost the webhooks, `ChatwootClient` and the
  label handling. `parse_payload` stays: the WhatsApp and Messenger adapters use it. HD Chatwoot Settings, Event
  and Inbox keep their names; renaming them is a migration of its own.
- **Files are fetched only from Meta's servers** (`chat_messages.may_fetch`); there is no Chatwoot host any more.
- **Outreach** finds the lead's chat by the number (`WhatsAppSender.start_chat`). The ids the ERP remembers from
  Chatwoot are ignored.
- **The settings' Chatwoot fields** are removed from the doctype, and the patch `v16_0_3.chatwoot_settings_removed`
  deletes their saved values (Singles) and secrets (`__Auth`).
- **Tests without Chatwoot.** `test_utils.use_test_channel(test_case)` replaces `FakeChatwootAPI` and the signed
  Chatwoot webhooks:
  - a test chat's delivery goes in through the normal path (`chatwoot_bridge.receive` and the event queue), already
    in the shape, through `ShapeAdapter`;
  - `RecordingSender` records what TBO Support sends, and `ChatRecorder` reads it back (`posted`, `statuses`,
    `sent`, `messages`);
  - customer message numbers start at 2,000,000,000, after the numbers TBO Support gives its own messages (the
    database sequence from 1,000,000,000), as on a live channel;
  - WhatsApp outreach is tested on a direct WhatsApp account with the fake Graph API (36.3).
