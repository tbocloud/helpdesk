# Ticket owners: who gets a customer's new tickets

The owner's request (2026-10-14): every customer has a **ticket owner**. A new ticket from
that customer is assigned to the owner automatically, anyone can still reassign it, and the
owner hears about it on Microsoft Teams. Many tickets sat unassigned (Hydrotech, Adka General
Contracting); tickets with no customer (system mails) stay as they are.

**The owner's rules of 28 Nov 2026:** beside the ticket owner, the ticket's **developer** from
Copilot People is assigned too; with neither the owner nor the backup working, the **project
coordinators choose** (no project team, "least busy" or team rotation any more). An
infrastructure alert (type Alert: the watcher's, or a Grafana mail) never goes to a ticket
owner: Infrastructure, then Infrastructure Senior take it, and only they, the Leaders and the
Project Coordinators see it ([tbo-copilot.md](tbo-copilot.md)).

## Fields

On **HD Customer** (doctype JSON, section "Ticket Owner"):

| Field | Type | Meaning |
| --- | --- | --- |
| `ticket_owner` | Link → HD Agent | Gets the customer's new tickets |
| `backup_ticket_owner` | Link → HD Agent | Gets them while the owner is on leave or inactive |

HD Agent is named after its user, so the value is the user ID the ToDo uses (`assign_to`).

`HDCustomer.validate_ticket_owners`, only when either field changes:

- Only the people who may set owners change them (`can_set_ticket_owner`, below), otherwise
  PermissionError. This also stops a portal customer manager (who can write their customer)
  from picking an owner.
- Both must be **active agents**: an HD Agent with `is_active` and an enabled User
  (`active_agents`).
- The backup needs an owner and must be someone else.

A customer whose owner was later deactivated can still be saved for other edits; the rule
only checks the fields that changed (an empty value sent as `""` or `None` is no change).

## Who may set owners

`can_set_ticket_owner(user)` in `hd_customer.py`: System Managers, Agent Managers, Project
Managers (`tasky.permissions.is_project_manager`) and department heads (`can_manage_team`).
It is in the session payload as `can_set_ticket_owner` (`authStore.canSetTicketOwner`).
Everyone else sees the owners read-only.

## Who gets a new ticket

A ticket only ever goes to someone **working today** (the owner's rule of 29 Oct 2026,
Phase 12): an active agent, not a Sales Employee, not on approved leave and not set to an
**Unavailable** status (`ticket_assignment.working_today`). `HDTicket.assign_customer_owner`
gives a customer's new ticket to:

1. The **owner** (`HDCustomer.ticket_owner_today`), else the **backup** while the owner is not
   working (`ticket_assignment.pick`).
2. **And** the ticket's **developer** from Copilot People (`people.for_ticket`, the owner's rule
   of 28 Nov 2026): the customer's own Developers (HD Customer → Copilot People), then the common
   **Seniors**, then the common **Developers** (HDS Copilot Settings → People), Main before the
   fallbacks; the people working at one step **take turns** (`people.next_in_turn`: the one TBO AI
   gave a ticket longest ago; a ticket someone got as its customer's owner or backup isn't a
   turn). The customer's owner and backup are never its developer, even when set in a Developer
   row (`people.ticket_owners`). Copilot's fix and hand-over tasks and approval cards go to the
   developer, never to the ticket owner. Nobody is added twice.
3. **Neither owner nor backup working, or none set:** the developer still takes it, and the
   customer's **Project Coordinators** choose who takes it: their card "Ticket #… from …: no ticket
   owner is set" (or "… the ticket owner and backup are away") with **Assign**
   (`people.tell_coordinators`, `people.waits_for_a_choice`); the customer's own coordinators,
   else the common ones, else a Leader. It is asked again each morning at 06:45
   (`people.ask_again`), which gives the ticket to the owner once they are back.

**Never** the customer's project team, "the least busy" or the **team's assignment rule** for a
customer's ticket (`HelpdeskAssignmentRule.get_ticket_user` returns nobody for it; it still
assigns tickets with no customer, working-today people only, Active before Away). When Copilot
People is not set up for the customer, `ticket_assignment.ask_for_unassigned` (every 10 minutes)
still asks the customer's project's **Project Coordinators** working today, else the admins,
about a ticket nobody took 5 minutes after it came in (not one Copilot's coordinators were already
asked about, `custom_copilot_waiting`).

A Sales Employee counts as not working here (they can't be given tickets,
[departments.md](departments.md#sales-wall-sales-employee)).

Leave is the approved leave synced from tboindia into **HD Leave** every hour at :15
(`work_calendar.on_leave`, the same reader the follow-ups use). A **half day still counts as
working**, as in the follow-ups.

### When someone goes on leave, and comes back

Every morning at 06:30, after the leave sync (and after **Sync holidays now**),
`ticket_assignment.daily` runs:

- **Give back** (`give_back`): each person moved off a ticket gets it back once they work
  again, **if their stand-ins still on it didn't work on it meanwhile** (no reply sent, no
  comment and no chat message by them since the move). Their stand-ins are followed through
  every link: owner A moved to B, then B, away in turn, to C; when A is back, C counts and
  is taken off, and B's own move ends too (CodeRabbit on PR #380). Work by the other side, or
  by someone a person added since (who keeps it too), doesn't keep it from them. Only those
  stand-ins are taken off; the other side keeps it. Otherwise it stays with the stand-ins.
- **Move** (`hand_over_from_leave`), per side (review of 30 Nov 2026): on a customer's ticket,
  the **ticket owner or backup** TBO AI gave it to goes to whichever of the two is working, and
  the **developer** TBO AI gave it to goes to the next developer (an alert: the next in
  Infrastructure or Infrastructure Senior), while the other side keeps it. Someone **a person
  assigned** moves only when everyone on the ticket is away (to the owner or backup and the
  developer), as does a ticket with no customer (to the team's rule). Each move is noted per
  person (`custom_away_moves`, hidden; `custom_away_assignee` and `custom_moved_on` show the
  first); the new assignees are told in Teams; the ticket's chat says "Moved to Vishnu Prasad:
  Rahul Nair is on leave until Fri 31 Oct." When no owner or backup is free, the developer
  keeps it ("…, and nobody is free to stand in; it stays with …") and the coordinators choose.

The assignee picker on the ticket shows "On leave until …" and does not offer someone on
leave all day (a half day still can); they can still be taken off a ticket.

### Copilot's developer

Copilot's "the customer's developer" (hand-overs, fix tasks, approvals, the error watch, ticket
news) is the developer above (`people.developer`), never the ticket owner (the owner, 28 Nov
2026). The older Copilot field **Assigned Developer** on HD Customer is no longer read.

### What the ticket owner sees and does

The ticket owner and the backup **see** every ticket of their customer, also when tickets are
restricted to teams (HD Settings "Restrict tickets by agent group"): `HDTicket._agent_query` and
`_agent_has_permission` let them in. They get no Copilot fix or hand-over task and no approval card:
those go to the ticket's developer. An infrastructure alert is never shown to them (below).

### People see only their own tickets

HD Settings **People see only their own tickets** (`only_own_tickets`, Settings → General → Tickets;
off by default, asked for on 2026-12-29). While it is on, an agent sees a ticket only when they
raised it (owner, contact or raised by) or it is assigned to them. These still see the others, under
the usual company, purpose and alert rules: System and Agent Managers, Project Managers, department
heads, Leaders, the project coordinators for every customer, and TBO AI; a customer's own project
coordinators see that customer's. So a ticket nobody has yet is seen by its raiser and by the people
who give tickets out. A **ticket owner or backup** sees only the customer's tickets assigned to them:
this replaces the rule above while it is on. It holds whether or not the person has a company role
(`_only_own_tickets`, in `_agent_query` and `_agent_has_permission`). Customers' own rules don't
change: their tickets, and a customer manager's whole company.

### Who sees an infrastructure alert

Only its people (the owner, 28 Nov 2026): the **Infrastructure** people, the **Infrastructure
Seniors**, the **Leaders** and the **Project Coordinators** for every customer
(`people.sees_alerts`), the alert customer's own Project Coordinators, and the System Managers
who run the site (and TBO AI, which raises and resolves alerts). For everyone else the ticket
list leaves alerts out (`HDTicket._without_others_alerts` on `permission_query`) and the ticket
does not open (`has_permission`), whatever the team settings. The escalation channel post
("Alert opened", Settings → Ticket intake) reaches whoever is in that Teams channel.

### When it runs

`HDTicket.assign_customer_owner()`:

- **On insert** (`after_insert`), after the customer is resolved (`set_customer` runs in
  `before_validate`, from the contact). A new ticket that still has no customer, isn't an
  alert and wasn't raised by an agent may then get one from the sender's email domain
  (`set_customer_from_domain`, see [ticket-intake.md](ticket-intake.md#customer-detection)).
  Owner assignment itself covers every channel, since every channel inserts an HD Ticket:
  email, the customer portal, the agent's New ticket, the API, the hub-client pull
  from customer sites (`ticket_puller`) and the chat bridge (`chatwoot_bridge.py`, including its stand-in
  default customer, if that customer has an owner).
- **Customer set later** (`on_update`, `assign_owner_of_customer_set_later`): a ticket that
  came in without a customer gets the owner once, when its customer is first set, and only if
  it has no open assignment then. Later customer changes, updates and reopening never
  reassign.
- **No customer**: nothing happens.

### Precedence over the assignment rules: why after_insert

Frappe's Assignment Rules (the HD Team round robin and the base "Support Rotation") run as an
`on_update` doc event (`frappe.automation.doctype.assignment_rule.assignment_rule.apply`).
On insert Frappe calls `after_insert` **before** `on_update`, and `apply` only assigns when a
document has no open assignment; it only unassigns ToDos the rule itself made
(`apply_unassign` checks `ToDo.assignment_rule`). So assigning the owner in `after_insert`
means:

- the owner wins over the team rotation;
- there is never a second ToDo: the rule sees the owner's ToDo and does nothing;
- a team change later doesn't unassign the owner through the rule (the ToDo isn't the rule's).

This needed no flag and no change to Frappe or to the rule override. The alternative, a
`before_insert` flag that skips the rule, would have meant patching Frappe's `apply` for one
doctype.

If a rule's assignment is already there when the owner is applied (only possible when the
method is called on an existing ticket), its ToDos are withdrawn first, even one the rule
gave the owner, so the assignment, activity and notice are the owner's. A person's
assignment is never replaced.

**Team:** a ticket with a team (agent group) still goes to the owner even when the owner
isn't in that team. The owner knows the customer; the team stays on the ticket. The existing
`remove_assignment_if_not_in_team` only acts when someone changes the team later: it now
also returns during the insert (`flags.in_insert`), where it used to return only because
the in-memory `_assign` was still empty. `assign_customer_owner` keeps that copy in step with
the database, so without the guard it would have taken the owner off on insert.
A later team change never clears a customer's ticket or an alert either (review of 30 Nov
2026): their people come from the owners and Copilot People, not the team's rule, so only a
ticket with no customer loses an assignee who isn't in its new team.

**Routing after triage** ([ticket-intake.md](ticket-intake.md#routing)) sets the team later,
as the automation user. It saves with `flags.keep_assignment`, so
`remove_assignment_if_not_in_team` leaves the owner's ToDo alone, and the team's round
robin skips the ticket because it already has an open assignment: the owner keeps it.

### What is recorded

- The ToDo is assigned by the automation user (HDS Hub Settings, "TBO AI").
- A ticket activity, credited to the automation user, not to whoever's session created the
  ticket (a portal customer, an email job): "assigned Reshma Rao, ticket owner of Hydrotech",
  or "assigned Anu Varghese, backup ticket owner of Hydrotech (Reshma Rao is on leave until
  Fri 16 Oct)", "(… is inactive)" or "(… is set to Unavailable)", or "assigned Arjun Menon,
  the least busy on Hydrotech's project team (…)".
- The same, in a sentence, in the ticket's chat (`ticket_assignment.tell_chat_about`), so
  everyone who opens the ticket sees who has it and why.
- The developer's own line, also credited to the automation user: "assigned Arjun Menon:
  developer" (or "… senior", "… developer for every customer", with the level and why someone
  was passed over), and "Assigned to Arjun Menon: developer." in the chat.

## Notification

Asked by Rubashed (2026-10-22): the owner and the backup both hear about a customer's new
ticket, with a sound for new tickets, and about its resolution and status changes.

### A new ticket

`HDTicket.notify_ticket_owner` sends the person who takes the ticket (the owner, or the
backup while covering) one notice of type **New Ticket** through
`work_reminders.notify_users`: the helpdesk panel, plus a Teams direct message when HD Chat
Settings is on (email when chat is off or can't reach the person, as for every reminder),
plus a mobile push when Mobile push is on:

> New ticket #29 from Hydrotech assigned to you: Material Request – Central Warehouse store
> not showing
> Priority: High · First response due 14 Oct, 13:12
> You're the backup owner while Reshma Rao is away. (backup only)

The ticket's **developer** gets the same kind of notice (`HDTicket.notify_assignee`), ending
"Why you: developer (Fallback 1) (…)."

`HDTicket.notify_backup_owner` gives the **backup** a quiet copy while the owner takes it:
panel and realtime only, no Teams message, email or push (`deliver=False`), so a backup isn't
pinged for every ticket of a customer they only cover:

> New ticket #29 from Hydrotech for Reshma Rao (you're the backup): Material Request – …

**The owner on leave or inactive hears nothing** about new tickets: the backup takes them
and the owner isn't working. They still see the ticket in the customer's list when back.

**Never about your own ticket:** nobody gets a new-ticket notice for a ticket they raised
(`raisers()`: the ticket's `owner` or `raised_by`), e.g. an owner logging a call for their own
customer. Nobody is notified when the rules decide instead of the owner, or when a person
assigned the ticket while creating it.

The links open `/helpdesk/tickets/<id>`.

**Not sent twice:** a plain assignment sends no Teams message. HD Notifications of type
Assignment stay in the panel only (`HDNotification.deliver` only delivers Mention, Reminder
and New Ticket), so this is the only chat message. The assignment itself still makes Frappe's
own "assigned to you" Notification Log, as every assignment does; whether that also emails is
the person's Notification Settings (Assignments), unchanged by this feature.

### The new-ticket sound

A per-person preference, **off by default**: the User custom field `hd_new_ticket_sound`
(`setup/install.py`, label "Sound for New Tickets"), set in **Settings → Preferences →
Notifications → Sound for new tickets** (a switch, and **Play** to hear the tone). It is in
the session payload as `new_ticket_sound` (`authStore.newTicketSound`); saving it reloads the
session, not the page.

`HDNotification.announce` publishes `helpdesk:new-notification` with `sound: true` only for
a New Ticket notice that is delivered, i.e. the person taking the ticket, not the backup's
quiet copy. The notification store (`stores/notification.ts`, `announceNewTicket`) then:

- always shows a toast with the notice (first line as title, the rest below) and **Open**;
- plays `NEW_TICKET_TONE` (`composables/notificationSound.ts`: a lower three-note figure, so
  it is told apart from the completed-task chime) only when `sound` is set, the person turned
  the preference on, **and** `canPlaySound()`: the browser reports the page has had a click
  or key press (`navigator.userActivation.hasBeenActive`). Browsers block audio before that;
  where the browser can't say, it tries and fails quietly. Without sound the toast and the
  bell's count still show.

The tab has to be open: there is no sound from a closed tab (the Teams message and mobile
push cover that).

### Status changes and customer replies

`HDTicket.notify_ticket_update` (`on_update`) sends one **Ticket Update** notice per change
to each follower, panel and realtime only (no Teams, email or push: these come often, and
the follow-ups chase what is late):

| Change | Notice |
| --- | --- |
| Status moves to a Resolved-category status (Resolved, Closed) | "Celine Joseph marked #29 Resolved: …" |
| Status category goes back to Open from Paused or Resolved | "Celine Joseph reopened #29: …" |
| A customer's message arrives (email or portal), whether or not it reopens | "Hydrotech replied on #29: …" |

A change by no person (the auto-close job, an email job) reads "#29 was marked Closed: …".
Other status changes (Open → Replied, Paused) send nothing.

**Followers** (`ticket_followers`): the assignees, the customer's ticket owner (always), and
the backup **only while covering** (`ticket_owner_today()` returns the backup, i.e. the owner
is on leave or inactive). The person who made the change is left out, and so is a Sales
Employee (`new_notification`). The owner always follows because the customer is theirs even
when someone else works the ticket; the backup only while covering, so they aren't told about
every ticket of a customer they normally don't look after.

**One notice per change:** this replaced the old reopen notice (type Reaction, assignees
only), so an owner who is also the assignee gets one notice, not two. A reply that reopens
the ticket is told once, as the reply. `mark_customer_reply` (called from
`on_communication_update` for a Received Communication) keys the notice by the
Communication (`dedupe_key` `ticket-reply:<communication>`): the message that opened the
ticket isn't a reply (no earlier Received Communication), and an incoming email, which
Frappe saves twice, is told once. A portal reply first saves the reopened status
(`create_communication_via_contact`, flagged `skip_update_notice`) and then creates its
Communication, which sends the one notice. Every message from a chat bridge counts as a
reply.

The 4-working-hour **Customer replied, no answer** follow-up ([follow-ups.md](follow-ups.md))
is separate: it chases a reply nobody answered.

### In the panel

`Notifications.vue` and `MobileNotifications.vue` show New Ticket and Ticket Update notices as
their message (`isTextOnly()` in `stores/notification.ts`), with a neutral circle and a Lucide
icon (`components/notifications/NotificationIcon.vue`: ticket-plus for a new ticket, ticket for
an update; the reminder keeps its alarm clock on `warning`). They open the ticket.

## Screens

- **Customer page** (`/customers/:id`): the header names the ticket owner and backup
  (`components/customer/TicketOwnerInfo.vue`), with "(On leave until …)" or "(inactive)"
  when they can't take new tickets. People who may set owners get **Change** / **Set owner**,
  which opens `components/customer/TicketOwnerDialog.vue` (owner and backup pickers of active
  agents, each showing their leave).
- **Customers list** (`/customers`): a **Ticket owner** column ("No owner" in gray), the
  owner on the second line on phones, and an owner filter (Any owner / No owner, in the URL
  as `owner`) so managers can fill the gaps. With "No owner" and nothing left: "Every customer
  has a ticket owner".
- **Bulk "Set ticket owner"**: people who may set owners get checkboxes (`md` and up, like
  bulk delete); the selection bar's **Set ticket owner** opens the same dialog for all of
  them (one selected customer too). The backup picker defaults to "Keep each customer's
  backup". `DirectoryList` gained a
  `selectable` prop and a `selection-actions` slot for this; bulk delete is unchanged.
- **Ticket page**: the Details panel shows **Customer owner** under the customer (read again
  when the customer changes; "Couldn't load" with Retry when the lookup fails, "Not set" only
  when it succeeded and there is none).
- **Settings → CRM → Customers**: **Fill ticket owners from CRM account managers** (below).

Shared: `composables/assignablePeople.ts` loads `helpdesk.tasky.api.get_users` once for the
pickers and names.

## APIs

| Method | Who | What |
| --- | --- | --- |
| `helpdesk.api.ticket_owner.set_ticket_owner` POST (no agent-only guard: `can_set_ticket_owner` decides) (`customers`, `ticket_owner`, `backup_ticket_owner?`) | `can_set_ticket_owner` | Sets the owner of one or many customers, all or none. An empty owner clears both. Without `backup_ticket_owner` each customer keeps its backup, except a backup that is the new owner (cleared). `""` clears the backup. |
| `helpdesk.api.directory.get_customer_directory` | agents | Rows carry `ticket_owner` and `ticket_owner_name`; `owner=none` lists customers without an owner |
| `helpdesk.api.crm.fill_ticket_owners_now` POST | System and Agent Managers | The CRM fill below |
| `helpdesk.api.mobile.get_ticket` | agents | `customer_owner` `{user, full_name}` or null ([tbo-smart-api.md](tbo-smart-api.md)) |

## Filling owners from the CRM

TBO's customers come from tboindia (see [tbo-crm-integration.md](tbo-crm-integration.md)).
A **CRM Organization** has no account owner field. An ERPNext **Customer** on that site has
`account_manager` (a user), so that is what is used.

**Fill ticket owners from CRM account managers** (`integrations.crm.customers.fill_ticket_owners`)
is a one-time action, run when someone clicks it:

- Only customers **without** a ticket owner are filled; owners already set are never changed.
- Matched by customer name like the customer sync (ignoring case and extra spaces), and the
  account manager by email (ignoring case) to an **active agent** here.
- Two ERPNext Customers with the same name and different account managers: neither is
  picked; the customer is listed as ambiguous and stays empty.
- The owner is written only while it is still empty (a conditional update), so an owner
  someone set meanwhile stays.
- The result says how many were filled, which customers have an account manager who isn't
  an active agent here, and which were ambiguous.
- No ERPNext on the CRM site (or no access): the error is shown and nothing changes.

## After deploy

1. `bench migrate` adds the two fields, the User field `hd_new_ticket_sound` and the New
   Ticket and Ticket Update notification types.
2. Set owners: Customers → filter **No owner** → select → **Set ticket owner**, or each
   customer's page. Or try **Settings → CRM → Fill ticket owners from CRM account managers**
   first.
3. For Teams messages, Settings → Chat & Teams (HD Chat Settings) must be on with direct
   messages working (see [follow-ups.md](follow-ups.md#after-deploy)); otherwise owners get
   the email fallback.
4. Each person who wants the new-ticket sound turns it on in Settings → Preferences →
   Notifications (off by default).
5. Existing unassigned tickets are not changed. A ticket that is still unassigned gets its
   owner only when its customer is first set.

## Files

- `helpdesk/helpdesk/doctype/hd_customer/hd_customer.json`, `hd_customer.py`
  (`validate_ticket_owners`, `ticket_owner_today`, `can_set_ticket_owner`, `active_agents`)
- `helpdesk/helpdesk/doctype/hd_ticket/hd_ticket.py` (`assign_customer_owner`,
  `assign_owner_of_customer_set_later`, `log_owner_assignment`, `notify_ticket_owner`,
  `notify_backup_owner`, `notify_ticket_update`, `ticket_followers`, `mark_customer_reply`)
- `helpdesk/helpdesk/doctype/hd_notification/` (New Ticket and Ticket Update types,
  `announce` sound flag, `deliver`), `helpdesk/mobile_push.py` (`PUSH_TYPES`)
- `helpdesk/api/ticket_owner.py`, `helpdesk/api/directory.py`, `helpdesk/api/auth.py`,
  `helpdesk/api/mobile.py`, `helpdesk/api/crm.py`, `helpdesk/integrations/crm/client.py`,
  `helpdesk/integrations/crm/customers.py`
- `desk/src/components/customer/TicketOwnerDialog.vue`, `TicketOwnerInfo.vue`,
  `desk/src/composables/assignablePeople.ts`, `desk/src/components/DirectoryList.vue`,
  `desk/src/composables/directory.ts`, `desk/src/pages/customer/Customers.vue`,
  `Customer.vue`, `desk/src/components/ticket-agent/TicketDetailsTab.vue`,
  `desk/src/components/Settings/CRM/CRMSettings.vue`
- `desk/src/stores/notification.ts`, `desk/src/composables/notificationSound.ts`,
  `desk/src/components/notifications/Notifications.vue`, `NotificationIcon.vue`,
  `desk/src/pages/MobileNotifications.vue`,
  `desk/src/components/Settings/Preferences/Preferences.vue`, `desk/src/stores/auth.ts`
- `helpdesk/ticket_assignment.py` (the chain, leave moves, coordinators asked, Copilot's
  developer), `helpdesk/overrides/assignment_rule.py` (`get_ticket_user`), the patch
  `helpdesk/patches/v16_0_2/copilot_developer_is_ticket_owner.py`,
  `desk/src/components/ticket-agent/AssignTo.vue` and `desk/src/composables/onLeave.ts`
  (`awayAllDay`)
- Tests: `helpdesk/tests/test_ticket_assignment.py`, `helpdesk/tests/test_ticket_owners.py`, `helpdesk/tests/test_ticket_alerts.py`
  (helpers `make_owned_customer`, `get_open_assignees`, `get_ticket_owner_activity`,
  `get_ticket_notices`, `FakeCRM.account_managers` in `test_utils.py`)
