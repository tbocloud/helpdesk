# Messages section (TBO Copilot phase 32)

**Status:** on main: phase 32 (the inbox), phases 33 to 35 (company knowledge, purposes, voice notes, pictures and
files read by the AI) and phase 36 (TBO Support talks to Meta and websites directly; 36.6b took Chatwoot out of the
code). Plan: the design repo's `phases/one-inbox-plan.md`, section 5, and `phases/phase-36.md`.

TBO Support answers WhatsApp, Instagram, the Facebook Page and the website chat itself, straight from Meta and its own
website widget (phase 36). Staff work in TBO Support's **Messages** section. Until 36.6b is deployed, a channel that
has not moved yet still comes through Chatwoot (TBO Chat).

The Messages section is separate from **Support**:
- Support's tickets and the customers' ERP chats stay where they are.
- A Meta chat that turns out to be ERP support from a known customer moves to Support.

## Step 1: every message kept in TBO Support (built)

**Switch:** HD Chatwoot Settings → *Messages section* → **Keep messages in TBO Support** (off by default).

With the switch off, nothing changes: the bridge reads only customers' messages and WhatsApp outreach receipts.
With it on:

- **Every message is kept** as an **HD Chat Message**, one row per Chatwoot message id:
  - **what is kept:** customers' messages, the AI's replies, replies typed in Chatwoot's own screens, templates,
    private notes, and Chatwoot's activity lines;
  - **its fields:**
    - in or out;
    - who: Customer, AI, Staff (the TBO Support user with the agent's email) or System;
    - kind: Text, Template, Note or Activity;
    - the text, and the message it replies to;
    - the time, from Chatwoot's `created_at`, in the site's time zone;
    - the delivery status;
  - the same message delivered by both webhooks, or retried, stays one row (unique Chatwoot id).
- **Who sent a reply.** A reply a person writes on a chat ticket is kept the moment TBO Support posts it, with that
  person as its sender. Chatwoot's own copy of the message arrives later and keeps that sender. Copilot's stage
  lines and the resolve message are kept as the System's. (`ChatConversation.keep_posted`)
- **Delivery receipts** (message updated) move a message's status forward only: Sent → Delivered → Read. Failed
  keeps Meta's reason, for example the 24 hours having passed.
- **Files** are copied into private Files by a background job (`chat_messages.copy_files`):
  - **only from known places:** a direct channel's file is fetched by its own connection (WhatsApp's media id,
    a website visitor's upload, a mail's attachment: `chat_messages.MEDIA_FETCHERS`); any other address must be on
    Meta's media servers, so a message can never make TBO Support fetch another address. (Until 36.6b, files on
    Chatwoot's own host or a host in the site config `chat_file_hosts` were fetched too.)
  - **redirects:** at most 3 are followed, each only to Meta's media servers. Any other redirect is refused, and the
    file keeps a note;
  - **size:** at most *Largest file to keep* (25 MB by default); a bigger file keeps a note;
  - **Instagram story mentions:** no media is kept, only a note (Meta's rule);
  - **locations:** kept as a map link.
- **The conversation's list fields** follow each new message, apart from notes and activity lines:
  - the last message and its time;
  - waiting on: Us after a customer's message, Customer after our reply;
  - unread;
  - for WhatsApp, Instagram and Facebook, when the 24-hour reply window closes.

  A message that arrives late, older than the last one, changes none of them.

**Chatwoot setup for the switch.** The account webhook must send **Message Created** (all messages, outgoing too)
and **Message Updated**. The owner sets this in Chatwoot. TBO Support never changes Chatwoot's settings.

**Code:**
- `helpdesk/chat_messages.py`;
- the bridge's `ChatwootEvent.keep_message` and `ignore_reason`;
- the doctypes HD Chat Message and HD Chat Message File;
- new fields on HD Chat Conversation and HD Chatwoot Settings.

**Tests:** `helpdesk/tests/test_chat_messages.py`.

## Step 2: a ticket for every conversation (built)

**Switch:** *A ticket for every conversation*, under the Messages section's switch (off by default). With it, two
more settings: **Front-desk team** and **Reopen within (hours)** (24).

**HD Ticket has two new fields** (`setup/install.get_custom_fields`, made by every migrate):
- **Section:** Support, or Messages;
- **Came In By:** WhatsApp, Instagram, Facebook, Website chat, Telegram, SMS and so on.

**A customer's message** (`ChatwootEvent.on_message`, `ChatConversation.open_messages_ticket`):
1. **The conversation's ticket is found or made.**
   - **The first message** makes a ticket. It is in the Messages section, on the front-desk team (whose assignment rule
     picks the person), with the first line of the message as its subject.
   - **The ticket is still open:** the message joins it. A ticket in *Replied* goes back to *Open*.
   - **The ticket was resolved within the reopen window:** it reopens.
   - **Later than that, or the ticket was Closed:** a new ticket starts on the same conversation. A new topic, a new
     ticket. The AI's reply count starts at 0 again.
   - **A chat left open without a ticket, or with a finished one** (many from Chatwoot's time): the next message starts
     with the AI, as in a closed chat (`direct.starts_again_with_ai`), unless a person wrote in it in the last 7 days.
     A chat whose ticket isn't finished stays with its people, also while nobody has answered: *Back to the AI* gives
     it back.
2. **The message is linked to that ticket** (HD Chat Message's ticket).
3. **Who answers:** with *Read each chat's purpose* on, the AI receptionist, by the chat's purpose (Phase 34).
   Otherwise a person, from the first message: no AI answers a Messages chat outside its purpose, and the ERP support
   chat's questions about an error never reach it (the owner, 17 Dec 2026; see "Never the ERP support chat" below).
4. **A person's chat:** the message is kept, and nothing more happens. The chat is read in Messages, not as replies
   on the ticket.

**A Messages ticket never sets off the support machinery:**
- no acknowledgement email: the reply goes in the chat;
- no customer's ticket owner: it goes to the front-desk team;
- no triage;
- no Copilot run;
- no coordinators' or Leaders' notice.

Each hook checks the section: `HDTicket.assign_customer_owner`, `triage.auto_triage_ticket`,
`copilot.runs.on_ticket_insert` and `copilot.people.on_ticket_insert`.

**When the ticket is resolved,** the Chatwoot conversation is resolved too, without the "This has been resolved"
message: that line suits support, not a sale or a job.

**Move to Support** (`chat_messages.move_to_support`; API `helpdesk.api.messages.move_to_support` for agents who
may change the ticket) is for a Messages chat that is really a customer's ERP problem. What a Support ticket gets on
arrival runs then:
- the customer's own people;
- triage;
- Copilot;
- the coordinators' notice.

From then on the chat is the ticket's channel, as for any chat ticket:
- the customer's next messages become replies on the ticket, but not the earlier ones, which stay in Messages;
- the AI stays out;
- Copilot's stage lines reach the chat. The chat's TBO Chat record, which carries them
  (`copilot.conversation.tbo_chat_ticket`), is made on the move when no AI reply made one.

**Not changed:** WhatsApp outreach replies from leads still go to the ERP lead, with no ticket. With the switch off,
a Messages chat goes to a person and gets a ticket only when an agent adds the label `ticket`; an inbox outside
Messages behaves as before (a ticket when the AI raises one, or the label).

## Step 3: Support's lists leave Messages tickets out (built)

**The rule** (`chat_messages.support_only`): Support's ticket lists leave out Messages tickets, unless the filter already
names a section. A manager filtering for *Section = Messages* still sees them. A ticket from before the field, with
no section, counts as Support's.

**Where it applies:**
- the agents' Tickets list and its views, and the customer portal's list (`api/doc.get_list_data`);
- the phone app's ticket lists (`api/mobile.get_tickets`).

Agent Home lists only the person's own tickets, so it needs no change: front-desk people see their chats there, and
nobody else does.

**SLA: set up in TBO Support, no code.** Helpdesk → SLA policies → new policy **Messages**:
- condition `doc.custom_section == "Messages"`;
- response time, for example 15 minutes in office hours.

Support's tickets keep the default policy, and SLA reports can be filtered by policy.

**Reports:** Helpdesk's reports read all tickets. Filter them by **Section** (a standard filter) until the Messages
report arrives in phase 34.

## Step 4: the Messages screen (built)

**Who:** System and Agent Managers, and the members of the front-desk team, while the Messages section is on
(`chat_messages.can_use`, sent as `can_use_messages`). The menu item **Support → Messages** and the page check it,
and so does every call (`helpdesk.api.messages`). The records themselves (HD Chat Conversation, HD Chat Message)
follow the same rule through the REST API and the desk (`chat_messages.permission_query` and `has_permission` in
hooks.py): other agents get no rows; managers always may read.

**The page** (`/helpdesk/messages`; `desk/src/pages/messages/Messages.vue` and `ChatThread.vue`; desktop and phone):
- **List:**
  - one list: people who may use *Customer chats* also see the customers' ERP chats here (channel *ERP support*);
    a channel filter (`get_conversations(channel=...)`), and under *To answer* the groups *Reply soon* (4 hours or
    less left), *Waiting* and *Reply time is over*. Its parts are in `desk/src/components/inbox/`;
  - views: *To answer*, *Mine*, *My teams*, *Unassigned*, *AI talking* and, for managers, *All*;
  - search by name, phone, text or ticket number;
  - each row shows the channel, *AI talking*, the reply window ("Closes in 5 h" or "Window closed"), unread, and the
    last message with its time;
  - closed chats appear only under All;
  - the view and the open chat are kept in the address.
- **Chat:**
  - bubbles for the customer, the AI, staff (with their name) and internal notes (amber);
  - Chatwoot's activity lines and Copilot's stage lines, small and centred;
  - pictures inline, voice notes and videos playable, other files as links, locations as map links;
  - delivery under our messages: ✓, ✓✓, ✓✓ Read, or *Failed* with Meta's reason.
- **Header:** *I'll answer* (the AI stops; the ticket is assigned to the person if nobody has it), *Move to Support*
  (asks first, then opens the ticket), and the ticket link.
- **A chat without a ticket** (one that came before its Channels row was ticked, or while *A ticket for every
  conversation* is off) has no ticket to close, so its header has **Close chat** (`close_chat`): closed in TBO Chat
  too; the next message opens it again. A chat with a ticket is closed on its ticket.
- **Back to the AI** (`give_back_to_ai`), on a chat with a person where the AI may answer (its inbox's *AI replies*,
  the AI's first reply on, the AI set up, and, the chat's only AI being the receptionist, *Read each chat's purpose*
  and *A ticket for every conversation* on): the AI answers the next message, its reply count starting afresh.
  - A chat without a ticket: on the ticket that message opens.
  - A chat with its ticket (since 18 Dec 2026; a chat that came in while the AI was off stayed with a person until
    its ticket closed): on that ticket, which keeps its team and people, so when the AI hands over they have the
    chat again. Only while its purpose (the fallback's while the AI is unsure) answers by itself (*Automatic*) and
    doesn't hand over *At once*: otherwise the AI would hand it straight back, and spam is closed. Never on a resolved
    ticket (the next message would open another one), never mail (the AI only drafts there) and never a chat moved to
    Support. Checked under the chat's and the ticket's row locks; TBO Chat is told last, so a refusal there changes
    nothing. A note on the ticket says who gave it back.
- **Reply box:**
  - a reply, or an internal note;
  - sending a reply takes the chat over from the AI;
  - Ctrl or Cmd + Enter sends;
  - **after WhatsApp's, Instagram's or Facebook's 24 hours** the reply box is locked with an explanation. Notes are
    still allowed; templates come in the next step.
- **Context column:** the contact (and whether their email or phone is verified), the customer, the ticket (status,
  team, who has it), and the contact's earlier Messages tickets.

**Sidebar:** the Messages badge counts the person's open Messages tickets. The Tickets badge no longer counts them.

**Refreshing:** the list every 15 seconds and the open chat every 10 seconds, until live updates (next step).

## Step 5: files, templates and live updates (built)

**Files from the reply box** (*Attach*):
- the person uploads files as private files, then sends them with or without text;
- `send_message(files=…)` takes only the person's own fresh uploads, at most 10, each within *Largest file to keep*;
- they go to Chatwoot as a multipart form (`ChatwootClient.post_files`);
- the message keeps them as its files, and the File records are attached to it;
- after a closed window, files are blocked like text, except in an internal note.

**WhatsApp templates after the 24 hours** (*Send a template*, WhatsApp chats only):
- the person picks one of the approved templates in use (Settings → TBO Chat → WhatsApp outreach);
- they fill its blanks, one box per `{{n}}`, and see the text before sending;
- `send_template` sends it through Chatwoot's template parameters, takes the chat over like a reply, and keeps it
  as a *Template* by that person;
- Instagram and Facebook say that a person may still answer in TBO Chat within 7 days (the human-agent tag; never
  the AI).

**Who sent it wins.** What TBO Support records about its own message (who sent it, its kind) wins over Chatwoot's
copy, also when that copy arrived first.

**Live updates:**
- each new message or delivery tick sends `helpdesk:chat-message` with only the conversation's name and whether the
  customer wrote;
- it goes to the room of HD Chat Conversation, never to the whole site. Frappe lets anyone with the Agent role join
  that room (it checks the doctype, not a record), which is why the update carries no text;
- the Messages page joins the room while it is open and reloads the list and the open chat at once;
- the old refresh runs every 60 seconds, only as a fallback.

**Notifications:** *Notify me* asks the browser's permission, and is remembered in that browser. A customer's
message in a chat the person isn't looking at shows "New message — A customer wrote in Messages", without the text.
Clicking it opens the chat.

## Step 5b: chat tickets after the 24-hour window (built)

**When it applies:** a person's reply on a chat ticket, a Copilot stage line, or the "resolved" message, for a ticket
moved to Support or raised by the AI. With the Messages section on, the bridge knows when the 24-hour window closed
(`ChatConversation.window_closed`).

**What happens after the window:**
- **WhatsApp, with a ticket update template:** the text goes as the template, filled with the customer's first name
  and the update (shortened to 200 characters, in one line). It is kept as a *Template* by its sender.
- **Without the template, or on Instagram and Facebook:** nothing is sent. The ticket gets a comment, *Not delivered
  on …*, with the reason and the text, so a person can reply by email or from TBO Chat within 7 days. Before this
  step, Meta refused such messages and nobody heard.

**Setup:**
1. In Meta WhatsApp Manager, create a Utility template with two blanks, for example *"Hi {{1}}, an update on your
   request: {{2}}"*, and wait for *Approved*.
2. Add it under Settings → TBO Chat → WhatsApp outreach (sync the templates).
3. Name it in **Ticket update template (WhatsApp)**.

## Step 6: Support → Customer chats (built)

The Support chat in each customer's ERP (the TBO Support Client app) already reached TBO Support: Copilot's chat engine
answers it and keeps every message (HDS Conversation). Until now, staff saw a chat only once its ticket existed.

**Switch:** HD Chatwoot Settings → *Support: customer chats* → **Customer chats in Support** (off by default; step 7).

**Who:** the people who work Support's tickets (System and Agent Managers, and the ERP team, `can_work_tickets`;
never the Sales team, even with Tickets ticked),
while the switch is on (`customer_chats.can_use`). The menu item **Support → Customer chats** and its badge (chats
waiting for a person) follow it, and so does every call (`helpdesk.api.customer_chats`). The customer's project team sees the chat once its ticket exists, as before
(decision 14's fuller version is later).

**The page** (`/helpdesk/customer-chats`; `desk/src/pages/customer-chats/`):
- **Views:** *Waiting for a person* (the customer asked for one), *AI talking*, *Mine* (the ticket is mine),
  *Answered by the AI* (no ticket, the AI answered from the knowledge base) and *All*. Search by customer, user,
  title or ticket.
- **The chat:**
  - the customer, the AI, TBO Support's people and Copilot's stage lines;
  - cards read-only, as the customer saw them, buttons included;
  - files by name (they reach the ticket when it is raised);
  - messages to the site not delivered yet are marked.
- **Beside it:**
  - the customer, their site, the user and their roles;
  - where they were: the record, or the page, and the error they saw;
  - what the AI has gathered so far;
  - the ticket, and the customer's other open tickets.
- ***I'll answer*** (`take_over`):
  - the AI stops;
  - if there is no ticket, one is raised from the chat, without starting Copilot (the person may start it), and the
    customer's chat says the ticket is raised;
  - the ticket is the person's if nobody had it;
  - the customer's chat says "*first name* from TBO Support joined the chat".
- **Reply** (`send_reply`): it goes as a reply on the ticket, exactly as from the ticket page, so it reaches the
  customer's chat at once (and by email where the ticket page's reply would). A chat with no person yet is taken over
  first.
- **Live:** each new message of an ERP chat (`conversation._record`) sends `helpdesk:customer-chat` (the
  conversation's name and who wrote, no text) to each person who may use the page, in their own room.

Files from staff to the customer's chat: step 7.

## Step 7: files from staff to the customer's ERP chat (built)

**What:** in Support → Customer chats, *Attach* in the reply box takes pictures (PNG, JPG, GIF, WebP) and PDFs. They
go with the reply to the customer's Support chat in their ERP, where a picture shows and a PDF opens as a link.

**It needs the TBO Support Client app's update** (capability `chat_files`, advertised beside `chat_v1`). TBO
Support learns what a site's app can do when the site is connected and at the daily check (`refresh_capabilities`),
so a site that updates today gets files from tomorrow, or at once when it is connected again.

**A site without the update:**
- the reply box says so above the text: "This customer's site needs the app update to receive files";
- a reply with files still goes: the text reaches the chat, the files go on the ticket only, and the person is told
  in words: "this customer's site can't receive files yet; update the TBO Support Client app";
- files without text send nothing to the chat, and the note says that too. Nothing is dropped without a word.

**The rules** (`send_reply(files=…)`, `customer_chats._uploads`):
- only the person's own fresh uploads (private, not attached to anything yet), as in Messages;
- pictures and PDFs only, judged by the file's name and its first bytes (an SVG, or a `.png` that isn't one, is
  refused);
- at most 10 files, 10 MB each and 25 MB together (`conversation.MAX_CHAT_FILES`, `MAX_CHAT_FILE_MB`,
  `MAX_CHAT_TOTAL_MB`). The customer's site checks the same again.

**Where the files are kept:**
- **on the ticket**, as the ticket page's own attachments (the reply's Communication has them too, and an emailed
  reply carries them);
- **on the chat's message** (HDS Conversation Message `files`: the hub's File, its name and type), so the thread shows
  them (a picture shows, a PDF is a link) and the five-minute resend (`delivery.resend_undelivered`) sends them again
  with the text when the site was down;
- **on the customer's site**, as private files attached to their chat (Support Conversation): its user, and the
  colleagues who read that ticket's chat, can open them.

**How they travel:** the reply is saved on the ticket as before (`reply_via_agent`). Its chat copy (`tell`, from
`conversation.on_communication_insert`) carries the files `send_reply` hands over (`REPLY_FILES_FLAG`, for that
ticket only and taken once). `_deliver` adds them to the site's `hub_api.post_message` as `files` (name and base64
content), only for a site that advertises `chat_files`. The site keeps each `hub_ref` once, so a resend never makes a
second copy. The customer's own files (screenshots, recordings) stay as they were: the AI's "attached" list counts
only theirs (`conversation._files`).

**Settings:** none. It is on for each site that has the update; nothing changes for a site without it.

## Step 8: the AI receptionist (built)

The AI that answers TBO Chat (WhatsApp, Instagram, Facebook and the website chat) is the **AI receptionist**. It
talks to the customer in the chat. Copilot is a different AI: it works on Support tickets, and the customer gets only
its short progress lines.

**Its own AI job, `inbox_reply`.** The AI's first reply in TBO Chat used the customers' ERP chat's job, `chat`. Now
it has its own job in HDS Hub Settings, `ai_jobs` (Inbox → AI receptionist): its own model, backup, sections and fallback, and
its own usage, cost and errors. The customers' ERP chats keep the job `chat`, unchanged. A site whose `chat` row
chose models gets the same choices for `inbox_reply` at the migrate
(`patches/v16_0_3/inbox_reply_from_chat`), so nothing changes until a System Manager picks other models.

**Checks in code, before the AI writes anything** (not only lines in the prompt):
- **The 24-hour window** (WhatsApp, Instagram, Facebook). The window runs from the customer's last message: the one
  being answered, or the last one the Messages section kept.
  - The AI doesn't start on a message whose window closes within 10 minutes. The chat goes to a person, without an
    AI message.
  - Every AI message (answer, hand-over line, last line) is checked again when it is posted
    (`ChatConversation.post_as_ai`).
  - When the window can't be known, it counts as closed.
  - The website chat has no window.
- **A limit per contact:** at most 5 AI answers a minute and 30 a day. A contact is TBO Support's contact when
  matched, else the Chatwoot contact. All their chats and channels count together.
- **A monthly cap:** at most 3,000 AI answers a month, all chats together (counted from the AI usage log). When the
  cap is reached, an Error Log says so, once a month.
- Past a limit or the cap, the chat goes to a person **without an AI message**.
- The ERP chat's own rate limit (per customer) no longer applies here: anonymous chats share the stand-in
  customer, so one busy day silenced them all.

**Settings:** Settings → TBO Chat → **AI receptionist**: *AI answers per contact a minute* (5), *a day* (30) and
*AI answers a month* (3,000). Blank or 0 means the default.

**Move to Support** (`ai_receptionist.hand_to_support`, from `chat_messages.move_to_support`):
1. While the window is open, the AI sends one last line: "Our support team for *customer* has this now and will
   update you here." The customer's name is left out for a contact without a known customer.
2. On Instagram and Facebook, when no email address is known, the line also asks for one, once.
   - The address the customer then types is kept on the chat as *Email for updates*.
   - It is noted on the ticket as typed in the chat and not verified.
   - The contact's own email is not changed.
3. The AI then **never writes in this chat again** (*AI Stopped* on the chat). Copilot's progress lines and people's
   replies still go, as before.

**"Is it fixed? Reply YES or NO".** With the Messages section on, a Support ticket from a WhatsApp, Instagram or
Facebook chat asks this when it is resolved, instead of "This has been resolved".
- **YES** confirms the fix, as the ERP chat's *It's fixed* does: the ticket closes (confirmation *Confirmed*, the
  Copilot run closed). The chat thanks the customer and is resolved again.
- **NO** reopens the ticket with a note ("Replied NO in the chat: …"), and the chat says a person is on it.
- **Anything else** is an ordinary reply on the ticket, which reopens it, as before.
- While the answer is awaited, Chatwoot reopening the conversation doesn't reopen the ticket: the answer decides.
- A website chat ticket, and every ticket while the Messages section is off, still get "This has been resolved".

**After the window, for automatic messages** (Copilot's progress lines, the resolved question):
- **WhatsApp:** the ticket update template carries them (step 5b).
- **Instagram and Facebook**, and WhatsApp without the template: no automatic message at all.
  - **With an email address** (the one the customer gave, the chat contact's or the TBO Support contact's), the
    update goes by email from the ticket's mail account. Replies come back to the ticket. The ticket notes *Chat
    window closed. Sent by email to …* with the text. The resolved question goes by email as "This has been
    resolved — reply here if anything else comes up", without YES or NO.
  - **Without one**, the ticket gets the note **Chat window closed. Update by email.** with the text, so a person can
    send it by email, or from TBO Chat within 7 days.
- A person's reply after the window is never emailed by the chat. The ticket says it was not delivered (step 5b).

**New fields:**
- HD Chatwoot Settings: the section *AI receptionist*.
- HD Chat Conversation: *AI Stopped*, *Email Asked*, *Email for Updates* and *Asked If Fixed At*.

**Code:**
- `helpdesk/ai_receptionist.py`;
- the bridge's `first_reply`, `post_as_ai`, `announce_resolution` and `deliver_after_window`;
- `copilot/conversation.chatwoot_decision`, which now runs as `inbox_reply`;
- `ai_engine.APPLICATIONS`: `inbox_reply` no longer "coming".

**Tests:** `helpdesk/tests/test_ai_receptionist.py`.

## Step 9: channels, response target, signature and spam (built)

All of these are in **HD Chatwoot Settings** (`/app/hd-chatwoot-settings`), each off or empty by default.

### Channels: which inboxes feed Messages

**The table** (*Channels*, child doctype **HD Chatwoot Inbox**): one row per TBO Chat inbox, with
- the inbox id, its name and its channel (`Channel::Whatsapp`, `Channel::Email` and so on);
- **In Messages:** its messages are kept and get Messages tickets;
- **AI replies:** the AI answers its new chats first (where TBO AI is the inbox's agent bot).

**Since 36.6b** each HD Messaging Account adds and names its own row when it is saved, and removes it when it is
deleted; the Chatwoot inboxes' rows stay for the history. The rest of this part is how the table was filled until
36.6b.

**Load inboxes** (until 36.6b, which removes it: the button at the top of the form;
`helpdesk.api.messages.load_inboxes`, System Managers) read the account's inboxes from TBO Chat (`GET /inboxes`):
- inboxes already in the table keep their ticks; their names are refreshed;
- new inboxes start with both ticks on, except email inboxes, which start with both off;
- inboxes TBO Chat no longer has leave the table;
- when TBO Chat doesn't answer, it says so and changes nothing.

**The rule** (`chat_messages.inbox_switch`), decided for this step:
- **An empty table:** every inbox is in Messages and has the AI, except email inboxes. support@ reaches TBO Support
  through its own email account already, and its TBO Chat inbox also gets the Grafana alert mails.
- **A table with rows is the list:** an inbox missing from it is out of Messages and has no AI until it is added (by
  *Load inboxes* until 36.6b; since then by its HD Messaging Account). A new inbox therefore changes nothing until
  someone looks at it.
- **The table applies while *Keep messages in TBO Support* is on.** With that switch off, the AI answers in every bot
  inbox, as before.

**An inbox out of Messages** is treated as before the Messages section:
- nothing of it is kept, and its agents' messages are ignored (`ignore_reason`, `chat_messages.keep`);
- no Messages ticket: a ticket only when the AI raises one or an agent adds the label `ticket`;
- it is not in the Messages list, and its chats can't be opened there.

**AI replies off:** a new chat in that inbox goes straight to a person (opened in TBO Chat, on the hand-off team),
as with *AI answers new chats first* off (`ChatwootEvent.answer_first`). `chat_messages.ai_replies_in` is the one
check for it.

### Response target

**Setting:** *Messages* → **Response target (minutes)**, 0 by default (no target); 15 is the plan's figure.

**How the wait is measured** (HD Chat Conversation's new field **Waiting For a Person Since**, kept by
`chat_messages.touch`):
- it starts at the customer's first message that no person has answered yet;
- a person's reply ends it: text, files or a template, from Messages, the ticket page or TBO Chat's own screens;
- the AI's replies don't end it;
- a resolved chat waits for nobody (`ChatConversation.set_values`).

**Over the target** (`chat_messages.over_target`) means: the chat is with a person (not the AI's, not spam), and the
customer has waited the target or longer. It shows:
- in the Messages list, as a red *Waiting 20 min* badge on the chat;
- in the sidebar, as a red count beside the Messages badge (`messages_overdue` in `get_nav_counts`): the chats over
  the target that are the person's own, or nobody's yet.

The AI's own chats never count: it answers within seconds, and a chat it hands over starts counting from the
customer's first unanswered message. SLA (step 3) stays the measure on the tickets themselves.

### Signature on replies

**Setting:** *Messages* → **Signature on replies**, empty by default (no signature), for example `— {first_name}, TBO`.
`{first_name}` and `{full_name}` become the sender's name.

It goes under each reply a person sends from Messages (`send_message`), after a blank line. Never under the AI's
replies, internal notes, templates (Meta fixes their text) or a message of files alone. It counts towards the 4,096
characters a message may have.

### Spam

**Mark as spam** (in the chat's header; `helpdesk.api.messages.mark_spam`, for those who may use Messages):
- the conversation is marked **Spam**, with who marked it and when;
- its Messages ticket is **Closed** (so it never reopens), with a comment; closing it resolves the chat in TBO
  Chat (step 2); a chat without a ticket is resolved in TBO Chat directly;
- the same contact's other Messages chats (one Chatwoot contact can have several) are marked and closed too; a chat
  of theirs that was moved to Support is left alone.

**After that, a new message from the contact** (`ChatwootEvent.on_message`):
- is still kept and shows in the chat;
- opens no ticket;
- gets no AI reply;
- a new conversation of the same contact is marked Spam at its first message.

**Not spam** (`clear_spam`) takes the mark off the contact's chats. Their next message opens a new ticket (the closed
one stays closed) and the AI answers again.

**The list:** a **Spam** view shows the marked chats; every other view leaves them out. Nothing is blocked in TBO
Chat itself, so the messages keep arriving and stay readable here (the plan's "block in Chatwoot" was set aside: a
blocked contact's messages would not reach TBO Support at all).

### Customer chats switch

**Customer chats in Support** (*Support: customer chats*), off by default. Off:
- the menu item and its count are hidden (`can_use_customer_chats`, `get_nav_counts`);
- every call of `helpdesk.api.customer_chats` is refused;
- no live updates are sent;
- the customers' ERP chats themselves go on as before: the AI answers, tickets are raised, replies on the ticket page
  reach the chat.

**Code:** `helpdesk/chat_messages.py` (channels, response target, spam), `ChatwootEvent.on_message` and
`answer_first`, `helpdesk/api/messages.py`, `helpdesk/api/customer_chats.py`, `helpdesk/api/sidebar.py`,
`desk/src/pages/messages/`, `hd_chatwoot_settings.js`.

**Tests:** `helpdesk/tests/test_messages_settings.py`; the switch in `helpdesk/tests/test_customer_chats.py`.

**How the owner tests phase 32:** `docs/messages-test-guide.md`.

## Phase 33: company knowledge (built)

TBO's own, current facts for the AI's replies, found by meaning. Plan: section 6; the owner took decisions 5
(the AI gives a price only from an item marked so) and 11 (HR keeps vacancies here; CVs stay on the ticket).

**The items** (HD Company Knowledge, one fact each):
- **kind:** About TBO, Service, Product, Offer, Price, Office hours and contact, Vacancy, Campaign, FAQ or Policy;
- **title** and **text** (plain words: the AI answers only from the text);
- **for which purposes:** Sales, Jobs, Support, Accounts, or All (phase 34's purposes take these names);
- **valid from / to:** an item counts from its first day to its last, then drops out by itself;
- **AI may give this price:** off by default;
- **links** (web page, Instagram post or reel, Facebook post, ad). *Pick a published post* lists the posts the
  content calendar published on Facebook or Instagram, and fills in the live link and the Meta ID;
- **a file the AI may send** (a public file, for example a brochure PDF; the AI may give its link);
- **the team that keeps it current** and a **review by** day;
- **Draft or Published:** only published, current items are searched.

**Who** (`company_knowledge.can_edit`, `can_read`; no names or roles in the code):
- System and Agent Managers, and the members of the **Knowledge editors** team, add and change items;
- everyone who works Messages reads them and may ask the AI;
- the records follow the same rule through the REST API and the desk (`permission_query`, `has_permission` in
  hooks.py).

**The page** (`/helpdesk/company-knowledge`, Support → Company knowledge;
`desk/src/pages/company-knowledge/`):
- the items by kind, with the views *All*, *Expiring soon* (ends within 14 days), *Needs review* (review day come,
  or ended while still published) and *Drafts*; ended and due items show in red;
- the editor; readers see the same form, read-only;
- **Ask the AI:** type a customer's question and see the reply the TBO Chat AI would give, the items it used, the
  items it was given, and whether the safety filter cut something. The same prompt, rules and filter as a real reply;
  nothing is sent;
- managers: *Rebuild search* (every published item and article again, in a job).

**Search by meaning** (`helpdesk/company_knowledge.py`):
- each published item, and each published knowledge base article, is split into passages of about a paragraph
  (HD Knowledge Passage);
- each passage gets a vector from the AI job **`knowledge_search`** (in `ai_jobs`: Company knowledge → Search by
  meaning; `ai_engine.embed`, OpenAI's embeddings API, also through the gateway). Usage, cost, speed and errors are
  logged as for any job;
- the vectors are kept on the hub and compared in Python (fine for a few thousand passages). A customer's question
  is turned into a vector to search with, and never kept: only company knowledge and the knowledge base are;
- keywords count beside the meaning (70% meaning, 30% keywords), so exact names still match;
- **no embedding model chosen, or it fails:** keyword search only;
- a saved item or article is searched again in a job; an unchanged passage keeps its vector. An ended item counts no
  more on the day after its last day, also before the nightly refresh (`company_knowledge.refresh`) removes it;
- the nightly refresh also adds what is missing: new sources, and vectors of a newly chosen model.

**The AI's rule** (TBO Chat replies):
- **Switch:** Settings → TBO Chat (HD Chatwoot Settings) → *Company knowledge* → **Company knowledge in AI
  replies** (off by default). Off, the prompt and the replies are as before;
- on, the bridge adds the items found for the customer's last messages to the reply's articles
  (`ChatConversation.find_articles` → `company_knowledge.add_to_articles`), shows them in the chat's data with
  "AI may give this price: yes/no" (`build_prompt`), and the rules join the channel's note
  (`conversation.knowledge_rules`): answer about TBO only from the items, name the items used, a price only from an
  item that allows it;
- **the checks** (`conversation.safe_text`, `cited`):
  - an answer must name an item or article it was given, else it is never sent;
  - a sentence with an amount is kept only when every number in it is stated by a given item marked *AI may give
    this price*; any other price is removed;
  - links survive only to the given articles and the items' links and file;
  - promises are removed as before, price or not;
- the reply's AI job is `inbox_reply` once it has left "coming", else `chat` (`company_knowledge.reply_job`).

**Content:** marketing and HR fill the items before the switch goes on. The owner's 20 typical questions are the
test for done-when 1 and 2 (Ask the AI); the tests use a fake embedding model with typical questions.

**Code:** `helpdesk/company_knowledge.py`, `helpdesk/api/company_knowledge.py`, `ai_engine.embed`, the doctypes HD
Company Knowledge, HD Company Knowledge Link and HD Knowledge Passage, two fields on HD Chatwoot Settings.

**Tests:** `helpdesk/tests/test_company_knowledge.py`.

## Phase 34: purposes and the AI receptionist (built)

Each chat reaches the right team and person, and the AI handles its first part. Plan: section 7. The owner took the
recommended decisions 2 (the starting set of purposes, as settings; the people in each team chosen in settings), 3 (a
sales chat makes an ERP lead owned by the TBO Support sales person in the chat) and 6 (office hours are the company's;
outside them the AI still answers from knowledge and says when people are back).

**Switch:** HD Chatwoot Settings → *Purposes and the AI receptionist* → **Read each chat's purpose** (off by default).
Chats are read only while *A ticket for every conversation* is on; the general addresses' email (below) is routed
either way. The switch always shows, so a manager can switch it all off. Off, nothing changes: chats go to the front
desk and the AI answers as in step 8. Every purpose's AI also starts **Off**. If routing fails, the chat stays with
the front desk. A ticket that had no purpose yet (a new chat, or a new ticket after an earlier one's purpose) is answered
by the fallback's mode (*Other*): the earlier ticket's purpose and details, which the rollback brings back, are cleared,
and the next message is read again. A failed **Read again** of a ticket keeps its purpose, and the AI goes on by that
purpose's mode.

**Never the ERP support chat in Messages** (the owner, 11 and 17 Dec 2026): a Messages chat is answered only by the
AI receptionist, by its purpose. One that reaches the bridge's first answer (`ChatwootEvent.answer_first`) goes to a
person, purposes on or off and with or without its Messages ticket, never to step 8's engine
(`conversation.chatwoot_decision`), which asks about an error, what was expected and the steps: a job seeker on
WhatsApp was asked what went wrong. That engine still answers first in an inbox outside Messages (Channels) whose AI
replies are on. Switching to purposes on with the tickets off warns that a person answers every new chat (once, when
a switch changes). The reader is also told whether the
sender is a known TBO customer (a real customer, the chat's identity verified): someone new is usually not writing
about an error, though a customer may write from a new number, so their words still decide. A mail's From proves
nothing, so mail is read without that line.

### Purposes are settings (HD Inbox Purpose)

One record per purpose (`/app/hd-inbox-purpose`; System and Agent Managers edit):
- **what belongs to it**, in plain words for the AI that reads it;
- **routing:** *Team* (its team; blank: the front desk), *Move to Support* (a known customer's support chat) or
  *Close as spam*; its **ticket type** and **priority**;
- **AI:** *Off*, *Suggest* or *Automatic*;
- **company knowledge for** Sales, Jobs, Support or Accounts (phase 33's purposes) and the **kinds** it may answer from;
  **may give prices** (off: every price is cut, even from an item that allows it);
- **instructions** (tone, what to say), **ask for** (one detail per line: name, company, what they need), the
  **maximum AI replies**, and **hand over**: *AI decides*, *Details collected* or *At once*;
- the **hand-over message** and the **out-of-hours message** (`{back}` becomes "tomorrow at 9:30");
- **creates an ERP lead**, **keeps the CV**, **only its team sees these chats**;
- **use when the AI is unsure** (one purpose: the starting set's *Other*).

**The starting set** (made at the migrate, `patches/v16_0_3/inbox_purposes_starting_set`, and at install; once, so a
deleted purpose stays deleted): Sales enquiry (lead), Job or internship (CV kept, only its team), Support (Move to
Support), Accounts and billing, Partnership or vendor, Marketing client, Spam (closed) and Other (when unsure). No team
is chosen in code: the owner picks each team, and the team's members are its people.

### Reading the purpose (`inbox_purpose`)

The AI job **`inbox_purpose`** (in `ai_jobs`: Inbox → Purpose of a message; it left "coming") reads a new ticket's first
customer messages (`inbox_purposes.read_text`) and returns the purpose and how sure it is, the language, the name and
company if given, and a short subject (it replaces the ticket's first line). Kept on the chat (Purpose, Sureness,
Language, Name and Company given) and the ticket (**Purpose**, **Purpose the AI Read**).

- **Not sure** (below *Sure enough*, 70%, a purpose that isn't one, or no answer): the chat stays with the front desk,
  marked **AI unsure** (a badge, and a note on the ticket). The AI works by the fallback purpose (*Other*).
- **Read again** from the next customer messages while it is unsure or *Other*, at most 3 reads per ticket, until a
  person replied or chose the purpose. A new ticket (a new topic) is read afresh. The first reading takes the first
  five customer messages; a reading again takes the first two and the newest three, since the newer ones may make the
  purpose clear. A new reading replaces what an earlier one suggested.
- Each message is read through `ai_receptionist.message_text` (phase 35 adds voice notes and pictures there).

### Routing (`inbox_purposes.route`)

- **The team:** the purpose's (else the front desk); its ticket type and priority.
- **The person:** a **returning contact** goes to the person who last replied to them (any of their chats) within
  *Same person for a returning contact* (30 days), if that person is working today. Otherwise the team's **least busy
  person working today**, Active before Away (an active agent, not on leave, not Unavailable).
- The assignment the front desk's rule made gives way. A person's own (I'll answer, Assign) stays, and so does the
  team: the AI never moves a chat someone took. With nobody free in the new team, a rule's or the automation's
  assignment to someone outside it goes anyway (it would keep a chat only that team sees open to them); when a
  person changes the purpose, everyone outside the new team's assignment goes too. Each is withdrawn by its own ToDo.
  On a purpose only its team sees, the **finished** (Closed) assignments of everyone else who may not see it are
  withdrawn too, quietly, at every save of the ticket before Frappe's assignment rule runs: the rule reopens every
  Closed one, and a rule with a close condition closes withdrawn ones too, which would open the chat to them again
  after a close and reopen (`inbox_purposes.on_ticket_update`).
- **Chats that waited for a team** (18 Dec 2026): a chat is routed when it comes in, so one that came while its purpose
  had no team (and no front desk was set) went to nobody. A team set on an enabled *Team* purpose, or the front desk
  set in HD Chatwoot Settings, routes again that purpose's (or the unsure and team-less) open Messages chats that
  nobody has, as above, with a note on each (`inbox_purposes.route_waiting`, in the background after the save, up to
  200 routed at a time). It looks at up to 2,000 of them, oldest first, a page at a time, so older chats that still
  can't go anywhere (their team has nobody working today) don't keep newer ones out. A chat someone has, a closed one
  and spam are left alone; clearing a team does nothing. If the database undoes the run (a deadlock), the chats stay as
  they were for the next run or *Read again*, with one Error Log. The patch `purpose_waiting_chats` does the same once
  at the deploy.
- **Salespeople** may take Messages chats: the Sales wall still keeps Support tickets and tasks from them
  (`tasky/permissions.check_sales_assignment`), but a Messages ticket is worked in Messages, which the sales team uses.
- **Who works Messages:** with purposes on, the members of every purpose's team too (`chat_messages.can_use`).

### What each purpose does (`inbox_purposes.act`)

| | Automatic | Suggest | Off |
|---|---|---|---|
| **Spam** | marked spam, ticket closed (step 9) | the AI suggests it | left to people |
| **Support from a known customer** (a real customer, the chat's identity verified) | moves to Support (`move_to_support`: the AI's last line, the customer's people, Copilot) | the AI suggests it | left to people |
| **A lead** (purpose *creates an ERP lead*) | made | the AI suggests it | the *Create lead* button |

A suggestion shows on the chat with **Do it** and **Dismiss**. A person who changes the purpose by hand gets spam or
the move at once (their choice confirms it).

### Sales: the ERP lead (`inbox_purposes.make_lead`)

- The lead's owner is **the person in the chat**: the ticket's person from the purpose's team (decision 3). Nobody of
  the team yet: no lead, and the ticket says why.
- It needs a phone or an email (WhatsApp gives the phone; on Instagram and Facebook the AI asks, and the lead follows
  once an email or number is given).
- **No duplicate:** `find_duplicate_leads` by phone and email first, as the owner; a match is linked instead of a new
  lead. The ERP site also refuses a number another lead has; its reason goes on the ticket.
- `create_lead` on the ERP site (the CRM connection), as the owner: name and company given, phone, email,
  **source = the channel** (WhatsApp, Instagram, Facebook, Website: the ERP site's Lead Sources must have them), owner.
- The lead's timeline gets a note with the chat's link and its customer messages (`add_note`). The chat and the ticket
  keep the lead (*ERP Lead*).
- Leads must be on (Settings → CRM).

### Jobs: the CV, for the team only

- A purpose that **keeps the CV**: the customer's files (copied into private Files, step 1) are attached to the ticket
  as well (`keep_files`, also after `chat_messages.copy_files`), by the purpose of the ticket they came in on, and only
  while purposes are on (also without *A ticket for every conversation*, for a ticket a person set to Jobs).
- A purpose **only its team sees**: its chats (Messages, the REST API), their messages and files, and their tickets
  (HD Ticket's list and record permissions) are seen only by that team's members (blank team: the front desk), the
  person who has the chat and System Managers (`hidden_purposes`, `may_see_chat`, `may_see_ticket`,
  `ticket_condition`), while purposes are on. The customer who raised a ticket still sees their own; the customer's
  other managers don't. Each message goes by its own ticket too (`hidden_tickets`, `message_filters`,
  `may_see_message`): when a job chat's ticket has closed and the chat goes on as a sales one, the job ticket's
  messages and files stay the team's, in Messages, on the ticket page, in the REST API, in *Summarise* and in
  *Earlier tickets* (which still lists such a ticket for the person it is assigned to). Ticket lists keep the tickets a
  person owns or raised, as their record permission does. Changing a purpose, **Read again**, **Do it** and *Create
  lead* need the ticket's write permission, as *Assign* does.
- Vacancies come from company knowledge (kind *Vacancy*, purpose *Jobs*), and from the openings HR publishes on the
  career page ([careers-site.md](careers-site.md)): a purpose whose company knowledge is *Jobs* always gets today's
  list (`ai_receptionist.open_roles`; title, place, type, closing date and the page's link; never a salary). No ERP
  Job Applicant (decision 11).

### The AI receptionist per purpose (`ai_receptionist.take_turn`)

**By mode:**
- **Off:** no AI message; a person has the chat.
- **Suggest:** the AI's reply is a **draft** the person sends or edits (*AI draft* in the reply box fills it); never
  sent by itself. A draft counts against the contact's limit and the month's cap. Out of hours, only the purpose's
  out-of-hours line goes to the customer.
- **Automatic:** the AI answers while it has the chat.

**Its reply** (job `inbox_reply`, `ai_receptionist.decide`): the purpose's description, instructions and questions,
the details given so far, the office's state, and its company knowledge only (`company_knowledge.for_reply(text,
purpose=…)`, filtered by kinds). Checked as every TBO Chat reply: an answer must name an item or article it was given
(else a person answers), prices only from items that allow them and only where the purpose may give prices, links and
promises cut (`safe_text`). The details the customer gives are kept on the chat and go on the ticket once all are given.

**It says** (`say`): its first message in a chat starts with the **disclosure**: "Hi, I'm TBO's AI assistant,
here for Team Back Office. Type *person* at any time to talk to a person." (*The AI's first line*). Each message is kept as the AI's at once.

**It says who TBO is** (the owner, 2 Jan 2027). A first message that is only "hi" or the like gets the **Welcome
message** of HD Chatwoot Settings; blank: who TBO is, the services published in Company knowledge, and "What can we
help you with?". The AI isn't asked for it. Other greetings are the AI's, which always has the "About TBO" items.
**"person"** before any need is said still hands over at once, and asks for the name, the company and what they need
(`person_line`), unless the purpose has its own hand-over message.

**It hands over** (`hand_over`) when:
- the customer types *person* or asks for a person (checked in code, before the AI);
- a complaint, a refund, a legal matter or a price negotiation (words checked in code; the AI hands over for the rest:
  upset, unsure);
- the knowledge has no answer;
- it has replied the purpose's maximum times;
- the purpose says so: *At once*, or *Details collected* once every detail is given.

**Until a person replies** (*AI helps until a person replies*, off by default; `help_while_waiting`): a customer who
writes again after the hand-over, before a person replied on the ticket or took the chat (I'll answer, Assign), still
gets an answer when the knowledge has one, up to as many again as the maximum. Anything else (and a person asked for, a
complaint, a refund, a price) gets "A colleague will reply here shortly", once in 12 hours. The window, the contact's
limit and the month's cap count as always. The chat stays with its people: a handed-over chat no person has answered is
**waiting for us**, so it shows in *To answer*, whatever the AI writes in it (until 2 Jan 2027 the AI's hand-over line
took it off that list; the patch `handed_over_chats_wait_for_us` put the last 30 days' back).

It says the purpose's hand-over message, the ticket gets **why** (*AI Handed Over Because*) and a **summary** (the
bridge's `summarise`) with the details, and the chat shows "Handed over: …".

**Office hours** (decision 6): *Office opens* and *Office closes* on the company calendar's working days (holidays and
the weekly off); blank, the default SLA's hours. Out of hours the AI still answers from the knowledge and adds when
people are back ("Our team is away now and back tomorrow at 9:30."), once in 12 hours; a hand-over says it too.

**Meta's limits:**
- **Messenger:** no answer within 20 seconds of the customer's message: a short holding line and a person, also
  when the AI was asked in time but answered later. The AI's call itself gets only what is left of the 20 seconds
  (`ai_engine.time_budget`), so a slow provider can't hold the chat past them; after 30 seconds, no automatic
  message at all.
- **WhatsApp:** the window and limits of step 8 still apply; an Error Log once a month when our WhatsApp replies reach
  *Warn at WhatsApp replies a month* (800 of Meta's 1,000 free). Checked after each AI reply and every hour
  (`ai_receptionist.check_whatsapp_month`), so people's replies and templates count too. It runs while the Messages
  section is on, with purposes on or off, so its setting shows whenever the section is on.
- The AI never uses the human-agent tag.

### Staff tools (Messages)

- **Purpose** bar: the purpose (or *AI unsure*), how sure the AI was or who set it, the AI's mode; **change the
  purpose** (re-routes the chat: team, type, priority and person, replacing the assignments), **Read again**.
- **AI draft** in the reply box; a Suggest-mode draft fills an empty box. A draft that comes after the person typed
  is offered beside the box (*Use the draft*), never put over their words. No text left (an answer the knowledge
  didn't support): no draft, and the month's answer goes back.
- The AI's **suggestion** with *Do it*; **Create lead** (beside the chat, and in the header on a phone);
  **Summarise** (the chat in a few lines); *Mark as spam* and *Move to Support* as before.
- The purpose can't be set back to *Not set*; another purpose replaces it.
- Beside the chat: the name, company, language and details from the chat, and the ERP lead.
- The list shows the purpose, *AI unsure*, *AI draft* and the suggestion.

### Email to the general addresses

*Email accounts routed by purpose* (one Email Account per line): a new ticket from one of them is read
(`inbox_purposes.route_email`, after the commit) and routed the same way: its team, type, priority and person (a
returning sender's person, else the team's, never the Sales team, who can't take Support tickets; with nobody free,
the team and purpose are still set). The job checks the switch and the address again before reading, and once more
after the AI answers, with the ticket's status: a ticket staff resolved meanwhile is left as it is. It stays a
Support-section ticket, as email always was. Spam is closed
(Automatic) or noted (Suggest); a support question stays with the customer's own people; unsure goes to the front desk
with a note.

### Measuring

**The Messages report** (`/helpdesk/messages/report`, *Report* in Messages, managers; `api/messages.get_report`), per
purpose and channel, for tickets opened in the days chosen: chats, **answered by the AI alone**, **handed over and
why**, the **first reply** and the **first person's reply** (median minutes), **leads**, **moved to Support**,
**AI misread** (of the chats the AI read, sure or unsure, those whose final purpose differs from its reading; an
unsure guess no one replaced isn't counted), and the AI's drafts: sent as drafted, edited, not used
(HD Chat Message *AI Draft*). WhatsApp replies this month are shown too. Support's reports stay as they are; the inbox
jobs' cost, speed and errors are in HDS AI Usage Log.

**Purpose accuracy before Automatic** (the bar: 90% on the inbox test set of 50 labelled past conversations, kept in
the private design repo only): on the server,
`bench --site <site> execute helpdesk.inbox_purposes.score_file --kwargs "{'path': '<file>'}"` with a JSON list (or
one per line) of `{"text": "<the customer's first messages>", "purpose": "<the right purpose>"}`; it returns the
accuracy and the misses.

**Settings** (HD Chatwoot Settings → *Purposes and the AI receptionist*): *Read each chat's purpose*, *Sure enough
(%)* (70), *Same person for a returning contact (days)* (30), *Email accounts routed by purpose*, *The AI's first
line*, *Office opens* / *Office closes*, *Warn at WhatsApp replies a month* (800).

**New fields:**
- HD Inbox Purpose (new doctype);
- HD Chat Conversation: *Purpose* section (purpose, sureness, AI unsure, reads, set by, language, name and company
  given, details, AI suggests, AI draft, handed over because, AI disclosed, out of hours told, ERP lead and owner);
- HD Chat Message: *AI Draft* (Accepted, Edited, Not used);
- HD Ticket: *Purpose*, *Purpose the AI Read*, *AI Handed Over Because*, *ERP Lead* (custom fields).

**Code:**
- `helpdesk/inbox_purposes.py`; `helpdesk/ai_receptionist.py` (its phase 34 part);
- `ChatwootEvent.on_message`: one call, `inbox_purposes.handle`;
- `helpdesk/api/messages.py`: `ai_draft`, `set_purpose`, `read_again`, `accept_suggestion`, `dismiss_suggestion`,
  `create_lead`, `summarise`, `get_report`;
- `chat_messages.can_use` and its permission queries; HD Ticket's `has_permission` and `permission_query`;
  `tasky/permissions.check_sales_assignment`;
- `desk/src/pages/messages/` (ChatThread, Messages, MessagesReport).

**Tests:** `helpdesk/tests/test_inbox_purposes.py`.

## Phase 35: voice notes, pictures, files and shared posts (built)

The AI, and staff, understand what customers send besides text. Plan: section 8; the owner took decisions 4
(voice notes in English, Malayalam, Arabic and Hindi; the model chosen in HDS Hub Settings, `ai_jobs`) and 8 (customers'
files and voice notes kept 12 months, then deleted; the text kept).

**Switches:** HD Chatwoot Settings → *Voice notes, pictures and files* (shown with the Messages section on):
**Voice notes**, **Pictures and files**, **Shared posts**, each off by default. Off, nothing is read and no AI is
called; a switch turned off before a waiting file is read reads nothing.

**The models** (HDS Hub Settings, `ai_jobs`):
- **Voice notes** (`inbox_voice`): a speech-to-text model of its own, never a section's chat model. Any model
  that speaks OpenAI's transcriptions API, straight or through the TBO AI gateway (`gpt-4o-transcribe`,
  `gpt-4o-mini-transcribe`, `whisper-1`, a Groq or Deepgram model the gateway serves…). Without one, voice notes
  say "choose a speech-to-text model". *Try* sends a second of silence. A model priced by the minute gets
  *Audio, $ per minute* in the model list.
- **Pictures and files** (`inbox_files`): follows the sections until it gets a model; its model must read
  pictures (and PDFs, for scans).
- The English of a voice note is written by the AI receptionist's models (`inbox_reply`), which speak the
  customers' languages, and counted as Voice notes (`call_haiku(models_of=…)`).
- Each call is a usage row of its job: calls, errors, speed and cost show in HDS AI Usage Log as for any job.

**Voice notes** (`inbox_media.read_voice`):
- the copy job keeps the file, then a job reads it (`after_copy` → `read_message`);
- the text shows under the player in the Messages chat, with its language (`ml`, `ar`, `hi`, `en`);
- not in English (by the provider's word, the script, or Latin letters that don't read as English, such as
  Manglish or Hinglish): an **English translation for staff** under it;
- the AI answers the transcript (below).

**Pictures** (`read_picture`): what it shows (1–3 sentences in English), the text in it as written, and what it
is: *Error screenshot* (the error and the screen), *Visiting card* (name, company, phone, email), *Receipt* (who
was paid, amount, date), *CV*, *Document*, *Photo* or *Other*. A picture over 2,000 pixels or 3.5 MB is made
smaller first.

**PDFs and documents** (`read_document`):
- a PDF's text is read here from its first pages (*PDF pages read*, 10); a scan (almost no text) sends its first
  3 pages to the model, which reads them;
- Word documents and text files are read too; a picture sent as a file is read as a picture; other files are
  skipped with a note;
- the model gives a short description, and for a **CV** its key facts (name, role, experience, current job,
  skills, education, location, email, phone, languages), kept on the file row as *CV Facts*.
- **Who sees CV facts:** managers, and the members of the **CV facts for** team when one is set (HR);
  everyone who works Messages when it is empty, as with the file itself. Others see "A CV: its key facts are shown
  to the HR team."

**Limits:** *Longest voice note* (5 minutes; read from the file's own header for Ogg, MP4/M4A and WAV), *Largest
picture or file to read* (10 MB; never over 25 MB for a voice note), *PDF pages read* (10), and a monthly cap per
job: *Voice notes a month* and *Pictures and files a month* (1,000 each). Past a limit the file is kept but not
read, and the chat says why; at a cap an Error Log says so once a month. Blank or 0 means the default.

**Where it is kept:** on the message's file rows (HD Chat Message File): *AI Reading* (Waiting, Read, Skipped or
Failed), *Why Not Read*, *Language*, *Transcript*, *In English*, *What It Is*, *What The AI Read*, *CV Facts*,
*Read At* and *File Deleted On*. A Messages ticket opened by a voice note or file alone ("[Attachment: audio]") is
renamed after the first line of what was read.

**Instagram's files:** Chatwoot passes Meta's own address for an Instagram customer's picture or voice note, so
the copy job may now fetch from Meta's media servers too (`chat_messages.may_fetch`: https only,
`lookaside.fbsbx.com`, `lookaside.facebook.com`, `*.fbcdn.net`, `*.cdninstagram.com`). Every other address is
still refused.

**The AI answers what it read:**
- every customer message reaches the AI through **one function**, `inbox_media.text_for_ai(message)`: its text,
  `[Voice note (ml): …]` and `[In English: …]`, `[Picture, Error screenshot: …]`, `[File cv.pdf, CV: …]` with
  `[CV: …]`, and `[Shared our post: …]`. A file not read stays `[Attachment: audio]`, as before. The bridge's
  `message_text` calls it, so the prompt, the knowledge search, the ticket's subject and transcript all use it;
  a message with files has up to 2,400 characters in the prompt (`MAX_MEDIA_MESSAGE_CHARS`);
- **the answer waits for the reading:** while one of the customer's voice notes or files (from the last 15
  minutes) is still being read, the bridge doesn't answer (`inbox_media.answer_after_reading`, in
  `ChatwootEvent.answer_first`). The reading job answers the chat's latest message once it is read
  (`answer_if_waited`), through the same checks (window, limits, a person taking over). With two files being
  read, the last one answers. A reading that never finishes (a worker stopped) is marked failed and the chat
  answered within 5 minutes (`finish_stale`).

**Shared posts** (`inbox_media.shared_post`, when a message is kept):
- **what is read:** a share's address (Instagram's carries the post's ID as `asset_id=…`), and every link in the
  text (our Instagram or Facebook link pasted in WhatsApp);
- **matched to Company knowledge** (published, current items): by Meta ID (a Facebook post's `PAGEID_POSTID`
  also by its post ID), by an Instagram post's or reel's code, or by the page's address;
- **the campaign:** a post the content calendar published (HD Content Publish), also one no item links yet,
  brings the items linked to any post of the same campaign (HD Content Post's *Campaign*);
- at most 4 items, kept on the message (*Our Post Shared*); the chat shows "Shared our post: …";
- **the AI answers from them:** the items of the customer's last 3 messages come first among the reply's
  articles (`inbox_media.add_shared_items`, from `ChatConversation.find_articles`), with phase 33's rules (cite
  them, prices only where allowed). This works with *Company knowledge in AI replies* off too.

**The nightly clean-up** (`inbox_media.clean_up_files`, daily; decision 8): with **Delete customers' old files**
on (off by default) and **Keep customers' files** (12 months), it deletes the File (and its copy on disk, when
nothing else uses it) of every customer file and voice note older than that: pictures, voice notes, videos and
documents of incoming messages. It keeps the message, its text, the transcript and English, what the AI read,
the CV facts, the file's name and a note ("Deleted after 12 months…"). Staff's own files are kept. Chatwoot keeps
its own copy: its retention is set in Chatwoot.

**Not built:**
- Video understanding, the story mention's thank-you, and a message from an ad's *Send message* button (plan
  section 8; the last needs Chatwoot's ad details, phase 34 or 36).
- The daily list of our Page's and Instagram account's posts through our Meta connection: posts are matched to
  Company knowledge links and the content calendar's published posts.
- The transcript on a Support ticket (a chat moved to Support): it shows in Messages only.

**With phase 34:** the purpose reader and the receptionist read messages through `ai_receptionist.message_text`,
which gives `inbox_media.text_for_ai(message)`. With purposes on, a message that comes while a voice note or file is
still being read waits before its purpose is read (`chatwoot_bridge.on_message` asks `answer_after_reading` first);
once read, `answer_now` hands the chat to `inbox_purposes.handle` (test: `TestPurposesWaitForTheReading`).

**Code:** `helpdesk/inbox_media.py`; `ai_engine.transcribe` and `TRANSCRIPTION_JOBS`; `chat_messages.keep`,
`copy_files` and `may_fetch`; the bridge's `message_text`, `find_articles` and `answer_first`;
`api/messages.get_conversation`; `desk/src/pages/messages/ChatThread.vue`; new fields on HD Chat Message, HD Chat
Message File, HD Chatwoot Settings and HDS Model Pricing.

**Tests:** `helpdesk/tests/test_inbox_media.py` (fake AI calls only).

## Phase 36: TBO Support talks to Meta directly

The plan: the design repo's `phases/phase-36.md` (approved 1 Dec 2026). Chatwoot is switched off one channel at a
time; until a channel moves, Chatwoot carries it as today. Step 36.6b takes Chatwoot out of the code once the last
channel has moved. The design of step 36.2 (one message shape in, one sender
out), the reviewer's decisions and what changed while building are in [meta-direct-design.md](meta-direct-design.md).

**On main (10 Dec 2026):** 36.1 to 36.6b, phase 33 (company knowledge), phase 34 (purposes and the AI
receptionist) and phase 35 (voice notes, pictures, files and shared posts read by the AI). Each part came in its own
pull request: 36.1 to 36.5, then 36.6a, then phases 33 to 35, then 36.6b. On main the receptionist's replies and
drafts take one of the month's answers before the AI is asked (`reserve_month_answer`), and give it back when the AI
gives nothing. Main's changes: "I'll answer" takes a direct chat over without asking anyone (our own row is its
status), and a file is copied from Meta's media servers only (https), each redirect checked before it is followed.
The ticket page's chat (phase 39) follows the same reply window as the Messages screen: a person may still reply
while Meta's Human Agent tag allows it, and a direct Instagram or Facebook chat past its window says to reply by email.

### 36.1 Reliability (built)

No setting: nothing a person sees changes, apart from the admins' line on the Messages screen when something was
lost.

**A queue of its own** (`chat_messages.job_queue`):
- the jobs that keep and answer customers' messages go to a **`messages`** queue when the server runs one, else to
  **`short`**, as before:
  - each TBO Chat delivery (`chatwoot_bridge.process_event`), which keeps the message and gives the AI's answer;
  - the copy of a customer's files (`chat_messages.copy_files`);
  - a person's reply on a chat ticket (`post_agent_reply`) and the message when the ticket is resolved
    (`announce_resolution`);
- "runs one" means `common_site_config.json` has a `workers` entry named `messages` (Frappe's
  `get_queues_timeout()` lists it). Frappe refuses a queue it doesn't know, and a queue without a worker never
  runs, so nothing changes until DevOps adds both.

**For DevOps: the server side.**
1. In `sites/common_site_config.json`:
   ```json
   "workers": {
     "messages": {"timeout": 300, "background_workers": 2}
   }
   ```
   (the TBO Chat job sets its own 6-minute limit; the others use the queue's 300 seconds, as on `short`).
2. A worker for it: on a bench run by supervisor, `bench setup supervisor` then `sudo supervisorctl reread` and
   `sudo supervisorctl update` add a `<bench>-frappe-messages-worker` program (`bench worker --queue messages`), with
   `background_workers` processes. On a dev bench, `bench setup procfile` adds it to the Procfile.
3. Restart the bench (`bench restart`): each process reads the queue list once.

**Add the config only together with the worker.** With the entry and no worker, message jobs wait in `messages`
forever, and the 5-minute check below leaves them alone, since RQ still holds them. To undo, remove the entry and
restart: new jobs go to `short`; jobs already waiting in `messages` need its worker to finish them. On Press, ask
whether a bench can run an extra worker queue; if it can't, leave the entry out and add workers to `short` instead.

**Each event worked once:**
- the delivery's job is queued under the event's own RQ job id (`chatwoot_bridge.event_job_id`), with Frappe's
  `deduplicate`: RQ never holds two waiting jobs for one event;
- the job **claims the event** before any work (`claim_event`): one UPDATE from *Queued* to *Processing* where it
  is still *Queued*, committed at once. Of two jobs for the same event only the one whose UPDATE changed the row
  goes on; the other does nothing. The claim's time is the event's *modified*;
- then, as before, *Processed*, *Ignored* or *Failed* (with an Error Log).

**Nothing left behind** (`chatwoot_bridge.requeue_lost_events`, every 5 minutes, while the bridge is on):
- **lost** means an event of the last 24 hours, older than 10 minutes, still *Queued* (its job never ran) or
  *Processing* for longer than the job's 6-minute limit (its job died), and whose job **RQ no longer holds**. An
  event whose job still waits in a long queue (a burst) or still runs is left alone;
- a lost event is **queued again**; HD Chatwoot Event's **Tries** counts its jobs (1 from the webhook);
- after **3 tries** it is **Failed**, with the note "Its job was lost 3 times…" and an Error Log ("TBO Chat event …
  was not processed");
- events older than 24 hours are left alone: answering a customer's message of days ago would confuse them, and
  WhatsApp's window has closed. Events kept before 36.1 count as one try;
- *Processed*, *Ignored* and *Failed* events are never touched;
- a job a stopped worker was running stays "started" in RQ until RQ's own clean-up marks it failed (after its time
  limit); the check queues it again after that.

**Shown to admins:** the Messages screen shows admins (who may read HD Chatwoot Event) a red line: "N messages from
TBO Chat were not processed in the last 7 days. Open the list.", which opens the event list filtered on *Failed*
(`api/messages.get_failed_events`). It counts every failed event: lost ones and those whose processing raised an
error.

**Not built:** the load test (200 messages in one minute on demo-tbo with a fake AI). It needs demo-tbo and the
`messages` worker there, after this is deployed.

**Code:** `helpdesk/chat_messages.py` (`job_queue`), `helpdesk/chatwoot_bridge.py` (`queue_event`, `claim_event`,
`requeue_lost_events`), `helpdesk/api/messages.py` (`get_failed_events`), `desk/src/pages/messages/Messages.vue`,
HD Chatwoot Event (the *Processing* status and *Tries*; needs a migrate), `hooks.py`.

**Tests:** `helpdesk/tests/test_message_jobs.py`.

### 36.2 One message shape in, one sender out (built)

**No change in behaviour:** Chatwoot carries every chat as before, call for call. What changed is underneath, so
that WhatsApp, Messenger, Instagram and the website chat can each be connected directly (36.3 to 36.5).

**One shape in** (`helpdesk/channels/shape.py`): every message reaches Messages as Chatwoot's webhook sends it, the
shape the whole section already reads. Each connection has an **adapter** that turns its webhook into that shape:
- Chatwoot's (`channels.chatwoot.ChatwootAdapter`): the signature check, what needs no work and the event key, as
  before; its payload already is the shape;
- the direct channels' adapters come in 36.3 to 36.5, with what they share already built
  (`channels/direct.py`: `customer_message`, `receipt`, `open_conversation`);
- every connection's deliveries go into the same log (HD Chatwoot Event) and the same queue, claim and 5-minute check
  (36.1). A delivery holding several messages (Meta's) logs each (`chatwoot_bridge.receive`).

**One sender out** (`channels.sender_for(chat)`): staff replies, internal notes, files, templates, the AI's replies,
the hand-over, Copilot's progress lines, the resolve message, status changes and WhatsApp outreach all go through
the chat's sender:
- **Chatwoot's** (`ChatwootSender`) makes exactly the calls TBO Support made before;
- **a direct channel's** (`DirectSender`, written per channel from 36.3) numbers each message it sends and keeps the
  channel's own id on it, so delivery ticks find it. **An internal note is never sent to a direct channel**: it stays
  in TBO Support. Status, teams and labels are our own row's: nothing to tell the channel;
- a direct connection whose sender isn't there yet sends nothing, and the Messages screen says why.

**A chat's connection** (HD Chat Conversation):
- **Connection**: empty means Chatwoot, so every existing chat stays Chatwoot's with no data patch;
- **Messaging Account** and **Customer's ID on the Channel**: one conversation per customer and account, reopened
  as Chatwoot reopens one;
- Chatwoot's webhooks now fill the customer's id on the channel when they carry it (`contact_inbox.source_id`). When
  a channel moves, the customer's first direct message takes over their Chatwoot chat by that id (on WhatsApp also
  by the stored number), so their history and ticket go on in the same chat;
- direct conversations and messages are numbered from 1,000,000,000 (a database sequence, `hd_chat_number_seq`, made
  on install and migrate), above Chatwoot's numbers, in the same columns;
- HD Chat Message keeps the channel's own message id (**Channel Message ID**).

**HD Messaging Account** (new, System Manager): one row per WhatsApp number, Facebook Page, Instagram account or
website TBO Support connects to directly, off by default. Each adds its own row to HD Chatwoot Settings → Channels,
switched off (In Messages, AI replies); *Load inboxes* keeps these rows, and they never change the rule for TBO
Chat's inboxes. Each channel's settings and secrets (Password fields) come with it in 36.3 to 36.5.

**For DevOps:** a migrate (new doctype, new fields, the sequence). Nothing to set up.

**Code:** `helpdesk/channels/` (`__init__.py`, `shape.py`, `chatwoot.py`, `direct.py`); the bridge's
`ChatConversation.sender`, `receive`, `store_delivery` and `handle_event`; `ai_receptionist`, `api/messages`,
`chat_messages` and `whatsapp_outreach` through the sender; HD Messaging Account; new fields on HD Chat
Conversation, HD Chat Message, HD Chatwoot Inbox and HD Chatwoot Event.

**Tests:** `helpdesk/tests/test_channels.py`: each Chatwoot sender call against the client call it replaces; a
test-only direct channel (`connect_fake_channel`, `send_fake_channel` in `test_utils`) giving the same kept message,
ticket and AI answer as Chatwoot; notes never reaching a direct sender; one conversation per customer; duplicates,
batches, the takeover, delivery ticks, and a connection without its sender. The modules of phases 32 to 36.1 run
unchanged.

### 36.3 WhatsApp straight from Meta (built)

Customers' WhatsApp messages come from Meta's WhatsApp Cloud API straight into TBO Support, and replies go straight
back; Chatwoot keeps carrying every other channel, and the WhatsApp number until its webhook is moved (below).
Everything after the message comes in is as for a chat through Chatwoot: kept, a Messages ticket, the AI
receptionist.

**Settings: HD Messaging Account** (desk `/app/hd-messaging-account`, System Manager only), one per WhatsApp number:
- **Our Account on the Channel**: the number's **Phone Number ID** (not the phone number);
- **WhatsApp Business Account ID**, **Display Number** (for people), and, in Password fields, the **Permanent Token**,
  the **App Secret** and a **Webhook Verify Token** you make up;
- **Webhook URL**: shown, read-only: `https://<site>/api/method/helpdesk.api.meta_messages.whatsapp`;
- **Off until switched on**. Switching it on checks the ids are digits and the WhatsApp Business Account ID, the token,
  the app secret and the verify token are there. The secrets are kept encrypted: the form shows asterisks, and no
  call returns them;
- its row in HD Chatwoot Settings → **Channels** starts with *In Messages* and *AI replies* off: tick them. Like a
  TBO Chat inbox, the account works only with HD Chatwoot Settings' *Enabled* and *Messages section* on.

**The webhook** (`helpdesk/api/meta_messages.py`, read by `helpdesk/channels/whatsapp.py`):
- **GET** (Meta's check of the address): `hub.mode=subscribe` and a `hub.verify_token` equal to an enabled account's
  verify token (compared in constant time) answer `hub.challenge` as plain text; anything else is 403;
- **POST** (a delivery): the `X-Hub-Signature-256` header must be the HMAC-SHA256 of the exact body with the app
  secret of an enabled account (constant time) **before anything in it is read**; else refused (401). Only the
  numbers of the accounts whose secret signed it are read; another number is ignored. A body over 3 MB is refused
  (413);
- each message and each delivery tick becomes one HD Chatwoot Event (source *whatsapp*, keys `wa:<wamid>` and
  `wa-status:<wamid>:<status>`): Meta's retries are duplicates, and 36.1's queue, claim and 5-minute check cover
  them. Meta gets its 200 at once; it retries a delivery for up to 7 days while it doesn't.

**What comes in** (`whatsapp.read_message`, then `channels.direct.customer_message`):

| Meta sends | Kept as |
|---|---|
| text | the text |
| image, sticker / audio, voice note / video / document | a file row Image / Audio / Video / File, `source_url = whatsapp-media:<id>`; the caption is the text; a document keeps its file name |
| location | a Location row (its map link) and "name, address" as the text |
| contacts | a Contact row per card: "name, phone, email" |
| reaction | the emoji, replying to the message it reacts to; a reaction taken back is not kept |
| button (a template's quick reply) / interactive (button or list reply) | the button's title; its payload in `content_attributes.button_payload` |
| `context` | *Reply To*: the message it answers, when we kept it |
| `referral` (a click-to-WhatsApp ad or post) | **From an Ad** on the message ("From our ad: headline — text (link, id)") and a note on the Messages ticket |
| unsupported, or a kind not listed | a line saying WhatsApp didn't pass it on |
| system (the customer changed number) | not kept |

- **The customer's name** is their WhatsApp profile name (`contacts[].profile.name`), their number `+<wa_id>`.
- **One chat per number and account**, as Chatwoot does (36.2): the first direct message of a customer **takes over
  their old Chatwoot chat** on WhatsApp, found by their WhatsApp number (`channel_customer_id`), else by the phone
  Chatwoot stored; a resolved chat reopens (with the AI where the account's AI replies are on).
- **A customer who hides their number** (a WhatsApp username, 2026): Meta then leaves out `wa_id` and `from` and
  sends only its own id for them (`user_id`, `IN.1349…`). Every chat keeps that id (*WhatsApp User ID*), so the
  customer's chat goes on when the number stops coming; a new customer's chat is opened under the id, with no phone,
  and takes the number the day Meta sends it. Replies to such a chat go to `recipient` in place of `to`. Not handled:
  a customer who changes number while hiding it gets a new id, and so a new chat.
- **Meta's time decides which message is newer** (decision 2): a message keeps Meta's `timestamp` as its *Sent At*,
  and on a direct chat "a newer message has come" (the AI's first reply, the receptionist) compares *Sent At* first,
  the number only breaking a tie. A retried older message then never gets an answer meant for the newer one.

**Delivery ticks:** `statuses[]` sent, delivered, read and failed move our message's *Status* forward only; a failed
one keeps Meta's reason in words (*Why It Failed*), for example "More than 24 hours have passed since the customer
last wrote: WhatsApp takes only an approved template now."

**Files** (`whatsapp.fetch_media`, from `chat_messages.copy_files`):
- the copy job asks Meta for the file's address (`GET /<media id>`, good for 5 minutes), checks it, and downloads
  it with the token, within *Largest file* (HD Chatwoot Settings; Meta's own size is checked before any download);
- **the token goes only to Meta's media servers, over https**: `lookaside.fbsbx.com`, `lookaside.facebook.com` and
  `*.fbcdn.net`. Any other address, or a redirect that ends elsewhere, is not read: "Not copied yet: its address
  isn't Meta's";
- the file is named from Meta's type (`image-<n>.jpg`, `audio-<n>.ogg`) or the document's own name;
- a file Frappe won't keep (a damaged picture or PDF fails Frappe's checks) is now noted on the row ("Not copied:
  the file is damaged") instead of failing the copy job; this holds for Chatwoot's files too;

**Sending** (`whatsapp.WhatsAppSender`, through the chat's sender as every connection's):
- **text** to the customer's number; over WhatsApp's 4,096 characters it goes in parts;
- **templates**: name, language and the blanks in order (`{{1}}`, `{{2}}`…; a named blank by its name): the reply
  box's templates, the ticket update template after the 24 hours, and outreach;
- **files**: uploaded to `/<phone number id>/media`, then sent by their media id: JPEG and PNG pictures (5 MB),
  audio (AAC, AMR, MP3, MP4, Ogg; 16 MB), MP4 and 3GPP video (16 MB), anything else as a document (100 MB). Every
  file is checked before anything is sent. The text is the caption of the first picture, video or document, else it
  goes first on its own;
- **notes never reach Meta** (DirectSender.note);
- the token goes in the Authorization header, never in an address;
- **Meta's refusals in words** (`whatsapp.error_words`) on the Messages screen, a failed tick and an Error Log
  ("WhatsApp didn't take a message"):

| Code | In words |
|---|---|
| 131047 | More than 24 hours have passed since the customer last wrote: only an approved template now |
| 131026 | This number can't receive WhatsApp messages |
| 130429, 131056 | Too many messages (for the number, or to this customer): tried again and still refused |
| 131048, 131049, 131050 | Limited for spam reports; held back by Meta's marketing limit; the customer stopped marketing messages |
| 131030 | The test number may only write to the numbers added to it in Meta |
| 132000, 132001, 132005, 132007, 132012, 132015, 132016 | The template's blanks, language, length, content rules, format, paused or switched off |
| 190, 10, 200 | The token expired or lacks `whatsapp_business_messaging` / `whatsapp_business_management` |
| others | "Meta said: …" |

- **Tried again after a wait** (2 s, then 5 s; `graph.retrying`): Meta's busy codes (130429, 131056, 131000, 131016,
  133004, and the Graph API's own temporary ones) and its server errors. A message whose send got no answer at all
  is **never sent again**: Meta may have sent it ("it may or may not have gone out").

**Templates and outreach:**
- WhatsApp outreach sends from the account when HD Chatwoot Settings → **WhatsApp inbox ID** is the account's
  **Channels Row** number (Settings → TBO Chat → WhatsApp outreach). Until 36.6b it otherwise went through Chatwoot;
  since 36.6b nothing is sent without that account (see 36.6b, "WhatsApp outreach");
- the lead's chat is found or made in TBO Support (`start_chat`: nothing is asked of Meta, an old Chatwoot chat is
  taken over by the number; the ids the ERP remembers are Chatwoot's and are not needed), the message is kept in
  Messages at once, and its ticks reach the ERP as before;
- the approved templates are read from Meta (`/<WhatsApp Business Account ID>/message_templates`, every page) on
  *Read from Meta* in that settings page and **every day** (`whatsapp_outreach.refresh_templates`), into the same
  template table the reply box and outreach use.

**Not built:** the Messages chat thread doesn't show the ad line yet (the ticket and the AI have it); Meta's other
webhook fields (template status, account updates) are not read; several WhatsApp accounts share one template table.

**For DevOps:** a migrate (new fields on HD Messaging Account and HD Chat Message). The webhook is public by design:
Meta can't sign in, so every call must prove itself (verify token or signature).

**Code:** `helpdesk/channels/whatsapp.py`, `helpdesk/api/meta_messages.py`, `integrations/meta/graph.py` (`call`,
`retrying`), `chat_messages` (`copy_one`'s media fetchers, `download`, `save_copy`, `ad_text`), the bridge's
`newer_message_came` and `note_ad`, `channels.direct.newer_message`, `whatsapp_outreach` (`inbox_ready`,
`keep_direct`, `refresh_templates`).

**Tests:** `helpdesk/tests/test_whatsapp_direct.py` (deliveries shaped like Meta's documented examples, anonymised;
a fake Graph API and media download): the GET check, signatures, every kind and tick, duplicates, the takeover,
Meta's time, files (hosts, redirects, sizes), each send with the words and the retries, templates' pages, outreach,
the settings, "I'll answer" on a direct chat, and one message all the way through (kept, ticket, the
receptionist's answer sent on WhatsApp).

#### The owner's steps in Meta for demo-tbo

Never paste a token or secret into chat, a ticket or a document: only into the HD Messaging Account form.

1. **Deploy and migrate** demo-tbo with this code. In HD Chatwoot Settings, *Enabled* and *Messages section* are on.
2. **The test number.** developers.facebook.com → My Apps → the Meta app that carries TBO's WhatsApp (the one
   Chatwoot uses) → **WhatsApp → API Setup**. Meta's free test number is there. Write down its **Phone number ID**
   and the **WhatsApp Business Account ID** under it. Under *To*, add the phones that may get test messages (up to
   5; each confirms with a code).
3. **A permanent token.** business.facebook.com → Business settings → Users → **System users** → the existing one or
   *Add* (Admin) → **Assign assets**: the app (full control) and the WhatsApp account (full control; for the test
   number, its test WhatsApp Business Account) → **Generate new token**: the app, expiry **Never**, permissions
   **`whatsapp_business_messaging`** and **`whatsapp_business_management`** → copy it (Meta shows it once). If the
   test account can't be assigned, API Setup's temporary token (24 hours) is enough for a first try.
4. **The app secret.** developers.facebook.com → the app → App settings → Basic → **App secret** → Show → copy.
5. **The account in TBO Support.** demo-tbo → `/app/hd-messaging-account/new`: Name (e.g. *WhatsApp test*),
   Connection **WhatsApp**, *Our Account on the Channel* = the **Phone number ID**, the WhatsApp Business Account ID,
   the display number, the token, the app secret, and a **verify token** you make up (long and random) → tick
   **Enabled** → Save. Note its **Webhook URL** and **Channels Row**.
6. **Channels.** HD Chatwoot Settings → Channels → the account's row: tick **In Messages**, and **AI replies** if the
   AI should answer.
7. **Point the test number at demo-tbo, and only it**, once its account is saved and *Enabled*. Meta sends a number's
   messages to the first callback it finds: the **number's own**, then the WhatsApp Business Account's override, then
   the app's own callback. Chatwoot sets a callback on each number it connects, so the number's own wins, and an
   override on the account (`/<WABA_ID>/subscribed_apps`) moves nothing (Arun, 7 Dec 2026). The app's own callback
   is Chatwoot's and carries the live number: don't change it. Change the number's (a terminal, or Graph API
   Explorer with the token). The app must be subscribed to the account (`GET .../<TEST_WABA_ID>/subscribed_apps`
   lists it); a Chatwoot number already is. First note the number's callback now, for the way back: it is under
   `phone_number` in the answer.
   ```
   curl "https://graph.facebook.com/v27.0/<PHONE_NUMBER_ID>?fields=webhook_configuration" \
     -H "Authorization: Bearer <PERMANENT_TOKEN>"
   curl -X POST "https://graph.facebook.com/v27.0/<PHONE_NUMBER_ID>" \
     -H "Authorization: Bearer <PERMANENT_TOKEN>" -H "Content-Type: application/json" \
     -d '{"webhook_configuration": {"override_callback_uri": "<Webhook URL>", "verify_token": "<the verify token>"}}'
   ```
   The answer is `{"success": true}`, and the first command then shows the Webhook URL under `phone_number`.
   Checked against Meta's page "Override callback URL"
   (developers.facebook.com/docs/whatsapp/embedded-signup/webhooks/override, 7 Dec 2026). Only message webhooks
   (`messages` and the like, with their ticks) follow it; template status and account webhooks always go to the
   app's own callback, which is fine: TBO Support reads the approved templates from Meta itself.
   **Back to Chatwoot:** the same `POST` with the callback noted and Chatwoot's verify token for that inbox, typed
   straight into the command. Or `{"webhook_configuration": {"override_callback_uri": ""}}` removes the number's own
   callback, and Meta falls back to the account's override, if any, then the app's callback: only when the first
   command showed Chatwoot's address there too. **Never `DELETE`** `/<WABA_ID>/subscribed_apps`: it unsubscribes the
   app from the account entirely.
8. **The `messages` field.** The app → WhatsApp → Configuration → Webhook fields → **messages → Subscribe** (on
   already for Chatwoot's app: check it).
9. **Try it** from one of the added phones: a text, a picture, a voice note, a location, a reply to our message, a
   reaction. Each shows in Messages (WhatsApp) with its ticket; the AI answers on the phone where it is on; a reply
   from Messages arrives with its ticks; after 24 hours of silence only a template goes.
10. **Outreach and templates (optional).** Settings → TBO Chat → WhatsApp outreach: *WhatsApp inbox ID* = the
   account's Channels Row → *Read from Meta* reads the approved templates from Meta (the test account has
   `hello_world`).

#### Moving the live number from Chatwoot (later, at night, after a backup)

1. A second HD Messaging Account for the live number: its Phone number ID and WhatsApp Business Account ID, the same
   app's secret, the system user's permanent token (assigned the live WhatsApp account), a new verify token;
   Enabled; its Channels row ticked. On the live hub this is the owner's step (guidance only).
2. Move **only the live number's own callback**, as in step 7, with the live hub's Webhook URL: note it with the
   `GET`, then `POST /v27.0/<LIVE_PHONE_NUMBER_ID>` with `webhook_configuration`. Meta then sends the number's messages
   to TBO Support; the app's own callback stays Chatwoot's, so nothing else moves.
3. Check a message from a phone arrives, in the customer's old chat (the takeover).
4. Outreach: *WhatsApp inbox ID* = the new account's Channels Row, then *Read from Meta*.
5. **The way back:** as in step 7, put the live number's noted callback back (Chatwoot's verify token typed straight
   into the command); **never `DELETE`** `/<LIVE_WABA_ID>/subscribed_apps` (that unsubscribes the app from the
   account). Then switch the account off and set *WhatsApp inbox ID* back to Chatwoot's inbox. What came in meanwhile stays in TBO
   Support.

### 36.4 Facebook Messenger and Instagram straight from Meta (built)

Customers' Facebook Messenger and Instagram messages come from Meta straight into TBO Support, and replies go
straight back. Both come through Meta's Messenger Platform with the Facebook Page's token: the Instagram account is
the Instagram professional account linked to the Page (Facebook Login; Meta no longer lets new apps use Instagram
Login). Chatwoot keeps carrying both until their webhooks are moved (below). As with WhatsApp, everything after the
message comes in is as for a chat through Chatwoot. The owner's decisions (4 Dec 2026): Instagram through the Facebook app; after
the 24 hours a person may reply for 7 days, once Meta approves the Human Agent tag; a reply typed in Meta Business
Suite or the Instagram app is kept, and the AI stops.

**Settings: HD Messaging Account** (desk `/app/hd-messaging-account`, System Manager only), one per Facebook Page
(*Connection* Messenger) and one per Instagram account (*Connection* Instagram):
- **Our Account on the Channel**: the **Page ID**, or the **Instagram account ID** (the professional account linked to
  the Page);
- in Password fields: the **Page token** (the Instagram account uses its Page's), the **App Secret** and a **Webhook
  Verify Token** you make up. Until App Review approves the app's messaging, the Page token must be made by a person
  who is an admin of the Page: with Standard access, a system user's Page token can reply only to people with a role
  on the app (Meta error 10, "Cannot message users who are not admins, developers or testers of the app"; found on
  live 18 Dec 2026). A person's Page token loses data access after about 90 days: renew it before then. After App
  Review, a system user's Page token never expires;
- **Human Agent tag approved**: tick it only once Meta has approved the app's *Human Agent* permission (App Review,
  which needs Business Verification). Until then nothing goes out after the 24 hours;
- **Webhook URL** (read-only): `https://<site>/api/method/helpdesk.api.meta_messages.messenger` for Messenger,
  `…meta_messages.instagram` for Instagram. In the Meta app, the *Page* webhook (Messenger) and the *Instagram*
  webhook take these addresses, with their message fields (messages, postbacks, reactions, deliveries and reads,
  referrals, and Messenger's message echoes); the Page is subscribed to the app;
- **Off until switched on**. Switching it on checks the id is digits and the token, the app secret and the verify
  token are there. The secrets are kept encrypted, as WhatsApp's;
- its row in HD Chatwoot Settings → **Channels** starts with *In Messages* and *AI replies* off: tick them.

**The webhook** (`helpdesk/api/meta_messages.py`, read by `helpdesk/channels/messenger_platform.py`), as WhatsApp's:
- **GET**: a `hub.verify_token` equal to the verify token of an enabled account **of that channel** answers the
  challenge; anything else is 403;
- **POST**: the `X-Hub-Signature-256` signature must be that of an enabled account of that channel, before anything
  is read (a WhatsApp app's secret never opens Messenger). Only the Pages or Instagram accounts whose secret signed it
  are read. Over 3 MB is refused (413);
- each item of `entry[].messaging` becomes one HD Chatwoot Event (source *messenger* or *instagram*; keys
  `ms:<mid>` / `ig:<mid>`, ticks `ms-status:<mid>:<status>`, a Messenger read `ms-read:<customer>:<time>`), queued
  like WhatsApp's.

**What comes in** (`messenger_platform.read_message`, then `channels.direct.customer_message`):

| Meta sends | Kept as |
|---|---|
| text | the text |
| image / audio / video / file | a file row Image / Audio / Video / File by its address on Meta's servers, copied by the copy job (no token; only `*.fbcdn.net`, `*.cdninstagram.com`, `lookaside.fbsbx.com`, `lookaside.facebook.com` and `cdn.fbsbx.com`, over https) |
| a shared post or reel, a link | a Share row with its title and address |
| a story that mentions us | a Story row: its media isn't kept (Meta's rule) |
| a reply to our story | the text, after "(A reply to our story)" |
| `reply_to` | *Reply To*: the message it answers, when we kept it |
| reaction | the emoji, replying to the message it reacts to; a reaction taken back is not kept |
| a button tap (postback) / a quick reply | the button's title / the text; the payload in `content_attributes.button_payload` |
| an ad's `referral` (click-to-Messenger or click-to-Instagram), on the message or just before it | **From an Ad** ("From our ad: <ad title> (id <ad id>)"), as WhatsApp's; an m.me link is not an ad |
| a message the customer took back, other events | not kept |

- **The customer's name** comes from Meta's profile, asked once per chat and never holding the message up: Messenger's
  first and last name (the app needs *Business Asset User Profile Access*), Instagram's name, else `@username`. When
  Meta gives none: "Facebook user" or "Instagram user".
- **One chat per customer and account**: the first direct message takes over the customer's old Chatwoot chat on that
  channel, found by their id on the channel. On Messenger the id is the one Chatwoot kept; on Instagram through the
  Facebook app it may differ, so an old Instagram chat may start afresh.
- **A reply typed outside TBO Support** (Meta Business Suite, the Instagram app) comes back as an echo: it is kept as a
  staff reply without a name, and the chat goes to *Open*, so the AI stops answering it (decision 3). The echo of our
  own message is skipped.
- **Delivery ticks**: Messenger says which messages were delivered; a read covers every message of ours up to a time
  (Messenger) or up to a message (Instagram). Ticks move forward only.

**Sending** (`MessengerSender`, `InstagramSender`):
- **text**: Messenger 2,000 characters, Instagram 1,000 bytes a message; a longer text goes in parts, cut at a line
  break or a space;
- **files**: Messenger takes each file uploaded with its message (25 MB). Instagram fetches the file from a link:
  PNG and JPEG pictures (8 MB), audio, MP4/MOV/AVI/WebM/Ogg video and PDFs (25 MB); any other kind isn't sent
  ("Instagram takes only pictures, voice notes, videos and PDFs"). The file is a private copy attached to the
  account, served by `helpdesk.api.meta_messages.file` through a signed link that works for 15 minutes, and removed a
  day later (daily clean-up);
- **no templates**; **notes never reach Meta**;
- **the 24 hours**: within them a reply goes as a reply (`RESPONSE`). After them, **only a person's reply** (the
  Messages reply box, or a reply on the ticket) goes, with Meta's `HUMAN_AGENT` tag, until 7 days after the
  customer's last message, and only when *Human Agent tag approved* is ticked. Never the AI, never an automatic
  message (the resolved notice, "Is it fixed?"): those go by email or stay a note on the ticket, as before;
- **Meta's refusals in words** (`messenger_platform.error_words`) on the Messages screen and in an Error Log
  ("Facebook didn't take a message" / "Instagram didn't take a message"):

| Code | In words |
|---|---|
| 10 / 2018278, 2534022 | More than 24 hours have passed since the customer last wrote (a person may reply for 7 days only once Meta approves the Human Agent tag) |
| 200 / 2018028, or 10 with Meta's "not admins, developers or testers" | This token may message only people with a role on the Meta app until App Review approves messaging; until then, a Page token made by a Page admin |
| 551, 1545041, 2018108 | This person isn't receiving messages from us right now |
| 2018109 | The file is too big |
| 2018008 | Meta couldn't fetch the file from TBO Support |
| 613, 2018338 | Too many messages, or too many with the Human Agent tag: tried again, still refused |
| 190 | Meta refused the Page token: add a new one |
| 10, 200 (others) | Meta's own words and the code, then: the Page token may lack pages_messaging (instagram_manage_messages for Instagram) |

**The Messages screen:** in the 7 days the window badge is orange, "People only: N d left", and the reply box says
"Only a person may reply now, until <time> (Meta's Human Agent tag); the AI doesn't." After them, or without the tag,
the reply box closes with "reply by email".

**Moving a Page from Chatwoot:** add the account (off), tick its Channels row, then point the Meta app's webhook at
the address above and switch the account on. Meta has one webhook address per app for Pages and one for Instagram:
moving it moves every Page of that app. Test first with the test app in development mode, a test Page and its linked
Instagram account, and testers who have a role on the app (until App Review, Meta lets the app message only them).

**Not in 36.4:** comments on posts and private replies, Instagram Login, typing dots, the persistent menu and ice
breakers.

### 36.5 Website chat straight to TBO Support (built)

Our own chat bubble for a website: one script line on the site, and the visitor's chat comes straight into TBO
Support; replies go straight back. No Chatwoot, no outside service. As with WhatsApp, everything after the message
comes in is as for a chat through Chatwoot: kept, a Messages ticket, the AI receptionist. The owner's decisions
(4 Dec 2026): a staff reply the visitor hasn't seen is emailed after 2 minutes; a browser remembers its chat for 30
days; no recognition of signed-in customers for now.

**Settings: HD Messaging Account** (desk `/app/hd-messaging-account`, System Manager only), one per website:
- **Connection** *Website*. **Our Account on the Channel** is made on the first save: a random public key that names
  the account in the bubble's calls (not a secret: it is in the website's page);
- **Website Addresses**: the site's addresses, one per line (`https://www.example.com`). They are kept as origins
  (https, no path); only a local address may be `http`, for testing. The bubble works only on these addresses (and on
  TBO Support itself, for the test page). Switching the account on needs at least one;
- **Greeting** (optional): the first line the bubble shows; empty shows "Hi! Ask us anything. We usually answer
  within a few minutes.";
- **Script for the Website** (read-only): the one line to paste on the website, before `</body>`:
  `<script src="https://<site>/assets/helpdesk/js/tbo-chat.js" data-key="<key>" async></script>`;
- its row in HD Chatwoot Settings → **Channels** starts with *In Messages* and *AI replies* off: tick them, as for
  WhatsApp. HD Chatwoot Settings' *Enabled* and *Messages section* must be on.

**Trying it before the website has the line:** a System Manager opens
`https://<site>/api/method/helpdesk.api.website_chat.test_page?key=<key>`, a page of TBO Support with the bubble on it,
working as it will on the website.

**What the visitor sees** (`helpdesk/public/js/tbo-chat.js`: plain JavaScript in its own shadow DOM, so the site's
styles don't touch it and it doesn't touch the site's):
- a round button, bottom right ("Chat with us"). Opened the first time: the greeting and a short form, name and
  email; then the chat;
- their messages, ours (with the first name of whoever answered) and the AI's ("TBO AI"). Notes are never shown;
- a paperclip ("Send a picture or PDF", 10 MB at most), with the typed text as its caption;
- new messages every 4 seconds while it is open; while closed, every 30 seconds, with a red dot when something new
  came;
- the chat is remembered in the browser for 30 days after the visitor was last seen; after that, or in another
  browser, they start a new chat (the old one stays in TBO Support).

**What staff see:** the chat in Messages like any other, under the website account's name, and its ticket. A reply is
typed as for WhatsApp; it isn't sent anywhere: it is kept, and the bubble fetches it. Our files reach the visitor as
links that expire after an hour (the bubble gets fresh links with every fetch).

**A reply the visitor hasn't seen** (checked every minute): a staff reply (not the AI's, not a note) that the visitor
hasn't fetched 2 minutes after it was kept is emailed to the address they gave, once, from the site's outgoing email
account, with **Continue the chat**: a link to the page the chat started on, which opens the same chat in that
browser. The link works once, for 7 days; using it gives that browser a new secret, so an older copy of the link
opens nothing. Replies older than 24 hours aren't emailed any more.

**Safety:**
- every call names the account's key, and the browser's *Origin* must be one of its addresses; the answer allows
  that address only. The calls are simple cross-site requests (no preflight), with the visitor's id and secret in the
  body, never in the address;
- the visitor's secret is random (32 bytes); TBO Support keeps only its hash (HD Website Visitor), compared in
  constant time;
- limits per IP address and per visitor (`LIMITS` in `helpdesk/channels/website.py`: new chats 10 an hour per
  address; messages 15 a minute and 300 a day per visitor; files 20 a day), a hidden trap field that only robots fill
  in (answered as if kept; nothing is kept), 4,000 characters a message;
- files are known by their first bytes, never their name: PNG, JPEG, GIF, WebP and PDF only. A visitor's file is kept
  private, attached to them, and copied onto their message by the same job as WhatsApp's; a file link serves a picture
  or a PDF only, never a page that could run a script;
- the bubble shows every message as text, never as HTML.

**Clean-up** (daily): a visitor's uploads once their message has its own copy (after a day), and visitors forgotten
30 days ago. Their chats and tickets stay.

**Not in 36.5:** recognising a signed-in customer (a signed token from their ERP), typing dots, and a visitor's
history across browsers.

### 36.6a Chatwoot's history copied into Messages (built; removed again by 36.6b)

Run it for the last time just before 36.6b is deployed: 36.6b removes the copy. What it copied stays.


Before Chatwoot is switched off, its old chats come into Messages: **Settings → TBO Chat → Chatwoot's history →
Copy Chatwoot's history** (System Managers). The owner's decisions of 5 Dec 2026 are in the design repo's
`phases/phase-36.md` ("36.6").

- **It reads only.** A background job (`helpdesk.chatwoot_history.run`, the long queue) reads the Chatwoot account
  that HD Chatwoot Settings points to, with the bridge user's token. It reads the conversations page by page, oldest
  first, then each one's messages 20 at a time back to the first, and a new chat's contact (for the customer's id
  on the channel). It never writes to Chatwoot.
- **What comes in:** every conversation of an inbox that is in Messages (WhatsApp, website, Facebook, Instagram),
  with every message, note and activity line, and their files. **The email inbox never does** (decision 1): it is a
  second copy of support@'s mail, which TBO Support reads itself.
- **Where it goes:**
  - HD Chat Conversation by Chatwoot's conversation number, and HD Chat Message by its message number;
  - each copied message is ticked **Copied from Chatwoot**;
  - a chat the bridge already has is the same row, and so is a chat that has moved to a direct channel;
  - a new one is made as the bridge makes it: matched to a Contact by email or phone, with the customer's id on the
    channel, so a direct channel's next message goes on in it (Messenger, WhatsApp). Instagram's ids differ
    (decision 3).
- **Quiet:** no ticket, no AI reply, nothing read by the AI, no notification.
  - A new chat comes in **Resolved** (decision 2), never unread, and waiting for nobody.
  - A chat the bridge already has keeps its status, unread mark and response time. Only its last message moves,
    when a copied one is newer.
- **The report** on the page shows the counts (chats, new chats, messages, files, kept already), the chats Chatwoot
  still had open with a link to each, and what couldn't be copied. While the copy runs, the page follows it.
- **Safe to run again:** a message already kept is skipped. Each conversation is saved on its own, so a failure
  undoes only that one; it is listed and comes in at the next run. Run it once when Messages goes live on the hub,
  and again just before Chatwoot is switched off.
- **Files** are copied into private files by the same code as the copy job (`chat_messages.copy_rows`), within *Max
  file size*. A file bigger than that, or one Chatwoot no longer serves, keeps its note. Instagram stories keep "Its
  media isn't kept (Meta's rule)"; shared reels and posts keep their link.
- **On the Messages screen** a line, "Earlier messages copied from Chatwoot", stands above the copied messages.

**The fields:** HD Chat Message `copied_from_chatwoot`; HD Chatwoot Settings `history_status` (Copying, Done,
Failed), `history_started_at`, `history_finished_at` and `history_report` (JSON). The page says "cut off" when a
copy's worker stopped. Needs `bench migrate`.

### 36.6b Chatwoot out of the code (built, held)

On its own branch (`feature/TASK-2026-00010-chatwoot-removal`; on main, `feature/TASK-2026-00010-chatwoot-out-main`). It is deployed only after every live channel has
moved to its direct connection and the last copy of Chatwoot's history (36.6a) has run cleanly. Needs `bench migrate`.
Deploy it in the same window as Chatwoot is switched off: staff sign-in to Chatwoot and the removal of leavers
from it go with this step ([chatwoot-sso.md](chatwoot-sso.md), "Deploy 36.6b together with switching Chatwoot off").

**Before the deploy, in this order** (on the code live before 36.6b):
1. **A backup of the live site.** Keep it until step 6 is done.
2. **Stop new Chatwoot deliveries.** In Chatwoot, delete the account webhook that points at the hub
   (`helpdesk.api.chatwoot.account_webhook`) and detach the TBO AI agent bot from its inboxes (its outgoing URL is
   `helpdesk.api.chatwoot.bot_webhook`). From then on nothing new arrives from Chatwoot.
3. **Drain what Chatwoot already delivered.** `/app/hd-chatwoot-event`, *Webhook* `account` or `bot`: wait until no
   row is **Queued** or **Processing** (the 5-minute `requeue_lost_events` picks up lost ones). Open any **Failed**
   row from the last days and decide: each is a delivery the hub never kept. 36.6b's code can't read these two
   sources any more (`adapter_for` refuses them), so a row left Queued would only fail after the deploy.
4. **The last copy of the history**, after step 2 so nothing arrives behind it: Settings → TBO Chat → Chatwoot's
   history → *Copy again*, and wait for **Done**.
5. **A clean report.** *Done* only means the list of conversations was read to its end: a conversation that failed
   is listed and the copy goes on. Open HD Chatwoot Settings → `history_report`: `failed_count` must be **0** (else
   *Copy again* until it is; each run retries the failed ones) and `error` empty.
6. **Files left on Chatwoot.** `files_not_copied` in the report counts files of messages this run copied that
   couldn't be kept (bigger than *Largest file to keep*, or not served). A message kept earlier (by the bridge, or a
   previous run) is skipped by *Copy again* before its files are looked at, so its missing files are not counted:
   find them in HD Chat Message File rows with a `source_url` on Chatwoot's host and no `file`. After 36.6b these
   files are never fetched (only Meta's servers are), and their links die with the server. If any count isn't 0,
   decide before the server stops: they stay in the server's snapshot.

Then deploy 36.6b with `bench migrate` and a desk build, move the WhatsApp app's callback to the hub, and stop the
Chatwoot server with a snapshot kept.

**What goes:**
- the Chatwoot webhooks (`helpdesk.api.chatwoot`) and the Chatwoot client, sender and adapter
  (`channels/chatwoot.py`);
- staff sign-in to Chatwoot (`chatwoot_sso`), the **Open TBO Chat** menu item and the HD Agent and User hooks that
  made and removed Chatwoot users. Offboarding still revokes tokens; its old "Removed from TBO Chat" rows stay;
- Chatwoot's labels, the hand-off to a Chatwoot team, **Load inboxes**, and outreach's Chatwoot contacts and
  conversations;
- the copy of Chatwoot's history (36.6a): its job, page and API. The **Copied from Chatwoot** tick on HD Chat Message
  stays, and so does the line above copied messages on the Messages screen;
- Chatwoot as a host files are fetched from: the copy job fetches only from Meta's servers;
- the Chatwoot-only fields of HD Chatwoot Settings: the connection, tokens, webhook secrets, the hand-off team,
  sign-in and the history copy's state. The patch `v16_0_3.chatwoot_settings_removed` deletes their saved values,
  the secrets included.

**What stays:** the names. HD Chatwoot Settings, HD Chatwoot Event, HD Chatwoot Inbox, `chatwoot_bridge.py` and the
`chatwoot_*` fields keep their names (renaming them is a migration of its own, for later). The bridge still reads
"the shape", the message format every channel's adapter turns its deliveries into (36.2).

**A chat Chatwoot carried** (its row has no connection, or "Chatwoot") is history:
- it shows in Messages, as its Channels row (an inbox of Chatwoot) says;
- nothing can be sent on it, and the AI does not answer on it. The reply box says "This chat was in Chatwoot, which
  is switched off: it goes on here when they write again." An internal note can still be added. Its thread shows
  that notice first and no *Send a template* button;
- a reply or an update from its linked Support ticket is not sent either, inside the window or after it: the ticket
  gets a note "Not delivered on …" with the same reason (`note_undelivered`), never "no template is set";
- the person's next message on a direct channel takes the chat over, as in 36.3 to 36.5.

**WhatsApp outreach** sends only from the WhatsApp account whose inbox is the *WhatsApp inbox ID* (36.3). Without
one, the lead page says WhatsApp isn't connected and the BD sends from their own phone (Open WhatsApp), as before;
Refresh in settings says "Connect a WhatsApp account and set its inbox as the WhatsApp inbox ID first."

**Settings → TBO Chat** keeps only WhatsApp outreach. The accounts themselves are HD Messaging Account rows (desk
`/app/hd-messaging-account`).

**Tests** no longer call Chatwoot's webhooks. `test_utils.use_test_channel` gives a test channel: a shaped
payload goes in through the bridge's normal path, and `RecordingSender` records what TBO Support sends. WhatsApp
outreach is tested on a direct WhatsApp account with the fake Graph API of 36.3.

## Phase 39: each channel's own look (built)

A chat shows in the colours and bubble shapes its customer sees, so staff know the channel at a glance. The owner
approved the look on 7 Dec 2026 (the design repo's `phases/phase-39.md`).

### One chat view (`desk/src/components/channel-chat/`)
- `ChannelChat.vue` draws a chat's messages; `ChatComposer.vue` is its reply box; `ChatMessageFiles.vue` its files.
  The Messages screen and the ticket page both use them.
- **The looks** (`channelLooks.ts` picks one by the chat's channel; the colours are in `ChannelChat.vue`, light and
  dark, each pair checked for contrast):

  | Channel | Look |
  |---|---|
  | WhatsApp | beige; the customer's bubbles white, ours light green; time and ticks inside the bubble, blue when read; day chips; system lines as pale yellow chips; round green send button |
  | Instagram | white; the customer's grey with their initials, ours purple; "Seen" under our last read message |
  | Facebook Messenger | white; the customer's grey, ours blue; a run's bubbles with tight inner corners; their initial under our last read message |
  | Website chat, Telegram, SMS and others | TBO's plain look |

- **The same in every look:** the AI's messages are labelled *AI assistant* and a person's carry their name;
  internal notes are amber, "Note, only our team sees this", and never sent; *Failed* with Meta's reason;
  pictures, voice notes, videos, files and locations; the reply-window chip. After the window a **Messages** reply
  box locks (a note is still allowed; WhatsApp takes a template in Messages); a **Support** ticket's reply stays
  open and goes its own way (below, *Replying from the ticket page*).
- **"Ticket #N starts here"** marks where each ticket of the chat begins.
- Like the apps, not copies: no logos and no copied images.

**The inbox (30 Dec 2026).** In Messages and Customer chats every chat but mail shows in the WhatsApp look (`lookOf(…, inbox)`), with our own line drawings behind it: one tick sent, two delivered, two blue read. A message's menu (`actions`): Copy, **Ask Copilot** (its words go into the Copilot panel's box) and **Forward to a teammate** (`messages.forward_message`: a team note on the chat with the message, and a notice to a teammate who can open the chat; the notice never says what the customer wrote; nothing goes to the customer). **Mark as unread** (`messages.mark_unread`) is in the chat's menu and closes the chat; it is unread for the whole team until someone opens it.

### The ticket page shows the chat
- **`helpdesk.api.messages.get_ticket_chat(ticket)`**: the chat a ticket came from, found by the conversation's
  ticket, or else by the ticket its messages came in on (an earlier ticket of a chat that has moved on).
  - **Who may read it:** whoever may read the ticket, Messages user or not.
  - **What:** this ticket's messages and everything after them (up to 500, the newest), and up to 100 before them;
    `starts_at` names the message where this ticket starts. People's comments on the ticket come in as notes;
    Copilot's and the hub's own stay in the Activity tab.
  - **Nothing** (`chat` None) for a ticket with no kept chat, or while the Messages section is off.
- **The tab:** the *Customer* tab of a chat ticket is named after the channel (*WhatsApp*, *Instagram*, *Facebook*,
  *Website chat*) and shows the chat first, with the part before this ticket folded ("Show N earlier messages").
  Emails, comments and calls are a chip away.
- **Which tab opens first:** a Messages ticket opens on its chat; a Support ticket keeps opening on Copilot's chat.
- **Replying from the ticket page** (`reply`):
  - `messages`, a Messages ticket for a Messages user: the Messages screen's reply (`send_message`, with the
    24-hour window and the AI stopping). Templates and spam stay in Messages: **Open in Messages**.
  - `ticket`, a Support ticket from a chat: the ticket's own reply (`reply_via_agent`), which reaches the chat
    through `chatwoot_bridge.on_communication_insert`; *Note* adds a ticket comment. The chat shows the reply once,
    from its kept message. The box doesn't lock after the 24-hour window: the reply goes as the ticket's update
    (WhatsApp's update template, or else email; Instagram and Facebook by email when the ticket has the customer's
    address), and if neither reaches the customer a note on the ticket says so. Files are attached only to a
    Messages reply: if the ticket moves to Support while files wait in the box, sending stops and says so.
  - none: a Messages ticket for someone who isn't a Messages user, or an earlier ticket of a chat that goes on in
    a newer one; the page says why.
- The header's *Reply* and *Comment* still open the ticket's email editor.
- The ticket's header says *via WhatsApp* (or the chat's channel, from *Came in by*), not *via Email*.
- The chat opens at its newest message, and stays there while pictures load, unless the person has scrolled up.
- A half-written reply and its files stay while the person looks at another chip or the *Activity* tab; another
  ticket starts afresh. A chip chosen, or *Reply* or *Comment* opened, before the chat loads stays chosen.
- If the chat's request fails, the *Customer* tab says so, with **Retry**; a ticket with no chat says nothing.
- The phone's ticket page comes later (decision 5); its Messages screen has the looks already.

### Email looks like email
On the *Customer* tab, the email count and when the thread started sit on top; older emails fold to one line (the
sender and the first words), the newest and the customer's since our last reply stay open, and so does an email a
search result links to; quoted text folds behind
**··· Show quoted text**. An email first loaded behind another tab sizes itself when its tab opens (it showed as
an empty line before).

No new fields: no `bench migrate`; a desk build.

## Phase 44: mail in Messages (built)

The general addresses' mail (for example info@, sales@, careers@) can be worked in the Messages screen, beside the
chats, instead of in Tickets. The owner's decisions (11 Dec 2026, plan `design/phases/phase-44.md`):
1. only the general addresses go to Messages; **the support mailbox stays in Tickets** (customers' ERP support belongs
   to Support). This is a setup choice: an address goes to Messages only once it has an Email messaging account. Since
   phase 47 a mailbox can also send only part of its mail here (*Sorted mail*, below);
2. **the AI only drafts** on mail; nothing goes out by mail until a person presses Send;
3. **only mail that arrives after the switch**: a thread that started before stays in Tickets, its new replies too;
4. a mail shows **its new text only** (the quoted earlier mail and the signature cut off); *Show the whole mail* opens
   it as received.

The address's Email Account keeps receiving and sending exactly as before: a new mail makes its HD Ticket, each mail
of the thread is a Communication on it, and replies go out through the same account, `Re:` the thread.

**Settings: HD Messaging Account** (desk `/app/hd-messaging-account`, System Manager only), one per address:
- **Connection** *Email*, and either **Mailbox Address** (the address, then *Connect Mailbox*, below) or **Email
  Account** (an Email Account set up by hand, which must have *Enable Incoming* ticked to switch the account on). One
  messaging account per mailbox; an Email Account linked by hand fills the Mailbox Address from its own;
- its row in HD Chatwoot Settings → **Channels** starts with *In Messages* and *AI replies* off: tick *In Messages* to
  bring the address's new mail to Messages, and *AI replies* for the AI's drafts. HD Chatwoot Settings' *Enabled* and
  *Messages section* must be on;
- HD Settings' *Enable reply email via agent* must be on (as it is for Tickets), or a reply from Messages is refused
  in words.

**Connect Mailbox (Microsoft 365 sign-in)**, as TBO Chat's email inbox was connected (`helpdesk/channels/mail_signin.py`):
- **Once, the Microsoft app** (HD Chatwoot Settings → *Mail Sign-in (Microsoft 365)*, shown while *Keep messages in TBO
  Support* is on): register an app in Microsoft Entra, add the *Redirect URI* the section shows
  (`<hub>/api/method/helpdesk.channels.mail_signin.callback`) as a **Web** redirect URI, give it the delegated
  permissions `IMAP.AccessAsUser.All` and `SMTP.Send` (Office 365 Exchange Online) and `offline_access`, `openid`,
  `email`, and make a client secret. Paste the *Application (Client) ID*, the secret's **Value** and the *Directory
  (Tenant) ID* (empty: any work or school account). Microsoft secrets expire: paste a new one before then. The mailbox
  needs IMAP and Authenticated SMTP switched on in Microsoft 365.
- **Per address:** a new HD Messaging Account with *Connection* Email, the **Mailbox Address**, *Enabled* ticked; save.
  The account waits for its mailbox. Tick *In Messages* (and *AI replies* for drafts) on its Channels row. Then press
  **Connect Mailbox** and sign in as the mailbox, or as someone with *Full Access* and *Send As* on it (a shared
  mailbox). Switched on first, the address's mail goes to Messages from the moment it connects, never to Tickets.
- **support@ (stays in Tickets):** on its Email Account (desk `/app/email-account`), **Connect with Microsoft 365**,
  then the same sign-in. It gets no messaging account, so its mail keeps opening Support tickets (intake rules, monitor
  alerts and all), unless it is listed in *Sort new mail* (below). This is how the hub takes support@ over from TBO Chat: switch TBO Chat's email inbox off first, as
  both would otherwise read the same mail. Any other address whose mail should stay in Tickets is connected the same
  way; an address with an Email messaging account is connected for Messages wherever the sign-in starts.
- **Back from Microsoft**, the hub keeps the sign-in's token, makes the address's Email Account (or switches an existing
  one to the sign-in): OAuth, `outlook.office365.com` (IMAP, INBOX → HD Ticket) and `smtp.office365.com`; Frappe tests
  both connections as it saves it. A messaging account is linked to it. The form the sign-in started from says how it
  went (*Mailbox Sign-in*, or *Microsoft 365 Sign-in* on an Email Account): who signed in and when, or why not
  (Microsoft's own words if the sign-in was cancelled or refused). A failed connection leaves nothing half made: start
  it again once it is fixed, and whenever the sign-in needs renewing.
- **Only new mail:** Frappe takes an inbox's unread mail for new mail, and a first sync reads the last 100-250 mails.
  So an Email Account the sign-in starts reading mail (a new one, or one with *Enable Incoming* off, as support@ is
  today) records **Connected Since** on itself, once; a new mail sent before it stays in the mailbox (replies to
  threads always come in). An account that was reading mail already keeps doing so as before. Frappe marks the mail
  it reads as read in the mailbox.
- Each mailbox gets its own Connected App (`TBO Mail: <address>`): Frappe keeps one token per Connected App and person,
  so one admin can connect several mailboxes. All of them come back to the one Redirect URI; a sign-in is taken only by
  the person who started it, and only once.

**What happens** (`helpdesk/channels/email.py`):
- **A new mail** to the address makes a **Messages ticket** from the start (`HD Ticket.before_insert`): on the front
  desk's team, without the acknowledgement mail, Copilot, triage or the coordinators' notice, as a chat's ticket. Its
  subject is the mail's.
- **One conversation per thread** (per ticket): connection *Email*, channel `Channel::Email`. Each mail of the thread,
  the customer's and a reply sent from the ticket page, is kept as a message of it once Frappe has saved it whole
  (`Communication.on_update`), with its attachments as the message's files. A mail is kept once however often it is
  saved.
- **A reply typed in Messages** goes out as the ticket's reply (`reply_via_agent`), with any files; it is the same
  Communication the ticket page shows. An internal note stays a note. Templates don't apply to mail.
- **The AI** never writes to the customer by mail: its posts are refused in code (`ai_receptionist.may_write` and the
  mail sender, which sends only a person's reply), and a resolved thread gets no "resolved" line. Where the address's
  *AI replies* are on, the AI drafts the reply for the person: by the purpose's mode while purposes are on (Off or spam:
  no draft; Suggest or Automatic: a draft), else from the general knowledge.
- **Purposes** read the subject and the first mails; the mail keeps its sender's subject (a chat's is rewritten).
- **Spam** marked on one thread holds for the sender's next mails (each new mail is a thread of its own).
- **Identity:** a mail's From is the sender's word (anyone can write any From), so a mail never unlocks the contact's
  tickets in the AI's prompts, as a website visitor's typed email doesn't.
- **Move to Support** sends the ticket back to Tickets; it is then answered there by mail, as any mail ticket
  (Copilot's stage lines never go into the thread).

**In the Messages screen:** an envelope on the *Email* badge, the subject on the list row and under the name above the
thread, no 24-hour window, and a search that also finds the subject and the sender's address. A received mail has
**Show the whole mail**, which opens it as it came, cleaned, in a sandboxed frame (no scripts; links open in a new tab).
The ticket page shows the mail itself, never the thread again as a chat.

**Sorted mail (phase 47):** a support mailbox's new mail can be sorted by the AI before it makes a ticket
([ticket-intake.md](ticket-intake.md#sort-new-mail)): only mail whose purpose has the routing *Team* comes to Messages,
on that purpose's team; the rest stays in Tickets or is ignored. Such a mailbox has *Only Sorted Mail* ticked on its
messaging account, which Settings → Ticket intake makes by itself. With it ticked, mail that wasn't sorted stays in
Tickets. A Support ticket that came in by mail can be moved here by hand: **Move to Messages** in the ticket's More
menu, the reverse of *Move to Support*. The AI's reading from the sorting routes the new thread, so it isn't asked
twice.

**Careful:** unticking *In Messages* hides that address's mail threads from the Messages screen while their tickets stay
in the Messages section. Before unticking, move the open ones to Support (*Move to Support*), or tick it back.

`bench migrate` (new fields on HD Messaging Account and HD Chatwoot Settings, two on Email Account, *Email* in the
connection lists, `email` in HD Chatwoot Event's sources) and a desk build. Tests: `helpdesk/tests/test_mail_in_messages.py`.

## Teams notices (built)

Two short notices reach people the way a Support ticket's *assigned to you* does: the helpdesk bell, and a Teams message
from the TBO Copilot bot, or an email, as **HD Chat Settings** says (Teams on or off, *email when unreachable*). No new
setting. `helpdesk/messages_notices.py`.

**Given to you.** A Messages chat assigned to a person, whatever gave it (purpose routing, the front desk's rule, Read
again, a purpose set by hand, Assign):

> New WhatsApp chat from Abhay krishna given to you: Job or internship. The reply window closes in 2 h.

- the channel (WhatsApp, Instagram, Facebook, website chat; *New mail from …* for a mail thread) and the purpose, when
  there is one;
- the reply window only for WhatsApp, Instagram and Facebook, and only while it is open;
- the *Open* link opens that chat in Messages (`/helpdesk/messages?c=…`), not the ticket page;
- none when the person took the chat themselves (*I'll answer*), and none for the automation's own users; once for each
  assignment, also when one notice named several chats (the chat keeps the assignments told, in a hidden field).

**Wrote again.** The person in a chat that is with a person writes again, and nobody opens the chat within about a
minute:

> Abhay krishna wrote again on WhatsApp. The reply window closes in 2 h.

- the chat waits a minute for someone to open it, then the every-minute check (`messages_notices.tell_due`) looks at it
  (so one to two minutes after the message): someone chatting with the person reads each message as it comes and hears
  nothing, and someone who replied and then left is told. Several messages in that minute are one check;
- the people who have the chat are told; with nobody on it, the ticket team's people working today (not on leave, not
  *Unavailable*), else the front desk's;
- one notice until a person replies (HD Chat Conversation's **Wrote Again Notice Sent At**); a closed, reopened or new
  ticket starts afresh;
- a person's reply ends the minute's wait too, also a reply from the phone (which leaves the chat unread); the person's
  next message waits afresh;
- only people with an enabled account count: with none, nobody is told and nothing is marked;
- none while the AI is talking, none once someone has opened the chat or replied since the message came, and none for
  the message that opened the ticket or got it assigned: *Given to you* covers that one (it goes at once).

The waiting chats are kept in Redis (cache); if Redis is restarted in that minute, that notice is skipped.

**Never in a notice:** what the person wrote, or a word that takes them for a client (they may be a job seeker, or
spam): only their name as Messages shows it (else their number or address), the channel, the purpose and the link. Spam,
a chat whose purpose closes it as spam, and a closed chat get no notice.

Both are decided once the transaction commits, in the background: an assignment the purpose's routing replaced a moment
later (the front desk's rule, then the purpose's team) tells nobody. The chats one change gives a person together (old
chats given to a team at once) come as one notice, with the *Mine* list as its link:

> 3 new chats given to you: Abhay krishna (WhatsApp), Asha Nair (mail), Riya (website chat).

`bench migrate` (the two new fields). Tests: `helpdesk/tests/test_messages_notices.py`.

## No messages are coming (built)

Meta gives no sign when it stops calling the hub. `helpdesk/messages_silence.py`, every 15 minutes: when nothing at all
(no customer's message, no tick on ours) has come from WhatsApp, Messenger or Instagram for **8 work hours**, the
infrastructure people of Copilot People hear of it, else a Leader. Once for each silence, in work hours only, and once
more when messages come again. Mail and the website chat are not counted.

What to do: send a test message to TBO's number. If it doesn't show in Messages, look at where Meta sends the number's
messages (Going live, below). A quiet day can look the same, so the notice asks for the test first.

Tests: `helpdesk/tests/test_messages_silence.py`.

## Late replies (built)

So that no customer's chat runs out of its 24 hours unseen. `helpdesk/messages_late.py`, every minute.

### Notices

They go the way *Given to you* goes: the helpdesk bell, and Teams or an email as **HD Chat Settings** says.

> Asha Nair has waited 45 min for a reply on WhatsApp. The reply window closes in 23 h.

| Notice | When | Who is told |
| --- | --- | --- |
| Late | the customer has waited longer than the **Response target** | the people who have the chat; with nobody on it, whoever watches the chats ([Needs me](needs-me.md)), else its team's people working today, else the front desk's |
| Still late | the customer has waited longer than **Tell that person after (minutes)** too | the person to tell when late, once per wait |
| Closing | the reply window closes within **Tell before the window closes (hours)** | the same people, and the person to tell when late |

- **Settings.** *HD Chatwoot Settings*: *Response target*, *Tell before the window closes (hours)* and *Person to tell
  when a reply is late*. An *HD Inbox Purpose* can name its own person. Each notice is off while its number is 0, as both
  are at first.
- The response target, the person to tell, who watches the chats and the office's hours are also set on *Waiting for a
  reply*, below, and on [Needs me](needs-me.md), by whoever may change the settings (System Managers).
- **Only in office hours** (the office's hours in the settings, else the default SLA's; not on holidays). A message that
  came while the office was closed counts from its next opening.
- **Closing while the office is shut:** when the time to tell falls outside office hours, it goes in the last half hour
  before the office closes. A chat that comes in after that, with no office time left before its window closes, gets no
  closing notice.
- **Once:** late once per wait, closing once per window. Both due at the same moment are one notice.
- **Never for old chats:** a wait that began more than a day ago is not told as late, and a closed window is never told, so
  switching this on does not send a notice for every old chat.
- **The limit** is the time a person may still reply: 24 hours, and 7 days on Messenger and Instagram accounts with the
  Human Agent tag. The website chat and mail have no limit: only the late notice.
- The person to tell must be someone who may see the chat; for a chat of a purpose only its team sees, anyone else is
  not told. The notice never has what the customer wrote, or the purpose.
- None while the AI has the chat, for spam, or for a closed chat.

### To answer

The first view in Messages, in place of *Waiting for us* (old `view=waiting` links open it): the chats with a person whose
customer waits for us, the least time left first, under three headings:

1. **Closing soon:** the reply time is over within 4 hours.
2. **Waiting:** the others. A website chat or mail is placed as if it had a day from the first unanswered message.
3. **Reply time is over:** last, the newest message first.

### Waiting for a reply

*Messages* → **Waiting for a reply** (`/messages/waiting`): the same chats and the customers' ERP chats in one table,
the longest wait first, with who has each. `helpdesk/api/messages_waiting.py`, `desk/src/pages/messages/MessagesWaiting.vue`.

- **Who:** everyone who works Messages; each sees only the chats Messages and Customer chats show them.
- **Two parts:** *Can be answered now*, and *Reply time is over* (WhatsApp, Instagram and Facebook past the time a
  person may reply). Views: all, nobody has it, mine; and one channel.
- **The wait** starts at the first message no person has answered. An ERP chat's starts when the AI handed it over, or at
  the customer's first message after a person's last one; an ERP chat a person answered last isn't in the list.
- **Several at once**, at most 50: *Give to* a person (only someone who may open each chat), or *Close* with a reason. A
  closed chat's ticket is closed with the reason on it, nothing is sent to the customer, and their next message opens
  the chat again. A chat that is refused stays, with why; the others go through. ERP chats are worked in the chat itself.
- **Who is told late** stands on top, and says so when nobody is.

## Next steps

1. The owner's test of phase 32, following [messages-test-guide.md](messages-test-guide.md).
2. Phase 33 (company knowledge), 34 (purposes and the AI receptionist) and 35 (voice notes, pictures, files and shared
   posts), from `design/phases/one-inbox-plan.md`.
