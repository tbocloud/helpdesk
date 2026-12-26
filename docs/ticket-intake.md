# Ticket intake: which mail becomes a ticket, and where it goes

The owner's request (2026-10-14), after a read-only audit of the hub's tickets from
29 Sep to 14 Oct. Of 26 tickets, 13 were noise:

- 10 from Grafana: 6 alert mails (`[FIRING:1]`, `[RESOLVED]`, `[FIRING:1, RESOLVED:1]`),
  each opening its own ticket that stayed Open, and 4 Grafana Cloud account mails;
- 2 "Weekly energy points summary" mails and 1 Anthropic mail.

10 of the 12 SLA failures were that noise. 23 of 26 tickets were unassigned, every ticket
was type Bug and priority Medium (the defaults), the triage's priority and category were
stored but never used, 0 of 74 contacts were linked to a customer and only 1 of 26
customers had a domain. Client-site imports for one customer failed, and only 2 tickets
ever reached Resolved, so the feedback mail went out twice and there were no ratings.

The owner said "no questions, do the recommended way"; the decisions below are recorded
with their reasons.

Everything is set in **Settings → Ticket intake** (`HD Intake Settings`, a Single), for
System Managers and Agent Managers.

## Mail rules

`helpdesk/intake.py`. Rules are an ordered table (`HD Intake Rule`): Name, On, Sender
(addresses or domains, separated by commas or new lines; a domain also matches its
subdomains, the same matching as the built-in filter, `email_filter.sender_matches`),
Subject (a regular expression, not case-sensitive) and an action. A rule needs a sender, a
subject or both, and every pattern it has must match. **The first enabled match decides.**

| Action | What happens |
| --- | --- |
| **Ignore** | No ticket. The mail is logged in **HD Intake Log** ("Ignored"). |
| **Alert** | A ticket of type **Alert**, or, when that alert is already open, a comment on it (below). |
| **Merge into open alert** | Only ever a comment on an open alert with the same key; with none open it is logged as Ignored. Never opens a ticket. |

The built-in filter (HD Settings: *Ignore automated senders*, `noreply@`, `notifications@`,
`mailer-daemon@`…, and *Always ignore mail from*) runs **after** the rules, so a rule can
still turn a monitor that mails from a noreply address into alerts. It is shown and edited on
the same page; its fields stay in HD Settings. Replies to a ticket are never filtered.

### Where it runs

- **Incoming mail** (`overrides/email_account.CustomInboundMail.process`): a new mail (not
  a reply, not already received) goes through `intake.handle_new_mail` first. An ignored mail
  or a repeat of an open alert is handled there and `process()` returns nothing, so no
  Communication or ticket is made and nothing is rolled back (the log and comments are kept).
  A mail Frappe would thread onto an old ticket by its subject still is, except a monitor's:
  alerts group by their own key, never onto an old closed alert ticket.
- **Any ticket opened by email** (`HDTicket.apply_intake_rules`, `before_insert`, only when
  `email_account` is set, as before): Ignore raises `UnwantedTicketEmail` (Frappe's receiver
  rolls back quietly, as the old filter did); Alert sets the type and `alert_key`.

### Monitoring alerts

`intake.parse_alert(subject)`. Grafana's subject is `[STATE] name group-labels
(common-labels)`:

- **Key** (`HD Ticket.alert_key`, indexed): the alert name and group labels, lower-cased,
  e.g. `site down tbocloud`.
- **Labels**: the words in parentheses. Grafana's common labels change as single alerts in a
  group fire and resolve: on the hub the FIRING mail said `(TBO Team critical tboindia
  production)` and its RESOLVED mail `(TBO Team critical production)`. So the labels only
  rank candidates (most labels in common, then newest); the key decides.
- **State**: resolved only when every part is resolved (`RESOLVED`, `OK`, `RECOVERED`, `UP`).
  `[FIRING:1, RESOLVED:1]` still has something firing.

A new alert opens a ticket of type Alert. A repeat while it is open (Open or Paused) adds a
comment "Monitor update: …" with the first 1,500 characters of the mail, logged as
"Grouped". The monitor's resolved mail adds the comment and sets the status **Resolved by
monitor** (a Resolved-category status), logged as "Resolved". A resolved mail with nothing
open opens nothing.

Alert tickets:

- **No SLA**: `HDTicket.set_sla` clears `sla`, `agreement_status`, `response_by` and
  `resolution_by` for type Alert (`apply_sla` and the working-hours check skip a ticket
  without an SLA). Chosen over an SLA condition: a condition on the default SLA would still
  give alerts an SLA record and figures, and the hub has only the default SLA.
- **Not counted**: left out of Home's open, new-today, unassigned and SLA counts
  (`api/home.NOT_AN_ALERT`, which the app's `get_sla_summary` reuses) and of the follow-up
  ticket rules (`follow_ups.TicketRules`). SLA figures (Team insights' breaches) read
  `agreement_status`, which an alert never has. The Scoreboard counts tasks, not tickets.
- **No triage, no acknowledgement mail, no feedback request, no customer by domain.**
- **Teams channel** (optional, *Post monitor alerts to the infrastructure channel*): "Alert
  opened: …" when the ticket opens and "Alert resolved: …" when the monitor resolves it. On
  Teams only to the TBO Copilot bot's *Infrastructure channel* of Chat & Teams, never the
  shared escalation channel, and nowhere while none is picked
  (`chat_notifications.post_to_infra_channel`, Phase 38); on Slack the escalation channel.
  Queued after the commit; a failure is only written to the log (on Slack the error digest
  posts to the same channel).

### Defaults (seeded once, all editable)

`intake.ensure_intake_defaults`, run on install and by patch
`v16_0_2.ticket_intake_defaults`. It also creates the **Alert** ticket type and the
**Resolved by monitor** status. Rules are seeded only while the rule list and the public
domains are both empty, so an owner's edits are never overwritten.

| Rule | Sender | Subject | Action |
| --- | --- | --- | --- |
| Grafana alerts | `grafana.net` | `^\[(FIRING\|RESOLVED)` | Alert |
| Other monitoring alerts | | `^\[(FIRING\|RESOLVED)` | Alert |
| Grafana account mail | `grafana.com` | | Ignore |
| Grafana Cloud notices | | `verify your grafana\|grafana stack is active` | Ignore |
| Weekly energy points summary | | `^weekly energy points summary` | Ignore |
| Vendor newsletters | anthropic.com, canva.com, figma.com, notion.so, linkedin.com, facebookmail.com, medium.com, substack.com, quora.com, zoom.us | | Ignore |

The vendor list holds only vendors' own domains, never mail services customers send from
(SendGrid, Mailchimp…), which would drop real tickets.

### Recently kept out

The page lists the last 20 HD Intake Log rows. Log Settings clears rows older than 30 days
(`default_log_clearing_doctypes`).

A mail the AI ignored (*Sort new mail*, below) is kept whole: the row shows the AI's reason and the
mail's text, and *Make a ticket* opens it. On Try the rows say *Tried*, with the ticket.

### Apply rules to open tickets (one-off cleanup)

The rules only see new mail. **Apply rules to open tickets** applies them to the open
tickets (Open or Paused, not merged) that came in by email, in the order they arrived,
up to 500. **Preview changes** (`helpdesk.api.intake.preview_cleanup`) lists what would
change and changes nothing; only then does **Apply N changes**
(`apply_rules_to_open_tickets`, POST) run the same plan as the automation user. It never
runs on its own. Steps:

| Step | For | What it does |
| --- | --- | --- |
| Close | An ignored sender, or a resolved alert with nothing open | Comment "Closed by the intake rule …", status Closed |
| Mark as alert | The first ticket of an alert | Type Alert and its key; the SLA is cleared |
| Group into #N | A later ticket of the same alert | Comment on #N, closed as merged into it (`is_merged`, `merged_with`) |
| Resolve | The alert, when a later ticket is its RESOLVED mail | Status Resolved by monitor |

Grouping doesn't use the ticket merge action (`hd_ticket/api.merge_ticket`), which emails
the sender (here Grafana) about the merge. No feedback mail goes out for a cleaned-up ticket
(`flags.skip_feedback`). A step that fails is reported and the others still run.

## Sort new mail

Phase 47 (the owner, 17 Dec 2026): a support mailbox also gets newsletters, notices and people
who aren't customers, such as job seekers and salespeople. `helpdesk/mail_sorting.py` sorts a
mailbox's new mail **before** it makes a ticket: noise is ignored, support opens a Support
ticket, and the rest goes to Messages for the team it concerns.

No mailbox, team, person or purpose is named in the code. The mailbox is the Email Account the
mail came in through; which ones are sorted is a list in the settings.

### Steps

Only new mail is sorted, never a reply to a ticket. The mail rules and the built-in filter run
first, as before. What they leave goes through these steps; the first that matches decides:

| Step | The mail | Where it goes |
| --- | --- | --- |
| 1 | From a known customer (a contact of an HD Customer, or an address on a customer's domain) | Support ticket. The AI isn't asked, and it is never ignored. |
| 2 | The AI names a purpose with the routing *Close as spam*, and is at least 90% sure | Ignored, and kept whole in the log |
| 3 | A purpose with the routing *Move to Support* | Support ticket |
| 4 | A purpose with the routing *Team* | Messages ticket for that purpose's team; with none set, the front-desk team |
| 5 | Unsure, the fallback purpose, spam under 90%, over 5 MB, or no answer from the AI | Support ticket, with an internal note saying why |

- **The AI** reads the mail as it reads a chat (the `inbox_purpose` job of the `ai_jobs` table in HDS Hub Settings, the
  purposes of HD Inbox Purpose and their *sure enough* percentage), with rules for mail: an
  automatic notice somebody must act on (a failed payment, a domain or certificate about to
  expire) is support, not spam. It sees the sender, the subject, the attachments' names and the
  first 3,000 characters. A *List-Unsubscribe* header is a hint, never the decision.
- **It is asked once.** Its reading goes with the mail to the ticket and to the thread in
  Messages, which is routed by it.
- **Why before the ticket:** a ticket that exists has already sent its acknowledgement and started
  its triage. So the mail is read inside the job that fetches it, with little time: 30 seconds a
  mail, 120 a fetch. After one failure, the rest of that fetch isn't asked. A mail that isn't read
  opens a Support ticket.
- **A mail is never lost:** if it can't be kept in the log, it isn't ignored.

### Turning it on

1. HD Chatwoot Settings: the Messages section and *Read each chat's purpose* must be on, each
   purpose with the routing *Team* needs its team, and the front-desk team must be set. The page
   lists what is missing.
2. **Settings → Ticket intake → Sort new mail → Add mailbox.** It offers the Email Accounts that
   receive mail into HD Ticket. Choose **Try** and save.
3. Read the results for about a week, then choose **On**.

| Sorting | What happens |
| --- | --- |
| **Off** | As before: every new mail opens a Support ticket. |
| **Try** | Every mail still opens its Support ticket. Where the AI would have ignored it or sent it to Messages, the ticket gets an internal note and the log a *Tried* line. |
| **On** | The steps above. |

Saving with Try or On makes the mailbox's Email messaging account once (`ensure_account`), with
*Only Sorted Mail* ticked and *In Messages* and *AI replies* on (on mail the AI only drafts). An
account made by hand for that mailbox is left as it is. To stop sorting, choose Off: with *Only
Sorted Mail*, nothing more goes to Messages, and the threads there stay.

### Putting a mail right

- **Ignored, but wanted:** *Recently kept out* → **Make a ticket**. The mail opens its Support
  ticket as if it had just come in, with its files; the rules and the AI aren't asked again. Once
  per mail.
- **Ignored, and always unwanted:** **Always ignore this sender** adds the address to *Always
  ignore mail from*, which runs before the AI.
- **In Support, but not support:** the ticket's More menu → **Move to Messages**, and choose what
  it is about. The ticket's newest 20 mails become its thread, that purpose's team gets it, and a
  Copilot run that can still be cancelled stops. Offered only for a ticket that came in by mail,
  through a mailbox that is on in Messages.
- **In Messages, but support:** *Move to Support*, as for a chat.

## Routing

`helpdesk/routing.py`, called by `triage.run_triage` after a triage succeeds
(`_route`; a failure is logged and rolled back, the triage stands). With **Apply AI
triage** on:

- **Priority**: the triage's priority (Critical becomes Urgent, the hub has no Critical),
  while the ticket still has a default priority (empty, Medium, HD Settings' default, its
  type's or its SLA's default) and no person has changed it.
- **Ticket type**: the category's route type, else from the request type (question →
  Question, issue → Bug), while the ticket still has the default type (empty, Unspecified
  or HD Settings' default, Bug on the hub) and no person has changed it. A customization is
  typed by `customization.record_triage_estimate`, which runs first and now also treats the
  default type as unset.
- **Team**: the category's route team (HD Intake Route: triage category → team and ticket
  type), else the **Default team**, while the ticket has no team and no person cleared it.

"A person changed it" means an HD Ticket Activity line `set priority to …` / `set type to …`
/ `set team to …` (or `cleared …`) by anyone but the automation user. The routing saves once,
as the automation user (`automation.as_automation_user`), so its own activity lines are
TBO AI's.

### Assignment

1. The customer's **ticket owner** gets the ticket on insert
   ([ticket-owners.md](ticket-owners.md)), before triage.
2. Routing sets the team; the team's Assignment Rule (round robin) then assigns a ticket
   nobody has. It skips one with an open assignment, so the owner keeps it.
3. Routing never takes an assignment away: it saves with `flags.keep_assignment`, which
   makes `remove_assignment_if_not_in_team` leave a person's or the owner's assignment alone
   even when they aren't in the new team.

A team's rule only assigns when the team has members (HD Team syncs them into the rule) and
the rule is on. On the hub *Billing* and *Product Experts* have no members, so the page warns
for every team it routes to: "Team X has no members, tickets routed there stay unassigned"
or "Team X's round robin is off …", with **Open Teams**. The data is
`api/intake.teams()` (members per team, and whether its rule is on).

## Customer detection

On a **new** ticket that has no customer after `set_customer` (the contact's), with **Match
customers by email domain** on, not an alert and not raised by an agent:

- `hd_customer.customer_for_email`: the sender's domain against each customer's **Domain**
  and **Other Email Domains** (new Small Text field on HD Customer, one per line; on the
  customer's Edit dialog). A subdomain matches (`mail.acme.com` → `acme.com`). Domains are
  normalised (`https://www.Acme.com/about` → `acme.com`).
- **Public mail domains** (Settings, one per line; seeded with gmail.com, outlook.com,
  hotmail.com, yahoo.com, icloud.com, live.com and others) never match.
- A domain two customers share matches neither.
- The domain → customers map is cached (`hd_customer.domain_customers`, 10 minutes) and
  cleared whenever an HD Customer is saved, renamed or deleted, and after the CRM fill, so
  a new ticket doesn't read every customer.
- The sender then becomes a contact of that customer (`hd_customer.add_customer_contact`,
  moved from the content portal's `add_portal_contact`; it adds the member row without
  saving the customer, so no portal role is granted). Their next ticket finds the customer
  through the contact, the usual way. Only a domain match links a contact: an agent raising
  a ticket for a customer is never added as its contact.

It runs before `after_insert`, so the customer's ticket owner gets the ticket.

**Fill customer domains from the CRM** (`integrations/crm/customers.fill_customer_domains`,
`helpdesk.api.crm.fill_customer_domains_now`, POST, System and Agent Managers): customers
without a Domain take their CRM Organization's or ERPNext Customer's website, matched by
name like the customer sync. Preview first, then Fill. Left empty: two CRM records with
different websites, a public mail domain, and a domain that another customer already has
or that is a parent or subdomain of another customer's (including ones this fill picked
earlier), since a sender there would match both and get neither. A Domain typed in
meanwhile is kept (conditional update).

## Client-site tickets (ticket puller)

`ticket_puller._create_hd_ticket`. Imports for one customer failed nine times with "The
selected customer … is not linked to the contact None": the pull that follows a site's ping
(`support_hub.ticket_raised`, allow_guest) runs as **Guest**, and `HDTicket.set_customer`
refuses a customer the contact doesn't belong to unless an agent raises the ticket. The
sender wasn't a contact at all. Now:

- The sender is the Support Ticket's **Raised By**, else its **owner** (the customer site
  user who created it), else the customer's own **Email ID**. A user ID such as
  `Administrator` is no address; before, an empty one became the hub's session user, which is
  why two tickets had `raised_by = Administrator`. TBO Support's own user on the site (the
  connection's **Support User**, signed in with Login to site) is skipped too: replies to it
  would come back to us.
- The sender becomes a contact of the connection's customer (`add_customer_contact`).
- The ticket is inserted as the automation user, so the import never depends on who the job
  runs as. HD Ticket records the description as a message from that user (shown as
  `admin@example.com` when no automation user is set); the import then credits it to the
  sender, with their contact's name (`_credit_opening_message`, as TBO Chat does).

The two existing tickets raised by Administrator are not changed.

## Customer feedback (CSAT)

Recommended option, implemented: **Ask for feedback on close** (on by default). The feedback
mail (Email Notifications → Share feedback) used to go out only on HD Settings' *feedback
status* (Resolved on the hub), and agents close tickets straight from Open, so it almost
never went out. Now `HDTicket.should_request_feedback` also sends it when a ticket is
**Closed** without ever having reached that status (no `set status to Resolved` activity).
Rules, for both paths:

- **Once per ticket**: `HD Ticket.feedback_requested_on` is set when it is sent; reopening
  and closing again sends nothing.
- **Only to customers**: never for an alert, an agent's own ticket, an automated sender
  (`is_unwanted_sender`), a chat contact without email, a portal ticket (the portal asks for
  the rating itself) or an already rated ticket. A cleaned-up ticket sends nothing.

The alternative, making Resolved the default close path in the UI, was not chosen: it
changes how every agent works and still misses tickets closed by the auto-close job or the
client sites.

## Files

- `helpdesk/intake.py`, `helpdesk/routing.py`, `helpdesk/api/intake.py`
- Doctypes: `hd_intake_settings`, `hd_intake_rule`, `hd_intake_route`, `hd_intake_log`;
  fields `HD Ticket.alert_key`, `HD Ticket.feedback_requested_on`,
  `HD Customer.email_domains`
- Sort new mail: `helpdesk/mail_sorting.py`, doctype `hd_sorted_mailbox`; fields
  `HD Intake Settings.sorted_mailboxes`, `HD Messaging Account.sorted_mail_only` and, on
  `HD Intake Log`, `email_account`, `purpose`, `reason`, `mail_text`, `message_id`, `raw_mail`;
  `helpdesk/channels/email.py` (`takes`), `helpdesk/inbox_purposes.py` (`read_text`,
  `read_at_intake`), `helpdesk/chat_messages.py` (`move_to_messages`), `helpdesk/api/messages.py`
- `helpdesk/helpdesk/doctype/hd_ticket/hd_ticket.py` (`apply_intake_rules`, `is_alert`,
  `announce_alert`, `set_sla`/`clear_sla`, `set_customer_from_domain`,
  `link_sender_to_customer`, `should_request_feedback`, `is_customer_sender`,
  `reached_status`, `remove_assignment_if_not_in_team`)
- `helpdesk/helpdesk/doctype/hd_customer/hd_customer.py` (`add_customer_contact`,
  `normalize_domain`, `customer_domains`, `public_email_domains`, `customer_for_email`)
- `helpdesk/overrides/email_account.py`, `helpdesk/email_filter.py` (`sender_matches`),
  `helpdesk/triage.py` (`_route`, alerts skipped), `helpdesk/consts.py`
  (`ALERT_TICKET_TYPE`, `MONITOR_RESOLVED_STATUS`, `TRIAGE_CATEGORIES`),
  `helpdesk/automation.py` (`as_automation_user`), `helpdesk/ticket_puller.py`,
  `helpdesk/integrations/crm/customers.py`, `helpdesk/api/crm.py`, `helpdesk/api/home.py`,
  `helpdesk/follow_ups.py`, `helpdesk/api/customization.py`
- Patch `helpdesk/patches/v16_0_2/ticket_intake_defaults.py`
- `desk/src/components/Settings/Intake/IntakeSettings.vue`,
  `desk/src/components/Settings/SettingsPreviewAction.vue`, `settingsModal.ts`,
  `desk/src/composables/customer.ts`, `desk/src/components/customer/EditCustomerDialog.vue`
- `desk/src/components/Settings/Intake/SortMailSection.vue`, `KeptOutList.vue`,
  `desk/src/components/ticket-agent/MoveToMessagesDialog.vue`
- Tests: `helpdesk/tests/test_ticket_intake.py` (helpers `set_intake_settings`,
  `make_mail_ticket`, `make_intake_mail`, `get_intake_logs`, `get_ticket_comments`,
  `make_domain_customer`, `make_ticket_type`, `log_activity_as` in `test_utils.py`);
  `helpdesk/tests/test_mail_sorting.py`

## After deploy

1. `bench migrate`: the doctypes, the fields, the Alert type, the Resolved by monitor status
   and the default rules.
2. **Review the seeded rules** in Settings → Ticket intake.
3. **Apply rules to open tickets**: Preview changes, check the list, then Apply.
4. **Add team members** (Settings → Teams) for every team the routing uses, and pick a
   default team and the category teams; the page warns about teams without members.
5. **Set customer domains**: Preview domains / Fill from the CRM, then add the rest on each
   customer (Edit → Domain, Other email domains).
6. **Sort new mail** (phase 47) needs a `bench migrate` and a desk build. No mailbox is sorted
   until one is added: follow *Turning it on* above.
