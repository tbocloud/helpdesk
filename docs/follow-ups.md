# Follow-ups and escalation

The owner's direction (2026-10-10): the company follows the **work**, not people's hours.
Everyone must follow through on their tasks and tickets; when something isn't done, the
reminders keep coming, in the app and in Teams, and the longer it waits the more people
hear about it. The same approach for tasks and for tickets. The rules
here look at due dates, status, SLAs and replies, not at hours: a task that takes longer than
expected is asked about on its own (docs/task-time.md, 2026-12-31).

One engine does all of it: `helpdesk/follow_ups.py`, run every 15 minutes
(`helpdesk.follow_ups.run` in `hooks.py`). It replaced the old scheduled reminders
(`send_task_reminders`, `send_hold_reminders`, `send_ticket_reminders` in
`helpdesk/work_reminders.py`) and the 10:00 morning brief (`helpdesk/morning_brief.py`),
which are gone. `work_reminders.notify_users` stays the one way the hub notifies people
about events (assignments, holds, reviews, completions); the engine posts through the same
module (`new_notification`).

## How a run works

1. **Evaluate** (`evaluate(ctx)`): every open task (not Completed, Cancelled or Template)
   and every open or paused ticket goes through the rules switched on in **HD Follow Up
   Settings**. Each hit is a `FollowUp`: the item, the rule, its stage (with the rule, what
   people were last told), a severity, the text, the recipients, the owners (assignees),
   the ladder level and whether it pings at once. Nothing is sent here, so the banner, the
   preview and the manager view use the same function.
2. **Quiet hours**: outside working hours, or on a day off, nothing is sent, except SLA
   breach notices when *Send SLA breaches outside working hours* is on (off by default).
3. **Record levels** (`save_levels`): `Task.escalation_level` / `escalated_on` and
   `HD Ticket.custom_escalation_level` / `custom_escalated_on`, written without touching
   `modified`. A level goes back to 0 when the item is no longer late; `Task.clear_escalation`
   (validate) also resets it as soon as a task is Completed, Cancelled or put On Hold.
   Switching follow-ups off clears every stored level on the next run (`clear_levels`), so
   no badge outlives the engine.
4. **Notices** (`post_notices`): one notification per person and item, see Dedupe.
5. **Customer follow-up emails** (`send_customer_follow_ups`), when switched on.
6. **Digests** (`send_due_digests`) at the digest times.

The result of step 1 is cached for 16 minutes (`current()`), longer than the run that
refreshes it, so page loads don't evaluate everything themselves; the cache is dropped when a
task's status or due date changes (`Task.refresh_follow_ups`) and when the settings are
saved.

The **async daily stand-up** ([standup.md](standup.md)) runs in the same 15-minute cron,
uses this module's `WorkCalendar` (its `previous_working_day` is the stand-up's
"yesterday"), skips people on leave the same way, and tells people through `notify_users`
(bell plus Teams direct message, like any Reminder). Its summaries go to each department's
Teams channel, else the escalation channel.

## Working days and hours

`WorkCalendar` in `follow_ups.py`, from what the hub already has; nothing new to set up:

- **Working days**: HD Work Settings' weekly off and Saturdays off, and the holidays on the
  default SLA's holiday list (`recurrence.working_day_checker`, the same check recurring
  tasks use). That list includes the holidays synced from the CRM site (see
  [tbo-crm-integration.md](tbo-crm-integration.md#holidays-and-leave-implemented-read-only)).
- **Working hours**: the default SLA policy's working days and hours (Settings → SLA
  policies). Without a default SLA, the whole working day counts.
- Every threshold counts working days, working hours or working minutes, so a weekend or a
  holiday never makes something look later than it is.
- **Leave**: see [Leave](#leave) below.

## Leave

Approved leave comes from ERPNext on the CRM site into **HD Leave** (hourly, see
[tbo-crm-integration.md](tbo-crm-integration.md#approved-leave)). Each run reads who is on
leave today once (`Context.on_leave`, `work_calendar.on_leave`); a half day doesn't count,
since they still work part of it.

- **Nobody on leave is nudged or escalated to** (`Context.cover_leave`, applied to every
  follow-up): they're taken off its recipients, at every ladder level.
- **The assignee is on leave**: when an owner (an assignee) would have been told, the
  follow-up goes straight to who covers for them instead, with the text ending "Anu Varghese
  is on leave until Wed 14 Oct":
  - a task: its assigner and the project lead (else the project managers);
  - a ticket: the team lead (the support department's heads, else the Agent Managers).
- **Nobody left** (everyone told is away): the cover people, else the Agent Managers.
- The item still counts as the assignee's (`owners`), so the banner and the manager view
  show it as their work.
- **Digests** skip people on leave, including the morning plan.
- A task held with the reason *Leave* still leaves the overdue ladder like any held task.

## The rules

All thresholds are in HD Follow Up Settings (**Settings → Follow-ups**). Defaults:

| Rule | When | Who | Severity |
| --- | --- | --- | --- |
| **Due next working day** (`due_tomorrow`) | Due on the next working day, not held or in review | Assignee | Due now |
| **Due today, not started** (`due_today`) | Due today, still Open, no timer ever run | Assignee in the morning, again from 14:00 (`afternoon_nudge_at`) | Due now |
| **Overdue** (`overdue`) | Past its due date (or due today and past its estimated hours, `is_task_overdue`), not held or in review. A task over its estimate before its due date, or with none, is overdue on the board but isn't escalated: the ladder counts days past the date | The ladder below, every working day until Completed, Cancelled or On hold | Overdue; Escalated from L2 |
| **Assigned, untouched** (`untouched`) | Open, no timer, no comment since the latest assignment, for 2 working days | Assignee; a day later also the assigner | Waiting on you |
| **Waiting for review** (`review`) | Pending Review for 1 working day (since the change to Pending Review in the task's history) | The coordinators (else the lead); a day later also the lead (else the project managers) | Waiting on you |
| **On hold** (`hold`) | On hold for 3 working days | Whoever put it on hold, to resume it or update the note; *Waiting on customer* also asks the assignees to follow up with the customer; at twice the days also the lead | Waiting on you |
| **No due date** (`no_due_date`) | Open (not held or in review) without a due date, 1 working day after it was created | The assigner, else the lead | Waiting on you |
| **Blocking an overdue task** (`blocked`) | Another open task depends on this one, and this one is overdue | This task's assignees ("… is waiting on your overdue task") | Waiting on you |
| **SLA** (`sla`) | First reply and resolution: 50% and 80% of the SLA's working time used, then the breach | The ticket ladder below | Due now; SLA breached |
| **Unassigned ticket** (`unassigned`) | Open, nobody assigned, for 30 working minutes since it came in | The ticket's team and the Agent Managers | Overdue |
| **Customer replied, no answer** (`customer_replied`) | The customer's last message is newer than the last agent reply, for 4 working hours (first reply already given). Each reply also gives an immediate panel notice to the assignees and the ticket owner ([ticket-owners.md](ticket-owners.md#status-changes-and-customer-replies)) | Assignee; at twice the hours also the team lead | Waiting on you; Overdue at L1 |
| **Waiting on the customer** (`awaiting_customer`) | Paused (e.g. Replied, not Waiting on Task) for 3 working days since the last agent reply | The follow-up email, or the assignee when emails are off | Waiting on you |

A ticket without an assignee goes to its team (HD Team members), else the Agent Managers.

### Lead rules

| Rule | When | Who | Severity |
| --- | --- | --- | --- |
| **Lead gone quiet** (`stale_lead`) | A lead on the ERP site has had no activity for its department's `stale_after_days` (default 3; [leads.md](leads.md#wave-1-assignment-duplicates-quiet-leads-website-form)) | L0: the lead's owner ("<Lead> has had no activity for N days"); L1, at idle days of twice the threshold or more: also the department's heads (a lead with no owner goes to the heads) | Waiting on you |

`LeadRules` in `follow_ups.py` reads the leads from the ERP site through the first manager
(`daily_sales_report.recipients()`) it answers for, since a manager sees every lead:
`get_lead_departments` for the thresholds and heads, then `get_stale_leads` (asked for the
shortest threshold, each lead kept at its own department's, `api.leads.read_stale_leads`). Owners
and heads are the ERP users' emails, which are the hub users'. A lead is not a hub record, so its
notice points at HD CRM Settings (`LEAD_DOCTYPE`) with the lead's name as the reference (the link
check is skipped for it) and opens `/leads/<name>`. Leave cover, dedupe (one notice per person
and lead; unread again only when L0 becomes L1) and the digest work as for any rule. The rule is
skipped while Leads is off, the switch (`stale_leads`, **Lead rules** in Settings → Follow-ups)
is off, or the ERP site can't answer (an older TBO Smart, or any error: nothing is added, the
run goes on). It is not snoozable and has no badge.

## The ladder

Each level **adds** people; nobody drops off.

| Level | Tasks (working days overdue) | Tickets | Badge |
| --- | --- | --- | --- |
| **L0** | From day 0: the assignee (no assignee: the project lead, else its managers) | SLA 50%: the assignee | none |
| **L1** | From day 1: plus the assigner and the project lead (else its managers) | SLA 80%: plus the team lead | Escalated to lead |
| **L2** | From day 3: plus the project coordinators and the department heads (the project managers when the project has no department) | Breached: same people, pinged at once | Escalated to head |
| **L3** | From day 5: plus the Agent Managers | Still breached after 2 more working days (L3 − L2 days): plus the Agent Managers | Escalated to managers |

- The days are settings (`ladder_l1_days`, `ladder_l2_days`, `ladder_l3_days`); they must be
  1 or more and in order.
- **Key tasks and milestones escalate one level sooner** (`key_tasks_escalate_faster`, on):
  a key task one day late is already at L2.
- **The tickets' team lead** is the heads of the *Support department* setting (Settings →
  Departments sets the heads). Without one, it's the Agent Managers (`department_heads(None)`),
  so a ticket ladder works with nothing configured.
- **Department heads** come from `tasky.permissions.department_heads` (the department's Heads
  plus role-based heads such as the Digital Marketing Head); coordinators and managers from
  the project's team (`Project User.custom_role`).

## Delegates

Asked by the owner on 2026-11-28: as an Agent Manager and lead or manager on many projects he
had 359 items in "Needs your attention"; he wanted the project coordinator (Archana) to deal
with them first.

- **Settings → Follow-ups → Delegates** (`HD Follow Up Settings.delegates`, child
  `HD Follow Up Delegate`: `user` → `delegate`) and **Back to the person after**
  (`delegate_grace_days`, default 2 working days). Each person once, never their own
  delegate (`HDFollowUpSettings.validate_delegates`); a disabled delegate is ignored.
- `route_to_delegates` runs at the end of `evaluate`, so the banner, the attention list,
  notices, digests and the preview all follow it. For each follow-up, a recipient with a
  delegate is replaced by the delegate (and listed in `FollowUp.delegated_from`) unless:
  - they own the item (their own task or ticket): always reaches them;
  - the delegate is on leave today: the person is told as before;
  - the item has waited `delegate_grace_days` working days since it went to the delegate:
    then the person is told too.
- `record_handoffs` (each run, `process`) writes an **`HD Follow Up Handoff`** (`user`,
  `reference_doctype`, `reference_name`, `handed_on`) the first time an item goes to a
  delegate, and deletes it once the item no longer needs anyone's attention, so a new
  problem on the same item starts the clock again. Removing every delegate clears them all.
- Turning it on empties the person's list at once; items come back only as they pass the
  grace days unresolved.

Tests: `TestDelegates` in `helpdesk/tests/test_follow_ups.py`.

## Delivery: persistent, not spammy

- **In the app**: one notification per person and item per day (the item's most pressing
  follow-up for that person). When a later run finds a different rule or a higher level the
  same day, the notification is rewritten and marked unread again instead of adding another.
  Follow-up notifications stay in the panel (`new_notification(..., deliver=False)`): they
  reach chat in the digest, not one message per item.
- **Immediate pings**: only for L2 and above, SLA breaches, and overdue key tasks and
  milestones. The notification then also goes to chat (Teams or Slack direct message) or,
  when chat can't reach the person, by email, through `HDNotification.deliver`. The team's
  escalation channel gets the item once per stage ("Escalated to head (Overdue): …"), through
  `chat_notifications.post_escalation`.
- **Digest**: at each digest time (default **09:30 and 15:30**, working days, in working
  hours) every person gets one message with everything that needs their action now, grouped
  by severity (SLA breached, Escalated, Overdue, Due now, Waiting on you), at most 8 per
  group, each line a link into the helpdesk. Something unresolved is in every digest, every
  working day, until it moves: that is how "Teams keeps going".
- **Morning plan**: the first digest of the day also carries the person's plan for today, as
  on Home (`helpdesk.home_plan`): today's AI plan when Home already wrote one, else the same
  steps from the rules (`rule_steps` over `api.home._day`). The digest never calls the AI.
  Everyone with an open task or ticket gets it, even with no follow-ups.
- **Where the digest goes**: chat when HD Chat Settings is on and reaches the person, else
  email (unless the person turned email notifications off, or chat is on and *Email people who
  can't be reached in chat* is off). A run that missed a digest time sends one digest, not one
  per missed time; `digest_sent_through` (hidden) records it before sending, so a failure
  halfway never sends anyone two (it is committed before the first message goes out,
  since chat posts can't be rolled back).
- **In-app strip**: `FollowUpStrip.vue` on Home (`get_home().follow_ups`) and at the bottom of
  the sidebar (`get_nav_counts().follow_ups`), e.g. "2 overdue · 1 escalated to your head ·
  3 waiting on you", linking to My Work, until the work moves (`summary_for`). The sidebar's
  card leaves that line out when it would only repeat its headline ("2 items are waiting on
  you" over "2 waiting on you" alone, with no meetings).

## Dedupe

The key is **(person, item, rule, stage or level)**:

- Stored on the notification as `HD Notification.dedupe_key`
  `follow-up:<date>:<rule>:<stage>`, one notification per (person, item); the date is the
  day it was last posted or rewritten.
- A run with the same rule and stage, on any day, changes nothing but the text (a read notice
  stays read, so the same overdue task doesn't come back unread every morning). A different
  rule or stage rewrites it as unread, and pings again only if the new stage is an immediate
  one. The ladder climbing (L1 → L2 → L3) is a new stage, so it does come back. The digest
  still lists everything open each time.
- The digest's own once-per-time guard is `digest_sent_through`; the channel's is
  `HD Chat Escalation` (once per message text).

## Snooze

The assignee may **acknowledge** a reminder from the TBO Smart app
(`helpdesk.api.mobile.snooze_follow_up` → `follow_ups.snooze`), with a reason and a date
(tomorrow to 7 days ahead):

- Only the item's assignee, and only while every follow-up they get on it is **L0 or L1**.
  L2 and above and SLA breaches can't be snoozed, and a snooze never quiets them: when the
  item climbs to L2 or breaches, the reminders come back at once (`snoozable`).
- Recorded as one **HD Follow Up Snooze** per person and item (user, item, until, the level
  then, reason). The record's name comes from the person and the item, so a new snooze
  replaces the last, even when two requests arrive at once. Every save checks the rules,
  however it is saved (`HDFollowUpSnooze.validate`): the person is the item's assignee,
  there is a reason (≤500 characters), and the date is tomorrow to 7 days ahead. Each snooze
  also leaves a note on the item ("Anu Menon
  acknowledged the reminder until 14 Oct: …") so whoever runs the work sees why. The
  follow-up notice about it is marked read.
- Each run takes the person off that item's L0/L1 follow-ups until the date
  (`drop_snoozed`, right after the run's result is cached): no notice and no digest line for
  them. Everyone else on the follow-up (the assigner or lead at L1) is still told. The
  reminders start again on the date itself.
- The banner, Overview → Follow-ups and the preview still count the item: it is still late.

HD Follow Up Snooze: System Manager full, Agent Manager read; written only through the
endpoint.

## Answering an escalation

The owner's direction (2026-12-31): escalations pile up because nobody has to say anything.
So whoever has the work is asked why, and what needs no answer can be closed
(`helpdesk/escalations.py`, tests in `helpdesk/tests/test_escalations.py`).

- **The question** (`EscalationQuestions.vue`, in both layouts): while an overdue task or a
  ticket past its SLA is at **L2 or above**, its assignee gets a dialog on opening the helpdesk,
  one item at a time: a reason, the day it will be done (today to 14 days ahead) and a note
  (required for *Other* and *Not my work*). "Ask me again in an hour" puts it away on that browser; opening an
  item from it, for 20 minutes. An open page looks again every 15 minutes.
- **The answer** is an **HD Escalation Answer** (every one is kept; the newest by a current
  assignee counts) and a note on the item. Until the promised day the item leaves the attention list,
  banner, notices and digest of everyone but its assignees (`drop_answered`). Overview → Follow-ups still
  counts it and shows the answer. *Not my work* stays on everyone's list: somebody has to act on it.
- **A missed day**: the item returns to all of them, in red with what was promised, and its assignee is
  asked again.
- **Closing** (`close_tickets`, the dialog and "Needs your attention", one or up to 50 at once): an
  escalated ticket's assignee or a manager closes it with an outcome (answered elsewhere, no request in it,
  duplicate, the customer went quiet, not for us, other), which is written on the ticket. Each ticket
  keeps its own rules; what is refused stays selected and says why.
- **Replies in Messages count** (`chat_messages.tell_ticket`): a person's reply to a chat records the
  ticket's first response and moves it to HD Settings' status after a reply, as an email does.
  Before, an answered chat kept escalating; the patch `record_chat_replies_on_tickets` corrects open ones.

## Customer follow-up and auto-close

- **The email** (*Email customers who haven't replied*, **off** by default): after the
  waiting days, the customer gets one polite follow-up as a reply on the ticket
  (`HDTicket.reply_via_agent`, to `raised_by`, as the automation user, or Administrator when
  that user isn't an agent, since only agents may reply). Each ticket's send runs in its own
  savepoint, so a failed email leaves no reply on the ticket and is tried again. The text is the
  *Follow-up email* setting, rendered with `{{ ticket }}`, `{{ subject }}` and
  `{{ customer }}` (`HDTicket._get_rendered_template`, the same as the other ticket emails).
  `HD Ticket.custom_customer_followed_up_on` records it, so it goes once per wait; an agent's
  later reply starts a new wait.
- **Closing**: this already existed and is reused, not duplicated. HD Settings' auto-close
  (Settings → General → Tickets: *Automatically close tickets*, the status and the days,
  **off** by default) closes tickets in that status after that many days without an email,
  daily (`hd_ticket.close_tickets_after_n_days`). The follow-up email is an email on the
  ticket, so the auto-close days count from it: that is the "M more days". When auto-close is
  off (or the ticket is in another status), the assignee is asked instead, after the same
  number of working days: "No reply … after the follow-up email: close the ticket or call the
  customer".

## Settings → Follow-ups

`desk/src/components/Settings/FollowUps/FollowUpSettings.vue`, System Managers and Agent
Managers (`helpdesk.api.follow_ups`, which checks the roles itself; HD Follow Up Settings
gives the same two roles write access):

- **Enabled** in the header; Save in the header (see [settings-ui.md](settings-ui.md)).
- **Delivery**: digest times, the plan in the first digest, breaches outside working hours,
  where messages go now (chat or email) with a link to **Settings → Chat & Teams**
  ([settings-ui.md](settings-ui.md#chat--teams)), and **Send me a test digest** (`send_test_digest`:
  today's digest for the caller only, to the caller only).
- **Escalation ladder**: the three days and the key-task switch.
- **Task rules** and **Ticket rules**: a switch per rule and its threshold; the support
  department.
- **Lead rules**: the switch for leads gone quiet (the days are per department, in Settings
  → CRM → Lead departments).
- **Project rules**: the switch for project status updates gone stale (7 days).
- **Adoption**: the switch for the Monday 09:00 adoption digest ([adoption.md](adoption.md)).
- **Customer follow-up**: the email switch and its template; a line on HD Settings'
  auto-close with a button to General.
- **Working hours**: read from the default SLA policy, with a button to SLA policies.
- **Weekly challenge**: the team's goal for the week shown in the TBO Smart app (close
  every key task due this week, finish every task due this week on time, or off); see
  [tbo-smart-api.md](tbo-smart-api.md#compete-scoreboard-for-the-app).
- **Preview** (`get_preview`): what each person would get in a digest right now, busiest
  first, each item with its rule and level.

Validation (`HDFollowUpSettings.validate`): digest times are 24-hour times (stored sorted,
"09:30, 15:30", at least one), the afternoon nudge is one 24-hour time stored as "14:00" (a
Data field, not Time: Frappe gives a new document's Time fields the current time instead of
their default, so a fresh or seeded site nudged "in the afternoon" from whenever it was set
up; the patch `v16_0_2.reset_seeded_afternoon_nudge` puts such a seeded value back to 14:00), the ladder days are 1 or more and in order, thresholds are 1
or more, and the SLA warnings are 1–99% with the second after the first. On the page a
cleared number box keeps its last value rather than sending 0.

Existing sites get the defaults stored by the patch `v16_0_2.seed_follow_up_settings`
(post model sync), since a new Single has nothing stored until it is saved; a site whose
settings were stored earlier gets the lead rule switched on by
`v16_0_2.enable_stale_lead_follow_up`, and the project status rule by
`v16_0_2.enable_project_status_follow_up`.

### Project rules

| Rule | When | Who | Severity |
| --- | --- | --- | --- |
| **Project status out of date** (`stale_status`) | An Open project's newest status update is more than 7 days old (none yet: 7 days since the project was created); not for a project whose stage is On hold | L0: the project lead and its coordinators; the managers when there is no lead | Waiting on you |

`ProjectRules` in `follow_ups.py` reads `project_status.stale_projects`. The notice is on the
Project, opens `/project-status?project=<name>` (the update dialog), and follows the usual
dedupe: one per person and project, unread again only if the rule changes. The switch is
`project_status` (**Project rules** in Settings → Follow-ups). Details and the report itself:
[project-status-report.md](project-status-report.md).

## Where escalation shows

- `EscalationBadge.vue` ("Escalated to lead / head / managers", warning at L1, danger from
  L2, with an icon): board cards, checklist rows, My Tasks rows, the task details, work rows
  (My Work, Overview lists, Home), the Tickets list (next to the subject) and the ticket's SLA
  panel ("Follow-up").
- **My Work → Needs your attention** (`NeedsAttention.vue`, `get_my_follow_ups`,
  `follow_ups.attention_for`): the list behind the sidebar card's count, for the person
  themselves (not when a manager looks at someone else's work). The 10 most pressing first
  (severity, then level, then the longest wait), each with why it is there, its escalation and
  who has it; **Show all** loads the rest. Nothing is shown when nothing waits. Before
  2026-11-15 the card said "294 items are waiting on you, Review now" and My Work listed none
  of them.
- **Overview → Follow-ups** (`FollowUpControl.vue`, System Managers and Agent Managers,
  `get_follow_up_overview`), across all projects and tickets (the page's filters don't apply,
  and it says so): counts of escalated (L2+), breached and overdue items, the
  escalated items, the oldest overdue tasks, and the people with the most open escalations
  (L1+, by assignee).
- **TBO Smart app** (docs/tbo-smart-api.md): `get_escalations` lists every L2+ item
  (`follow_ups.escalations()`, the same list the Overview shows the top of), for the same
  people. A manager can **nudge** an item's assignees from there (`nudge`: a Reminder through
  `notify_users`, sent every time, plus a note on the item) or reassign it.

## Files

- Engine: `helpdesk/follow_ups.py`; API: `helpdesk/api/follow_ups.py`; settings:
  `helpdesk/helpdesk/doctype/hd_follow_up_settings/`; snoozes:
  `helpdesk/helpdesk/doctype/hd_follow_up_snooze/`.
- Fields: `Task.escalation_level`, `Task.escalated_on` (task.json);
  `HD Ticket.custom_escalation_level`, `custom_escalated_on`, `custom_customer_followed_up_on`
  (custom fields in `setup/install.py`); `HD Notification.dedupe_key`.
- UI: `FollowUpSettings.vue`, `EscalationBadge.vue`, `FollowUpStrip.vue`, `followUps.ts`,
  `pages/work/components/FollowUpControl.vue`, `NeedsAttention.vue` and `FollowUpList.vue`.
- Tests: `helpdesk/tests/test_follow_ups.py`, `helpdesk/tests/test_stale_leads.py` (lead rule),
  `helpdesk/tests/test_project_status.py` (project status rule).

## After deploy

- **Teams**: Settings → Chat & Teams (HD Chat Settings) → enabled, platform Microsoft Teams,
  and the TBO Copilot bot on (HDS Copilot Settings → Teams bot) with its *Escalation channel*
  picked. Every Teams message comes from the bot (Microsoft Teams Workflows were removed in
  Phase 38 release B). Someone the bot can't reach (no personal chat with it; see *Who the bot
  can't reach* on the same page) gets digests and pings by email when *Email people who can't
  be reached in chat* is on. People are matched by their user email.
- **Working hours and days**: the default SLA policy's hours, HD Work Settings' weekly off
  and Saturdays off, and the business holidays (synced from the CRM site when Settings → CRM
  → Holidays and leave is on, which also brings approved leave).
- **Follow-ups**: digest times, the ladder days, the support department (and its heads in
  Settings → Departments), whether to email customers, and auto-close in General.
