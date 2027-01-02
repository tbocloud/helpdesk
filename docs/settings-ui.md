# Settings: the page pattern

Every page in the Settings modal (`desk/src/components/Settings/`) is built from the same few
pieces, so the pages look and behave alike: one header, one Save button, the same rows, lists
and states. It follows [ui-guidelines.md](ui-guidelines.md) and
[engineering-guardrails.md](engineering-guardrails.md).

## The modal (`SettingsModal.vue`, `settingsModal.ts`)

- **Sidebar** (from `sm`): groups Account, Email Settings, App Settings, Integrations, each
  with a heading. Pages are buttons in a list; the current one has `aria-current="page"` and
  the app sidebar's active style (`data-slot="sidebar-item"` in `theme.css`: panel surface,
  hairline, brand icon). Up/Down, Home and End move between pages.
- **Small screens**: the sidebar is replaced by one native select (grouped by the same
  headings), so every page stays reachable.
- **Close button**: an X at the modal's top right, always visible (Escape and a click outside
  are off while a page is dirty, so it is the one way out). On a dirty page it asks the same
  "Leave without saving?" first. `SettingsLayoutBase` keeps the header's right edge clear of it.
- **Leaving a dirty page**: while a page holds unsaved changes the modal can't be dismissed by
  an outside click, and switching pages asks "Leave without saving?".
- Pages and their role gates live in `tabs` (`settingsModal.ts`); `setActiveSettingsTab(name)`
  opens one by its label. The gates are only for the UI; the server checks permissions.

## Page shell: `layouts/SettingsLayoutBase.vue`

Every page renders inside it. It draws the header with `SettingsLayoutHeader.vue` (the one
settings header) and the scrolling content area.

| Prop / event | What it does |
| --- | --- |
| `title`, `description` | The page name (same as its sidebar label) and one line on what it changes. Slots `title` / `description` replace them when the description needs a link. |
| `badge` slot | A status next to the title, e.g. ERPNext "Not installed". |
| `back-label`, `@back` | A back button for sub-pages (an SLA policy, a team, Twilio…), named e.g. "Back to SLA policies". |
| `dirty` | Shows the **Unsaved** badge and keeps the modal open until saved or left. The page no longer sets `disableSettingModalOutsideClick` itself. |
| `@save`, `saving`, `save-label`, `save-disabled` | Renders the page's one primary button in the header: **Save changes** by default, or an outcome label for new records ("Create policy", "Create team", "Add account"). Disabled until `dirty`; `save-disabled` overrides that (a new record that can be saved as it is, or a form whose required fields aren't set). Shows a spinner while `saving`. Hidden while the page loads or has failed. |
| `header-actions` slot | Secondary header actions before Save: an **Enabled** switch (frappe-ui `Switch` with its `label`), Preview, Pull emails, a ⋯ menu. |
| `header-bottom` slot | Search and filters for list pages. |
| `loading` | A skeleton instead of the content. |
| `error`, `@retry` | "Couldn't load these settings" with the server's message and **Try again**. A `PermissionError` (or HTTP 403) shows "You can't open these settings" instead, with no retry. |

### Save behaviour

- **One Save per page**, in the header, labelled by outcome. Never a floating or footer Save.
- Disabled until something changed; spinner while saving; a success toast says what was saved
  ("CRM settings saved"); a failure toast carries the server's message and the form keeps its
  values so the user can fix and retry.
- Field errors show under the field (`ErrorMessage role="alert"`), saying what to fix.
- **Exceptions kept from upstream:** on General, the seven switches in `toggleFields` (Mobile push among them) and
  "Disable signup" save as soon as they change; list rows' Enabled switches (SLA, assignment
  rules, field dependencies) and Departments' actions save straight away, each with a toast.
- Sub-pages ask "Leave without saving?" before going back with unsaved changes.

## Form pieces

- **`SettingsSection.vue`**: a titled group of settings (title, optional description and
  `actions` slot). Sections in one parent are separated by a hairline; the first has none.
  Replaces the old `<hr class="my-8">` + heading markup.
- **`SettingRow.vue`**: one setting with its label and help text on the left and the control
  on the right; stacked on small screens. Every control must be named by the visible label:
  its slot gives `id` and `labelledby`. Controls that take an id (Switch, FormControl, frappe-ui
  Select such as `AvailabilityMenu`) bind `:id="id"`. Popover triggers (`SelectDropdown`,
  `Link`, both `Autocomplete`s) take `:id="id" :labelledby="labelledby"`, so the trigger is
  named by the label plus its current value. A Button with its own text needs neither.
- **`ChipListInput.vue`**: picked records as removable chips plus a Link picker to add more
  (File storage's document types, Content's alert recipients).
- **`SecretField.vue`**: a saved secret shown masked with Replace and, when `removable`,
  Remove (Undo until saved); the value never comes back from the server. Chat & Teams,
  GitHub and TBO Chat. `secretEdit.ts` (`secretValue`) turns an edit into
  what Save sends: a new value, `""` to remove it, or nothing.
- **`SettingsAction.vue`**: a button that runs a POST action on the saved settings (`method`,
  `params`, `icon`) and shows its `{ok, message, details?}` result in success or danger with
  an icon, and `details` as a label/value list. Disabled with "Save your changes first"
  while the page is `unsaved`. Send a test and Send a test of each kind (Chat & Teams), Test
  token and Request a merge bot run now (GitHub).
- **`SettingsPreviewAction.vue`**: a one-off change with a dry run. **Preview** lists what
  would change (rows from a slot), and only then **Apply N changes** appears; the result
  replaces the list. Both wait while the page is unsaved. Ticket intake's Apply rules to
  open tickets and Fill customer domains from the CRM.
- Plain fields use frappe-ui `FormControl` with `label` (above the field) and `description`.
- The large upstream editors (SLA policy, holiday schedule, assignment rule) keep their own
  layout, with section headings and dividers matched to `SettingsSection`.

## List pieces

- **`SettingsList.vue`**: the one settings list. Handles every state: error (Try again),
  loading skeleton rows, "Nothing matches" when a search or filter is on (Clear search), the
  empty state (icon, title, one line pointing at the page's primary action), then a bordered
  list with an optional column header and **Show more** when there are more pages. Rows come
  from the default slot (`{ item, index }`).
- **`SettingsListItem.vue`**: one row. Title (greyed when `muted`, e.g. disabled or inactive)
  and subtitle; `prefix` (avatar, provider icon), `badges` (`TaskyBadge`: Default, Inactive,
  Disabled), `meta` (owner, scope, priority) and `actions` (Enabled switch, ⋯ menu with an
  accessible name) slots. With `@open` the title area is a button that opens the record, and a
  chevron shows when there are no actions.
- **`SettingsSearch.vue`**: the search box above a list (debounced, with Clear search).
- **`DuplicateDialog.vue`**: "Duplicate …" for SLA policies, holiday schedules, assignment
  rules and saved replies: one name field and **Make a copy**.

Used by Agents, Teams (and a team's members), Departments, SLA Policies, Business Holidays,
Assignment Rules, Field Dependencies, Saved Replies, Email Accounts, Email Notifications,
Telephony providers and pending invites.

## Pages

| Page | Notes |
| --- | --- |
| Profile | Photo (upload, change and remove are buttons), availability, emails and signature (sub-page), password. |
| Preferences | Theme (a radio group of buttons; the current theme carries the brand border), the **Old look** switch (the teal look from before January 2027; kept in the browser like the theme, also in the profile menu), language and timezone; saving reloads the app. |
| Email Accounts | List with each account's role badge (Default Inbox, Default Sending…; info tone when that direction is on). Add and edit are sub-pages with Back, Save in the header and Pull emails now. |
| Email Notifications | List of the four emails; each opens an editor with Enabled and Save in the header. |
| General | Branding, Tickets, Workflow and knowledge base, User sign-up, Mobile app (Mobile push, see tbo-smart-api.md) and, for System Managers, Offboarding (switch, domains, dry run, limit, Preview and Run now with their results, and the recently disabled; see tbo-smart-api.md "Offboarding") sections. The Offboarding settings save with Save changes; Preview and Run now use the saved settings, so they wait until the page is saved. |
| Agents | Search, All/Active/Inactive filter, role menu per agent (managers), deactivate/reactivate. Invite agents is the primary action. |
| Invite Agents | Emails and role, Send invites; pending invites with Cancel invitation. |
| Employees, Invite employees | An HR Manager's own two, in place of the two above ([employee-onboarding.md](employee-onboarding.md)). |
| Recruitment emails | Admins, Agent Managers and HR Managers. New applications (switch, who gets it), Interviews (switch, which ones, when, reminder, replies), Send from and Wording: the nine emails by who gets them, each an editor sub-page with a text per interview round, Send me a test and Use the standard text. See [recruitment-emails.md](recruitment-emails.md). |
| Teams | List; a team page with Add members, Enabled and a ⋯ menu (assignment rule, rename, access, delete). |
| Departments | Add department (labelled field), then the ordered list with move, rename, activate and delete inline. See [departments.md](departments.md). |
| SLA Policies, Business Holidays, Assignment Rules, Field Dependencies, Saved Replies | List page + editor sub-page with the shared header. |
| Sign-off templates | List (inactive greyed, question count) and an editor sub-page with Active, Back and Save in the header. See [project-signoff.md](project-signoff.md). |
| Content, Tasks, File storage, CRM | TBO pages; sections of `SettingRow`s, Save in the header, load errors with Try again. See [content-calendar.md](content-calendar.md), [ai-task-descriptions.md](ai-task-descriptions.md), [project-files.md](project-files.md), [tbo-crm-integration.md](tbo-crm-integration.md). Tasks also has the Support hours section (email the customer when their hours run low; [support-contracts.md](support-contracts.md)). CRM also has the Invoicing section, whose pickers are read live from the CRM site and checked on save ([timesheet-invoicing.md](timesheet-invoicing.md)). |
| Rates and proposals | Everyone who sees Leads; editable only for the people who edit quotation presets and prices on the ERP site. Segment rate card (price list and discount band per segment), Service rates per list, and Proposal templates (list and an editor sub-page with Enabled, Back and Save). See [proposals.md](proposals.md). |
| Follow-ups | System Managers and Agent Managers. Enabled in the header; Delivery (digest times, Send me a test digest), Escalation ladder, Task rules and Ticket rules (a switch and threshold per rule), Customer follow-up, Working hours (read from the default SLA) and a Preview of each person's digest. See [follow-ups.md](follow-ups.md). |
| Stand-up | System Managers and Agent Managers. Enabled in the header; Times (drafts open, reminder, summary posts) and Show hours logged; Departments and channels (each department with its TBO Copilot bot channel, picked from the channels the bot knows; without one, its summary goes to the escalation channel); Team view (heads, leads and coordinators, project managers). See [standup.md](standup.md#settings--stand-up). |
| Ticket intake | System Managers and Agent Managers. Mail rules (ordered, each with On, move and remove), the built-in filter (HD Settings), Post monitor alerts, Apply rules to open tickets (Preview, then Apply), Recently kept out, Routing (Apply AI triage, default team, team per triage category, warnings for teams that would leave tickets unassigned), Customer detection (public mail domains, Fill customer domains from the CRM) and Customer feedback. See [ticket-intake.md](ticket-intake.md). |
| Companies | Super Admins and company admins. The companies list (New company) and, for Super Admins, Lead reporting (the one reporting copy's sync health, Set up lead reporting) and the reporting currency (saves when picked); the company editor and the lead reporting editor are sub-pages with Back. The company editor picks its ERP company from the ERP site's Companies. See [companies.md](companies.md#settings). |
| Roles & permissions | Super Admins and Company Super Admins. Pick a company and a role; tick Open / Create / Edit / Delete per menu feature and whose records for Leads and Projects; New role, Duplicate, Delete. Shows the people with the role, and labels what a tick can't give by itself (Switched off, Needs more). The Company Super Admin role is locked. See [companies.md](companies.md#roles--permissions-owner-2026-12-22). |
| Chat & Teams | System Managers and Agent Managers. Every HD Chat Settings field; the TBO Copilot bot's escalation and infrastructure channels, who the bot can't reach, Send a test of each kind; on Slack the bot token masked, with Send me a test and Send a test to the channel. See [Chat & Teams](#chat--teams) below. |
| TBO Chat | System Managers. **WhatsApp outreach** (the WhatsApp account's inbox ID, default country code, send automatically after approval, the approved templates, read from Meta or typed by hand, with its own Save). See [whatsapp-outreach.md](whatsapp-outreach.md). Until phase 36.6b it also held Chatwoot's connection and staff sign-in ([chatwoot-sso.md](chatwoot-sso.md)). |
| GitHub | System Managers and Agent Managers. Every HD GitHub Settings field: the webhook (Payload URL with Copy, events, secret), the task sync, the org merge bot with Test token and Request a merge bot run now, the last webhook delivery and setup help. Secrets masked as on Chat & Teams. See [github-sync.md](github-sync.md#the-settings-page). |
| Telephony | Default medium, then Twilio and Exotel as list rows that open their sub-pages. |
| ERPNext | Enable switch, in-sync / sync-needed status (success or warning soft panel, with icon). |

## Chat & Teams

`desk/src/components/Settings/Chat/ChatSettings.vue`, with the shared `SecretField.vue` and
`SettingsAction.vue`, backed by `helpdesk.api.chat_settings`, which checks for System Manager or Agent Manager
itself and saves HD Chat Settings with `ignore_permissions` (the doctype stays writable by
System Managers only). No new storage: it is the same Single the desk form edits.

- **Header**: Enabled switch and Save changes.
- **Delivery**: platform (Microsoft Teams or Slack) and *Email people who can't be reached
  in chat*.
- **TBO Copilot bot** (Teams only, Phase 38): every Teams message comes from the bot.
  Microsoft Teams Workflows (Power Automate URLs) were removed in release B; there is no
  Workflow URL to paste.
  - *Escalation channel (TBO Copilot bot)* and *Infrastructure channel (TBO Copilot bot)*:
    each a choice among the channels the bot knows (**HDS Teams Channel**, kept when the bot
    is added to a team; `chat_settings.channel_options`). A channel the bot has since left
    still shows, marked "(the bot left it)". Escalations, the error digest and the stand-up
    summaries of departments without a channel go to the escalation channel; alert notices
    (opened, resolved), repair lines, a quiet monitor and infrastructure actions that keep
    waiting go **only** to the infrastructure channel, and are not posted at all while none is
    picked. Use a standard channel in a team whose members are only the infrastructure people:
    a bot can't be added to a private channel, and Bot Framework doesn't list them.
    `HDChatSettings.validate_bot_channels` refuses a newly picked channel the bot has left,
    and the same channel for both.
  - **Who the bot can't reach** (`chat_settings.unreachable_people`): active agents (HD
    Agent, enabled user) without an HDS Teams User row holding their personal chat, with a
    one-line hint: the Teams admin installs the app for the staff in Teams admin center → Teams
    apps → Manage apps → TBO Copilot → Users and groups → Install for.
    Also listed, with the reason: agents Teams refused in the last day. When Bot Framework
    answers `BotDisabledByAdmin` (the Teams admin blocked the app for them),
    `BotNotInConversationRoster` (the app was removed for them) or `ConversationBlockedByUser`,
    `teams.send_card` keeps it on their HDS Teams User (*Teams refused since*, *Why Teams
    refused*) and raises `teams.Unreachable`: they get no Teams message (an email when *Email
    people who can't be reached in chat* is on; Copilot's cards wait in their TBO Support
    panel) and no Error Log, and the bot leaves them for a day, or until they write to it in
    their personal chat.
    A warning shows while the bot is off (HDS Copilot Settings → Teams bot).
- **Slack** (Slack only): Bot Token and Escalation Channel ID, each with its test
  button.
- **Test each kind**: **Send a test of each kind** (`send_test_of_each_kind`, POST, below).
- **Error alerts**: post hub errors to the escalation channel, and the titles to ignore.
  The digest groups titles that differ only by a number into one line with a count
  (`error_alerts.group_similar`). System Managers also get **Mark old sync errors as seen**
  (`chat_settings.mark_old_sync_errors_seen`): the customer-site sync errors
  (`error_alerts.SYNC_ERROR_TITLES`) older than a day are marked seen in the Error Log. It
  only runs when clicked, never on a schedule ([client-site-sync.md](client-site-sync.md)).
- **Last delivery problem**: shown only when the Error Log has a chat delivery failure
  (`error_alerts.CHAT_ERROR_TITLES`); its title and time, never the traceback, which can
  hold a URL or a secret.

**Secrets** (the Slack bot token): once saved it never goes back to the browser.
`get_settings` returns `secrets[field] = {set, masked}`, the mask being the token's `xoxb-`
prefix. A saved secret shows masked with **Replace** (an input with Cancel).
`save_settings(values)` keeps a secret whose key isn't sent (or is null), stores a sent value
trimmed, and removes it for "". A save error that starts with a field's label (a bot channel
the bot has left) shows under that field as well as in a toast.

**Send a test** (`send_test(target)`, POST, `direct` or `channel`): uses the saved settings,
so the buttons are disabled while the page has unsaved changes. It returns `{ok, message}`:
sent, not set up yet (on Teams: pick the bot's escalation channel, or the bot can't reach
you yet), or the platform's error with a hint (`chat_notifications.describe_error` /
`error_hint`: Slack `invalid_auth`, `not_in_channel`, `missing_scope`…). A network error shows
only its kind, since its text can hold the URL. On Teams the page tests with **Send a test of
each kind**. The desk form's *Send test message*
(`chat_notifications.send_test_message`) uses the same wording. Tests:
`helpdesk/tests/test_chat_settings.py`.

**Send a test of each kind** (`send_test_of_each_kind`, POST, System and Agent Managers): one
sample of each kind, its text starting "Test:", through the senders the real messages use.
To the caller: mention, reminder, new ticket, task assignment, stand-up draft
(`chat_notifications.direct_route`, then the HD Notification's own email when chat can't reach
them and *Email people who can't be reached* is on) and the follow-up digest (the same, then
`follow_ups.email_digest`). To the channels: the escalation and the error digest
(`channel_route`), the stand-up summary of each department with a channel
(`standup.post_summary`), the alert notice and the repair line (`post_to_infra_channel`). It
returns `{ok, message, results, details}`; each result is a kind with how it went: sent by
the TBO Copilot bot, by Slack, by email, or not sent and why (no channel picked, the bot is
off or left the channel, it has no personal chat with you, its post failed, or the platform's
error). The page shows `details`, one line per kind. With chat off, the
message adds that real notifications still go by email. Tests:
`helpdesk/tests/test_teams_one_bot.py`.

Settings → Follow-ups links here from its Delivery section ("Where do messages go?").

## Copy

- Buttons say the outcome: Save changes, Create policy, Add department, Invite agents, Send
  invites, Make a copy, Test connection, Sync now.
- Errors say what happened and what to do ("Save your changes first", "Add a name and at
  least one member, then create the team.").
