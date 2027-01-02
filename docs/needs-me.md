# Needs me

One list of what waits for you, and the news apart from it. The bell shows how many things wait; a click opens the list,
and **See all** opens the page (`/needs-me`). On a phone the bell opens the page.

Code: `helpdesk/api/needs_me.py`, `helpdesk/chat_watch.py`, `desk/src/stores/needsMe.ts`,
`desk/src/components/notifications/`, `desk/src/pages/needs-me/NeedsMe.vue`.

## Needs me

Read from the work itself, not from notices, so it can't be cleared away: a thing leaves when it is done. Each thing is
there once, however many messages it has.

| What | Whose list | Past the time |
| --- | --- | --- |
| A customer's chat that waits for a reply (every channel, and the ERP chats) | who has it; with nobody on it, whoever watches the chats, else its team and the front desk | the response target passed (an hour when none is set), or the channel takes no free reply any more |
| The same chat, waiting longer than *Then tell ... after* | the person to tell, too | always |
| An open ticket that waits for us | who has it; with nobody on it, whoever watches the chats | its first reply or its solution is late |
| Someone mentioned you and you haven't looked (30 days) | you, once per ticket | never |
| A task to review, a meeting to approve | its approver | never |
| Your task due today or earlier | you | it is overdue |

- **Order:** past the time first; customers before mentions, approvals and tasks; then the longest wait. Chats that take no
  free reply any more come after those that can be answered.
- **Time:** a chat's wait is counted from the office's opening when the customer wrote while it was closed.
- **Take it** gives a chat or ticket nobody has to you, and opens it. If someone was quicker, it says who.
- At most 50 of each kind are shown; the counts are of all.
- A salesperson has no tickets, tasks or approvals here, as elsewhere ([departments](departments.md)).
- It is read again when a notice comes, when a chat moves while the page is open, and every two minutes.

## News

Every other unread notice, one row per kind: "12 code changes" instead of twelve lines. A click shows the newest five.
**Clear all** marks them read, or one kind with its tick. Mentions are never cleared by it, and what came after you looked
stays. A notice about something in *Needs me* isn't repeated here. **All notices** has every notice, read ones too.

## Who watches the chats

*Needs me* → **Who watches the chats**, or *Messages* → *Waiting for a reply* → **Change**, for whoever may change
*HD Chatwoot Settings* (System Managers):

- **Watches every day:** one person who works in Messages. Every chat and ticket nobody has taken is on their list, and a
  late chat nobody has is told to them in place of the whole team. Nothing is assigned to them by itself.
- **When they are away:** takes over by itself on the watcher's leave days (HD Leave; a half day counts as working). With
  both away, the chat's team has it.
- **Remind the person who has it after**, **Then tell** and **After:** the late notices
  ([messages](messages.md), "Late replies"). These are for chats; tickets keep their own reminders.
- **Office opens / closes:** the office's hours on working days. Empty: the default SLA's hours. The AI's welcome uses
  them too.

A chat of a purpose only its team sees is never shown or told to a watcher outside that team.

Tests: `helpdesk/tests/test_needs_me.py`.
