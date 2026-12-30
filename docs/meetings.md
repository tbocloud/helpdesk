# Meetings

The team's meetings on one page (`/meetings`, **Meetings → All meetings**): what is on today,
what is coming, and what was held with its minutes of meeting (MOM). Meetings about a ticket
or a task are scheduled from it (Teams, [ticket-agent-page.md](ticket-agent-page.md)); this
page shows those too.

## The page

`desk/src/pages/meetings/Meetings.vue`, API `helpdesk.api.meetings.get_meeting_board`.

- **Cards** (`StatTile`, pressed narrows the list to its meetings; pressing the card that
  is on keeps it on: it used to fall back to every meeting, which read as Today showing the
  wrong meetings and its count flickering, 2026-12-23):
  - **Approvals** (first, amber, only while some wait or it is on): meetings waiting for
    my approval (`approvals`; "Approvals in the sidebar" below). An approver whose company
    role doesn't open Meetings (or who is in the Content team) gets this card alone.
  - **All meetings**: every meeting, whatever its date or status (`all`).
  - **No MOM**: meetings held, running, or past their start time, not cancelled, that have
    no minutes yet (`no_mom`, `_without_minutes`). The card turns red while there are any,
    and each such meeting carries a red **No MOM** badge in the list and in its details
    (`needs_minutes`).
  - **Today**: today's meetings, whatever their status but cancelled.
  - **Upcoming**: scheduled from tomorrow.
  - **Previous**: every meeting before today but the cancelled, started or not
    (`previous`), so past meetings no one started are not lost between the cards.
  - **Completed**: started and stopped.
  Each counts with the filters below applied. On a phone they sit three a row, compact. A
  card or filter changed before the last answer came drops that answer (`board.abort()`), so
  an older list never lands over a newer one.
- **By type**: a small card for each meeting type (every type in use, and a turned-off one
  that still has meetings), counting its meetings in the card that is on (Today, Upcoming,
  Completed, or all) with the other filters (`type_counts`). Pressing one sets the Type
  filter; pressing it again clears it. Picking a type doesn't change the other type cards.
- **Download all MOMs** (Meetings Admin): every MOM the list holds with the card and filters
  that are on, in one PDF, a meeting to a page ("Minutes of meeting" below).
- **Filters**: search (subject or client), client (the clients of my meetings), type, from / to
  date, and the order: date latest or soonest first, client, or type (meetings without one go
  last). Every card reads latest first until the order is changed (the API's own default,
  `get_meeting_board(sort=…)`, stays soonest first; the page asks for `date_desc`). Project
  leads, managers and Meetings Admins (`sees_every_meeting`) switch Mine / Team. On a phone the filters fold
  behind **Filters (n)**.
- **Times** read on the 12-hour clock everywhere a meeting is shown or told about: 3:30 PM,
  not 15:30 (`TIME` in `meetingBoard.ts`; `TIME` / `DATE_TIME` in `hd_meeting.py`). A
  meeting's notes and emails say its date and time, start to end (`when_label`: "Wed 23 Dec
  2026, 3:00 PM – 3:30 PM").
- **The list**, 50 at a time (**Show more**): grouped by day (today marked), or by client or
  type when sorted that way. Each meeting is a card of its own, with a stripe on its left in
  its status's colour (brand scheduled, info in progress, success completed, gray cancelled),
  always beside the status in words. It shows its date and time (every row, not only the day
  heading), the meeting's name, type (and branch), client, organizer, **the time taken**
  (`MeetingTimeTaken.vue`, below), **Awaiting approval · name** while its approver hasn't
  answered,
  the people, **No MOM** in red when its minutes are missing, **Awaiting approval (n)** while
  requests are unanswered, the status (or **Approval needed** for a request I haven't
  answered) and its one next step: **Start**, **Create / Edit MOM**, **View MOM** and
  download, **Approve or reject** or **Join**. The
  row opens the meeting.
- **A meeting** (`components/meetings/MeetingDetailDialog.vue`, `get_meeting`): when, type,
  client, organizer, the meeting it follows and its follow-ups (each opens), the agenda, and the
  people with **Assigned** / **Requested** and a requested person's answer (and, for whoever
  writes the minutes, a **Can view MOM** box under each person not in the meeting, below). Its
  actions follow its status: Start, Create / Edit MOM, Stop, View MOM, Download, Approve /
  Reject, Approve / Reject as admin ("Meeting requests" below), Delete (only
  before it starts), Cancel meeting (until it is completed; "Deleting or cancelling a meeting"
  below), **Schedule follow-up**. `?meeting=<name>` opens it, so a reminder or
  a shared link lands on the meeting (`work_reminders.helpdesk_path`).

## Meeting types (`pages/meetings/MeetingTypes.vue`)

Agent Managers and System Managers add, edit and **delete** types (HD Meeting Type, through
`get_meeting_types` / `save_meeting_type`; role permissions decide who may). Each type may
have an **Approver** and **Branches** (`HD Meeting Type Branch`: branch, approver), the
departments under it (e.g. Internal meeting: DM department, ERP department), each with its own
approver. Branch names are trimmed and unique (case aside); an approver needs an active
account. The list shows a type's branches and approvers. A type
no meeting uses is deleted after a confirm; one that meetings use is kept (`on_trash` refuses
it, as each meeting keeps its type), and the confirm offers **Turn it off** instead, so it
can't be picked for new meetings. Agents only read them.

## Approval by the type's approver

A team meeting of a type with an approver, or with branches, needs that approval before it
can start (`HD Meeting Type.approval_route`: with branches, the meeting's **Branch** is
required, one of the type's, and its approver approves; without, the type's approver, if any).
On HD Meeting: `branch`, `approver`, `approval_status` (Pending / Approved / Rejected; empty
when none is needed), `approval_by`, `approval_on`.

- **Asked** (`require_approval`, `ask_approval`): on scheduling, the approver (the branch's,
  or the type's) gets a note in TBO Support (and on their phone), "… asks you to approve a
  meeting on Wed 23 Dec 2026, 4:00 PM – 4:30 PM: …", which opens the meeting where they
  approve or reject it, and an **Outlook meeting request** (below). An approver who scheduled
  it themselves approves it at once. The people invited are told as usual, after the
  approver (see "The approver's email" below).
- **The Outlook request** (`send_approval_request`, `teams_meetings.create_approval_event`):
  when Teams meetings are set up (HD Meeting Settings; the same Graph app and its
  Calendars.ReadWrite, nothing new to grant), the approver gets "Approval needed: <subject>"
  as an Outlook meeting request for the meeting's own time, from the organizer mailbox
  (`organizer_mailbox` of whoever scheduled it: the shared mailbox, or their own). It lands in
  their Outlook inbox and calendar with the meeting's details and **Open in TBO Support**;
  it asks for no reply and keeps their time free, since they answer in TBO Support. Its ID
  is kept (`approval_event_id`, hidden). It is withdrawn (Outlook tells them and clears it,
  `withdraw_approval_request`) once it no longer stands: answered either way, moved or
  rerouted (a new one follows), no longer needing approval, cancelled or deleted. Outlook
  not set up, or refusing (logged as "Meeting approval request not sent to Outlook"): the
  email goes instead, as before. A failed withdrawal is logged and never stops the change.
- **The approver's email** (`send_email`, `APPROVAL_MAIL_PRIORITY`; only without Outlook,
  above): every mail of a
  request is queued and sent right after the save, in the order it was made. The approval
  request used to be made last, after every invitation, so on a meeting with a few people it
  was the mail that hit the mail server's limits: the live site sends through Resend
  (smtp.resend.com), which refuses mail past its per-second rate and its daily quota ("550
  You have reached your daily email sending quota", seen on live). A refused mail is tried
  again three times by the queue (about every 4 minutes), with everything else queued, and
  then left as Error, so the approver had the note in TBO Support and no email. Now the
  approver is asked **before** the people are invited, so theirs is the first mail out, and
  at priority 10 (the others 1), so a retry reaches it first. If the daily quota is used up,
  no mail goes out at all until it resets: the plan's limit is then the fix, not the code
  (Email Queue on the site shows "daily email sending quota" in the error).
- **Seen**: the approver sees the meeting (`can_view_meeting`, `visible_meetings`, the
  permission query) among their own; its row reads **Approval needed** with **Approve or
  reject**, and the details show the approval panel. Everyone else sees **Awaiting approval ·
  name** and, in the details, the approver and where it stands ("Approved by …, date").
- **Approvals in the sidebar**: every meeting approver (a meeting type's or branch's
  approver, the type not turned off, or the approver of a meeting still waiting:
  `is_meeting_approver`) has **Approvals** under Work → My work, even with nothing waiting,
  with the count of meetings waiting for their approval (Pending, still Scheduled,
  `approvals_waiting`) as its badge (`get_nav_counts` → `meeting_approver`,
  `meeting_approvals`; the item is `approversOnly`). It used to show only while something
  waited, and only to people whose company role ticked All meetings, so approvers couldn't
  find it (2026-12-30). Approving is their duty, so no company-role tick or department
  wall hides it: the router opens the Meetings page on `?view=approvals` for anyone, and
  the server lists only meetings waiting for them. It opens the page on the **Approvals**
  card (the board's `approvals` view), shown first among the cards while it has any; each
  row there has **Approve or reject**. The count refreshes as I move between pages.
- **Start waits** while it is Pending (`_can_start`, `HD Meeting.start`: "Waiting for … to
  approve the meeting").
- **Answer** (`answer_approval(meeting, response, reason)`): the approver, or a Meetings Admin
  for them ("as Meetings Admin"; the approver gets a note). **Approve** lets it start; the
  organizer gets a note and an email. **Reject** needs a reason and cancels the meeting (in
  Outlook too, for a Teams one), its reason "Rejected by …: …"; the organizer and everyone in
  it hear why.
- **Changed** (`update_team_meeting`): a new time, type or branch asks the approver again (the
  new one, if it changed) and the meeting waits once more; other changes keep the approval.
- Meetings about a ticket or task have no type and need no approval. Meetings scheduled
  before approvers came have none (`approval_status` empty).

## Scheduling (`schedule_team_meeting`)

`components/meetings/TeamMeetingDialog.vue`. Purpose, meeting type (one in use), date, start
and end, all required. A new meeting opens on today with its start **and** end at the time
it is opened, for the organizer to set by hand (moving the start or picking a type then
moves the end along, as before); Schedule waits until the end is after the start. **No past time**: a meeting starts today or later, never on a past date or at an
hour already gone (`_not_in_the_past`, "A meeting can't be scheduled in the past"). The date
picker starts at today and the form says so before Schedule; the server checks it too.
`PAST_GRACE` (15 minutes, the same in the form) lets a start a few minutes back through, as the
form opens on the current minute and takes a moment to fill in. A meeting already held can't be
recorded afterwards. The end must come after the start, and the length be a real meeting's. The times are read in
the country picked under them ("Country times" below).
Meetings about a ticket or task (`schedule_meeting`, `ScheduleMeetingDialog.vue`, "Later")
follow the same rule. Then:

- **Project** (required, `HD Meeting.project`, `_check_meeting_project`): the project the
  meeting is for. Its timesheets and the tasks from its minutes go there; without one they
  read as "No project". The list (`get_meeting_projects`) is the projects the organizer can
  see **or is a member of** (`may_use_project`: someone whose role leaves Projects out still
  meets about the projects they work on), open ones only; a meeting being changed keeps its
  own project even once it closed. Schedule waits for one, and the server refuses a meeting
  without ("Pick the project the meeting is for"), a closed project, or one the organizer
  can neither see nor is in. Editing without a project keeps the meeting's own; a meeting
  scheduled before projects were asked for must pick one when it is next edited. A
  follow-up starts with the earlier meeting's project. The details show it. A meeting about
  a task takes the task's project; one about a ticket has none.
- **Client**: a customer (HD Customer), a lead from the hub's copy of the ERP's leads
  ([lead-mirror.md](lead-mirror.md); read from the copy, never the ERP, so it works while the
  copy no longer syncs), or another client: **+ Add new client** (always at the foot of
  the list; type the name, then **Add "…" as a new client**). A client added that way is
  only a name on the meeting (`HD Meeting.client`, no customer record, nothing to the ERP)
  and is offered to everyone from then on under **Other clients** (`search_clients` →
  `others`: the names on meetings with no customer or lead, the spelling first used, a
  name a customer has left to the customer). Agent Managers and
  System Managers see every lead; others the leads of their ERP scope once a sync has given
  it, else the leads they own or are assigned to. `HD Meeting.client` keeps the name shown and sorted on; `customer`
  or `lead` the link.
- **Follows meeting**: an earlier meeting, not cancelled, of mine (anyone's for project leads,
  managers and Meetings Admins). Picking one fills the agenda with its action items, one a line ("• action
  (responsible, by deadline)", `parent_agenda`); a typed agenda is never replaced. Without a
  follow-up, or when the earlier meeting has no action items, the agenda must be written. The
  server fills it the same way when left empty.
- **People**: active employees free then, as before; each picked person is **Assign** (in the
  meeting) or **Request** (asked: they approve or reject; "Meeting requests" below). Assigned people get "… assigned you
  to a meeting" and requested people "… requested you to attend a meeting"; each an email
  (`email_attendees(role=…)`) and a note in the panel. Someone both assigned and requested is
  assigned.
- **Meeting link** (optional): a Google Meet, Zoom or other link to join, kept in
  `HD Meeting.join_url` (`meeting_link`, must start with http:// or https://). The invitation,
  request, change and reminder emails carry it as "Join the meeting", the reminder note says
  "Join: …", and the meeting's details show **Join**. Hidden when **Add a Teams link** is
  ticked: a Teams meeting's link is the one Outlook makes.

## Country times (2026-12-30)

People in other countries are told a meeting in their own time (`helpdesk/country_time.py`,
`components/meetings/countryTime.ts`).

- **Stored** as before: `starts_on` and `ends_on` are the site's time, so the busy check, the
  reminders and Outlook work as they did. The form turns the picked country's time into the
  site's before it is sent (`toSite`).
- **Country time** in both forms (a team meeting, and **Schedule for later** on a ticket or
  task): whose clock the date and times are read off, the organizer's own at first. Kept on
  `HD Meeting.time_zone`, so Edit opens in it. When it isn't the organizer's clock, the form
  says their own time under it. The list (`get_country_times`) is Frappe's countries; one with
  several time zones is there once for each: "United States (New York)".
- **Each person's country**: under the people picked, with the meeting's time there. It starts
  as the time zone of their profile (Settings → Preferences); another picked there is for this
  meeting only (`HD Meeting Attendee.time_zone`; empty: their profile's). The site's time zone
  is used for whoever has none.
- **Notifications** (`HD Meeting.notify`, `send_email`, `by_time_zone`): every note, email and
  reminder (invited, requested, approval, moved, changed, removed, cancelled, deleted, before
  it starts, not stopped) says the time in the reader's own country, with the country's name
  when it could be taken for another: "Wed 30 Dec 2026, 1:30 PM – 2:00 PM (United Arab Emirates
  time)". Where everyone's clock is the site's, they read as before. A message that says a time
  is therefore a function of the time zone. The minute they go out doesn't change.
- **Teams invitations** are Outlook's, which shows each person their own time.
- **Shown** in the reader's own time on the Meetings page, a meeting's details and the ticket's
  or task's panel. The details give each person's time and country when they differ. The day
  cards (Today, Upcoming), the Calendar, the MOM's PDF and the note on a ticket or task stay
  on the site's time.

## Editing (`update_team_meeting`)

**Edit** in a meeting's details, and the pencil on its row: the organizer (or a manager or
Meetings Admin) changes a team meeting until it starts, in the same form, filled from the meeting (it keeps
its length; a Teams meeting keeps its link, so the Teams box is not offered). The same checks
as scheduling apply, but the meeting doesn't make its own people busy. The past-time rule
applies only when the start moves: a meeting late to start can still change its details or its
end, keeping its start, but can't be moved to another time already gone. A meeting about a ticket
or task is changed from it.

- People added are told they were assigned or requested, as when scheduling; a person whose
  role changed too. A requested person who stays requested keeps their answer, and everyone
  who stays keeps **Can view MOM**.
- People removed are told they were removed (a note and an email).
- Everyone else hears "moved the meeting to …" when the time changes, or "changed the
  meeting" when the subject, type, agenda, client or meeting link does. A Teams meeting keeps
  its Teams link (`is_teams` in the details), so its form has no Meeting link field. Moving it resets the reminders.
- A Teams meeting is changed in Outlook too (`teams_meetings.update_event`), which emails the
  attendees itself.

## Busy and free (`people_in_meetings`)

A person is busy in a meeting that overlaps, or comes within 10 minutes of, the time asked for:
its assigned people, the requested ones once they accept, and whoever scheduled it. A meeting
**in progress** keeps its people busy past its end until it is stopped (but not for a time that
hasn't come yet: it will have stopped by then). Completing or cancelling a meeting frees them
at once. Accepting a request that now clashes is refused.

## Who may do what

| Who | Sees the meeting | Edits, cancels, starts, stops | Deletes (before it starts) | Writes the MOM, says who views it | Views and downloads the MOM |
| --- | --- | --- | --- | --- | --- |
| Whoever scheduled it (`scheduled_by`) | yes | yes | yes | yes | yes |
| **Meetings Admin** (role) | every meeting | every meeting | every meeting | every meeting | every meeting |
| Agent Manager / System Manager | every meeting | every meeting | no | no | no |
| Project lead (`can_see_overview`) | every meeting | no | no | no | no |
| A person in it (assigned, or requested and approved) | yes | no | no | no | yes |
| A requested person not (yet) in it | yes | no | no | no | when let in (**Can view MOM**) |

- **Meetings Admin** (`MEETINGS_ADMIN_ROLE`, `is_meetings_admin`) is created on migrate
  (`meetings.ensure_role`, from `setup.after_migrate`) and given from the user's Roles; the
  person must be an agent, as for all of Meetings. They see every meeting (`sees_every_meeting`:
  the board's Team switch, HD Meeting's permission hooks) and do all the organizer does
  (`can_change_meeting`, `can_write_minutes`, `can_delete_meeting`). The Meetings page opens
  on **Team** for them (`is_meetings_admin` in `auth.get_user`, the store's
  `isMeetingsAdmin`), and the Calendar's Team view shows them every meeting, with their own
  tasks and leave (everyone's stay for project leads and managers); the Calendar opens on Team
  for them too. They also approve or reject for a requested person who hasn't answered
  ("Meeting requests" below). Meeting types stay with
  Agent Managers and System Managers.
- Managers still don't see the minutes: those are given by the role or by the organizer.

## Deleting or cancelling a meeting

What its details offer follows its status (`can_delete` and `can_cancel` on each row and in
`get_meeting`):

| Status | Delete | Cancel meeting |
| --- | --- | --- |
| Scheduled (not started) | whoever scheduled it, a Meetings Admin | whoever may change it |
| In Progress | a Meetings Admin | whoever may change it |
| Completed or Cancelled | a Meetings Admin | no |

- **Delete** (`delete_meeting`, `components/meetings/DeleteMeetingDialog.vue`, after a
  confirm): the meeting is removed for good. Whoever scheduled it deletes it before it starts;
  a Meetings Admin deletes any meeting, in any status (to clear test meetings, or ones held
  by mistake). A meeting still to happen or under way is told about: a Teams meeting is
  cancelled in Outlook first (Outlook tells its people), the others are emailed "Meeting
  deleted", and the staff of its ticket or task get a note. A completed or cancelled one goes
  quietly: nobody is emailed. Either way a meeting about a ticket or task gets a note there,
  its minutes of meeting (HD Meeting Minutes) are deleted with it, and the tasks given from
  their action items stay (their "Open the meeting" link then opens nothing). Its Timesheets
  are cancelled (drafts deleted) and their logs no longer point at it (a link, even from a
  cancelled Timesheet, would stop the delete); their title still names it. The notes about
  the meeting itself (invitations, reminders) are removed, as they would open nothing, and a
  follow-up of it keeps its agenda but no longer follows it. Agent Managers cancel but don't
  delete.
- **Cancel meeting** (`cancel_meeting`, `CancelMeetingDialog.vue`, a reason required): before
  it starts or while it runs (a meeting broken off part way); it stays, Cancelled, and its
  people are free again. A completed meeting isn't cancelled (a Meetings Admin may delete it).
  The ticket or task panel (`MeetingsCard.vue`) and the Calendar offer Cancel by the same rule
  (`can_cancel_meeting`); Delete is on the Meetings page.

## Meeting requests (approve or reject)

A **requested** person is asked, not assigned: they **Approve** or **Reject** in the
meeting's details (`respond_to_meeting`; stored as Accepted / Declined on
`HD Meeting Attendee.response`, the words Outlook uses). The organizer gets a note.

- **Start waits for every answer.** While any requested person has neither approved nor
  rejected (`is_unanswered`, Tentative from Outlook included), the meeting can't start: Start
  is hidden (`_can_start`), `HD Meeting.start` refuses ("Waiting for … to approve or reject
  the meeting"), the details say who it waits for (`waiting_for`) and the board row shows
  **Awaiting approval (n)**.
- **A Meetings Admin can answer for them** (`respond_as_admin(meeting, email, response)`):
  in the details, each requested person still waiting has **Approve as admin** and **Reject
  as admin** (`can_answer_for_others`, while it is scheduled). Only for someone who hasn't
  answered; approving still needs them free then. The person and the organizer get a note.
  It is kept on the row (`HD Meeting Attendee.answered_by_admin`), and the person's status
  reads **Approved as admin** / **Rejected as admin**; their own answer reads **Approved** /
  **Rejected** (and clears the flag, from TBO Support or Outlook).
- Once everyone has answered, Start shows as before.

## Running a meeting (organizer only)

Only whoever scheduled it, an Agent Manager / System Manager or a Meetings Admin
(`can_change_meeting`; the minutes are below):

- **Start** (`start_meeting`): from 15 minutes before its time, once every request is
  answered and its approver has approved it (above); Scheduled → In Progress, `started_at`. It can still be started after its end (someone forgot).
- **Create MOM** while it runs, or after (`components/meetings/MinutesDialog.vue`). Saving asks
  **Is the meeting completed?**: yes stops it.
- **Stop** (`stop_meeting`): In Progress → Completed, `completed_at`.
- **Time taken** (`hd_meeting.timing`, `MeetingTimeTaken.vue`): while it runs, a clock since
  `started_at`, ticking each second on its own badge; once completed, how long it took. The
  **extra time** is what it ran beyond its planned length (end − start as scheduled), shown in
  red ("12 min extra"); a meeting started late but held for its length took none. The details
  show when it was held and its planned length; the MOM prints it (below).
- **Timesheets** (`HDMeeting.log_timesheets`, on Stop, and when a meeting held in Teams but
  never started here is completed from its transcript, `meeting_ai_minutes.draft_one`): each
  person in the meeting gets a submitted Timesheet, "Meeting: <subject>", with one time log
  from `started_at` for the time it ran to `completed_at`, so its extra time is in. The people
  are the TBO staff attending (assigned, and requested who accepted; not clients, not the
  requested who declined) and whoever scheduled it (`staff_users(attending_only=True)`). The
  log carries `meeting` (Timesheet Detail, a link), the meeting's project (else that of the
  task it is about) and its task, the description "Meeting, 3:00 PM – 3:45 PM: 45 min (planned 30 min, 15 min
  extra)", and is **not billable** (a meeting doesn't use up a customer's support hours).
  The Timesheet's employee is the person's Employee, if they have one (logged without one
  otherwise), and its owner is them, as reports and permissions take it. Each person once:
  one already logged for the meeting is skipped. A meeting stopped within a minute logs
  nothing. One person's Timesheet failing is logged ("Meeting timesheet not created for …")
  and doesn't stop the meeting or the others; one that won't submit stays a draft.

## A lead's discovery checklist

A meeting with a lead (`HD Meeting.lead`) offers its organizer **Checklist** in its details,
and **Start** opens it while the lead's checklists aren't complete, at this meeting's number
with the lead (`lead_meeting_no`, `lead_checklist_complete` in `get_meeting`), so each
meeting's part is filled in as it goes ([lead-checklists.md](lead-checklists.md)).

## Minutes of meeting

`HD Meeting Minutes`, named after its meeting (one each): agenda, attendees (name,
designation, organisation), discussion points (discussion, outcome), action items (action,
responsible, deadline), next meeting.

A Teams meeting can record itself and have its MOM drafted by AI from the transcript, in
English, for the organizer to check and save: [meeting-ai-minutes.md](meeting-ai-minutes.md).

- **Who writes them** (`can_write_minutes`): whoever scheduled the meeting, and Meetings
  Admins; not the people in it and not managers. They write them once the meeting has started
  (`save_minutes`); anyone else gets "Only the person who scheduled this meeting or a Meetings
  Admin can write its minutes."
- **Who views them** (`can_see_minutes`): those who write them, everyone in the meeting
  (assigned, or requested and approved: `is_attending`), and anyone else invited they let in. They view them (`get_minutes`, read-only for the let-in: `can_edit` false) and
  download them (`download_minutes`); anyone else gets "The person who scheduled this meeting
  hasn't let you view its minutes."
- **Letting people in** (`set_minutes_access(meeting, emails)`): in a meeting's details, whoever
  writes the minutes ticks **Can view MOM** under each person not in the meeting (a request
  waiting or rejected; the people in it show **Sees the MOM**), at any
  time: before the meeting, while it runs, after it, even before the minutes exist; unticking
  takes it back. Each tick saves at once. `emails` is the full list let in; anyone not in the
  meeting is refused. It is kept on the person's row (`HD Meeting Attendee.can_view_minutes`),
  written straight to the database so the meeting's own checks and emails don't run. Someone
  newly let in gets a note in TBO Support ("… let you view the minutes of the meeting on …").
  Editing the meeting keeps it for whoever stays.
- The board and a meeting's details offer **Create / Edit MOM** to whoever writes them
  (`can_write_minutes`), **View MOM** and **Download** to whoever views them
  (`can_see_minutes` on each row). A lead's **Checklist** follows `can_write_minutes`. A
  follow-up takes the earlier meeting's action items as its agenda (`parent_agenda`) when its
  organizer may view the earlier minutes.

- **The draft** starts with the meeting's agenda and its people (the organizer first, then the
  assigned and the accepted), our organisation (the brand name), and each person's designation
  from the last minutes that listed them. Client-side people are added by hand.
- **Responsible** suggests the attendees as "Name, Designation", as printed.
- **Each action item** is a card: Action, Responsible, Deadline, then **Project** (required)
  and **Estimate** (optional, hours and minutes, kept in hours: `EstimateInput`). The project
  list is the writer's open projects, those they see or are in (`get_meeting_projects`), plus
  an item's own project if it has closed since; a new item starts in the meeting's project,
  else that of the task it is about (`default_project` from `get_minutes`,
  `meeting_tasks.task_project`). Saving refuses an item with no project, or one the writer can
  neither see nor is in (`_check_action_projects`, `may_use_project`), and a negative
  estimate. Minutes written before this have no project on their items: saving them again
  asks for one (the meeting's task's project is filled in where there is one).
- **The PDF** (`download_minutes`, `templates/meeting_minutes_pdf.html`, through
  `utils.send_report_pdf`, a page per meeting from `_minutes_page`): A4 on the site's default
  Letter Head, or the brand logo and name on a teal band; title, the meeting's name, client /
  meeting / type (and branch) / organised by / date / scheduled time / when it was held and
  how long it took / the **extra time** in red when it ran over,
  then 1. Attendees, 2. Agenda, 3. Discussion points, 4. Action items (next-to-each-other items
  for the same person and deadline share a row, one bullet each, `action_groups`), the next
  meeting ("Date and time to be confirmed" when blank) and the request to send corrections
  within 2 working days. Named `MOM_<client>_<dd-Mon-yyyy>.pdf`. **View MOM** opens it in the
  browser; where wkhtmltopdf is missing (a laptop) the same page opens ready to print.
- **Download all MOMs** (`download_all_minutes`, Meetings Admin only): the meetings the board
  lists with the same card, filters, order and Mine / Team (`_board_criteria`,
  `_board_order`) that have minutes, in one PDF, each meeting from a new page
  (`new-page`), named `MOM_<n>_meetings_<dd-Mon-yyyy>.pdf`; the footer's dates run from the
  earliest meeting to the latest. At most 200 (`MAX_MINUTES_EXPORT`): more asks to narrow the
  filters; none says "None of these meetings has minutes yet."
- **How it looks** (2026-11-30, laid out after TBO's own `MOM_Green_Bio_Products` minutes): the
  Letter Head's header across the top (9mm from the page edges) and the content set 7.5mm in
  from it; the title in dark navy capitals, the meeting's name in orange-red under it; the
  facts table at 56% width with a tinted label column; every table headed in the letterhead's
  teal (`#177892`) with white bold text, every other row tinted (`#ecf3f6`), the attendee
  number in teal; the Letter Head's footer image on every page with **Page N** centred under
  it. Without a Letter Head footer the page foot keeps the brand line and "Page N of M". On
  wkhtmltopdf the margins come from `download_minutes` (9mm sides, 44mm foot for the footer
  image); printed from the browser the footer is pinned to the foot of every page and a
  repeating table footer keeps the text clear of it. Frappe's Letter Head gives its image a
  fixed pixel width, which the template overrides to the full width.
- **The Letter Head** on a site: Letter Head with *Image* as the header and footer source and
  **Default** ticked. On crmhelpdesk (2026-11-30) it is "TBO Letterhead", from
  `/files/tbo-letterhead-header.png` and `/files/tbo-letterhead-footer.png`; being the site's
  default, Frappe's own print formats use it too.

## Action items become tasks (`helpdesk/meeting_tasks.py`)

When the organizer saves the minutes (`save_minutes`), each action item whose **Responsible**
names TBO staff becomes a **task in TBO Support** for that person:

- **Who**: the name before the comma ("Arun P S, Sales Head" -> "Arun P S"), matched without
  regard to case against the meeting's staff (organizer, invited people) first, then every
  active employee (HD Agent with an enabled account). A name two people share, a client-side
  person ("Client") or a name that matches nobody gets no task.
- **The task**: the action as its subject (140 characters at most), due on the action's
  deadline, its description saying which meeting it came from with a link; in the item's
  **project**, with the item's **estimate** (`Task.custom_estimated_hours`, 0 when none). Assigned to the person (a ToDo, so it is
  in their My Work and board); the organizer owns it and sees it too.
- **They are told at once**: one email (`now`) listing their actions from the meeting (each
  with its deadline, project and estimate) with a link to each task, and a note per task in TBO Support and on their phones (Assignment, no
  chat). Frappe's own "assigned a new task" email is not sent (the ToDo is inserted directly),
  so it is one email, not two. The organizer naming themself gets the task, no email.
- **Saving again** keeps each item's task (same action, same person): no second task or
  email; a changed deadline, project or estimate changes the task while it is open
  (`_update_task`). An item whose person
  changes gets a new task for the new person; the old task stays with whoever had it.
- **Not given a task**: a Sales Employee (nobody gives them tasks) and a task in a department
  their team keeps out of (the item's project's); they are still emailed their actions.
- Each action item keeps `project`, `estimated_hours`, `responsible_user` and `task` (HD
  Meeting Action Item); the minutes
  form shows "Task TASK-…" under an item that has one, and saving says how many were given.

## Needs your attention (`helpdesk/meeting_attention.py`)

The sidebar's **Needs your attention** card (and Home's strip, `FollowUpStrip.vue`) counts,
next to the follow-ups, what the person's meetings ask of them now
(`get_nav_counts` / `get_home` → `follow_ups.meetings`):

- **Meeting requests to answer**: requested, not yet accepted or declined, not over.
- **Meetings today**: theirs (organised, assigned, or accepted) still to come or under way
  today: the reminder.
- **Meetings to close** (organizer, in red): ended in the last 7 days but never stopped.
- **Minutes to write** (organizer): completed in the last 7 days with no minutes.

The meetings line opens the Meetings page; **Review now** goes to My Work when follow-ups
wait, else to Meetings. The count adds both. A Sales Employee, who has no follow-ups to
see, gets the card with their meetings only. It refreshes on every page change.

## Reminders (`hd_meeting.send_reminders`, every minute)

- **Before**: `HD Meeting Settings.reminder_minutes` (default 15) before a scheduled meeting,
  the assigned and accepted staff get a note in TBO Support and on their phones (TBO Smart,
  when Mobile push is on) and an email with the meeting's details and its link (Teams or typed in); the
  organizer gets the same, their own. Any meeting, not only Teams ones. Not by chat: the
  email is the meeting's own (`chat_or_email=False`).
- **On time, never late**: the job is set for every minute, but the scheduler only runs every
  `scheduler_tick_interval` (4 minutes on Frappe Cloud), so a meeting is reminded of on the
  last run before it is `reminder_minutes` away (the window is `reminder_minutes` plus the
  tick): with 15 minutes and a 4-minute tick, 15 to 19 minutes before.
- **At the start**: the organizer is emailed that it is due, to press Start.
- **Not stopped**: once its end passes while it is still scheduled or in progress, the organizer
  is emailed once (still running: press Stop; never started: start it or cancel it). Meetings
  that ended more than a day ago are left alone.

**Emails go at once.** Every meeting email (invitation, request, change, cancellation,
reminder) is sent as the change is saved (`HDMeeting.send_email`, `frappe.sendmail(now=True)`),
not when the email queue next runs, which on Frappe Cloud is up to 4 minutes later. The notes
that go with them (invited, requested, removed, cancelled, accepted / declined) are in TBO
Support and pushed to phones too.

Each is sent once (`reminder_sent`, `organizer_reminder_sent`, `start_reminder_sent`,
`overrun_reminder_sent`); a meeting moved in Outlook is reminded of again.

Each flag is written straight to the database **before** its reminder goes out (`_remind`), and
the meeting is not saved, so its own checks (a meeting it follows that was cancelled since, a
client deleted since) can't stop a reminder. Each reminder is sent on its own savepoint: one that
fails is logged as "Meeting reminder failed" against the meeting and is not tried again, so nobody
gets the same email every run and the other meetings are still reminded.

"Follows meeting" (`validate_parent`) is checked only when it is picked or changed: a follow-up
whose earlier meeting was cancelled afterwards can still be started, stopped, moved or cancelled.

## Tests

`helpdesk/tests/test_meeting_board.py` (assign or request, client, follow-ups, start and stop,
busy and free, minutes and the PDF, who views the minutes and the Meetings Admin, the
organizer's reminders, the board, action items as tasks in their project);
`test_meeting_approvals.py` (a type's approver and branches, asking, approving, rejecting,
answering as admin, asking again on a new time, the types page, time taken and extra time,
every MOM in one PDF); `test_meeting_timesheets.py` (who is logged, the hours with extra
time, once each, on a task, cancelled on delete; the meeting's required project, taken by its
timesheets and minutes); `test_team_meetings.py` and `test_teams_meetings.py` for scheduling
and Teams.
