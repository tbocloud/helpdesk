# Workspace pages: Overview, In progress, Scoreboard, Team, Project status, Summaries, Projects, My Work, Timesheets

Pages for the people who run projects (what's late, who is doing what, what each customer was
told) and for everyone doing the work (their projects, what to do next, the hours logged). They follow [ui-guidelines.md](ui-guidelines.md): neutral tiles, colour only
where it means something (always with an icon or text), and only figures the server computes.
No invented trends ("+12% vs last week") and no activity feed.

Shared building blocks, in `desk/src/components/`:

- **`StatTile`**: the one stat tile. Static, a link (`to`, shows a chevron) or a toggle
  (`pressed`, a button with `aria-pressed`). `loading` shows a skeleton. The icon sits in a
  circle: soft-tinted by `iconTone` only when that carries meaning (done success, overdue
  danger, time info; [ui-guidelines.md](ui-guidelines.md) §8), neutral gray otherwise.
  `valueTone` colours the number the same way; `delta`, `deltaText` and `deltaTone` add a
  change line with an up/down arrow; `compact` tightens it for a strip above a list (an
  inline icon, no circle). Used by Overview, Team, the By project view, Performance, the
  tickets view tabs ([tickets-and-calendar-pages.md](tickets-and-calendar-pages.md)), and
  the customer report and the customer and contact pages ([customer-pages.md](customer-pages.md)).
- **`DirectoryList`**: the Customers and Contacts list (link rows, bulk delete, paging and
  every state), with `useDirectory()` keeping search and sort in the URL
  ([customer-pages.md](customer-pages.md)).
- **`SectionCard`**: the one titled card (optional icon and count, title, description,
  header actions slot, "See all" link). Used by Home, Overview and Team.
- **Segmented controls**: frappe-ui `TabButtons` everywhere a page switches view, period or
  status filter (Scoreboard, Team, Timesheets, My Work, My tasks, Projects, Performance,
  content plans); `theme.css` fills the checked option in brand. Counts go in its `suffix`
  slot. Wrap it in `overflow-x-auto` where it may be wider than a phone.
- **`TaskyState`**: the one empty, error and no-access message (icon, title, message, actions).
- **`TaskyBadge`**: the one small status badge (label, tone, icon).
- **`tone.ts`**: the one `Tone` type (`neutral`, `info`, `warning`, `success`, `danger`) and
  its class maps: `INK` (text), `TRACK` and `FILL` (meters and bars), `TONE_CLASSES` (badges).

**People in pickers and filters**: only those who still work here, so never a disabled account or
a deactivated agent. A list the server builds goes through `only_active(rows, keep, key)`
(`helpdesk/utils.py`; `keep` holds the person already picked). `Link` and the list filters search
through `helpdesk.api.agent.search_users` and `search_agents` (`PEOPLE_SEARCH` in `filter.ts`).
Reports still count the work of someone who left (the CEO report never names them). Two
exceptions: Settings → Agents, which reactivates people, and the handover's "Person", whose
work may need handing over after they leave.

A failed call's message comes from `errorText(error, fallback)` in `desk/src/utils.ts`.

## Sidebar

Two levels, a **rail** and a **panel** (`AppSidebar.vue` holds them; `NavRail.vue`,
`NavPanel.vue`, the nav data in `navigation.ts`, the role rules and the active-page logic
in `useNavigation.ts`, state in `stores/sidebar.ts`).

- **Rail** (3.5rem, always visible on desktop, dark in both themes): the panel's collapse
  button, one icon per area, Notifications, Settings and the avatar with the account menu at the bottom. Icons are
  neutral and lighten on hover (contrast 9:1 idle, 10:1 hovered, both on the dark rail); the
  selected area is filled with `brand` (3.3:1 against the rail) and carries a marker on the
  rail's edge, which also marks the area holding the open page while another is selected.
  Tooltips carry the labels: they open with no delay on hover and on keyboard focus, and
  the button has its own `aria-label`, so the tooltip never has to be reached.
- **Panel** (15rem): a compact workspace card (logo, "Team Back Office", the person's
  department), Search (opens the command palette, Ctrl/Cmd+K), the selected area's name as a
  heading, its groups under small uppercase headings, then the follow-ups strip, the
  onboarding/permission banners and "Help & docs". Only the items list scrolls: the card,
  Search and the area name stay at the top, the strip and Help & docs at the bottom.
  The help / getting-started panel never opens by itself: only from Help & docs, the
  getting-started banner or Ctrl/Cmd+H.
  The current page is tinted `brand-soft` with `aria-current="page"`. Raising a ticket is
  on the Tickets page (there is no separate help card).
- **Command palette** (`components/command-palette/CP.vue`, Search or Ctrl/Cmd+K; not for
  salespeople or on phones). As you type it filters, in this order:
  - **Pages**: the sidebar's own pages (`areas` from `useNavigation`, passed in by
    `AppSidebar.vue`), so it only offers pages the person's sidebar shows; matched on the
    page or area name. With nothing typed it lists them all.
  - **Projects** and **Tasks**: from 2 characters, `helpdesk.tasky.api.search_work` (250 ms
    debounce) matches title or ID through `frappe.get_list`, so permissions and department
    walls apply; newest change first, 8 of each. A project opens its dashboard
    (`TaskyProject`), a task opens its details on My Work (`?task=`). An answer for an older
    query is never shown under a newer one.
  - **Search tickets for "…"**: from 2 characters, to ticket workers only; opens the
    full-text search page (`SearchAgent`).
  - `#<id>` instead shows only "Go to ticket #<id>". While tasks load it says so; with
    nothing found it says "Nothing matches".
- **Collapsed panel** (`NavPanelCollapsed.vue`, 3.5rem): the rail's top button (Collapse /
  Expand menu) folds the panel to an icon-only column instead of hiding it, so the pages
  stay one click away. It shows Search (opens the command palette), the selected area's
  items as icons in the same order (groups split by a thin rule), the follow-ups bell with
  its count and Help & docs. The current page is tinted `brand-soft` with
  `aria-current="page"`; names show in a tooltip with no delay on hover and focus, and each
  icon also has an `aria-label`. A count (My Work, Tickets) is a small badge on the icon and
  is part of the label. A tree (Saved views) shows its icon and **opens a small menu beside
  it** with the saved views (keyboard and Esc work; the menu is frappe-ui's Dropdown) rather
  than expanding the panel, so the person keeps their place and the page does not shift. The
  width animates (200 ms, none under `prefers-reduced-motion`). The choice is remembered per
  person (`nav_panel_open:<user>`) and changes only when the button is pressed; picking
  another area on the rail swaps the icons and leaves the column folded. The mobile drawer
  always shows the full panel.
- **Areas**, mapped from the old menu (every item keeps the role rule it had; an area with
  no page a person can use never shows):

  | Area | Items |
  | --- | --- |
  | Home | Home, Stand-up, Scoreboard |
  | Work | My work: My Work (count), Board, In progress, Calendar, Timesheets. Projects: Projects, Project status, Templates. Team: Overview, Team, Adoption |
  | Support | Tickets (count), Saved views (a tree), Knowledge base |
  | Sales | Today's calls, Leads, Add a lead, My leads, Commission. Team: Overview, Business |
  | Content | Content, Performance |
  | People | Customers, Contacts |
  | Reports | Summaries, Customer report, Support hours |

  The customer portal has one area, Support (Tickets, Knowledge base). The project's own
  Commission is a project tab, not a sidebar page, so it stays in its project; the Sales
  Commission is the Leads page's tab. Saved replies have no page of their own (they live in
  Settings), so Support has no item for them.
- **Sales items are tabs of the Leads page** (`?view=today|all|overview|business|commission`),
  shown by the page's own rules (`useNavigation.ts`, from the CRM options): Today's calls only
  where a department hands out call batches; Overview for everyone who is not a BD; Business
  only where the CRM site allows it; Commission for everyone with Leads (a BD sees their own).
  A BD with call batches sees Today's calls in place of Leads (their other tabs sit on that
  page), and the Sales Employee allow list is unchanged. The Leads page drops the tab from the
  URL when it is the one it opens on, so the active item is worked out from that default.
- **Tree:** Saved views (the pinned ticket views) fold open to a tree with a guide line and
  a dot per view; each view keeps its options menu. Its chevron is `aria-expanded`.
- **Deep links:** the area and item for the open page are selected on every navigation, and
  detail pages (a ticket, a project tab, a lead) keep their list page highlighted (`also` in
  `navigation.ts`). On a desktop, choosing another rail icon opens that area's first page, so
  a click always changes the screen (with the panel folded to icons, swapping only the links
  looked like nothing happened). On a phone the drawer lists the area's pages instead, and only
  an area with a single page goes straight to it. The rail icon of the area already open only
  shows its pages.
- **Never collapses by itself.** The panel closes only when the person presses the button at
  the top of the rail (aria-expanded), not on navigation, on pointer leave or when the window
  is resized on desktop. It defaults to open; picking a rail icon leaves it open or folded as it was.
  Trees stay as the person left them and one opening never closes another. The choice is kept
  per person in localStorage (`nav_panel_open:<user>`, `nav_trees:<user>`); `useStorage`
  falls back to memory when storage is blocked.
- **Mobile:** the hamburger opens a drawer with the rail and the panel side by side; it
  closes when a page is picked (the only place the menu closes itself). There is no bottom
  navigation, so nothing is duplicated.
- **Roles:** Sales Employees get no Search (as before) and see only their sales pages; the
  content team, DM and ERP employees see the same items as before, regrouped.

## Who sees which tasks

Inside a project, people who run it see every task; everyone else sees only their own.
One rule on the server, `task_query` (lists) and `task_has_permission` (a task opened
directly) in `helpdesk/tasky/permissions.py`, so every page that lists tasks through
`frappe.get_list` follows it: the project Dashboard, Checklist, Board, Timeline, Overdue
and Recurring tabs, My board, My Work, My tasks, the Overview, Team, the work Calendar,
Home, the project cards' stats, the timesheet task pickers and task details.

| Who | Sees in a project |
| --- | --- |
| System Managers, Agent Managers | Every task of every project |
| The project's owner, its members with the Project Manager project role, its lead | Every task of that project (`can_manage_project`) |
| Its members with the Project Coordinator project role | Every task of that project, and they run its tasks (`can_coordinate_project`, see [What a Project Coordinator may do](#what-a-project-coordinator-may-do)) |
| A Project Manager (role) who is on the project's team | Every task of that project, but no manager powers |
| Digital Marketing Head | Every task of content calendar projects and of Digital projects, on the team or not, and they run those tasks as a coordinator does (`heads_project`); also every task given to a DM Employee in any other project, to read only |
| DM Coordinators | Every task of content calendar projects and of Digital projects |
| Everyone else (developers, functional consultants, content people) | Only their own tasks: assigned to them, given out by them (they assigned it to someone), or created by them, assigned or not |

`sees_all_tasks(project)` answers these rows, down to DM Coordinators, for one project, and
`get_project_detail` returns it as `sees_all_tasks`. "Assigned to" and "given out by" come
from the task's ToDos (`allocated_to`, `assigned_by`), matched exactly: a LIKE on `_assign`
would read `_` in a user ID as a wildcard. A finished assignment (Closed ToDo) still counts,
so people keep seeing the tasks they completed; a withdrawn one (Cancelled) doesn't.

**A finished task's ToDos close.** When a task becomes Completed or Cancelled,
`Task.close_assignments` sets its open ToDos to Closed; when it goes back to an open status,
`Task.reopen_assignments` opens the latest closed ToDo of each current assignee who has no
open one. Closed, not Cancelled, so the assigner (`get_assigners`) and visibility still read
them. The status is written straight to the ToDo table rather than through Frappe's
`assign_to`, because Frappe rebuilds `_assign` from the open ToDos: `_assign` keeps naming
who did the task, which the Scoreboard, the Team page and Capacity read. The patch
`close_finished_task_todos` closed the ToDos of tasks finished before this. Every count of
someone's work still filters on the task's status (sidebar My tasks, Home, Capacity,
follow-ups, In progress, Team, Scoreboard); what changes is Frappe's own ToDo list and
anything reading open ToDos, such as who gets the daily plan (`follow_ups.open_work_owners`).
The ticket list's "Assigned to" filter counts a task's closed assignments as tasks do
everywhere else. The
department walls ([departments.md](departments.md)) apply on top of every row except admins,
and so does the content team rule: outside the content team, a content post's tasks are only
seen when they're the person's own, whatever the row
([content-calendar.md](content-calendar.md#who-sees-the-content-calendar)).

**Exact "assigned to" everywhere.** Every list of someone's tasks or tickets matches the
assignment through ToDos, never a LIKE (or JSON_SEARCH) on `_assign`: My tasks
(`get_my_tasks`), the sidebar Board (`get_kanban_tasks` without a project), My Work and its
Completed tab, the Overview's assignee filter, the work Calendar, the sidebar counts
(`helpdesk.api.sidebar.get_nav_counts`), the projects a member sees through an assigned task
(`project_query`, `has_assigned_task`), the agent home's ticket lists and analytics (`analytics_utils`), the ticket permission query (agents see tickets assigned to them), the analytics dashboard's
agent filter, the Ticket Analytics and Ticket Summary reports, and the ticket list's "Assigned
to" filter (`handle_assigned_to_filter` in `helpdesk/api/doc.py`, which turns `_assign like
%user%` into a name filter). The one rule is `assigned_names_query(doctype, user, finished)` in
`helpdesk/utils.py` (a subquery for `frappe.qb`; `assigned_to_filter` turns it into a
`frappe.get_list` name filter with one ToDo query, since `get_list` can't take a subquery;
`_assigned_tasks_subquery` in `permissions.py` is the same rule in SQL for the permission query
conditions). Tasks count finished (Closed) assignments; open-ticket lists and counts don't
(`finished=False`, what `_assign` holds), since resolving a ticket closes its ToDos and a
reopened ticket may go to someone else, and the same holds for the dashboard and the reports; only My Work's Completed tab counts them.

- **What a member sees of the project**: the project itself stays visible (members, lead,
  files). On the task tabs a line under the tab bar says they see their own tasks
  (`ProjectNav`, when `sees_all_tasks` is false). The Dashboard's tiles, phases and
  milestones count only their tasks and its progress reads "Your progress"; the Team list
  hides its per-person open-task counts, which would be partial.
- **Recurring tab**: members see the schedules assigned to them or that they set up
  ([recurring-tasks.md](recurring-tasks.md)).
- **Deliberate exceptions**: "Waiting on" shows the blocking task's ID and subject even when
  the viewer can't open it, so they know what they wait for. A ticket's Linked work lists
  the tasks raised from that ticket to whoever can read the ticket. The content calendar
  shows each post's team and how far each person's part is (`get_team_task_status`); the
  tasks themselves follow the rule.

## What a Project Coordinator may do

A member whose project role (`Project User.custom_role`) is **Project Coordinator** runs that
project's tasks, without managing the project. One rule, `can_coordinate_project(project)` in
`helpdesk/tasky/permissions.py` (its managers and lead, plus its coordinators), backs the
server checks; `get_project_detail` returns it as `can_coordinate`, and the board, checklist,
task details, Edit task and the project dashboard show the task controls on it. The role
counts only on the project where the person holds it.

**The Digital Marketing Head has the same powers in every Digital and content calendar
project** of their companies without being on its team (2026-12-17: the head follows the
whole team's tasks and gives them out). `is_project_coordinator` and
`get_coordinated_projects` include them. One power more than a coordinator's: they may give
a task to someone outside the team, which adds that person to it (`can_bring_in_people`,
sent as `can_bring_in_people` by `get_project_detail`). The stand-up's team view reads only
listed coordinators (`get_coordinator_memberships`), so it isn't widened by this.

**Overview and Team for the head:** `can_see_team` (`helpdesk/api/work.py`, `canSeeTeam` in
the store) opens the Overview, the Team page with its projects and capacity, and a team
member's My Work. It is apart from `can_see_overview` on purpose: that one also opens
everyone's meetings, the team's timesheets and the tickets' SLA. The Team page lists only
the DM Employees and DM Coordinators (and the head), never anyone else: not the rest of a
Digital project's team, and not ERP people, even when the head also holds an admin role
(Agent Manager, System Manager), leads or manages other projects, or manages a company
(2026-12-18). Picking a project shows that project's DM people. `_team_members` narrows it, so
Capacity and opening a team member's My Work follow the same list (an admin head may still
open anyone's My Work by link).

| Action | Coordinator | Where it's checked |
| --- | --- | --- |
| See every task of the project | Yes | `sees_all_tasks`, `task_query` |
| Create tasks and assign them to the team | Yes | `add_task` (`can_add_tasks`) |
| Reassign, hand over any task | Yes, to people on the team | `update_task`, `hand_over_task` (`_get_own_task`) |
| Edit a task, move it between phases | Yes | `update_task` (`_check_can_edit`) |
| Change due dates (recorded as slips), key, milestone, dependency; AI due dates | Yes | `update_task_plan`, `estimate_undated_tasks` |
| Put on hold, resume, move on the board | Yes | write permission (`task_has_permission`) |
| Approve or send back a review; their own "done" skips review | Yes | `approve_task`, `send_back_task`, `Task.route_completion_to_review` |
| Approvals on Home, Plan and Approve on My Work | Yes | `_approvals` (`get_coordinated_projects`), `_items` |
| Give a task to someone outside the team (adds them to it) | No | `_check_can_bring_in` |
| Edit the project, its team, roles or lead | No | `update_project`, `set_project_lead`, `rotate_project_lead` (`is_project_owner`) |
| Delete tasks | No | `task_has_permission` |
| Recurring schedules, Sign-off, Generate checklist | No | `can_manage_project`, project write permission |
| Invoicing | No | admins only (`helpdesk/api/invoices.py`) |
| Move a task to another project | Only one they assigned, as anyone may | `can_move_task`, also on a plain form save (`Task.check_project_move`) |

**A task needs a due date or an estimate.** Every task a person creates needs at least one of
the two, so it can be planned (with only an estimate the AI dates it, `task_estimates`): New task
(`add_task`), Create task on a ticket (`create_task_from_ticket`; an approved customization
estimate fills both in, and its dialog starts from them), Ask for help (`request_help`), a
stand-up blocker's task (`create_task_from_blocker`), a repeat issue's root-cause task
(`create_root_cause_task`) and the app's quick add (`mobile.quick_add_task`). The server refuses
one with neither (*Give the task a due date or an estimate.*, `tasky.require_due_or_estimate`);
each form has an Estimate (`EstimateInput.vue`) next to the date, marks both labels with the red * of a required field (`RequiredMark.vue`, read out as *a due date or an estimate is required*; not the browser's required check, since either one is enough), says so under them while both
are empty, and keeps Create disabled until one is set (`taskMeta.hasDueOrEstimate`). Tasks the
hub makes itself (content posts, recurring tasks, proposal plans, GitHub, sign-off
clarifications) set their own dates.

## Overview (`/overview`)

`desk/src/pages/work/Overview.vue`; API `helpdesk.api.work.get_overview(project, customer,
assignee, department)`. Project managers and project leads only.

- **KPI row**: Active work, Unassigned, At risk, On hold open their list below the dashboard;
  Open projects links to Projects and People busy to Team (with the project and customer
  filters). The list scrolls into view when it's off screen.
- **Buckets** (server): `overdue`, `at_risk`, `due_soon`, `key`, `review`, `waiting_on_task`,
  `on_hold`, plus `unassigned` (open work with no assignee) and `all` (every open task and
  ticket, overdue first). `counts` has each bucket's size.
- **`open_projects`**: open projects the user may read under the filters (the task filters
  already carry project, customer and department). With an assignee filter, only the open
  projects that person has open tasks in.
- **`people_busy`**: distinct assignees of the open work under the filters.
- Each bucket shows up once on the page: the KPI row, the Work status column (Overdue, Waiting
  for review, Waiting on task) or the tiles beside Action required (Due soon, Key).
- **Due soon / Key** tiles say "N open · M in progress"; in progress is a task with status
  Working, open is the rest, so the two add up to the tile's count. Worked out in the browser
  from the bucket's items.
- The bucket and filters live in the URL (`bucket`, `project`, `customer`, `assignee`,
  `department`).
- **Live**: reloads on Task `list_update`, debounced, as In progress does (see there).
- **Follow-ups** (System Managers and Agent Managers): escalated (L2+), breached and overdue
  counts, the escalated items, the oldest overdue tasks and who has the most open escalations
  (`FollowUpControl.vue`, see [follow-ups.md](follow-ups.md#where-escalation-shows)).

## In progress (`/in-progress`)

`desk/src/pages/work/InProgress.vue` (route `InProgress`); API
`helpdesk.api.in_progress.get_in_progress(group_by, department, customer, person,
only_overdue, hide_on_hold)`. One answer to "what is being worked on right now, across every
project and the content calendar?". In the sidebar after Overview, for everyone (the Content
Team too); Home's Your day "In progress" part links here.

- **What's in it**: tasks that have started and aren't finished, status Working, Pending
  Review or On Hold (`IN_PROGRESS_STATUSES`); not Open ones, which nobody has started. And
  content posts in production, status Drafting, Design, Internal Review, Manager Approved, Client
  Review, Changes Requested or Approved (`PRODUCTION_STATUSES`); not Idea (not started), Scheduled
  (ready to go out), Published or Cancelled.
- **Who sees what** (all on the server): tasks come through `frappe.get_list`, so
  [the #94 rule](#who-sees-which-tasks) decides: admins see every project, a project's
  managers, lead and coordinators (and Project Managers on its team, the DM leads for Digital
  and content projects) see its tasks, everyone else only their own; the department walls and
  the content team rule apply on top. Posts come through `frappe.get_list` on HD Content Post,
  so only the content team gets any ([content-calendar.md](content-calendar.md#who-sees-the-content-calendar));
  outside the content leads (`_is_content_lead`: Project Managers, DM Coordinators, the Digital
  Marketing Head, admins) only the posts the viewer is on or created, even where the post
  permission would show a client's every post. `scope` is `"team"` for people who run some
  work beyond their own (admins, project managers, leads, coordinators, the DM leads) and
  `"own"` otherwise; it only changes the page's wording and hides the Person filter.
- **Lanes** (`group_by`): by project (the default: one lane per project, its customer under the
  name, plus one "Content calendar" lane for the posts), by person (a task shared by two
  people sits in both their lanes; a post sits with whoever has its pending part, and posts
  waiting on a reviewer or the client go to the "Content calendar" lane), by department (the
  project's department, "No department" for none; posts in the Digital lane). Lanes with the
  most overdue and missed work come first, then the biggest.
- **Lane counts**: in progress (Working), in review, on hold, overdue, escalated; for posts in
  production, missed and "not approved, live soon". Shown as badges with icons, only when
  above zero.
- **Task rows** (`WorkItemRow` with `opens`): subject, key star, escalation badge, project and
  ID, assignee (avatar and name; on phones the name moves into the second line), status or the
  hold reason with `HoldNote`, the due label (red when overdue, the hub's `is_task_overdue`),
  the [status age](#status-age) ("In progress 9d"), and the timer from the server's fields
  (`taskTimer`): "Tracking 2h 01m" or "Paused 1h 24m", refreshed every 30 seconds. Clicking opens `TaskDetailDialog` in place (`mine` when the
  viewer is an assignee), so every step the viewer may take is there.
- **Post rows** (`components/InProgressPostRow.vue`): title, "Not approved yet" when it goes
  live within 2 days unapproved (`REMINDER_WINDOW_HOURS`, the board's rule), customer, platform
  icons (`ChannelIcon`), format, who has the pending part and which part, the stage
  (`StatusPill`, which adds Missed) and when it goes live ("Missed · 11 Oct" in red once its
  time has passed). Clicking opens `PostDialog` in place.
- **Pending part** (`_pending_parts`): the parts the post's stage waits on, the same people
  `NEXT_PERSON` notifies: the writer in Drafting, the designer and video editor in Design, all
  three in Changes Requested, the marketer once Approved. A part whose task is done (by
  `task_for_role`, as the board reads it) no longer waits, except in Changes Requested, which
  reopens the work. Internal Review, Manager Approved and Client Review wait on no one's
  part: `waiting_on` says "Internal review", "Sending to the client" or "Client approval".
- **Summary line**: "4 in progress · 1 in review · 1 overdue · 1 escalated · 4 content posts in
  production · 1 on hold" (the posts part only for the content team). It counts the view under
  department, customer and person, before the two switches, so hiding held work still says how
  much is on hold.
- **Filters** (in the URL): `group` (`person`, `department`; project is the default and left
  out), `department`, `customer`, `person`, `overdue=1` (only overdue or escalated tasks, and
  missed posts) and `hold=hide`. A department other than Digital leaves the posts out, since the
  content calendar is the Digital team's. The person filter matches tasks through ToDos
  (`assigned_to_filter`) and posts by everyone on them.
- **Compact**: a lane shows 6 rows, then "Show all N".
- **Live**: the page reloads when a task changes, through Frappe's `list_update` for Task
  (`useListUpdate("Task", …)` in `desk/src/composables/realtime.ts`, which joins the
  `doctype:Task` room). Frappe already sends it on every Task save (status, hold, complete,
  approve); changes made without a save send it from `helpdesk.tasky.api.notify_task_list`:
  the timer (`start_timer`, `stop_timer`) and assignments (the ToDo `on_update` hook,
  `notify_task_assignment`). It goes out once per request after the commit, carries only the
  task's name, and reaches only sockets allowed to read Task. The page waits 1.5 seconds
  after the last event (at most 10 seconds under a steady stream); an event that arrives
  while a load is running reloads once more when it ends, since that answer may predate the
  change, and nothing reloads after the page is left. It still loads again when the window regains focus (in case the socket was
  down), and on Refresh. Content posts send nothing, so they still refresh only that way.
- **Performance**: one call; tasks capped at 1000 and posts at 500 (`truncated` says so and the
  page asks to filter). Project names, customers and departments, assignee and pending people's
  names, holders' names, open dependencies, the posts' teams and their role tasks each come
  from one query for the whole list, never per row.
- **States**: skeleton lanes on first load; an error with Retry; "Nothing in progress" or
  "Nothing matches these filters" with Clear filters.
- The TBO Smart app gets the same answer from `helpdesk.api.mobile.get_in_progress`
  ([tbo-smart-api.md](tbo-smart-api.md#manager-views)).
- Shared with the Overview: `scoped_task_filters` in `helpdesk/api/work.py` (the status,
  project, customer, assignee and department filters on tasks).
- Tests: `helpdesk/tests/test_in_progress.py`.

## Scoreboard (`/team-dashboard`)

`desk/src/pages/work/TeamDashboard.vue`; API `helpdesk.api.team_dashboard.get_team_dashboard`.
Who finished what in a period (today to this year), on-time rates, hours, overdue work, and the
champion per department and for the whole team, with an AI analysis, open to every agent. Its
comparisons ("↑ 3 vs last week") are computed by the server from the same records for the
previous period up to the same point, not invented. Everything else is in
[team-dashboard.md](team-dashboard.md).

## Team (`/team`)

`desk/src/pages/work/Team.vue`; API `helpdesk.api.work.get_team_workload(project, customer)`
for By person, `get_project_portfolio` for By project (`components/ProjectPortfolio.vue`),
`helpdesk.api.capacity.get_capacity` for Capacity (`components/CapacityPlanner.vue`, see
[Capacity](#capacity-teamviewcapacity)).

- **By person / By project / Capacity** switch, kept in the URL as `view` (`project`,
  `capacity`; By person is the default and left out).
- **Summary tiles**: People, Working now and Free (with their share of the team), Overdue and
  Waiting review (with how many people), Done this week (the last 7 days). A tile narrows the
  people table to those it counts; the narrowing is `show` in the URL.
- **People table**: person, current in-progress task (+N more), open work chips (open, review,
  on hold, overdue, estimated hours), due this week (next 7 days), done this week, tickets
  (with SLA breached), next due task and date. Sort select (`sort` in the URL): most overdue
  first (the server's order), most open work, most due this week, next due date, name.
- **On leave**: someone on approved leave today has an "On leave until Wed 14 Oct" (or "Half
  day today") badge under their name. A whole day of leave means they aren't Free: the
  server's `on_leave` per person and `totals.free` agree with the badge and the Free tile. The
  badge text comes from
  `composables/onLeave.ts` (`helpdesk.api.calendar.get_on_leave`, loaded once a day, so an app left open overnight asks again),
  which the assignee pickers use too: the task dialogs' and teammate pickers show it in place
  of the email, and the ticket's assignee list shows it next to the name and warns when such a
  person is assigned.
- **A row opens the person's work** (`/my-work?user=...`), which leads and managers may open for
  people on their projects. The table no longer expands inline, so the API no longer sends each
  person's task list.
- Below `xl` each row becomes a card with labelled values.

### Capacity (`/team?view=capacity`)

Planning, not time tracking: "can we take this on, and who has room?" It never shows the
hours someone spent, only how much open work is planned against the time they have. API
`helpdesk.api.capacity.get_capacity(weeks, department, project)`; project managers and project
leads only (`can_see_overview`), over the same people as By person (`_team_members`: everyone
for admins, else the people on the projects they manage or lead). A lead can't filter to a
project they don't run (it returns no one).

- **Window**: 1, 2 or 4 calendar weeks (`weeks`, 2 by default), from today to the Sunday of
  the last week. When this week has no working day left (a Sunday, or a Saturday off), it
  starts next Monday.
- **Available hours** per working day are HD Work Settings' `dev_hours_per_day` (focused
  hours, 6 by default; `hours_per_day()` in `api/customization.py`). Working days skip the
  weekly off, the Saturdays off rule (`work_calendar.py`) and the holidays in the default
  SLA's holiday list (including those synced from the CRM site). Approved leave (HD Leave,
  synced from the CRM site, see
  [tbo-crm-integration.md](tbo-crm-integration.md#approved-leave)) takes a day's hours off
  what the person has, a half day half (`work_calendar.leave_fractions`). Leave for the whole
  window reads "On leave" instead of "No working days"; part of it adds "N day(s) on leave"
  (info tone, palm-tree icon); each day carries its `leave`.
- **Planned hours** come from open tasks assigned to the person with status Open, Working,
  Overdue or Waiting on Task (On Hold and Pending Review wait on someone else). Each task's
  remaining hours = `custom_estimated_hours` (else the standard estimate from
  `task_estimates.fallback_estimate`, marked "~" and counted in a note) minus the hours
  already logged on it in draft or submitted timesheets, floored at 0. A task shared by
  several people is split evenly between them.
- **Load-spreading rule** (`task_allocation`): the remaining hours spread evenly over the
  working days from the task's start (today, or its planned start if later) to its due date.
  Only the share that falls in the window counts, so a task due in six weeks takes its
  proportional bite now. An overdue task is owed in full from the first working day on, a
  full day's hours at a time. A task with no due date gets one from the standard estimate's
  working days, as a new task would. A due date on a day off puts it all on the next working
  day.
- **Flags** (`load_flag`): Overloaded above 100% of the available hours, Busy from 80% to
  100%, Available under 80%; each a badge with an icon and text. A week or day with no working
  time says "No working days".
- **Tiles**: Team load (planned of available hours), then Overloaded, Busy and Available
  people; a flag tile narrows the list (`load` in the URL).
- **People**: name (opens their My Work, `?user=`), flag, a meter and "planned / available h"
  per week (neutral fill, red with an icon only when over), the window's total. Sort
  (`sort`): most loaded first (the server's order), most free hours, name. Expanding a row
  (`components/CapacityDetail.vue`) shows a bar per working day, hours by project and the
  biggest tasks. Work on projects the viewer doesn't run counts toward the person's load but
  shows only as hours under "Other projects", without task names.
- **Who's free next week** (or this week with a 1-week window; "next week" goes by the
  server's `today`, not the browser's clock): people under 80% that week,
  most free hours first. Typing hours of new work (the "what if") lists who has that many free
  hours in the whole window, with their load before and after.
- **By department / By project**: the window's planned hours by the department of each task's
  project, and per project with how many people. In both, work on projects the viewer doesn't
  run is one "Other projects" row, so a lead never sees another project's department.
- **Filters** in the URL: `department` (that department's projects' people) and `project`
  (shared with By person). With a filter, a person's load is still all their planned work,
  since their time is one pool.

## Project status (`/project-status`)

The coordinator's weekly status table, in the hub: one row per open project with the written
stage, who it waits on and a few lines, beside the facts computed from its tasks, with an AI
split for a spoken or pasted update, history and a PDF. Linked from the Team and Projects
headers; members see their own projects. Full spec: [project-status-report.md](project-status-report.md).

## Summaries (`/work-summaries`)

`desk/src/pages/work/WorkSummaries.vue`; API `helpdesk.api.work_summary.get_summaries(customer,
week, kind, limit)` returns `{summaries, can_generate}`.

- **Filters** in the URL: `customer`, `week` (the Monday of a week: summaries whose period ends
  in it; the last 12 weeks are offered) and `kind` (`ai` or `plain`).
- **Grouped by period**, newest first. Each row: customer, kind badge, the week in numbers
  (tickets opened and resolved, tasks done, overdue in red with an icon), generated date. The
  numbers come from the summary's stored stats (`highlights`); a summary without stats shows
  "No figures" rather than zeros.
- **Duplicates explained**: one customer can have several summaries, from the Monday run and
  from "Generate summary" (which covers the 7 days up to that day). The period group tells them
  apart, and when the same customer and period was generated again, the older row is marked
  "Older version".
- **Generate summary** (primary action) only shows when `can_generate`: Agent Managers, or
  project managers of at least one customer's project (the same rule `generate_summary`
  enforces per customer).
- **Held tasks** (`helpdesk/work_summary.py`, `task_stats`): each held task in the stats
  carries its reason, its note (`hold_note`) and who put it on hold (`hold_by`, as a name from
  one User query for the list, `hold_by_names`), so the AI and the plain summary's Risks line
  ("On hold since … (Other: note): task (project). Put on hold by …") say what would unblock it.

## Projects (`/projects`)

`desk/src/pages/tasky/Projects.vue`, one `components/ProjectCard.vue` per project; APIs
`helpdesk.tasky.api.get_projects` and, per project, `get_project_dashboard` (task stats built
from the tasks the viewer can see, so a plain member's card counts their own tasks).

- **Header**: "New project" (project managers) is the page's one primary action; Refresh.
- **Recent**: a row of links to the projects the user opened last (up to 8, newest first),
  above the summary tiles; hidden until they open one, and left out if it fails to load. See
  [Recent projects](#recent-projects).
- **Summary tiles**, over open projects under the department filter: Open projects; Overdue
  tasks (summed from the cards' stats, with how many projects have any, or how many projects'
  stats didn't load); Ending in 14 days (open projects whose end date is today to 14 days out,
  with how many more are past their end date). Overdue tasks and Ending in 14 days are toggles
  that narrow the cards to what they count and switch to the Open tab.
- **Filters**: status tabs (Open, Completed, Cancelled, All), search, department chips (see
  [departments.md](departments.md)). Counts on tabs and chips follow the other filters.
- **URL**: `status` (Open is the default and left out), `department` (`__none__` for No
  department), `q`, `show` (`overdue` or `ending`).
- **Back keeps the place**: the page is kept alive (`<keep-alive include="Projects">` in
  `desk/src/roots/AgentRoot.vue`), so Back from a project's board, checklist or any page
  shows it at once with its cards, then refreshes everything in the background (what's on
  screen stays while it loads). The list scrolls inside a panel, which the router's own
  scroll restore doesn't cover, so `useScrollRestore` (`desk/src/composables/scrollRestore.ts`)
  keeps the panel's position per history entry (vue-router's `history.state.position` and
  the path on leaving) in the tab's `sessionStorage` (`hd-scroll:` keys; in memory too when
  storage is blocked) and puts it back only when coming back to that entry (its
  `history.state.forward` is set). A fresh visit (sidebar, link) starts at the top and takes
  that link's filters, even where it reuses a history position an older entry saved under.
  The background refresh can change the cards' heights, so the position is put back again
  once it's in, unless the person scrolled meanwhile (wheel, touch, key or pointer on the
  panel). The in-memory copy is read first, as it has the latest save even when storage
  refused it.
  While kept alive the page never writes its filters into another page's URL. If the page
  wasn't alive (a full reload, or the mobile and desktop layouts switched), Back puts the
  position back once the projects, recent row, departments and every card's stats are in,
  as the cards grow with their stats.
- **Card**: name (links to the project), customer and ID; status badge only when not Open;
  lead and dates, with "N days past end" in red (with an icon) or "Ends in N days" for open
  projects; one neutral progress bar (green once the project is Completed) with done/total
  and %, then overdue (red, with an icon), in progress, in review and on hold counts;
  collapsible phases. Footer: Open, Board and the files count on the left; New task (members
  who may add tasks) and a menu with Edit project (project owners) and Generate checklist
  (managers and leads) on the right. A card whose stats fail says so instead of hiding.
- **Empty states**: no projects yet (with New project for managers) vs nothing matching the
  filters (Show all projects).

### Project dashboard tiles (`/projects/:id`)

`desk/src/pages/tasky/PMDashboard.vue`; API `helpdesk.tasky.api.get_project_dashboard`.

- **Eight tiles** (the shared `StatTile`, each a link named "Show on hold tasks: 2" and so on;
  two columns on a phone, four from `sm`): Total tasks, Completed, In progress, Waiting
  review, Overdue, On hold, Rescheduled, Cancelled. Waiting review (info), Overdue (danger),
  On hold and Rescheduled (warning) are coloured only when above zero.
- **What each counts** is `DASHBOARD_STAT_RULES` in `helpdesk/tasky/api.py`, over the tasks the
  viewer can see: Completed, In progress (Working), Waiting review (Pending Review), On hold
  and Cancelled by status; Rescheduled is any task whose due date was ever moved later
  (`slip_count > 0`, whatever its status now); Overdue is `is_task_overdue` in
  `helpdesk/api/work.py`, the Overdue page's rule (past its due date, or due today and already
  worked past its estimate, and not Completed, Cancelled or On hold). The API returns the counts in `stats` and the
  task names behind each in `stat_tasks`, both built from the same rules, so a tile's number is
  always its list's length.
- **Where a tile goes**: Total tasks opens the Checklist unfiltered; Overdue opens the Overdue
  page; every other tile opens the Checklist with `?status=<key>` (`completed`, `in_progress`,
  `reviewing`, `on_hold`, `rescheduled`, `cancelled`). A tile at 0 still links, to the
  filtered empty state.
- **Checklist filter** (`desk/src/pages/tasky/Checklist.vue`): with a known `status` key it
  shows the dashboard's `stat_tasks` for that key instead of the collapsible phases. A bar
  reads "Showing: On hold · 2 tasks · Clear filter" (Clear removes `status` from the URL).
  Rows stay grouped by phase in the checklist's order, with No phase last, and phases with no
  match are left out. Nothing matching shows "No tasks match this filter" with Clear filter.
  An unknown key is ignored. The labels live in `CHECKLIST_FILTERS` in `taskMeta.ts`. The
  Checklist rather than the Board is the target because it lists every status (including
  Completed and Cancelled) and Rescheduled isn't a status column.

## My Work (`/my-work`)

`desk/src/pages/work/MyWork.vue`; API `helpdesk.api.work.get_my_work(user)`. `?user=` opens a
team member's work, for leads and managers of their projects (the Team page links here).

- **Layout**: the header bar shows the title, "N open · M due today" and the one primary
  action, **New task** (`NewTaskDialog`, which asks for the project; hidden on someone else's
  work), next to the person picker and refresh. On wide screens a right column holds
  **Working on now** (`components/WorkingNow.vue`: the first task in progress, its running
  stretch ticking from `get_timer`, **Pause** / **Resume** through `stop_timer` / `start_timer`
  (one running timer per person, the 8 h daily cap and work hours stay on the server) and
  **Complete**, which opens the same Complete step with hours and notes) and **This week**
  (done since Monday from Completed, tasks due this week, tasks whose due date has slipped).
  On phones Working on now comes first and This week after the list. Task rows
  (`WorkItemRow` with `card` and `checkable`) have a checkbox that opens the Complete step
  (the task stays open until it is done), a **KEY** tag (`components/KeyTag.vue`) and the
  deadline as a pill. There is no Group by: the groups below are the only grouping.
- **Groups**, in this order, each with its count, from `dueGroup()` in `workMeta.ts`: Overdue
  (past the due date or SLA), Today, This week (the next 7 days, as on the Team page), Later
  (further out, no date, or a ticket whose SLA is paused), On hold, In review. Held and
  in-review tasks leave the date groups because they wait on someone. Within a group the
  server's order stays: overdue, then key, then deadline.
- **Tabs** filter before grouping and stay in the URL as `tab`: All, Overdue, At risk, Key,
  Tasks, Tickets, [Assigned by me](#assigned-by-me) (`tab=assigned`), Completed (the last 30
  days, with hours).
- **Steps on a task** (`components/WorkItemActions.vue`, in `WorkItemRow`'s `actions` slot):
  one button for the next step (Approve when the viewer may sign it off; else Start an Open
  task; Complete a working one; Resume a held one) and a menu with Details, Complete (when
  Start is the button), Put on hold and Plan. Start and Approve run straight away; Complete,
  Put on hold, Resume and Plan load the whole task first (timer, hold note, dependency)
  through `TaskDetailDialog` with `action`, so Plan can't clear a dependency it didn't load.
  A task waiting on another can't be started or completed, as the server refuses both.
- **Plan** shows only when `can_plan`: `get_my_work` marks every task with whether the viewer
  manages its project (owner or lead). The Overview doesn't ask for it, so it doesn't pay for
  the per-project lookup.
- **Someone else's work**: a banner names whose work it is, says only they can start, complete
  or pause it, and links back to your own. Rows offer only Approve and Plan, and the detail
  dialog only the lead's and manager's steps.
- **Task details** (`desk/src/pages/tasky/components/TaskDetailDialog.vue`): the one task panel,
  shared with My Tasks (`/my-tasks`) and the Content Calendar's role boxes and Tasks view ([content-calendar.md](content-calendar.md#tasks-view)). Hold and dependency notices, status, priority, project,
  phase, assigned to, assigned by, due, estimate, timer (from `taskTimer` and
  `formatElapsed`: a running timer ticks every second while the dialog shows it, a paused one
  stays still; the ticker stops when the dialog closes or the timer stops), description,
  images, videos and documents ([task-attachments.md](task-attachments.md)), pull requests and
  meetings. Its
  actions follow `mine`: the assignee may edit, complete, hold or resume, ask for help and hand
  over; the project's manager, lead or coordinator may edit, plan, approve and send back, and also hold, resume and hand it over. "Move to
  project…" shows when the task says `can_move` (see [Moving a task](#moving-a-task-to-another-project)).
- **Rows** say "Assigned by Arun" next to the project when someone other than the assignee gave
  the task out, and **New** or **Reassigned** while the task hasn't been opened since it was
  given (see [New tasks](#new-tasks)). A task row's title opens the task details in place
  (`WorkItemRow` `opens`); a ticket row's title opens the ticket.
- **`?task=<name>`** opens that task's details on My Work, for anyone who may read the task;
  closing the dialog drops it from the URL. Notifications about a task link here
  (`helpdesk_path("Task", name)` in `helpdesk/work_reminders.py`).
- **Who may see another person's work** (`_work_owner` in `helpdesk/api/work.py`, shared by
  `get_my_work` and `get_assigned_by`): admins anyone's; people who see the overview (project
  managers and leads) the people on the projects they manage or lead; everyone else only their
  own. Anything else is a `PermissionError` from the server, not only a hidden control.

### Status age

How long a started task has sat in its current status, so a task "In progress" for weeks
stands out. `status_since` on every task item of `get_my_work`, `get_overview`,
`get_assigned_by` and `get_in_progress` (Working, Pending Review and On Hold tasks; `null`
otherwise), from `status_since()` in `helpdesk/api/work.py`:

1. On Hold: the task's `hold_since`.
2. Else the task's Version history: the latest change that moved `status` into its current
   value (`status_changed_on()`, one query for the whole list; the JSON is read in Python so a
   move *out of* the status never counts). Task has `track_changes`, so every save through the
   app writes one.
3. Else (no history row, e.g. set straight in the database) its `exp_start_date`, else its
   `creation`.

The Follow-ups "waiting for review" rule reads the same history through `status_changed_on()`
(keeping its own fallback, the task's last change).

`WorkItemRow` (`statusAge()` in `workMeta.ts`) shows it once, for every page that uses the row
(My Work, the Overview, In progress): a small neutral mono "9d" after the status badge, in
calendar days, with the tooltip "In progress since Wed 14 Oct" and the screen-reader text "In
progress for 9 days". Held tasks don't repeat it there: their due column already says how long
the hold has lasted.

### Assigned by me

The My Work tab for the person who hands work out: "which tasks did I give to whom, in which
projects, and where do they stand?". API `helpdesk.api.work.get_assigned_by(user)`:

- **What's in it**: open tasks (not Completed, Cancelled or Template) with an open ToDo whose
  `assigned_by` is the person and whose `allocated_to` is someone else (`given_out_query()`,
  shared with Home's "Given out" part). The task list goes through `frappe.get_list`, so the
  viewer only gets tasks they may read, and is capped at `LIST_LIMIT`. Each item is the usual
  work item (status, status age, due, risks, pull requests, `can_plan`, `can_approve`) plus
  `given_to`, the people the person gave it to; it skips `assigned_by`, which is the person on
  every row.
- **Whose**: the viewer's own by default. On someone else's My Work (`?user=`) the tab is
  "Assigned by them" and lists what that person gave out, under the same rule as the rest of
  the page ([who may see another person's work](#my-work-my-work)); managers and leads use the
  header's "Show work for…" picker for it, so there is no second person picker.
- **Layout**: one card per person the tasks went to, busiest first, with a count; a task given
  to two people sits in both. Rows are `WorkItemRow` with the assignee column (avatar and
  name) instead of "Assigned by", with Approve and Plan where the viewer may (`mine` false),
  opening the task details in place.
- **Filters**: Person and Project (frappe-ui `Select`, built from the results), with Clear
  filters; kept in the URL as `to` and `project` next to `tab`, and reset when the page
  switches to another person.
- **States**: a skeleton while loading; "Couldn't load the tasks given out" with Retry; "You
  haven't assigned any open tasks."; "Nothing matches these filters" with Clear filters. The
  tab's count is the number of tasks, before the filters.
- Tests: `helpdesk/tests/test_task_aging.py` (with the status age).

## Board (`/my-board`)

The sidebar's **Board** (after My Work, for everyone including the Content Team) is the project
board (`pages/tasky/Kanban.vue`, route `MyBoard`, no `projectId`) showing the current user's own
tasks from every project they're assigned in, by status: Open, In progress, In review, On hold,
Completed, Cancelled. `get_kanban_tasks()` without `project` returns tasks assigned to
the user (through `frappe.get_list`, so permissions and department walls apply), with finished
and cancelled ones only if changed in the last 30 days. Each card names its project.
Every column lists the newest-created task first, except Completed, which lists the last
finished first (`completed_on`, a date, so same-day ties go by last change); this ordering
applies to project boards too. Dragging,
the timer, hold/resume, complete, edit, ask for help and hand over work as on a project board,
each using the task's own project; project-level actions (Plan, Approve/Send back, Make
recurring) stay on the project's board.

**Move to** in a card's ••• menu (every board, `cardActions` in `Kanban.vue`) lists the other
columns, in the person's column order, and moves the card as dropping it there does
(`changeStatus`): On hold asks why, Completed and In review open the Complete dialog, a blocked
task is refused, and the timer pauses. It is there because a far column, such as Cancelled,
was hard to drag a card to. A completed card has no Move to, as it can't be dragged.

**Column order** is each person's own: dragging a column by its header moves it (a brand line
shows where it lands), and the grip button in the header does the same from the keyboard with
the left and right arrow keys. The order is kept in this browser per person
(`hd-board-columns:<user>` in `localStorage`) and applies to every board, the project boards
too; a status it doesn't list yet joins at its usual place at the end. Dragging a task still
moves it between columns. While a task or column is dragged near the board's left or right edge
(96px), the board scrolls that way, faster the closer it gets, so a column off screen (e.g.
Completed) is reached in one drag; it stops on drop, at the end of the drag or on leaving the board.

**New task** (header, the primary action) opens the same `NewTaskDialog` as a project, with a
**Project** picker first: `get_projects` cut to open projects where `can_add_tasks` is true (the
rule `add_task` checks), with a note when there are none. Picking a project loads its team,
open tasks (for Depends on) and the default assignee: the person themselves when they're on
that project's team, so the new task lands on their board, which reloads once it's created.
Changing the project cancels the previous project's loads, clears Depends on and an assignee
the person didn't pick, and drops a picked assignee the new project can't take (not on its
team, and the person can't bring them onto it). Phase
suggestions are only offered on a project's own board.

## Tasks: assigned by, created by, on hold, moving, the timer

### Assigned by and created by

Every task payload (`get_task_detail`, `get_kanban_tasks`, `get_my_tasks`, and the task items
of `get_my_work` and `get_overview`) carries `assigned_by` and `assigned_by_name`, added in
bulk by `add_assigners()` in `helpdesk/tasky/api.py` (a few queries per list, no per-task
lookups). The source is `get_assigners()` in `helpdesk/tasky/permissions.py`: the current
assignee's latest ToDo that wasn't cancelled (`assign_to` records `assigned_by`), else whoever
created the task. The UI (`assignedByName()` in `taskMeta.ts`) shows it as muted "Assigned by
…" text on board cards and My Work rows, as a row in the task details and in Edit task, and
hides it when the assignee took the task themselves.

Who created the task is kept apart from who gave it out: the same payloads carry `created_by`
and `created_by_name` (`get_creators()` in `helpdesk/tasky/permissions.py`, two queries per
list). That is the Task's `owner`, except for a content post's task, which names the post's
creator: the task is made by whoever saves the post with someone on the part, often a lead
assigning it later, who shows as "Assigned by" instead. `createdByName()` in `taskMeta.ts`
shows it as a "Created by" row in the task details and in Edit task, and as "Created by …"
before "Assigned by …" on board cards and My Work rows, where it is left out when the same
person did both. Editing the post later doesn't change either: the task isn't recreated.

### Estimate

A task's estimate is typed as **hours and minutes** (`EstimateInput.vue` in
`pages/tasky/components`), in New task, Edit task, the recurring task dialog and each template
task on Templates. It is stored in hours as before (`custom_estimated_hours`,
`HD Recurring Task.estimated_hours`, `HD Task Template Task.estimated_hours`): 1 h 30 min is
1.5 and 20 min is 0.333, so workload, overdue and timesheet sums are unchanged. Minutes over 59
carry into hours (90 min is 1 h 30 min). Once the timer passes the estimate the task is
overdue, whatever its due date (see [When a task is overdue](#when-a-task-is-overdue)). Task details and Edit task show it the same way
(`formatEstimate()` in `taskMeta.ts`: "1 h 30 min", "45 min", "2 h"). The content calendar's
per-role hours are still typed in hours.

### New tasks

Spec for the request "a newly assigned task must stand out from the ones people already had".
Code: `helpdesk/tasky/new_assignments.py`.

- **The notice.** Every assignment is a ToDo, so `notify_assignee` runs on ToDo
  `after_insert` (hooks.py) and catches every way a task is given out: New task, Edit task,
  checklists, recurring tasks, tasks from tickets and sign-offs, the desk. It sends one HD
  Notification of type **Assignment** (the bell, open tabs through `helpdesk:new-notification`,
  and phones when Mobile push is on), from the assigner, linking to `/my-work?task=<name>`, and,
  when HD Chat Settings is on, one Teams or Slack direct message
  (`HDNotification.queue_chat`). It sends no email: Frappe's own assignment notice already
  emails the person as their Notification Settings allow, and its link now opens the task in
  `/helpdesk` too (`extends/notification_log.py`). Assignment (not Reminder) keeps the bell's
  wording right and leaves the reminder email and its dedupe out of it.
- **Wording.** "Meera Iyer assigned you a new task: …"; "… reassigned a task to you: …" when it
  was taken off someone else; "… assigned you … again" when the person had it before.
- **No notice** when someone assigns themselves, for the automation user, Administrator and
  Guest, for a disabled account, and for callers that tell the person in their own words
  (they run inside `told_by_caller()`): handing over ("handed you a task"), asking for help
  ("needs your help"), content posts ("New content task", or the plan's summary), stand-up help
  ("asked you to help") and a sign-off's clarification task (the sign-off notice). A checklist
  made from a template sends one notice per person ("… assigned you 3 new tasks in …"). The
  notice's wording describes the event ("reassigned" = taken off someone else), while the row's
  mark describes the reader ("Reassigned" = they had it before), so a task moved to someone new
  reads "reassigned a task to you" in the bell and "New" on the row. The mark uses the brand
  accent on purpose: it is the viewer's current to-do signal, with its text always shown.
- **Seen.** `HD Task Seen` (user, task, seen_on; unique per user and task) records when a person
  last opened a task. `TaskDetailDialog` calls `mark_task_seen(task)` (POST; needs read
  permission) when it loads a task the viewer is assigned to. Frappe's `_seen` isn't used: it
  resets on every save. Tasks people already had when this shipped were marked seen by the
  patch `mark_assigned_tasks_seen`, so nobody starts with a page of New marks.
- **The mark.** `assignment_states(user, tasks)` (two queries for any list) gives each task the
  person has an open ToDo on, created after they last opened it, a state: `reassigned` when they
  had an earlier ToDo on it, else `new`. `get_my_work` (the viewer's own list only, not a team
  member's) and `get_my_tasks` return it as `assignment_state` (null once opened).
  `NewTaskBadge.vue` shows it as a brand-soft "New" or "Reassigned" badge with text, after the
  title on My Work and My Tasks rows; opening the task clears it at once and the server
  remembers.

### On hold: why, and who

`helpdesk.tasky.api.hold_task(task, reason, note)` puts a task on hold through the Task
controller (`start_hold`), which stores `hold_reason`, `hold_note`, `hold_since` and
`hold_by` (the user who held it; read-only). Resuming (`resume_task`, or a board move out of
On Hold) clears all four in `end_hold`.

- **Reason "Other" needs a note.** `start_hold` refuses an Other hold with a blank note, since
  "Other" alone tells the lead nothing. `HoldTaskDialog.vue` labels the note "Why is it on
  hold?", marks it required, shows an inline error after the field is left empty, and keeps
  Put on hold disabled until it's filled. The note stays optional for the other reasons.
  GitHub's automatic hold (a PR closed without merging) always writes a note, as Other.
- **Payloads.** Task lists select the hold fields from one list, `TASK_HOLD_FIELDS` in
  `helpdesk/tasky/api.py` (`get_kanban_tasks`, `get_my_tasks`, `get_phase_tasks`,
  `get_project_dashboard`, and `TASK_FIELDS` in `helpdesk/api/work.py`). `_format_task` adds
  `hold_by_name`. List endpoints (`_format_tasks`, and `_items` and `get_team_workload` in
  `work.py`) fetch every holder's name in one User query (`hold_by_names`) and pass it in, so
  a board doesn't query User per card; a single task (details, a dialog's response) looks
  the user up directly (`hold_by_name`). Work items (`get_my_work`, `get_overview`, team pages) carry
  `hold_note` and `hold_by_name` only while the task is on hold.
- **UI.** The warning pill still shows the reason and days held; under it,
  `components/HoldNote.vue` shows the note as neutral text (clamped to two lines) and "Put on
  hold by …", on board cards, checklist rows, My Tasks rows and work rows (`WorkItemRow`), so
  the reason is readable without hovering. The full note, and "Put on hold by … · date", are
  in the task details and the Resume dialog.

### Handing a task over

`helpdesk.tasky.api.hand_over_task(task, teammate, reason)` (POST), "Hand over" in the board
card's menu, the checklist row's menu and the task details (`HandOverTaskDialog`).

- **Who:** the task's assignee, for their own share of it, or the project's managers and
  lead or coordinators, for the whole task (`_get_own_task`). Open tasks only, with the timer stopped.
- **To whom:** an active agent on the project's team; managers and leads may pick anyone
  (they join the team). A content post's task may go to any active agent, since content
  people work on the content calendar without joining its project (`TeammatePicker`
  `anyone`); the department walls still refuse the other team, and an ERP Employee is refused
  a content task before anything changes. Tasks outside a project can't be handed over. A
  content post's task follows the post's team, so only someone on the post's part for it (its
  role, or any role for the shared task) can hand it over; anyone else given the task directly
  is asked to have a DM Coordinator change the post's team.
- **What changes:** the hander's ToDo is cancelled and the teammate's names the task's
  original assigner (`get_assigners`) as `assigned_by`, not the hander. So "Assigned by"
  keeps showing who gave the work out, and the task leaves the hander's lists unless they
  gave it out or created it. Other people sharing the task keep it. On a content post's task
  the post's role (or every role, for the post's shared task) gets the teammate in the
  hander's place (`HDContentPost.replace_on_part`, saved without re-syncing its tasks), so
  the post's next save doesn't give the task back.
- **Record and notices:** comments "Reassigned from … to … by …" and "Handed over by …:
  reason"; the teammate is notified ("… handed you a task", with no separate assignment
  notice, see [New tasks](#new-tasks)), and the project lead (or its
  managers when it has no lead) and the original assigner hear who took it and why, each
  only while they may still read the task.

### Moving a task to another project

`helpdesk.tasky.api.move_task_to_project(task, project)` (POST). The name `move_task` was
already the board's column move, so this one says where it moves to.

- **Who:** whoever assigned it (from `get_assigners`), the source project's managers and lead,
  and admins (`can_move_task` in `permissions.py`). Never the assignee: someone who assigned
  the task to themselves counts as its assignee, not its assigner. The mover must also be able
  to read the task.
- **Where:** an open project the mover can add tasks to (`can_add_tasks`), not the one it's in.
- **What changes:** the project; the phase is cleared unless the new project has a task in a
  phase of the same name (phases are task fields, not a list on the project); `depends_on_task`
  is cleared, and tasks in the old project that waited on it stop waiting (a task only waits
  on tasks in its own project). The assignee keeps the task. When the mover manages the new
  project, assignees outside its team join it as Developers (`_add_member_for_assignment`);
  otherwise they're returned in `not_on_team` and the dialog warns. Closed tasks can't move.
- **Record:** an Info comment ("Moved from X to Y by Z.", plus what was cleared) and a
  notification to the assignee. The response adds `phase_cleared`, `dependency_cleared`,
  `dependents_released` and `not_on_team` to the task.
- **UI:** "Move to project…" in the board card's menu and the task details' actions, shown when
  the task's `can_move` is true; `components/MoveTaskDialog.vue` picks the project with a
  Combobox (open projects the user can add tasks to) and explains what will be cleared.

### Back

Every project page (Dashboard, Checklist, Board, Timeline, Overdue, Recurring, Files, Sign-off)
shares the header in `ProjectNav`, which starts with a **Back** arrow, then the "Projects › name"
breadcrumb (owner's request, 2026-10-14). Back goes to the **previous page**, one step at a time:
out of a folder to its parent folder (opening a folder adds a history step), back to the tab or
list you came from (`router.back()`). When there is no previous page in the app (the page was
opened directly or in a new tab: `history.state.back` is empty), it goes to the project list
instead of leaving the app. The "Projects" breadcrumb still goes straight to the list.

### Recent projects

`record_project_view(project)` (POST) runs when a project page (any tab) loads, from
`ProjectNav`; it records the visit in Frappe's View Log (one row per person and project, its
`modified` the last visit), so the list follows the user across devices, and keeps only the
latest 8. `get_recent_projects()` returns them newest first through `frappe.get_list`, so a
project the user can no longer read drops out, and deleted projects take their View Log rows
with them.

### Recurring tasks

A project's **Recurring** tab lists the schedules that create repeating tasks (monthly
backup check, GST filing reminder, weekly status report); "Make recurring…" in a board
card's menu and the task panel starts one from a task. See
[recurring-tasks.md](recurring-tasks.md).

### The board timer

A task's timer runs only while it is In progress and has `custom_timer_start`; banked time sits
in `custom_timer_elapsed`. The server is the only record: the board derives each card's timer
from those fields (`taskTimer()` in `taskMeta.ts`) and replaces its local state on every load.
Pause calls `stop_timer` (banks the time, the task stays In progress) and Resume calls
`start_timer`, which only works on a task In progress; resuming a card that left In progress
moves it back there like a drop. Nothing else starts a paused timer, and starting one task never
touches another's: there is no one-running-task rule. Before this, Pause only changed the
board's local state, so the server timer kept running and the next load (moving or editing
another task, or coming back to the board) showed the paused task running again.

### Dropping a card on In review or Completed

Done work always goes through the Complete dialog, so the hours and notes reach the timesheet
(`move_task` refuses Completed and Pending Review). Dropping a card on **Completed** opens it as
**Complete task** (`complete_task`); on a project with review before done the controller still
routes it to Pending Review, unless a lead or coordinator completes it. Dropping on **In review**
opens it as **Send for review** (`complete_task(..., for_review=1)`): the task stays in
Pending Review on any project, not only those with review before done, and the lead or managers
get the "Ready for review" notice (`flags.review_requested`). A lead dropping a reviewed card on
Completed approves it (`approve_task`).

### Partly completed

The card menu's **Move to** has **Partly completed** under Completed, for a task with some
of its work done (owner's request, 2026-12-08): the hours worked so far go to the timesheet
and the task keeps its column. It opens the same Complete dialog as **Log work so far**:
the same day rows, notes, attachments and checks, saved by
`log_partial_work(task, days, notes)`. That logs one timesheet per day with the time logs not
marked `completed`, records and stops the timer and marks its sessions `logged` (so the
next completion offers only the time after this), and adds the hours to actual hours
(`_settle_timer`, shared with `_mark_completed`). Hours over the estimate are refused, with
the dialog saying so under the hours: only completing sends extra hours to the project
manager (docs/extra-hours.md); hours still held from a completion that was sent back are
left for the next completion and not counted here. A Completed or Cancelled task takes no more hours. Tests:
`helpdesk/tests/test_complete_task.py`, `TestLogPartialWork`.

### Hours by day

The timer remembers the day it ran (owner's request, 2026-10-16: "yesterday's hours went on
today"). Before, banked time was only a total in `custom_timer_elapsed`, and completing the task
logged it all as one time log ending now, so yesterday's work landed on today.

- **Sessions:** every stretch the timer runs is saved as an **HD Task Time Session** (task, user,
  `started_at`, `ended_at`, hours, `logged`, `timesheet`; not `start`/`end`, which newer Frappe's
  list-query check rejects as SQL keywords), clipped to the work day so each row is one stretch
  of one day (`helpdesk/tasky/time_sessions.py`, `record_session`). It's written wherever the timer stops:
  Pause (`stop_timer`), leaving In progress (`move_task`), going on hold (`Task.start_hold`), a
  GitHub event moving the task (`github_sync`, on the task's only assignee rather than the
  webhook's Administrator, else the automation user; only once the move is saved: a refused move keeps
  the timer running, and saving the stretch then would count it twice), and completion
  (`_mark_completed`). Moving In progress to Cancelled saves the stretch already `logged`
  (`settled`): it's kept for the record but not offered at completion, as cancelling never
  banked it.
- **Complete task dialog:** `get_completion_days(task)` returns `{today, days}`: the site's today
  (the dialog checks dates against it, not the browser's clock or time zone) and one entry per
  day, `[{date, hours, from_time, long}]`, from the task's unlogged sessions plus the stretch
  still running. Time banked before sessions were kept (no sessions behind it) goes on today.
  The dialog shows a row per day (date and hours, each rounded to the nearest quarter hour, so a
  few minutes on a day are left out unless that leaves no time at all; "From the timer: …"),
  with **+ Add another day** and remove. Only the latest request's answer fills the rows, so a
  slow reply for a task closed a moment ago never fills another's. The response also has
  `yesterday` and `left` (`{date: hours still free}` for those days, today and yesterday); each
  row shows "8 h left today" and the dialog refuses more than that. The time on each row is typed
  as **hours and minutes**, either or both (`EstimateInput.vue`, as for an estimate), and sent in
  hours: 45 min is 0.75. The dialog's own times read the same way ("1 h 30 min").
- **Saving:** `complete_task(task, notes, days=[{date, hours}])` checks each day (a date, not in
  the future, not before the task was created, listed once, more than 0 hours, within the day's
  remaining capacity and, for hand-entered hours, today or yesterday: see "The work day" below)
  (a malformed `days` gets a message, not an error) and logs **one timesheet per day**, each with that day's single time log, so a person reading
  their timesheets sees each day's hours on their own (owner's decision, 2026-10-16: one
  timesheet holding several days read as one larger number). The response lists them in
  `timesheets`; `timesheet` is the first, `timesheet_status` is Draft if any couldn't be
  submitted, and `draft_timesheets` names those. A day's log starts when its timer first ran; today without a timer ends now, as before;
  another day without one starts at 09:00 (`DEFAULT_DAY_START`). The start moves earlier where
  needed so the log ends by now (today) or by midnight (another day), never before the day began
  (`_day_start`). Each day's sessions are then marked `logged` with that day's timesheet,
  and any left (a timer day taken out in the dialog) are marked `logged` too, so completing a
  reopened task starts afresh. `hours_worked` alone (the mobile app) still logs on today.
- **One timer per task:** the timer lives on the task (`custom_timer_start`,
  `custom_timer_elapsed`), not on a person, as it did before sessions were kept. So completing
  logs the task's tracked time, whoever started or paused it, to the completer's timesheets; a
  session's `user` only records who stopped that stretch (for a GitHub move, which runs as Administrator, the task's only assignee, else the automation user). Splitting a shared task's hours between
  its assignees would need a timer per person, which this doesn't add.
- Hours land on their own day everywhere timesheets are read: Timesheets, the Scoreboard, the
  customer report and support hours.

### The work day: time is recorded in real time

Owner's decision, 2026-10-29: staff work 10:00 to 18:00, so no day can show 16.8 or 20.4 hours.
Those came from timers left running overnight (a 00:00 to 10:12 session), two timers running at
once for one person, hours typed in the Complete dialog against no real day, and reports summing a
task's `custom_actual_hours` on the day it was completed. One definition now serves the timer, the
dialog and the reports (`helpdesk/work_hours.py`):

- **Days and hours:** the hub's working days (HD Work Settings' weekly off and Saturdays off, and
  the default SLA's holiday list, as the follow-ups use) and the default SLA's hours for that
  weekday; without a default SLA, 10:00 to 18:00. `work_windows(day)` returns the day's
  `(start, end)` windows (none on a day off) and `max_hours(day)` is the day's work hours: the
  smaller of HD Work Settings' **Most Hours a Day** (`max_hours_per_day`, 8) and the windows' sum.
  What a person's day can *hold* is `day_limit(day)`: the same without taking the lunch break off,
  so 8 at 10:00 to 18:00 (2026-12-31). Time past it goes on an overtime sheet (docs/overtime.md).
- **Lunch is optional.** HD Work Settings' `lunch_start` and `lunch_end` are empty by default, so
  the day is one window. Set them (say 13:00 and 14:00) and the day has two windows, time at
  lunch isn't counted, and the timers stop at lunch.
- **Clipping:** `record_session` keeps only the part of a stretch inside a window: nothing before
  the day starts, at lunch, after it ends or on a day off, and nothing past what the day has left
  for the person (`day_left`). The hours it keeps are what the timer banks
  (`custom_timer_elapsed`, `custom_actual_hours`).
- **Auto-stop:** `stop_timers_outside_work_hours` runs every 5 minutes and pauses every running
  timer whose window has closed, at that window's end (the task stays In progress, the session is
  saved), and tells the person "Your timer on X stopped at 6:00 pm. Start it again when you
  resume." A run missed at the close (the scheduler down overnight) still stops it at that close
  once it runs, even inside the next window, so a timer never carries on into the next days and
  they aren't counted as worked; a timer still in the window it started in keeps running.
- **Several timers per person:** the task records whose timer runs (`custom_timer_user`). Starting
  a timer (Start, moving a task to In progress, resuming from hold) leaves the person's other
  running timers alone, so several tasks can be in progress with their clocks running at once
  (owner's request, 2026-12-19; it used to pause the other timer). Start is refused outside a
  window; moving a task to In progress then leaves its timer paused.
- **Daily cap:** per person per day, timesheet hours plus not-yet-logged sessions can't pass
  `day_limit(day)`, approved overtime aside. `complete_task` checks every day's hours against what is left (the task's own
  sessions are replaced by the dialog's rows, so they don't count against it). Typed-in hours
  are for today and the last **N working days** (HD Work Settings → Days Hours Can Be Typed
  In, `hand_entry_days`, 7 by default, 1 to 60; owner's request, 2026-11-03, as staff found
  older tasks hard to complete when it was the day before only). The days are counted as the
  cap counts them, by their work hours (`working_days_before`, `oldest_hand_entry_day`): a
  Saturday without SLA hours and holidays are skipped, and the search stops at the task's
  creation, the earliest day hours can go on. `get_completion_days` returns the earliest
  allowed day as `oldest` (and the working day before today as `yesterday`, as before), and
  `left` for each day in the window. An older day takes only what the task's timer recorded on it, the stretch still running included,
  rounded to the nearest quarter hour as the dialog offers it (`timer_allowance`: 7.13 h may be
  logged as 7.25), unless a System Manager passes `backdate_reason`. The refusal says what the
  timer recorded on that day and the most it allows ("…the timer recorded 0.24 h on it, so you
  can log at most 0.25 h"), or that it recorded nothing, and from which day hours can be typed
  in. The Complete task dialog keeps the
  timer's hours by date (`timerByDay` in `CompleteTaskDialog.vue`), not on the row they first
  filled: a row moved to another day shows that day's "From the timer" hours (none if the timer
  didn't run then) and is checked against them with the same rounding (`timerAllowance`), so the
  dialog never passes a day the server then refuses. Complete is never disabled: pressing it
  shows what is wrong with the days or the notes (the problems show only once it is pressed),
  and nothing is sent until they are fixed. It used to be disabled while anything was invalid,
  so a too-old day left a greyed-out button and no message.
- **Today's bar on My board** (owner's request, 2026-12-27): `DayProgress.vue`, one slim line between the
  title and the columns, beside the search box (not on a project's board), shows the person's own day from
  `tasky.api.get_my_day` (`time_sessions.day_progress`). The target is the **day's
  real work hours**, `max_hours(day)`: 10:00 to 18:00 with an hour's lunch is 7, and 8 while no
  lunch is set in HD Work Settings. (Changed 2026-12-28; it was 6, Development Hours per Day, which
  Team capacity and delivery dates still use.) It is one plain continuous bar (the owner tried hour
  blocks and chose this back). The solid part is today's timesheets, the dimmer part time timers
  recorded that no timesheet has yet, and the line the pace: the hours that keep up with the target
  by now, growing evenly over the work day (it waits during lunch). Half an hour or more behind it is
  pointed out ("35 min behind pace", "missing today" once the day ends). Hours past the target follow
  the full green bar as a separate blue piece, "+1 h". A day off says why and expects no hours. It
  reloads with the board and every minute.
- **Saturdays Off** takes "2nd" (only the 2nd Saturday), "2nd and 4th", "1st and 3rd" or "All".
- **Reports:** hours per person per day come from timesheets (one per day worked, see above) and
  sessions, never from a completed task's `custom_actual_hours`. The Scoreboard's and the
  stand-up's hours (`team_dashboard.logged_hours`) scale a person's day down to `day_limit` for
  logs older than the cap. The done list in My Work shows a task's own total, not a day's hours,
  and has no per-day source.
- **Old data:** the patch `clip_unlogged_time_sessions` clips sessions not yet logged to the
  windows, keeps one of exact duplicates for the same person and takes the cut hours off the
  task's banked time; logged sessions are left alone, and it reports its counts. Safe to rerun.

### Telling the assigner a task is done

When a task becomes **Completed**, whoever assigned it (the same person the "Assigned by" label
shows, from `get_assigners()`) gets a **Task Completed** notification: "Fathima Rizwana completed
Bank reconciliation", credited to the assignees who did the work (when a lead's review approval
completes it) or else to whoever completed it, linking to the task's details on My Work (`/my-work?task=`).
`Task.tell_assigner_it_is_done()` sends it through `notify_users(…, notification_type="Task
Completed", user_from=…, once=False)`, so completing a reopened task notifies again. It isn't sent
when the assigner completed (or, on review projects, approved) it themselves, when the assignee
took the task themselves, or when a published or cancelled content post closes its tasks
(`flags.from_content_post`). On projects with review before done, the notice goes out when the
lead approves, not when the assignee sends it for review.

It stays inside the helpdesk: no email or chat (`HDNotification.deliver` only sends those for
Mention and Reminder). Every new HD Notification is pushed to its recipient's open tabs
(`announce()` publishes `helpdesk:new-notification` to that user after commit), so the bell's
count updates without a reload. For Task Completed the notification store
(`stores/notification.ts`) also plays a short two-note chime (`composables/notificationSound.ts`,
made with the Web Audio API, no sound file) and shows the message as a toast. Browsers only play
sound after the person has used the page; if audio is blocked the chime is skipped and the bell
and toast still show. The panel shows the completer's avatar and the message
(`isTextOnly()` in `stores/notification.ts`, used by `Notifications.vue` and
`MobileNotifications.vue`). New-ticket notices have their own sound preference, see
[ticket-owners.md](ticket-owners.md#notification).

### When a task is overdue

One rule everywhere, on the server (`is_task_overdue` in `helpdesk/api/work.py`) and in the
browser (`isOverdue()` / `isOverEstimate()` in `taskMeta.ts`). A task that isn't Completed,
Cancelled or On Hold is overdue when:

- its due date (`exp_end_date`) has passed, counting a due date on a day off as due on the
  next working day (see "Due dates and days off" below), or
- **it has been worked longer than its estimate**, whatever its due date and with none
  (owner's request, 2026-11-03): the timer's banked time plus its running stretch
  (`custom_timer_elapsed` + now − `custom_timer_start`) exceeds `custom_estimated_hours`. E.g. a
  30 min task (see [Estimate](#estimate)) moved to In progress at 10:00 and still open at 10:31
  is overdue, even if it's due next week. Until 2026-11-03 this counted only on the due date.

#### Due dates and days off

A task is never due on a day off, and never goes overdue over one (owner's request,
2026-11-15). A day off is a day on the hub's holiday list (the default SLA's, which also holds
the holidays synced from the CRM site), the weekly off or a Saturday off (HD Work Settings);
`helpdesk/work_calendar.py`, "days off and task due dates", is the one place that decides.

- **Saved:** a due date on a day off moves to the next working day when the task is saved
  (`Task.move_due_off_day_off`), whatever set it: New task, Reschedule, Request help, a task
  from a ticket or a repeat issue, a recurring task, an AI estimate or the end of a hold. Whoever
  saved it gets a toast: *Sun 10 Jan is a weekly off, so the task is due Tue 12 Jan.*, and the
  task's activity keeps a note for whoever opens it later, also when a job moved the date
  (`Task.record_day_off_move`): *Due date moved off Sun 10 Jan (a weekly off) to Tue 12 Jan.* It runs
  before `track_slip`, so the move is no slip of its own. A **content task** is due before its
  post goes live, so it moves back to the working day before instead; when that day has passed
  already it keeps its date.
- **Before saving:** every due-date picker shows where the date will go, under the field
  (`DueDateNote.vue`, asking `helpdesk.api.work_days.check_due_date`): New task, Reschedule,
  Request help, Create task from a ticket, a repeat issue's task and a content role's due date.
- **Overdue:** a task is overdue when its due date is before the **overdue cutoff**
  (`work_calendar.overdue_cutoff`): today, moved back over the days off right before it. On a
  Monday after a Sunday off the cutoff is Sunday, so a task due that Sunday (saved before this
  rule, or a holiday added after its date was set) counts as due Monday and isn't overdue until
  Tuesday. A plain date, so queries use it too: `is_task_overdue`, the Scoreboard's
  `overdue_tasks`, team insights, the weekly summary, the competition's on-time check and a
  content post's lateness. The browser asks for it once a day
  (`helpdesk.api.work_days.get_overdue_cutoff`, `overdueCutoff()` in
  `composables/workDays.ts`), so `isOverdue()` and the Calendar agree with the server; until it
  arrives they count from today. The "at risk" reasons use the next working day the same way.

The hours clock is the board timer, so it starts when the task moves to In progress (not when it
was created or assigned), stops while the timer is paused, and counts work-day hours only (the
timer stops at the end of the day and lunch, see "The work day"). A task with no estimate is
overdue only by date. The board card says "Overdue" even when the task has no due date, and
My tasks and the Overdue page say "Past its estimate". **Escalation still goes by the date:**
the follow-ups' overdue ladder counts working days past the due date, so a task over its
estimate before it (or with none) shows as overdue but isn't escalated until it is due
(`FollowUpRules.overdue` in `helpdesk/follow_ups.py`). Home's "given out" list fetches tasks
over their estimate whatever their date. An overdue task carries no "at risk" reasons, so it's counted once (overdue), not in both buckets.
My tasks and the phase checklist load the timer fields for this. Where it shows: My Work
(Overdue group and tab; the label
reads "Overdue · past its estimate"), Overview buckets, Team and Projects counts, the
follow-ups ([follow-ups.md](follow-ups.md)), the project board, My tasks and the Overdue page ("Past its estimate"), the project
dashboard (count and milestones) and the ticket page's Linked work (`is_overdue` from
`get_ticket_linked_work`). The weekly AI summaries still go by due date only.
Overdue is worked out when the page loads, so an open page turns red on its next refresh.

### Follow-ups and escalation

Reminders about tasks (due next working day, due today and not started, overdue, untouched,
waiting for review, on hold, no due date, blocking an overdue task) and the overdue ladder
(the assignee, then the assigner and lead, the coordinators and department heads, the Agent
Managers) come from one engine, described in [follow-ups.md](follow-ups.md). How far up the
ladder an overdue task has gone is `Task.escalation_level`, shown as a badge
(`EscalationBadge`: "Escalated to lead / head / managers") on board cards, checklist rows, My
Tasks rows, work rows and the task details, and counted in the strip on Home and in the
sidebar. It goes back to 0 when the task is completed, cancelled or put on hold.

### Activity

The task details show the task's history, newest first, with a box to add a comment.
`helpdesk.tasky.api.get_task_activity(task)` returns `{"items": [...], "can_comment": bool}`;
the logic is `TaskActivity` in `helpdesk/task_activity.py`.

- **Who may see it:** anyone who can read the task (`check_permission("read")`, so own-tasks-only,
  department walls and the ERP rules apply). Anyone who can read it may also comment;
  `can_comment` is true for every signed-in viewer. Someone who can't read the task gets a
  PermissionError from both endpoints.
- **Every item** has `kind`, `at` (`YYYY-MM-DD HH:MM:SS`, site time as stored), `by` (user or
  null) and `by_name` (full name or null). Items are sorted by `at` (to the microsecond, so one
  save keeps its order) and capped at 300; each source is read newest first, at most 300 rows.
  All names come from one bulk User query (`user_full_names`) over `by` and the `to` of
  `assigned` / `unassigned` items (elsewhere `to` is a status, date or hours, not a person).
- **Kinds and where they come from:**
  - `created` — the Task's `owner` (for a content post's task, the post's creator, as
    `get_creators()` gives it) and `creation`; `origin` is `{type, name}` with type
    `ticket` (`hd_ticket`), `content_post` (`content_post`), `recurring`
    (`custom_recurring_task`) or null.
  - `assigned` — one per ToDo on the task, any status: `to`, `to_name`, `by` = `assigned_by`
    (else the ToDo's owner), `at` = its creation. `note` is the ToDo description as plain text,
    or null when it is Frappe's own "Assignment for Task …" filler or just the task's subject
    (what a monthly content plan writes).
  - `unassigned` — for each cancelled ToDo: `to`, `to_name`, `by` = `modified_by`, `at` =
    `modified`. Closed ToDos (the task was completed) are not an unassignment. When `by` is
    the person removed (a hand-over removes the giver's own ToDo) it reads "X left it".
  - `status` (`from`, `to` as raw values, e.g. `Working`), `due` (`from`, `to` as
    `YYYY-MM-DD`, `reason` null; a stored value that isn't a date passes through as is) and
    `estimate` (`from`, `to` as floats) — from the task's Version history (`status`,
    `exp_end_date`, `custom_estimated_hours` in `changed`); `by` is the Version's owner.
    Only Versions whose data mentions one of those fields are read (filtered in SQL), so saves
    that change other fields don't use up the 300-row cap. That filter only narrows rows down (a
    field name can also appear inside an unrelated value, e.g. a description), so rows are read
    300 at a time until 300 real changes are found or the history runs out
    (`TaskActivity.change_items`). Versions store dates in the site's
    display format (e.g. `05-10-2026` on a `dd-mm-yyyy` site), so `due` values are parsed with
    `parse_date`, which tries the site's format first (`getdate` would read them month first).
    The UI shows only the new status; a value it doesn't know (`Overdue`, `Template`, or a
    status stored translated) is shown as stored with a neutral icon, not as Open.
  - `note` — the app's own Info comments (on hold, resumed, due date moved with its reason,
    sent for review, approved, sent back, handed over, reassigned, moved project, help asked…)
    as plain text (html stripped and unescaped).
  - `comment` — people's comments (Comment type `Comment`): `text` as plain text with line
    breaks kept, and `name` (the Comment).
  - `time` — one per time log (Timesheet Detail) on this task whose timesheet isn't cancelled:
    `hours`, `date` (the log's `from_time` day), `by` = the timesheet's owner, `at` = when the
    log was saved. **Decision:** everyone who can read the task sees who logged how many hours
    on which day for this task; the log's description and other tasks' time are not shown.
- **One change, one item:** a status or due date change that a note already explains is
  dropped and the note kept: same user, within 10 seconds, and the note starts with "Due date
  moved" (explains due), "On hold" or "Resumed" (status and due), or "Sent for review",
  "Approved", "Sent back", "Handed over", "Reassigned" (status). So moving a due date later
  through Plan shows one "Due date moved from … to …. Reason: …" note, not also a bare date
  change. Moving it earlier writes no note, so it shows as a `due` item.
- **Not shown:** the `Assigned` / `Assignment Completed` comments Frappe writes (the ToDo rows
  replace them), and other comment types (likes, attachments, edits).
- **Adding a comment:** `add_task_comment(task, content)` (POST only) needs read permission,
  strips the text, refuses an empty one ("Write a comment first.") or one over 5000 characters,
  stores it as a `Comment` with the html escaped and line breaks as `<br>` (`comment_email` /
  `comment_by` the session user), and returns the new `comment` item.
- **Tests** (`helpdesk/tests/test_task_activity.py`) turn version history on with
  `record_versions()`, since Frappe skips it in tests unless a save asks.

## Timesheets (`/timesheets`)

`desk/src/pages/tasky/Timesheets.vue`; APIs `helpdesk.tasky.api.get_my_timesheets` (the list,
the 500 most recently updated), `get_timesheet_summary` (the totals),
`get_timesheet_days` (the By day view) and `export_timesheets` (the Export menu; built in
`helpdesk/tasky/timesheet_report.py`).

- **Scope**: Mine, or Team for leads and managers (the timesheets on projects they lead or
  manage). Filters: agent (Team; active people only), project, From and To (the day the work was done). Every
  filter applies alike to the tiles, the breakdowns, the list, By day and the export
  (`_timesheet_filters` for the timesheets, `_time_log_filters` for their time logs).
- **Cancelled timesheets** never count: `_time_log_filters` skips cancelled time logs, so
  the hours, By day and the export leave them out. The list still shows the timesheet with its
  Cancelled status.
- **URL**: `scope=team`, `view=day`, `agent`, `project`, `from`, `to`.
- **Summary tiles**: Hours logged in the period, Timesheets (500+ when the list is capped) and
  Drafts.
- **By person** (Team) and **By project**: `get_timesheet_summary(team, agent, from_date,
  to_date)` adds up the time logs themselves, in the chosen dates, from the timesheets the
  viewer may see; it doesn't use each timesheet's total, so a timesheet across several
  projects or days splits correctly. Six rows each, then "N more · Xh". The bars are neutral
  and show each row's share of the period.
- **Export** (header menu): View PDF, Download PDF, Download Excel.
  `export_timesheets(file_format=xlsx|pdf, view, team, agent, project, from_date, to_date)`
  uses the same filters and permission path as the list. Other formats are refused.
  - The report (`timesheet_report.build`) groups the time logs by person in name order, so
    people are never mixed. Each person's logs come in date order (date, timesheet and its
    status, project, task, plain-text notes, billable, hours), followed by that person's
    total, days, time logs and billable/non-billable split. The total hours come at the end.
  - **PDF** (`helpdesk/templates/timesheet_report_pdf.html`, A4 portrait): the site's default
    Letter Head when there is one, otherwise the brand logo and name (`report_brand()` in
    `helpdesk/utils.py`, shared with the sign-off documents). Then the title, scope, period
    and project, stat boxes (total, billable, non-billable, employees or time logs) and, for
    the team with more than one person, a summary by employee with a Total row. Each person
    then gets a teal band with their hours, a log table and a "Total for …" row. After the
    summary every person starts on a new page. A person's last log and their total sit in a
    block that never splits, so a total never starts a page alone. The grand total comes
    last. A footer on every page (`#footer-html`, which Frappe hands to wkhtmltopdf) shows
    the brand, title, period, who generated it and when, and "Page X of Y", with the Letter
    Head's footer under it when one is set. The bottom margin is 48mm with a Letter Head
    footer (a page-wide image band) and 22mm without. The Letter Head's `/files/` images are
    embedded (`inline_images` in `helpdesk/utils.py`), so wkhtmltopdf never fetches them over
    the network. Notes are cut at 500 characters in the PDF (`PDF_NOTES_LIMIT`) because a
    row taller than a page runs over the repeated column headings in wkhtmltopdf. The
    Excel export keeps the full notes. The bands are single blocks, not table cells, because
    side-by-side filled cells leave a seam in PDF viewers.
  - **View PDF** returns the same PDF inline (`send_report_pdf(..., inline=True)`: type
    `download`, `application/pdf`, `display_content_as=inline`), so it opens in a browser tab.
    Without wkhtmltopdf the page prints itself instead.
  - **Excel** (openpyxl): a Summary sheet (employee, email, days, time logs, billable,
    non-billable, total hours, then a Total row) and a Time logs sheet with each person's
    band, column headings, logs (real dates and numbers) and "Total for …", and the grand
    total at the end. Text that starts like a formula is written as text.
- **List | By day** (segmented control above the list). **By day** is the employee's daily
  log of the work, for them and their manager: one card per person (name order; Mine shows
  just you) with their hours and the number of days, then each day with time logged
  (oldest first) with its total, and under it one row per task, or per project for time
  logged without a task: the task (with its project under it), the hours and the work notes
  as plain text. Days without time are left out. Hours are facts only: no targets, no
  "under 8h" or idle warnings, no rankings or comparisons between people.
  - `get_timesheet_days(from_date, to_date, team, agent, project)` uses the same permission
    path as the list (`_timesheet_filters`, then `timesheet_query` through `get_list`), so a
    developer sees their own, a lead or manager the timesheets on their projects, a Sales
    Employee only their own (Team refused). It reads the time logs in one query and the
    project, task and people names in one query each.
  - Bounded: at most 62 days (`TIMESHEET_DAYS_MAX_RANGE`; the page says "Pick up to 62 days
    at a time." and doesn't ask); more than 2000 time logs (`TIMESHEET_DAYS_MAX_LOGS`)
    returns `too_many`, shown as "Too many time logs to show day by day" with Download Excel,
    rather than a partial picture.
  - The period defaults to this week (Monday to Sunday) when no dates are picked; one date
    alone gets the week from or up to it. In By day this week isn't counted as a filter.
  - States: loading skeleton, error with Retry, too many, and empty ("No time logged in
    these dates": Clear filters when filtered, otherwise Log time).
  - No print view of its own: the Export menu's PDF is the printable report.
- **Leads opening a timesheet**: `timesheet_has_permission` lets a lead read a timesheet with
  time on a project they lead, matching `timesheet_query` (before, the list showed it and
  opening it was refused).
- **Tests**: `helpdesk/tests/test_timesheet_days.py` (grouping and sums, own vs team, the
  project filter across days, summary, list and report, Sales Employee, cancelled, date bounds,
  plain notes, a lead opening a timesheet) and `TestTimesheetReport` (grouping and totals,
  the Excel sheets, PDF download and view, team refused for a developer, other formats
  refused); the list, summary and report in
  `helpdesk/tests/test_work_control.py` (`TestTeamTimesheets`).
- **List**: a titled card; Timesheet, Person (Team), Status, Hours (right-aligned, tabular)
  and Updated columns from `md`; below that a two-line row with person, status and date in
  the second line. Empty states tell "no time logged in these dates" (Clear filters) from
  "no timesheets yet" (Log time).
- **Log time** dialog: a Billable checkbox, on by default. Non-billable time doesn't use up a
  customer's support hours ([support-contracts.md](support-contracts.md)). **Date worked**
  (today by default) is the day the hours go on, so work entered late isn't dated today.
  `create_timesheet` keeps it to the daily cap and the hand-entry window of "Hours by day"
  (`check_manual_log`): today and the last `hand_entry_days` working days, never a day off, a
  future day or one before the task was created. Hours must be more than 0. The dialog shows
  the hours left on the chosen day (`get_manual_log_days`). Tests: `TestManualLog` in `helpdesk/tests/test_work_hours.py`.
