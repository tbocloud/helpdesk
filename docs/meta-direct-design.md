# Phase 36.2: one message shape in, one sender out (design for review)

**Status:** design only, 3 Dec 2026. Nothing here is built yet. Plan: the design repo's `phases/phase-36.md`, step
36.2 (approved 1 Dec 2026). Step 36.1 (reliability) is built: see `docs/messages.md`, "Phase 36".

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
- **Our account on the channel** (`channel_account`, Data): the WhatsApp phone number id, the Page id, the Instagram
  account id, or the website's key;
- **The customer's id on the channel** (`channel_customer_id`, Data): the WhatsApp number (`wa_id`), the Page-scoped
  id, the Instagram-scoped id, or the visitor id;
- **`channel_key`** (Data, unique): `connection:account:customer`, empty on Chatwoot rows. MariaDB lets many rows
  leave a unique column empty, so old rows are untouched.

A direct conversation still gets a `conversation_id`: a number from a counter that starts at **1,000,000,000**
(Frappe's `tabSeries`, which hands out numbers under a row lock, on v15 and v16). Chatwoot's numbers are in the
hundreds and stop growing when it is switched off, so the two never meet. The same for messages: a direct message's
`id` (kept in `chatwoot_message_id`) comes from a second counter from 1,000,000,000. Frappe's Int column holds up to
2,147,483,647, so that leaves over a billion of each.

**One conversation per customer and account**, as Chatwoot does here ("messages after a conversation is resolved
reopen it", study 08 §2.3): a new message on a Resolved direct conversation reopens it. The ticket for each topic is
already separate (phase 32 step 2).

**When a channel moves from Chatwoot**, the customer's old row should go on, not a second one start. So, in 36.2, the
Chatwoot side fills `channel_customer_id` from Chatwoot's `contact_inbox.source_id` when a webhook carries it (for
WhatsApp it is the number; for Messenger and Instagram the scoped id). In 36.3, the first direct message from a
customer finds that row by channel and customer id and takes it over (sets *Connection* and `channel_key`). Its ids
grow from 1,000,000,000 on, so ordering within the chat stays right.

**HD Chat Message** gains `channel_message_id` (Data, unique, empty on Chatwoot rows). Duplicates from Meta (it
retries for 7 days) and the delivery ticks find the message by it.

**The Channels table** (HD Chatwoot Settings → Channels: which inboxes feed Messages and where the AI answers) is
keyed by `inbox_id`. Each direct account (the number, the Page, the Instagram account, the website) gets a row in the
same table, with an id from the same counter and *Our account on the channel*. `inbox_id` on its conversations is that
row's id, so `in_messages_inbox` and `ai_replies_in` keep working.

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

### The sender

`helpdesk/channels/__init__.py`: `sender_for(chat)` gives the sender of the chat's connection.

```python
class Sender:
    def send_text(self, chat, text, as_ai=False) -> dict | None: ...
    def send_files(self, chat, text, files) -> dict | None: ...
    def send_template(self, chat, content, template) -> dict | None: ...
    def note(self, chat, text) -> dict | None: ...           # internal: never reaches the customer
    def set_status(self, chat, status, as_ai=False): ...      # open, resolved
    def assign_team(self, chat, team_id): ...
    def set_labels(self, chat, labels): ...
    def history(self, chat) -> list[dict]: ...                # the latest messages, in the shape
    def templates(self) -> list[dict]: ...
    def start_chat(self, phone, name) -> "chat": ...          # outreach
    can_answer_as_ai: bool                                    # today's `client.bot_token`
    last_error: str                                           # in words, for the screen
```

- **The same contract as today:** each send returns the posted message in the shape (with its `id` and, for direct
  channels, `channel_message_id` and `status: sent`), or **None** when it failed, logged and never raised. So
  `keep_posted`, `chat_messages.keep` and every `if posted is None` stay as they are.
- **`ChatwootSender`** wraps `ChatwootClient` one to one: the same URLs, tokens (bridge user or bot) and bodies. The
  existing tests check those calls exactly (`FakeChatwootAPI`), so any difference shows.
- **Notes never leave TBO Support on a direct channel:** `note()` keeps an HD Chat Message of kind Note and sends
  nothing. On Chatwoot it posts a private message, as today. This is the one place where a mistake would reach a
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
6. **Schema** (one migrate): HD Chat Conversation `connection`, `channel_account`, `channel_customer_id`,
   `channel_key`; HD Chat Message `channel_message_id`; HD Chatwoot Event `source` options; the Channels table's
   *Our account on the channel*; the two counters (`channels.next_id`). The Chatwoot sync fills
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
  Meta can deliver a retried older message after a newer one, which then gets a higher number. Mitigation: the
  direct adapter compares Meta's `timestamp` too before answering; to settle in 36.3 with recorded payloads.
- **A note reaching a customer.** On Chatwoot a note is a private message. On a direct channel there is no private
  message: `note()` must never call Meta. Own tests (step 7).
- **The ERP stores Chatwoot's ids.** Outreach returns `contact_id` and `conversation_id` to the ERP, which sends them
  back next time (`known`). On WhatsApp direct, `contact_id` means nothing and `conversation_id` is ours. To check what
  the ERP does with them before 36.3 (the ERP side is in another repo).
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

## 7. Open questions for the reviewer

1. **The shape:** keep Chatwoot's shape as the one shape (recommended), or a new neutral one now?
2. **Numbers:** direct conversations and messages numbered from 1,000,000,000 in the existing columns (recommended),
   or new string keys and every use of `conversation_id` / `chatwoot_message_id` changed now (about 100 lines, more
   risk)?
3. **One conversation per customer and account,** reopened like Chatwoot today (recommended), or a new conversation
   after each Resolved?
4. **Taking over the old row** when a channel moves (by `channel_customer_id`, recommended), or a fresh row with the
   old one left as history?
5. **Field names:** *Connection* for what carries the chat (the plan says "Channel", but `channel` already holds
   Chatwoot's channel type and stays as it is).
6. **Settings home** for the direct channels (36.3): new fields in HD Chatwoot Settings, or a new doctype per account
   (one row per number, Page or Instagram account; easier when there are several numbers)?
7. **Outreach's ids in the ERP:** who checks the ERP side (another repo) before 36.3?
