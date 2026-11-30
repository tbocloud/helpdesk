# Phase 32 test guide: Messages and Support → Customer chats

For the owner. It checks each *Done when* item of phase 32 (the plan's section 5) on the **demo hub (demo-tbo,
https://demo-tbo.tbocloud.in)**, connected to a separate Chatwoot account **"TBO Test"** with **Meta's free WhatsApp
test number**. The live TBO Chat account and its inboxes are not touched.

What each part does is in `docs/messages.md`. Start when the phase 32 code is deployed on demo-tbo (its deploy runs the
migrate).

## Part A: Meta's free WhatsApp test number

1. On developers.facebook.com: **My Apps → Create app**, type *Business*, then **Add product → WhatsApp**.
2. **WhatsApp → API Setup** shows the test number. Note:
   - the **Phone number ID**;
   - the **WhatsApp Business Account ID**.
3. Under **To**, add your own phone (up to 5 phones). WhatsApp sends each a code to confirm. Only these phones can
   write to the test number and receive from it.
4. A token that doesn't expire: **Meta Business Settings → Users → System users → Add**, then **Generate token** for
   the app, with `whatsapp_business_messaging` and `whatsapp_business_management`. The token on the API Setup page
   lasts only 24 hours.
5. Templates (needed for items 4 and 6), in **WhatsApp Manager → Message templates** of the test account:
   - `hello_world` is there already, approved;
   - create a **Utility** template with two blanks for ticket updates, for example *"Hi {{1}}, an update on your
     request: {{2}}"*, and wait for *Approved*.

## Part B: the "TBO Test" account in Chatwoot

1. **The account.** A Chatwoot super admin creates *TBO Test* (Super Admin console → Accounts → New) and adds you as
   its administrator. Its number is in the address bar: `/app/accounts/<number>/…`.
2. **The bridge user.** Add an administrator named, for example, *TBO Support*. Sign in as it once and copy its
   **Access Token** (Profile settings).
3. **Inboxes** (Settings → Inboxes → Add inbox):
   - **WhatsApp**, provider *WhatsApp Cloud*: the Phone number ID, the Business Account ID and the token from part A.
     Chatwoot then shows a **webhook URL** and a **verify token**. Put both in the Meta app (**WhatsApp →
     Configuration → Webhook → Edit**, then **Verify and save**), and subscribe to the **messages** field.
   - **Website**: any name and address. Open `https://<chatwoot address>/widget?website_token=<the inbox's token>` in
     a browser to chat as a visitor, or paste its script on any test page.
   - Optional: **Email** (any address, forwarding), only to see that email stays out of Messages.
   - Optional: a test Facebook Page or Instagram account, if you have one.
4. **The AI bot.** Settings → Bots → Add: name *TBO AI*, webhook URL
   `https://demo-tbo.tbocloud.in/api/method/helpdesk.api.chatwoot.bot_webhook`. Copy its **access token** and, if shown,
   its **webhook secret**. In each inbox: Settings → **Bot configuration** → *TBO AI*.
5. **The account webhook** (Settings → Integrations → Webhooks → Add):
   - URL: `https://demo-tbo.tbocloud.in/api/method/helpdesk.api.chatwoot.account_webhook`;
   - events: **Conversation Created, Conversation Status Changed, Conversation Updated, Message Created and Message
     Updated**. *Message Updated* carries the delivery ticks (✓, ✓✓, Read) and Meta's reasons for failures; without
     it, staff never see *Delivered*;
   - copy the webhook's **secret**.

## Part C: the settings on demo-tbo

Write down the current values first: demo-tbo moves to TBO Test with these steps (this also affects *Open TBO Chat*
sign-in on demo-tbo, which uses the same account).

**1. HD Chatwoot Settings** (`/app/hd-chatwoot-settings`):

| Section | Setting | Value |
|---|---|---|
| top | Enabled | on |
| | Chatwoot URL | the Chatwoot address |
| | Account ID | TBO Test's number |
| | Bridge User Access Token | from B2 |
| | Agent Bot Access Token | from B4 |
| Webhooks | Account Webhook Secret | from B5 |
| | Agent Bot Webhook Secret | from B4; if there is none, add `?token=<Account Webhook Secret>` to the bot's URL instead |
| AI and Hand-off | AI answers new chats first | on |
| Messages section | Keep messages in TBO Support | on |
| | A ticket for every conversation | on |
| | Front-desk team | a team with the testers who answer chats |
| | Reopen within (hours) | 24 |
| | Ticket update template (WhatsApp) | the Utility template's name from A5 |

Save. Then:
- **Load inboxes** (button at the top). The *Channels* table lists TBO Test's inboxes: WhatsApp and Website ticked
  (*In Messages*, *AI replies*), Email unticked.
- *Messages*: **Response target (minutes)** `2` for the test (15 later), **Signature on replies**
  `— {first_name}, TBO`.
- *Support: customer chats*: **Customer chats in Support** on.

Save again.

**2. The templates** (Settings → TBO Chat → WhatsApp outreach): add `hello_world` (language `en_US`, no blanks) and the
Utility template (two blanks) **by hand**, ticked *In use*.
- Leave **WhatsApp inbox ID** empty, unless demo-tbo's Leads connection to its CRM site works. With an inbox ID, every
  WhatsApp message is first checked with the CRM site for a sales lead, and when the CRM can't be reached the
  message fails (HD Chatwoot Event shows *Failed*).
- With the inbox ID and a working CRM, **Read from TBO Chat** fills the templates for you.

**3. SLA for Messages** (optional, for item 2): Helpdesk → SLA policies → new policy *Messages*, condition
`doc.custom_section == "Messages"`, first response 15 minutes.

**4. People.** For item 11 you need two test users besides yourself:
- a **front-desk member**: in the Front-desk team, not in the ERP team;
- a **support person**: in the ERP team (Role *ERP Employee*), not in the Front-desk team.

**5. Item 6 only:** a Contact on demo-tbo with your phone number, linked to a demo customer that has Copilot on and its
site connected (Alpha or Beta). Without it, your WhatsApp chat is an unknown contact.

## Part D: each *Done when* item

Keep demo-tbo open as yourself (a manager) in one window and the front-desk member in another. **Support → Messages**
is in the sidebar.

### 1. A message reaches Messages in under 10 seconds, with its files
- From your phone, WhatsApp the test number: "Hi, do you do ERPNext?". Then send a photo and a PDF.
- **You should see:** within 10 seconds the chat at the top of *Waiting for us*, the AI's reply under it, then the
  photo inline and the PDF as a link. A file arrives a few seconds after its message (it is copied in the background).
- Repeat from the website widget (text, then a file).
- **If nothing comes:** HD Chatwoot Event (`/app/hd-chatwoot-event`) shows each delivery. None at all: check the
  webhook URL and its secret. *Failed*: open it and send the error.

### 2. It has a ticket in the Messages section; Support's lists, SLA and reports don't show it
- In the chat's header: **Ticket #N**. Open it: *Section* = Messages, *Came In By* = WhatsApp.
- **Support → Tickets** and its views: the ticket is not listed. Add the filter *Section = Messages*: now it is.
- With part C3: the ticket has the *Messages* SLA, not the default one.
- Reports: filter by *Section* to see them apart.

### 3. A staff reply (text, picture, PDF) reaches the customer and shows *Delivered*
- In the chat, type a reply and press **Send**; then **Attach** a picture, and then a PDF, and send each.
- **On your phone:** the text ending with "— *your first name*, TBO" (the signature), the picture and the PDF.
- **In Messages:** under each reply ✓ (sent), then ✓✓ (delivered), then *✓✓ Read* once you open it on the phone.
  Ticks need *Message Updated* in the account webhook (B5).

### 4. After 24 hours, WhatsApp offers only templates
- Don't write from the phone for 24 hours (the window counts from the customer's last message). The list shows
  "Closes in N h", then *Window closed*.
- Open the chat: the reply box is locked and says the window closed; *Internal note* still works.
- **Send a template** → `hello_world` → **Send template**. It arrives on the phone. Free text is refused.

### 5. No Copilot run, triage or coordinators' notice for a Messages ticket
- On the ticket from item 1: no Copilot run on the ticket page or the Copilot board, no triage result, and the
  coordinators (Copilot People) got no "new ticket" notice in Teams.
- The customer got no acknowledgement email.

### 6. *Move to Support* puts it with the customer's own people; Copilot runs, its progress reaches the same chat
- With part C5 done, write a real problem on the demo customer's site from your phone, for example as testers do for
  the demo apps.
- In the chat: **Move to Support** → confirm. The ticket opens in Support: section Support, assigned to the
  customer's own people, triage and Copilot start (as for any Support ticket of that customer).
- **On your phone:** Copilot's progress lines (looking into it, a fix is ready, fixed) in the same WhatsApp chat.
- **After 24 hours** without a message from the phone, the next progress line or reply arrives as the Utility
  template ("Hi *name*, an update on your request: …"). Without the template set, the ticket gets a note *Not
  delivered on WhatsApp* instead.

### 7. A message in a customer's ERP chat shows within a second, with what the AI gathered
- On a demo customer's site with the TBO Support Client app, paired to demo-tbo: press **Support** and describe a
  problem.
- **Support → Customer chats** (as yourself or the support person): the chat appears at once under *AI talking*,
  with the customer, the site, the user and their roles, the page they were on, and the fields the AI has gathered
  so far, filled in as the chat goes on.

### 8. *I'll answer* stops the AI, and the customer sees the person join
- Press **I'll answer**. The AI stops; a ticket is raised if there was none, and it is yours.
- **On the customer's site:** "*your first name* from TBO Support joined the chat".

### 9. A staff reply shows live in the customer's chat
- Reply from Customer chats. It appears in the customer's chat on their site at once, and on the ticket as a reply.

### 10. A site without the app update gets text, and a note instead of files
- **On a site with the updated TBO Support Client app:** attach a picture and a PDF in Customer chats' reply box and
  send. The customer's Support chat shows the picture in the message and the PDF as a link; both are kept on the ticket.
- **On a site without the update:** the reply box warns before sending; the text arrives, the files don't, and you see
  a note that the customer's site needs the TBO Support Client app update. The files stay on the ticket.
- The hub learns a site's abilities at pairing and at the daily check, so an updated site gets files from the next day
  (or after re-pairing).

### 11. A full day without Chatwoot's screens, each team seeing only its own section
- Work one day's chats only from Messages and Customer chats.
- **The front-desk member** sees *Messages* (with its count), and no *Tickets* or *Customer chats*.
- **The support person** sees *Tickets* and *Customer chats*, and no *Messages*.
- **You (manager)** see all, and the *All* view in Messages.

## Part E: the new switches and settings (step 9)

### Channels
- **Load inboxes** again after ticking something: your ticks stay.
- Untick **In Messages** on the Website inbox and save. Write from the widget: nothing new in Messages, no ticket;
  the AI still answers there (as before Messages). Tick it again.
- Untick **AI replies** on WhatsApp and save. Write from the phone: the chat comes to Messages with its ticket, the AI
  says nothing, and the chat is *With a person*. Tick it again.
- Email inbox (if added): it stays out of Messages.

### Response target
- With the target at 2 minutes: write from the phone, press **I'll answer**, and don't reply.
- **After 2 minutes:** the chat shows a red *Waiting 2 min* badge, and the sidebar shows a red count beside
  *Messages* (for the person who has the chat, and for everyone while nobody has it).
- Reply: the badge and the red count go. Chats the AI is still answering never turn red.
- Set the target to 15 when done.

### Signature
- Item 3 shows it on replies. An internal note and a template have none; the AI's replies have none.
- Empty the setting: replies go as typed.

### Spam
- Write from the phone, then in the chat press **Mark as spam** → confirm.
- **You should see:** the ticket *Closed*, the chat in the **Spam** view only, a note *Marked as spam by …*.
- Write again from the phone: the message shows in the chat, but no new ticket and no AI reply.
- **Not spam**, then write again: a new ticket opens and the AI answers.

### Customer chats switch
- Untick **Customer chats in Support**: the menu item and its count go (reload the page), and the page refuses to
  open. Chats on the customer's site still work, and their tickets still arrive. Tick it again.

## Reporting

For anything that doesn't behave as written: the item number, the time, a screenshot, and, for chats, the row in
HD Chatwoot Event (`/app/hd-chatwoot-event`) if it shows *Failed*.

When all items pass on demo-tbo, the live channels are switched on after the night deploy, one channel at a time
(the plan's section 13).
