# TBO Copilot: a guide for each role

Who does what, what Copilot sends you, and what you press. The full reference is [tbo-copilot.md](tbo-copilot.md). Who holds each role is set in **HDS Copilot Settings → People** (every customer) and **HD Customer → Copilot People** (one customer); see "People" in the reference.

## The customer (on their ERP site)

- **Support button:** opens the chat with TBO Copilot. Write what happened in your own words; Copilot answers from TBO's guides, or asks a few questions and raises a ticket. **Talk to a person** hands you to TBO's team at once: from then on a person answers you in the chat, and when they resolve it the chat asks "Is it fixed?".
- **After the ticket is raised,** the same chat is the ticket's channel: the team answers there, and what you write reaches them, even while the AI is switched off. If a message cannot be sent, it stays in the box and the chat says so; press Send again.
- **Stages** show where your ticket stands: Working on it, Waiting for you, With our team, Fix scheduled, Resolved.
- **Resolved:** press **It's fixed** to close the ticket, or **Still broken** with what is still wrong. The question comes again after every fix.
- **The ticket form** (sites without the chat): a comment you add is your reply; the team hears it.
- Nothing on your site is changed without a TBO senior's approval, and every change is logged on your site.

## An agent (TBO Support)

- **The ticket's Copilot chat** (on the ticket page) shows what Copilot found, its draft reply and its buttons. Copilot never sends anything to the customer by itself: you read the draft and send it.
- **Writing to the customer in the chat:** on a ticket the customer raised from their chat, switch the box above
  **Send** from **Copilot** to **Customer** and write as in a chat; your words reach the customer's chat at once as
  your reply. **Edit** on Copilot's draft puts it in that box to change first. Your replies (from here or the
  Customer tab) show in the chat as "<your name> to the customer".
- **Buttons that ask for a reason** (Reject…, Undo…) open a box. A button that is refused says why in a message at the top.
- **The paperclip** attaches files to the chat (the panel and the ticket chat). A screenshot or copied file can also be
  **pasted** into the message box (Cmd+V, or Ctrl+V); the cross beside its name leaves it out before you send.
- **"What is waiting for me?"** in the Copilot panel or Teams lists your fix approvals, release and action approvals, and tickets waiting for you to choose who takes them, then each approval's card with its buttons. The same list comes at 09:00 each working day.
- **Answering in words:** "approve" or "reject" brings the card of what you mean, with its buttons, to press: the one Copilot just showed you, or the one on the ticket you are on. A typed word never approves anything by itself.
- **Asking about a fix:** after you approve an action, ask "what did you do?" or "what did the restart show?" in Teams or the panel: Copilot answers from what ran (the Press job and its result, who approved, the watcher's check), and the question shows in the ticket's Chat tab too.
- **The Copilot board's Done column** lists what Copilot finished in the last 30 days and what ended each ("Fixed by Copilot: …", "Fix deployed", "Answered").
- **"Open in TBO Copilot"** on a task opens it in the desktop app with its project's folders: in the task's dialog, in **Edit task** (from the project board or the checklist) and on the task's form. It shows for everyone who may use the desktop app, on any open task. Without the app, the notice offers **Install**.

## A project coordinator

- **Every new ticket** of your customers comes to you as a card (Teams, else the TBO Support panel), with who has it and who Copilot goes to.
- **Assign to:** pick a person (the customer's own people come first) and press **Assign**; **Keep** leaves it with whoever has it. The first choice stands; **Change** on the decided card picks again. Assigning the ticket by hand on the ticket page also ends the wait.
- **When no developer can take a ticket** (none set, or none working today), you are asked to choose. The card comes again at 06:45 on working days.
- **Every step of your customers' tickets** comes to you too: Copilot's diagnosis, a fix ready, approved or rejected, the deploy, resolved or reopened, failures, and each reply from the customer. **Mute this ticket** on a message stops one ticket.
- **Talk to a person:** when a customer asks for a person, the coordinator working today joins the ticket and handles the customer. Copilot stays out of that ticket: it does not look into it or write to the customer. Press **Start Copilot** on the ticket if you want its help; it then works for the team only.
- **You do not approve fixes or press Deploy**: that stays with the developers, fix approvers, Seniors and Leaders, even on a ticket you gave to yourself.
- You also write in the ticket chats of your customers, and hear risk alerts (with the settings' tick).

## A developer or fix approver

- **Fix approvals** reach you as a card with the change, its risk, its checks and **Approve** / **Reject…**. You never approve a fix you wrote; a fix in a sensitive area goes to a Senior.
- **Main, then fallbacks:** while you are on leave or Unavailable, the next person in Copilot People gets the work; a waiting approval moves to them the next working morning.
- **Deploy:** after the merge, press **Deploy** (Tonight). Approving an automatic deploy is enough: it needs no second permission.
- **Going live from a task** (desktop app): ask for your task's release to go live; the approver's card carries your request and your note.
- **Hand your open pull request to Copilot** (Phase 26): press **Ask to go live** on the task while its pull request is still open. Copilot fixes what CodeRabbit and CI find (at most 3 rounds, pushing to your branch and answering CodeRabbit), then sends one approval card to the customer's Fix Approver (a Senior for risky code); on Approve it merges, the release runs its sandbox check and deploys (now for low risk if you asked for now, else tonight). You hear every step. **Merge without CodeRabbit** on Copilot's card skips waiting for CodeRabbit (CI still counts). If you push yourself meanwhile, Copilot starts again from your commit.

## A Senior or a Leader

- **Seniors** decide sensitive fixes, data and settings corrections, releases that need a senior, **Deploy now**, and letting a release through without green CI or a staging check (with a reason).
- **Leaders** are the last resort: escalations, approvals nobody else could take, "Copilot needs a person", failed deploys, the AI budget, the weekly pilot email. With no Leader set, the Agent Managers get these, and the settings page warns.
- **Leaders also see everything** in TBO Support's notifications (the bell), never in Teams: each new ticket of every customer, and every step of every ticket (the same steps the coordinators get). Teams stays for what you must act on.
- **Deploy now** on a fix scheduled for tonight moves the same deploy to now.
- **Leaders** approve risky infrastructure actions when no Infrastructure Senior is working (a deploy, restore or new site; later: rollback, reboot, MariaDB), and take an alert when Copilot's action did not fix it.

## An admin (System Manager)

- **HDS Copilot Settings → People:** one row per role and person: Role, Person, Level (Main, Fallback 1–3), Active, Until (a temporary cover). A customer's own rows (Developer, Fix Approver, Project Coordinator) are on the customer, in **Copilot People**. **Who takes a ticket** (the owner, 28 Nov 2026): the customer's Ticket Owner (the Backup while away) and the ticket's developer: the customer's own Developers, then the common Seniors, then the common Developers, taking turns. Copilot's tasks and approval cards go to the developer, never the Ticket Owner. With no owner or backup working, the project coordinators choose. Alert tickets are seen only by the Infrastructure people, Infrastructure Seniors, Leaders, Project Coordinators and System Managers.
- **Who Copilot Goes To Today** (same page) shows every role and customer, who gets the work now and why, and warns about empty roles, no Leader, people who are not active agents, disabled accounts and ended covers.
- **Hand over someone's places** (button on the page): someone leaves or changes job. It counts first, then moves every row and their waiting fix approvals.
- **After a deploy:** `helpdesk.api.monitor.deploy_check` (System Manager) shows each app's version and commit and whether the last migrate finished.

## DevOps (Infrastructure people)

- **Press, AWS and repair actions** come to the Infrastructure people as cards (else Infrastructure Senior, else a Leader); a risky one, such as a bench deploy, goes to Infrastructure Senior (else a Leader). Nobody approves their own request. The card goes to the one person it is assigned to (the Infrastructure person working today, else Infrastructure Senior; a Leader only when neither can take it). When someone was passed over, the card says who and why, for example "Hana is asked as infrastructure (Fallback 1), because Gopal is on leave until Mon 1 Dec". It is in their Teams and their TBO Copilot panel, and the ticket's Chat tab shows them **Approve** / **Reject…** at the top; they decide in any of them, once. Everyone else on the ticket sees who it waits for.
- **Copilot on alerts (Phase 25):** when the watcher opens an alert, the TBO Copilot bot tells you ("Alert: …"), Copilot looks into it and posts what it found. Its messages go to the Infrastructure people and the Infrastructure Seniors working today, and to the project coordinators set on the alert's customer itself; not to its ticket owner, the developers or the coordinators for every customer. An alert that came in **by mail** (a Grafana mail) gets the same "Alert: …" card. If the TBO Copilot bot cannot reach you in Teams, you also get TBO Support's notice (bell, plus its Teams message or email), not only the Copilot panel; start a chat with the bot in Teams once to get the cards there. "The monitor went quiet" and an approval nobody was given reach both Infrastructure and Infrastructure Senior too. When one of its listed actions (back up, restart a bench, migrate or update a site) would help on a place it may change, you get an **Approve / Reject** card; nothing runs before that. Otherwise its card says what a person should do. Reply in Teams to ask it why. After an approved action, the watcher's next checks decide: healthy is "Fixed by Copilot"; still failing after 30 minutes goes to a Leader.
- **Alert tickets** (the watcher's and alert mails) are assigned to Infrastructure, then Infrastructure Senior, taking turns, never the customer's ticket owner; with neither working, the project coordinators choose who takes it. Its **follow-up tasks** (a disk filling, a certificate expiring) go to the Infrastructure person working today, else Infrastructure Senior, else a Leader, with a comment saying why. "pause auto-repair: <why>" and "resume auto-repair" in Teams work for you and the Leaders.
- **HDS Hub Settings → Monitoring** shows **Watcher last seen**; "Quiet" means no heartbeat for the quiet time.
- **A new site on Press (Phase 45):** say "create a new site acmeco" in Teams or the panel. Pick the bench group and the name (the part before Press's domain), press **Next**, tick the apps, pick the plan (with its price), say why, and press **Ask for approval**. An Infrastructure Senior (else a Leader) approves; Press then creates the site, and Copilot tells you when it is ready, with the Press dashboard link to open it (Login as Administrator). In the desktop app, ask the same in your own words. A taken or wrong name is caught before anyone is asked.
- **Deploy notices:** one per Press deploy (started, live, failed), naming every release in the night's train.
- **The watcher** reads the hub's `self_check`, which now includes the deploy state: a migrate that stopped half-way shows as patches still pending.
