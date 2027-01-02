# TBO Copilot (hub side)

TBO Copilot is the AI support engineer: a customer's ticket comes in, a worker investigates it on a sandbox, the hub routes the result (explain, fix, hand over, ask), one person approves a change, and the customer is kept informed on their own ticket. The design and the build plan live in the `tbocloud/tbo-copilot` repository (`docs/tbo/system-design.md`, `build-plan.md`, `phases/`). This page describes what is implemented in `helpdesk`.

Code: `helpdesk/copilot/` (one module per concern), `helpdesk/api/copilot*.py` (endpoints). Doctypes are prefixed `HDS Copilot …` and named `TBO-<KIND>-.YYYY.-.#####` like the other hub doctypes.

## Settings (`HDS Copilot Settings`)

| Field | Meaning |
|---|---|
| Enabled | A Copilot run starts for every new ticket of a customer with **Copilot enabled** (HD Customer) |
| Shadow mode | On by default. Copilot investigates and notes its diagnosis for the team only: the customer sees no stages and no portal question, no hand-over Task is created, and agents rate each diagnosis (see **Shadow mode** below). Switch it off only when the ratings show Copilot is right often enough |
| Hand-over project | Tasks for hand-overs go here when the customer has no project of their own |
| Lease minutes | A worker keeps a run alive by heartbeat; after this long without one the run is given back to the queue (default 5) |
| Max lease losses | After this many lost leases the run fails and a person is told (default 3) |
| Min confidence | An investigation below this confidence (0 to 1) is treated as unclear (default 0.6) |
| Messages to the customer | One row per stage (Received, Working on it, Fix scheduled, Resolved, With our team, Waiting for you); an empty or missing row uses the built-in text in `helpdesk/copilot/settings.py`. Placeholders: `{date}`, `{resolution}` |
| Press URL, API key and secret, team | Copilot's own Press user in TBO's Press team, for deploys (see **Deploying through Press**). Without them Deploy is refused and Mark deployed stays the way |
| Deploy window starts, ends, timezone | Deploy Tonight goes out in this window (default 21:00 to 06:00, Asia/Riyadh) |
| Wait for Press (minutes) | How long a deploy waits for a reason of its own (the merged commit not yet on the bench, Press not answering) before it moves to the next window (default 60). Waiting for another deploy has no limit (Phase 46) |
| Check after deploy (minutes) | How long the check after a deploy may keep asking a site that does not answer (default 30) |
| Skip Press's backup | Test benches only (off by default): Press updates the sites without a backup first, so a failed update cannot be restored from one. The Deploy dialog says so. Leave it off for customers' live sites |
| Auto-deploy categories | Empty in the pilot. Root-cause categories or risk levels, one per line, whose approved fixes are scheduled for the window by themselves |
| Feedback tasks go to | The project that "report a problem" files its tasks in (Phase 21); empty: HDS Hub Settings' internal project |
| Teams app version, privacy page, terms page | The Teams app package's version (raise it for every update: Teams refuses a version it already has; empty: TBO Support's own version) and the pages its listing links to (empty: the hub's address) |

`helpdesk/copilot/settings.py`: `get_settings()`, `is_enabled()`, `is_shadow()`, `template_for(stage)`.

On HD Customer: **Copilot enabled** opts the customer in; **Assigned developer** receives the task when Copilot hands a ticket over to a person.

## Site registry (`HDS Site Registry`)

One row per customer site and environment (Production, UAT, Sandbox): the customer, the connection it is reached through, the site URL, and its apps (`HDS Site App`: app, GitHub repository, branch, deployed commit, drift status). A customer and connection have one Production row.

`helpdesk/copilot/registry.py`: `registry_for_ticket(ticket)` finds the Production site by the ticket's connection, else by its customer; `apps_for(registry)` hands the apps to a worker as plain dicts.

A row is created by hand; then **Refresh from the site** on the form (`helpdesk.api.copilot.refresh_site_card`, System Manager) reads every app the site runs through its connection (`get_code_identity`): the repository (from the git remote; an app reported without one keeps the repository already on the card), the branch (an app on no branch keeps the card's: a site on Press runs a commit, not a branch), the deployed commit, and Drift when the site's code has uncommitted changes. A sandbox copy needs all of them. For a site on TBO's Press, its Press site name and release group (the bench) are typed in once. **Refresh from Press** (`helpdesk.api.copilot.refresh_site_card_from_press`, write access to the card) then reads the bench from Press: each app's branch becomes the one Press deploys it from (releases follow that branch, so a Press site's card needs this once), an empty repository is filled from Press, an app whose Press commit differs from the one the site reported is marked Drift (the site's own commit stays), and **Other sites on the bench** lists the sites that share its code. A card the site already filled keeps exactly the site's apps: a shared bench holds every site's apps, so Press's other apps are only listed (`bench_only` in the answer), never added. An empty card is filled from Press.

**Before every run the card is read again** (`registry.refresh_for_run`, when a worker claims a run or a fix job): a deploy made outside Copilot, from Press's dashboard for example, would otherwise leave the card behind, and the worker would read older code than the site runs. It is one quick read through the connection (8 seconds, no retry), skipped when the card was read in the last 2 minutes. The run records what changed (`site_refreshed`, each app's old and new commit), or that the site did not answer (`site_not_refreshed`), in which case the worker reads the commits the card had; the run context says when they were read (`site.apps_read_at`).

## Runs (`HDS Copilot Run`, `helpdesk/copilot/runs.py`)

A run is Copilot's work on one ticket. It starts when a ticket of a customer with **Copilot enabled** is created (settings **Enabled** on), or when an agent starts one; a ticket has one active run at a time (`custom_copilot_run` points at the latest). Every change of state writes an `HDS Copilot Event`, mirrors the stage on the ticket (`custom_copilot_stage`, `custom_root_cause`) and publishes `helpdesk:copilot-run` with the ticket and run names to the ticket's room, nothing more.

| From | To | Who | When |
|---|---|---|---|
| — | Queued | hub, agent | the ticket arrives; Start Copilot; a follow-up after the customer's reply |
| Queued | Investigating | worker | `claim_job` |
| Investigating | Queued | hub | the lease expired (fewer than **Max lease losses** times) |
| Investigating | Failed | worker, hub | `submit_result(failure)`; too many lost leases (a Leader is told) |
| Investigating | Explaining | hub (router) | question, not_allowed_request, customer_mistake, unclear |
| Investigating | Preparing Fix | hub (router) | wrong_setting, bug, data_damaged_by_bug |
| Investigating | Handed Over | hub (router) | core_issue |
| Explaining | Answered | hub, agent | the agent sent the reply |
| Answered, Handed Over | Closed | customer, agent, hub | the customer confirmed |
| Answered, Preparing Fix, Handed Over | Escalated | customer, agent | the customer reopened; a person takes over |
| Preparing Fix | Awaiting Approval | hub | the fix's pull request is ready for review (see **The fix**) |
| Awaiting Approval | Approved | agent | the one approval |
| Awaiting Approval, Approved | Preparing Fix | agent, hub | rejected with a reason; the pull request went back to draft or was closed |
| Approved | Awaiting Approval | hub | new commits arrived after the approval |
| Approved | Merged | hub | the hub merged it |
| Preparing Fix, Awaiting Approval | Merged | hub | merged on GitHub without the approval (recorded, a Leader told) |
| Merged | Resolved | agent | Mark deployed, after an engineer deployed it |
| Merged | Deploying | hub | Press started the deploy (or the bench already runs the merged commit) |
| Deploying | Verifying | hub | Press updated every site |
| Verifying | Resolved | hub | the check after the deploy passed |
| Merged, Deploying, Verifying | Escalated | hub | the deploy or the check failed |
| Resolved | Closed, Escalated | customer, agent | the customer confirmed, or reopened |
| any active state up to Approved | Cancelled | agent | Cancel |

An undo is a run of its own (`kind` revert, `reverts` the run it undoes); see **Deploying through Press**.

A run started while **Shadow mode** is on is a shadow run (`shadow`) for its whole life, whatever the setting says later. `base_app` and `base_commit` (set with `start_run(..., base_commit=, base_app=)`) make the worker read that app at that commit instead of the deployed code; the evaluation uses them to put Copilot in front of the code as it was before a known fix.

**Leases.** A claim gives the worker a token for **Lease minutes**; `heartbeat` extends it, and every later call must carry it. The cron `*/5` (`expire_stale_leases`) sends a run whose lease ran out back to the queue, or fails it after **Max lease losses**. A cancelled run keeps its token so the worker's next heartbeat is answered with `cancel`.

**Router** (`helpdesk/copilot/router.py`). `submit_result` with `kind: investigation` is validated (`root_cause_category` among the nine, `confidence` 0–1, bounded strings and lists) and routed by the table above; a confidence below **Min confidence** is treated as `unclear`, with the reported category kept in the run's investigation JSON.

## Worker API (`helpdesk/api/copilot_worker.py`)

POST only, for users with the role **Copilot Worker** (created on migrate, no desk access; give it to a worker user with API keys).

| Call | Does |
|---|---|
| `claim_job(worker_id, free_slots=1, capabilities="", run="")` | the oldest queued run, or the named one when it is queued (an evaluation claims exactly the runs it started): `{run, lease_token, lease_expires, context}`, or `{}` |
| `heartbeat(run, lease_token, stage="")` | keeps the lease; `{ok, action: continue or cancel}` |
| `post_events(run, lease_token, events)` | stores `[{seq, type, payload}]`; a repeated `seq` is ignored; payloads over 16 KB are cut and marked |
| `submit_result(run, lease_token, result)` | `{kind: investigation, root_cause_category, confidence, summary, evidence[], proposal{}, customer_message, questions[], cost{tokens_in, tokens_out, usd, model}}` or `{kind: failure, reason}`; the run keeps the tokens and the model |

The context holds the ticket, its triage fields, the customer, the registered site and its apps, the last 20 messages, the file list and earlier runs, whether the run is a shadow run, the base app and commit when set, and `models`: for `investigate`, `fix` and `review`, each AI provider section in the hub's order with that job's model (Models per job, else the section's model) and its price per million tokens. Never credentials: the worker holds its own provider addresses and keys and uses only the sections it has a key for ([AI providers](ai-providers.md#models-per-job)). Events are kept 90 days.

**The worker's AI cost.** The `cost` in `submit_investigation` and `submit_change` may carry `stages`: one entry per job and model (a stage that moved to its fallback model has two). Each becomes an HDS AI Usage Log row with the run, its ticket, the job and `fallback`, once per run, job, attempt and model, so a ticket's hub and worker AI cost show in one report.

**Trying it without a worker:** `bench --site <site> execute helpdesk.test_utils.run_fake_worker --kwargs "{'category': 'bug'}"` claims the oldest queued run and reports that root cause with demo text (`abandon: True` claims and stops, to watch the lease expire; `ticket: '0042'` starts a run for that ticket first).

## After the worker reports (`helpdesk/copilot/router.py`, `customer.py`)

| Root cause | Run | The customer sees | What else happens |
|---|---|---|---|
| question, not_allowed_request, customer_mistake | Explaining → Answered when the agent sends | Working on it → **Resolved** ("please confirm, or reopen") | the worker's `customer_message` lands in the agent's suggested-reply card; nothing goes out by itself |
| unclear (or confidence below the setting) | Explaining → Answered when the agent sends | Working on it → **Waiting for you** | the questions land in the card; the customer's reply (email, portal or their site) starts a **follow-up run** |
| wrong_setting, bug, data_damaged_by_bug | Preparing Fix | **Working on it** | continues in the next phases (sandbox, pull request, approval) |
| customization_request | Explaining → Answered when the agent sends | Working on it → **With our team** | the explanation says it is a change, not a fault, and offers an estimate; a live run makes the ticket a Customization by itself (`customization.estimate_from_copilot`), with Copilot's hours unless triage or an agent estimated it already, and its draft of **What we will build** and **Done when** (a shadow run leaves the ticket alone); the agent checks the estimate card and sends it; once the customer approves it, **Build with Copilot** (see **Builds of approved customizations**) |
| core_issue | Handed Over | **With our team** | a Task for the customer's developer (Copilot People) in the customer's open Project (else the hand-over project); without a project a Leader is told |

Every diagnosis is an internal note on the ticket (category, confidence, summary, evidence, proposal), credited to the hub's automation user.

**Stages on the customer's site.** A stage is delivered once per run, stage and text: to a connected site whose client advertises `hub_api_v1` as an update row on its Support Ticket (the raiser is notified there), and as an internal note on the hub ticket; `custom_copilot_stage` mirrors it. An older client gets no stage (its status is still pushed as before). The texts come from HDS Copilot Settings. A site that cannot be reached is logged once an hour per ticket; the stage still shows on the hub.

**Confirm and reopen.** On the customer portal the ticket page shows "Is this solved?" while the stage is Resolved (`helpdesk.api.copilot.get_resolution` / `decide_resolution`); on a connected site the customer presses the same buttons on their own ticket and the sync relays the answer. Confirmed closes the ticket (through the controller) and the run. Reopened needs a note, reopens the ticket, escalates the run, creates the hand-over Task and tells the developer (or the managers); the customer sees **With our team**.

**Shadow mode.** A shadow run does everything above for the team and nothing for the customer:
- stages are recorded as events only (`shadow: true`, `pushed: false`), with no note on the ticket and no `custom_copilot_stage`, so the customer's site, the portal question and follow-up runs stay untouched;
- the diagnosis note is marked "(shadow)" and asks the agent to rate it;
- explanations and questions still land in the suggested-reply card, where the agent decides;
- a core issue is not handed over (an event `hand_over_skipped` records it).

**Rating a diagnosis.** On a run with a diagnosis, the agent presses **Rate diagnosis** in the ticket's Copilot chat and chooses **Right**, **Partly** or **Wrong**; Wrong needs the root cause the agent found, and a note is optional (`helpdesk.api.copilot.review_diagnosis(ticket, verdict, root_cause, note)`, agents with read access to the ticket). The run keeps the latest rating (`review_verdict`, `reviewed_root_cause`, `review_note`, `reviewed_by`, `reviewed_at`); every rating is also an event. The ratings measure Copilot before shadow mode is switched off.

**On the ticket page** everything Copilot does is in the ticket's **Copilot** chat (Phase 11, see Ticket chat): start a run, see where it stands, rate the diagnosis, cancel it, start again. The old Copilot dialog (HD Form Script "Helpdesk Copilot Actions") is removed on migrate. API behind it: `helpdesk.api.copilot.start_run`, `get_run`, `review_diagnosis`, `cancel_run` (agents), which the chat's buttons call as the person.

**Connections** record `client_version` and `client_capabilities` from registration and the daily health check (`helpdesk/client_api.py`: `call`, `hub_api`, `supports`).

## The fix (`helpdesk/copilot/fixes.py`, `approvals.py`, `risk.py`, `github.py`)

A run at Preparing Fix needs a code change. Until the worker can open pull requests (Phase 1c-2), a developer makes the change; the hub holds it, asks one person to approve it, merges it, and tells the customer once it is deployed.

1. **The fix task.** A live run gets a Task "Copilot fix: <subject>" in the customer's open project (else the hand-over project), assigned to the customer's **Assigned developer**, with the diagnosis and the instruction to open a pull request that says `Closes TASK-…`. A shadow run gets it from **Create fix task** in the ticket's Copilot chat. With no project at all the run says so on the ticket.
2. **The pull request.** The GitHub sync links it to the task and calls `fixes.on_pull_request`. The hub puts the **hold label** (`no-auto-merge`, a setting) on it: the org merge bot and the repository's auto-merge workflow skip pull requests with that label, so nothing merges it before the approval. A draft waits; when it is ready, an **HDS Copilot Approval** is opened for its head commit, with the changed files, the risk and the checks, and assigned. One pull request per fix: while the run's own is open, another that closes the same task is left alone (an event says so) and is followed once the first is closed.
3. **The risk** (`risk.py`, fixed rules on the changed files): accounting and tax, stock, payroll, permissions, migrations, `hooks.py`, doctype JSON, raw SQL writes, dependencies or CI make it **high** and **sensitive**; more than 300 changed lines make it high; no test makes it medium; otherwise low. Each reason is listed on the card.
4. **Who approves.** Copilot People (see **People**): the person a coordinator chose for the ticket (never a coordinator who is only that), then the Fix Approver chain (the customer's fix approver, its developers, the common developers, the common Fix Approvers, the Seniors, the Leaders; **Project Coordinators never approve**, Phase 24), the first with someone working today, the one with the fewest waiting approvals; a sensitive fix only a **Senior** (with no Senior set, the Leaders); never the people the fix task is assigned to. The approver hears it by chat or email with a link to the ticket; a sensitive one, and any approval that waits past **Escalate after**, also goes to the team's channel.
5. **Deciding** (`approvals.decide`, row lock): the first decision wins. **Approve** with the planned deploy date: the hub re-reads the pull request, and if new commits arrived the approval is superseded and a new one opened. **Reject** needs a reason, which goes to the task and the pull request; the run goes back to Preparing Fix, and the rejected commit is not asked again: the developer's next push opens a new approval.
6. **The merge** (`fixes.try_merge`): when the head is still the approved commit, every check run passed (success, neutral or skipped) with the commit status green or absent, and GitHub calls the merge clean, the hub merges with the approved commit pinned (GitHub refuses with 409 if the head moved), using the repository's own method as the org merge bot chooses it (merge commit where allowed, else squash, else rebase). It retries on every check webhook and the 10-minute refresh. A lasting block (failing checks, merge conflicts, a branch behind its base, a review GitHub requires) is told to the approver and the developer once, in plain words; GitHub still settling the merge state (`unknown`, `unstable`) is a quiet wait. Each finished workflow also updates the checks on the card. After merging, the hub replays the merged pull request through the task sync, so the fix task completes at once; GitHub's own webhook arriving later changes nothing, because the sync acts once per change of state. The customer then sees **Fix scheduled** with the planned date.
7. **Merged elsewhere.** A pull request merged on GitHub without the approval moves the run to Merged too, with a note on the ticket, an event and a Leader told.
8. **Deploy, or Mark deployed.** A site on TBO's Press is updated with **Deploy** (see **Deploying through Press**). Otherwise, after an engineer deploys the merged fix by hand, **Mark deployed** in the dialog resolves the run; the customer is asked to confirm (Resolved), as in Phase 1a. Mark deployed is refused while a deploy is waiting or running.

The GitHub token in Settings → GitHub needs, on the repositories Copilot fixes: Contents read and write (to merge), Pull requests read and write (the pull request, labels, comments), Commit statuses read, and Checks read. GitHub gives no fine-grained personal token Checks read; with one, give it Actions read instead: the hub then reads the commit's GitHub Actions workflow runs, the card says that only those were seen, and GitHub's own merge state still has to be clean. Those repositories must also be allowed in the sync. Copilot follows pull requests only while the GitHub sync is on: switched off, the refresh says so and nothing acts on GitHub's events. Crons: `fixes.refresh_open` every 10 minutes (reads every open fix's pull request from GitHub and replays it as its webhook would have; finds one that says `Closes TASK-…` but never reached the hub, and moves on to a new pull request when the run's was closed), `approvals.remind_and_escalate` every 15 minutes (a reminder after **Remind after** hours, then a senior or the Agent Managers after **Escalate after** hours). API (agents): `helpdesk.api.copilot.create_fix_task`, `decide_fix(ticket, approve, note, deploy_date)`, `refresh_fix`, `mark_deployed`; `get_run` returns the fix card (deploys: see below). When the Task of a Copilot fix completes on the merge, its note on the ticket says to deploy and press Mark deployed instead of "Reply to the customer".

## Copilot's own fix (Phase 1c-2: `fixes.request_copilot_fix`, `github_app.py`)

Copilot writes the fix itself instead of a developer (Phase 11). After a live bug diagnosis at the Fix level, it **starts the fix by itself** and asks once, when the fix is ready. It asks **before** editing when `fixes.needs_asking` gives a reason; the ticket's chat then shows **May Copilot fix this?** with Yes and Not now. The reasons:

- the cause is data or settings (`data_damaged_by_bug`, `wrong_setting`, a correction);
- the diagnosis names a sensitive area (the `risk.SENSITIVE_PATHS` rules on its files and code evidence: accounting and tax, stock, payroll, permissions, migrations, hooks, doctype definitions, dependencies, CI);
- the diagnosis rates the fix high risk;
- **Ask Before Every Fix** is on (HDS Copilot Settings → Ticket Chat).

**Let Copilot fix it** (the chat's button, or "fix ticket 0009" in Teams or the panel) asks it for one run, live or shadow. All of these use the same checks (`fixes.fix_refusal`).

1. **The fix job.** Asking queues a fix job on the same run, still at Preparing Fix (`fix_requested`, `fix_status` Queued). It also makes sure the fix task exists, because the pull request must say `Closes TASK-…`. A worker that can fix (`claim_job(..., capabilities="fix")`) claims it with a lease, as for an investigation. Its context adds the diagnosis and `fix`: the task, the branch to push (`copilot/TASK-…-r<run>-a<attempt>`), the site's repositories, the dollar cap and Copilot's commit email.
2. **The push key.** `copilot_worker.repo_token(run, lease, repository)` gives the worker a GitHub App key for **one repository of the run's site card**, valid an hour, allowed only to push and open the pull request. Any other repository is refused.
3. **The report.** The worker opens the pull request and reports it with the MCP tool `submit_change`: repository, number, head commit, and what it tested on the sandbox copy (each check pass, fail or not run). The hub keeps it on the run (`change`), ends the lease and follows the pull request at once, so the approval opens with the results. The card shows them under "Tested by Copilot", and says when they belong to an older commit than the pull request's head.
4. **Who approves.** When the GitHub App opened the pull request and every commit carries Copilot's commit email, nobody on the fix task wrote it, so the customer's developer may approve it. If a person added commits, the 1d rule applies again.
5. **When it fails.** A failure report (`submit_result` with `kind: failure`) sets the fix to Failed. The run stays at Preparing Fix, and the reason goes to the fix task and to its developer. A worker that stops reporting is tried again until **Fix attempts per run** (2) are used, then the same happens.

**The GitHub App** (HDS Copilot Settings: App ID and private key): when it is set up, every Copilot call to GitHub uses an installation key for the repository in question, and the search for an unlinked pull request asks each owner of the site's repositories. Without it, the personal token in Settings, GitHub is used as before. It also lets the hub read check runs, which a fine-grained personal token cannot.

## Builds of approved customizations (Phase 8: `fixes.request_build`, `api.customization`)

A customization the customer approved in writing goes the way of a Copilot fix. The estimate carries **What we will build** and **Done when** (one check per line); the customer approves that text with the hours, and the approval keeps its hash (`customization.approved_scope`; see `docs/ai-customization-pipeline.md`).

1. **Build with Copilot** (the ticket's Copilot chat, or "build ticket 0004" to the staff assistant, behind Yes; `helpdesk.api.copilot.build_customization`, POST, write access to the ticket). It is refused, with the reason shown in the dialog, unless: Copilot found a `customization_request`; HDS Copilot Settings → **Copilot Builds Approved Customizations** is on (off by default); the estimate is Approved and its hours, scope and checks are still what the customer approved (an edit means sending it again); it has a scope and at least one check; its hours are within **Max Build Hours** (default 8; bigger goes to a developer); the customer is at the Fix level or above; the site card lists a repository; and no build is running. When a customer approves a buildable estimate, the ticket's agents are told "Copilot can build it".
2. The run keeps the approved scope (`build_scope`: scope, checks, hours, who approved and when, the hash) and moves Explaining or Answered → Preparing Fix (agents only). A run closed in the meantime gets a new `code` run that carries the investigation on. The ticket's open task is used (Create task on the estimate card), else a Task "Copilot build: …" is made, and the fix job is queued.
3. The worker's job context gets `fix.build` (scope, checks, hours, hash) and the budget **Dollar cap per build** (blank: twice the cap per fix). It builds only the scope, in the customer's app, with one test per check that fails before the change and passes after, and reports them as `check_results` with `submit_change` (check, test, before, after: pass, fail or not_testable, note).
4. The approval binds the scope: its payload carries `build` and `scope_hash`, and the hash is part of `payload_hash`. The approval dialog and the Teams card show **what the customer approved** next to the change, and each check with its result ("no test" when none was reported).
5. Merge, Deploy and the check after are a fix's. The customer reads "We are building the change you approved", "Your change is ready and will go live on …" and "Your change is live. … Please check it", built in (`settings.BUILD_TEMPLATES`); Confirm or Reopen as for fixes, and a reopen goes to a person.

The weekly pilot report counts builds started, merged and reopened, their estimated hours and their AI cost.

## Deploying through Press (Phase 2: `press.py`, `deploy.py`, `verify.py`)

After the merge, a person presses **Deploy** on the ticket's Copilot card: **Tonight** (the next deploy window; inside the window, at once) or **Now**. The Fix Approvers for every customer, the Seniors, the Leaders and the Agent Managers may deploy Tonight, and so may whoever may decide the customer's fixes (Copilot People and its fallbacks) once the fix was approved, never its authors (a fix merged on GitHub without its approval stays with the first group). Only the Seniors, the Leaders and the Agent Managers may deploy Now, and a bench other customers' sites share needs a Senior. An automatic deploy after an approval needs no second permission: the approval was the go. Deploy now on a fix already scheduled for tonight moves that deploy to now, under the same rules. If other customers' sites share the bench, only a senior may deploy, and they stay on their old code: Press's normal update moves only the sites it is given, and keeps every other app at its last deployed commit. TBO Support's own site may share the bench too (TBO's demo bench does): it is not another customer, it never moves (a site card naming it is refused), and its code stays as it is. The Deploy dialog lists the exact sites it updates before it is pressed, and pressing it approves that set: the deploy request keeps them as a fixed list (a change to it is refused), and only those rows go to Press. The card lists the sites left on the bench under **Not moved**; until they move, Press runs the old and the new bench side by side.

**What moves.** The Press site of each of the customer's Production site cards on that bench, with the merged commit of the app whose repository the fix changed. The request (`HDS Deploy Request`, `TBO-DEP-.YYYY.-.#####`) lists the sites, the app with its old and new commit, and the other sites on the bench.

**The steps** (the cron `deploy.run_due`, every 5 minutes):

1. **Scheduled** until its time.
2. **Starting.** When its time comes (Tonight's window, or Now) it first checks that no deploy is running (Phase 46, below): no other Copilot deploy going out or being checked (a lock, freed after 3 hours at the latest), none building (Copilot's build slot), nothing at work on TBO's Press on any bench group, no deploy approved earlier still waiting, and Press not deploying that bench. If one is, it is **Waiting for Press** until that finishes, with no time limit, and the approver and the person who pressed Deploy hear it once. The merged commit must also be Press's next release for the app (else the hub asks Press to fetch it and waits); that wait is its own, and after **Wait for Press** minutes it moves to the next window. When it starts, the approver and the person who pressed Deploy hear it ("Deploy TBO-DEP-… started on Press for …"). A bench that already runs the merged commit goes straight to the check.
3. **Deploying.** `deploy_and_update` for those sites only, with Press's backup first (unless **Skip Press's backup** is on) and Press's check that the update will not fail; the run is Deploying. The hub follows each site's Site Update. Failure, Fatal, Recovered or Recovery Failed (Press puts the site back on its old code), or no answer in 2 hours, fails the deploy. It also reads the bench's newest Deploy Candidate Build (Deploy Candidate itself has no status on TBO's Press): a build in Failure fails the deploy at once, with a link to the build, since Press then updates no site. Agent Jobs are not read: some fail by design on TBO's Press ("Add User to Proxy" on every new bench) without the deploy failing. With Press's new deploy flow on (Release Pipelines, as on TBO's Press) the hub follows the same Site Updates.
4. **Checking.** The run is Verifying, and the hub checks the site through the customer's connection: it runs the merged commit; no error signature since the deploy began that the week before did not have (the connector's own left out); the scheduler is on and maintenance mode off; the documents the diagnosis names still open. A site that does not answer is asked again for **Check after deploy** minutes. A ticket without a connection is not checked, and the card says so.
5. **Succeeded.** The run is Resolved, the customer sees Resolved ("The fix is live") and is asked to confirm, and the approver and the person who pressed Deploy hear it finished ("Deploy TBO-DEP-… finished: live on … and checked").

**When it fails**, the request is Failed with Press's reason or the failed check, the run is Escalated, a note goes on the ticket, and the approver, the person who pressed Deploy and the Leaders are told. **Cancel deploy** works while the request has not started.

**Undo the fix.** On a run whose merged fix went wrong (Escalated or Resolved), an approver or Agent Manager presses **Undo the fix** with a reason. The hub asks GitHub for its own revert of the merged pull request (`revertPullRequest`; with the GitHub App when it is set up) and starts a revert run with its own task ("Copilot revert: …"); the revert pull request says `Closes` that task and goes through the one approval and the merge like any fix, then Deploy (Now, for a senior). The ticket's card follows the revert run. The customer hears nothing from it: its stages are recorded as events only. One undo per run. A database restore from Press's backup stays a person's decision.

**Automatic deploys.** With **Auto-deploy categories** filled (empty in the pilot), a fix whose root cause (for example `bug`) or risk level (`low`, `medium`) is listed is scheduled for the window by itself when it merges, on its approver's behalf. Never a sensitive or high-risk fix, an undo, or a bench other customers' sites share; whatever stops it is an event (`auto_deploy_skipped`) and Deploy stays with a person.

**The Press client** (`press.py`) posts `{Press URL}/api/method/<method>` with `Authorization: token <key>:<secret>` (and `X-Press-Team` when set) and shows Press's own message on a refusal. The key goes only to an `https://` Press URL, with certificate checks, and a redirect is refused, never followed. Press has no narrower role for an API user, so keep the key on the hub and, where Press's web server allows, accept it only from the hub's address.

API (agents): `helpdesk.api.copilot.request_deploy(ticket, when)`, `cancel_deploy(ticket)`, `undo_fix(ticket, reason)`; `get_run` adds the deploy to the fix card (status, time, sites, other sites on the bench, the check, the error).

**When a deploy goes wrong (runbook)**

1. Read the card: Press's reason, or the check that failed.
2. **Press failed the update** (Recovered): Press put the site back on its old code from its own backup. Open the site to confirm, read Press's Site Update for the step that failed (often a patch), then fix forward with a new fix, or Undo.
3. **The check failed after a good update:** the site runs the new code. If the customer is hurt, Undo and deploy the revert Now (a senior); otherwise fix forward.
4. **Data changed by a failed patch:** only a person restores from Press's backup (the site's Backups on Press), after telling the customer.
5. A deploy stuck in Deploying fails by itself after 2 hours; a lock left by a crash frees itself after 3 hours, and Copilot's build slot 20 minutes after nothing follows its build any more.

**One deploy at a time, day or night (Phase 46, `build_line.py`; the owner, 18 Dec 2026).** The owner: "if a person ask deploy, and after arun approval check any deploy currently running - if yes then copilot wait until that finish - also inform arun and user other deploy is running now after that i will deploy that only - not need again send request - after starting their deploy just inform them started and notify them when finishes also". Every Copilot deploy that builds follows it: the Press deploy action (Press tools), a customer's fix and a release or pull request taken live.

- **The approvals don't change.** The card goes to the approver as before; Tonight and Now for a fix are as before (a Tonight deploy checks when its time comes).
- **After the approval, Copilot checks whether any deploy is running** (`build_line.turn`): a Copilot deploy building (one build slot in Redis, `copilot:build-slot`, held from the start until Copilot sees Press's build end, renewed while the build is followed, lapsing 20 minutes after that stops), anything at work on the Press team Copilot sees on any bench group (`build_line.press_busy`: a Deploy Candidate Build pending, preparing or running, a Release Pipeline running, a Site Update running; records left at work more than 12 hours are not counted), or a deploy approved earlier still waiting. Copilot sees only its own Press team; when Press cannot answer the look, the deploy goes on to Press, whose own checks still refuse a second deployment.
- **If one is running, it waits until that finishes**, with its approval kept: no new request, no new card, no time limit and no "still waiting" message. The person who asked and the approver hear once, in plain words: "Another deploy is running now. Yours starts as soon as it finishes; no need to ask again." The Infrastructure people (a Press action) or the deploy notice people (a fix or a release) get one line with the reason. The Press deploy action looks again every minute (`press_tools.start_waiting_deploys`), a fix or a release every five (`deploy.run_due`).
- **Oldest approval first.** Waiting deploys start in the order they were approved (a fix: when it became due), whichever path they came by (`copilot:build-line`, a Redis sorted set). A waiter keeps its place while its cron keeps looking at it (`copilot:build-line-seen:<name>`, 12 minutes): one that ended, or whose cron stopped, drops out. A deploy waiting for a reason of its own (its commit not on Press yet), or one that cannot even be looked at (an error), is out of the line and holds up nobody.
- **When nothing is running it starts**, and the person who asked and the approver hear it started; when the build ends they hear it finished or failed, as before.
- **Press's one-deployment guard** (Arun's `tbo_press_guard`, 17 Dec 2026: "Another deployment is in progress (…). Only one deployment can run at a time. Please try again after it finishes.") refusing a deploy because of a build Copilot cannot see (another team's) counts as "still running": the deploy keeps waiting and tries again at the next look (told once, if it was not told already). The refusal is matched by its words in one place (`build_line.REFUSALS`). Any other refusal fails as before.
- **Other Press actions** (decision 3a): a restart, a site update or a new site that the guard refuses waits and tries again the same way, with the same one message; they take no place in the line.

## Releases of every merge (Phase 7: `releases.py`)

Every merge into a branch a customer's site runs reaches the site the same way as Copilot's fixes, whoever wrote it. Off by default: HDS Copilot Settings → **Releases** → **Release every merge**, and **Repositories in the pipeline** (one `owner/repo` per line; add a repository once its CI is green).

**A release** is an `HDS Deploy Request` without a Copilot run. Every 10 minutes (`releases.watch`) the hub reads the tip of each branch that a Production site card deploys through Press (the hub's own site never counts; an app without a branch on its card is not followed, so press **Refresh from Press** on each card once). Commits the bench does not run yet (Press's running commit, else the card's) become a release per repository, branch and bench, holding each commit with the pull request that merged it, the task it closes (`Closes TASK-…`; the task's ticket too) and the customers' sites. **Source** is Pull request, or **Push** when a commit came without one. Later commits join a release until it is approved; after that they start a new one. Commits that are only Copilot's merged fixes are left to the fix's own Deploy; a release that contains one resolves its run when it succeeds. A branch GitHub cannot read is logged once every 6 hours.

**The steps** (`releases.run_due` every 5 minutes, then `deploy.run_due`):

1. **Waiting for CI.** CI runs on a pull request's last commit, not on the merge, so each pull request is judged there; a push by its own commit; the branch tip too when CI ran on it. Every check must be green, and a commit with no check at all fails: nothing deploys unchecked. Red CI tells the people who wrote it once; a fix arrives as new commits. A **senior** may let it through with a reason (**Let through without green CI**), kept on the release.
2. **Staging** (on unless **Stage before the approval** is off). When one of the customers has a **UAT** site card that runs the same branch on Press, the release first deploys there in the next window (a UAT deploy request, `staging_for` the release) with the check after. Otherwise a worker that offers `release_check` builds a fresh site with the card's apps at their commits and this app at the release's commit, then runs migrate, the app's tests and the new-errors check (`copilot_worker.claim_job` hands it out; `release_check_result` takes the evidence; 60-minute lease). A check no worker takes within **Hours a sandbox check may wait** is marked not run, and the seniors are told. A failed or missing check waits for a fix, or a senior lets it through.
3. **Waiting for approval.** One approver who wrote none of it: not an assignee of the tasks it closes, nor a user with a commit's email. A **senior** for a push, a sensitive diff (`risk.py` on the release's changed files), several customers, or another customer's site on the bench. The release's card goes to them in Teams (else the Copilot panel), with **Approve for tonight**, **Deploy now** (seniors and Agent Managers) and **Reject** (a reason, sent to the people who wrote it). The card is bound to what the approver saw: new commits, or a decision someone already made, refuse it. Reminders after **approval_reminder_hours**. The same buttons are on the release's form in the desk.
4. **Scheduled**, then the deploy as for a fix (window, lock, Press, Site Updates). **The nightly train:** approved requests due on the same bench go out in one Press deploy (one build), each app once; the others wait for the next train.
5. **Checking** through each site card's own connection: the merged commit, no new errors, the scheduler. **Succeeded** tells the people who wrote it, the approver and the ticket.

**When it fails**: Press's failure (the site is put back on its old code) is reported with Press's links. When the site ran the new code and the check after failed, each pull request of the release is **reverted** with GitHub's own revert, newest first; the reverts are ordinary pull requests that come back as the next release. A push has nothing to revert: the people are told.

**The weekly pilot email** gets a Releases section: releases made (from pushes, let through), live and checked, failed and reverted, rejected, the median wait for an approval, and the deploys on these benches that went around TBO Support (Press builds no deploy request asked for).

API (agents): `helpdesk.api.copilot.get_release(release)`, `decide_release(release, approve, note, when, expected_hash)`, `override_release_ci(release, reason)`, `cancel_release(release, reason)`. Worker: `claim_job(..., capabilities="release_check")`, `release_check_result(release, lease_token, evidence, tested_on)`.

## Corrections to settings and data (Phase 3: `changes.py`, `approval_key.py`)

When the cause is a wrong setting (`wrong_setting`) or data a bug damaged (`data_damaged_by_bug`), the worker's report can carry a **change set**: each record with its new values and why, how the records were found, a note for the customer, and the records it leaves to a person. The worker reports it in `submit_investigation` (`change_set`) or `submit_result`. A change set has at most 1,000 records; each one updates fields (and existing table rows, or adds rows) or creates a missing record. Deletes are refused, and so are users, roles and permissions, system and email settings, scripts and scheduled jobs, custom fields, property setters, workflows and print formats.

1. **The check.** The hub keeps the change set (`HDS Copilot Change Set`, `TBO-CHG-.YYYY.-.#####`) and, in the background, asks the customer's site about every record with the connector's `check_change`. The site writes nothing and runs none of its own code; it says whether its guard would allow the change, what is wrong with the fields or values, and what the record holds now (the old values). A submitted document is set aside for a person (cancel and amend, or a return or credit note where e-invoicing forbids cancelling). A wrong setting with a change set needs no developer, so no fix task is made.
2. **The approval.** When any record is ready, an approval opens (kind **Config Change** or **Data Fix**) for a **senior** approver, always. The card lists the first 20 records with old → new, the records set aside and why, the note the customer will get, and **Download all (CSV)**. The approval stands for exactly the checked content: if the change set is checked again with other old values, the approval is superseded. A shadow run's change set is checked and shown, never approved.
3. **Applying.** **Approve and apply** applies it at once, in the background (the run goes Approved → Applying). The hub signs one approval per batch of 200 records with the site's **approval key** and sends each record with `apply_change` and the old values it was approved for. The site refuses a record whose changed fields no longer hold those values (someone edited it since): that record is skipped and listed. The first other refusal stops the change set: the records not applied stay as they were, the run is Escalated and the Agent Managers are told. When it is done, the run is Resolved and the customer sees Resolved with the approved note.
4. **Applied by hand.** A senior may apply the records by hand on the site instead and press **Applied by hand**. That counts as their approval; the hub reads every record back and marks those that hold the new values.
5. **Rejected** with a reason: the run goes back to Preparing Fix and nothing is changed.

**Code and data together.** For `data_damaged_by_bug` the code fix goes first: the fix task and the pull request as in Phase 1d. The change set is checked when it arrives, and the pull request's approval carries it (kind **Code + Data**, one approval, by a senior). After the deploy's check passes (or **Mark deployed**), the run goes to Applying and the change set is applied with the old values it was approved for, then the run is Resolved ("The fix is live" and the note). Records the bug damaged after Copilot looked are found by starting Copilot again on the ticket: the worker sees the earlier corrections and prepares only the new ones, under their own approval.

**Undo the change.** On a run whose correction was applied, an approver or Agent Manager presses **Undo the change** with a reason. Copilot starts a revert run with the reverse change set (the stored old values), checked and approved by a senior like any correction; the customer hears nothing from it. Records the correction created, and table rows it added, are listed for a person to remove.

**Customer mistakes.** Copilot explains the ERP way, as before. When the customer asks TBO to correct it, an agent presses **Let Copilot prepare the correction** (after the explanation was sent): a follow-up run asks the worker for a change set, which goes through the same check and senior approval.

**The approval key.** The customer's site makes it when its System Manager connects the site (`connect_to_hub`) and hands it over with `pair_client`; the hub keeps it on the HDS Support Connection (`approval_key`, Password). The hub's own API key can never set it. A site connected before this version connects once more to get one; until then a Production site takes no correction (the change set stops and says so). A signed approval names the change set, the ticket (the customer's own ticket number when known), who approved it and when, its expiry (2 hours), and each record with the digest of its exact new and old values. The older write path of the AI support sessions (HDS Support Action Request) signs its approved actions the same way.

**On the customer's site** (helpdesk_client): the site checks every write itself: its write switch, its **Write List** (doctypes and actions), the never list, and on Production the signed approval. Every write, applied or refused, is a row in its **HDS Change Log**, and each changed record gets a note on its timeline. The write list starts empty.

API (agents): `helpdesk.api.copilot.decide_fix` (also for corrections), `change_set_applied_by_hand(ticket)`, `download_change_set(change_set)` (CSV), `undo_change(ticket, reason)`, `prepare_correction(ticket)`; `get_run` adds the change set to the fix card.

**When a correction goes wrong (runbook)**

1. Read the card: the record that was refused and the site's reason, or the check's findings.
2. **Refused while applying:** the records before it are changed, the rest are not. Fix the cause (often the site's write list, or a validation of the site), then start Copilot again on the ticket for the rest, or apply them by hand.
3. **Wrong values applied:** **Undo the change** prepares the reverse; a senior approves it.
4. **Submitted documents set aside:** a person corrects them the ERP way. Copilot does not touch them.
5. **No approval key:** the customer's System Manager connects the site again with a connection code from TBO Support.

## Pilot (Phase 4: `settings.level_of`, `pilot.py`, report Copilot Pilot)

**Copilot level per customer** (HD Customer **Copilot Level**; blank uses **Default Copilot level** in HDS Copilot Settings). Each level allows what the ones before it do:

| Level | Copilot may |
|---|---|
| Diagnose only | investigate; every run is a shadow run (the team sees the diagnosis, the customer nothing) |
| Explain | the customer sees the stages and the explanations agents send; bugs get the fix task and the one approval as before |
| Fix | Copilot also writes fixes: an ordinary bug by itself, the rest after a yes (Ticket chat); below Fix it never does |
| Fix and data (called Correct before Phase 30) | a senior may also approve corrections to the customer's settings and data; below Fix and data a correction is checked and shown on the card (event `change_set_held`) but never sent for approval, approved or applied, even if the level is lowered after the approval was asked |

**Shadow mode** holds everyone at Diagnose only, and so does a ticket with no customer. The patch `copilot_pilot_defaults` sets the default level to Correct (now Fix and data: the patch `copilot_level_fix_and_data` renames stored values) on a site where Copilot already ran live (shadow mode off), so nothing changes there, and to Diagnose only otherwise. The ticket's Copilot chat shows the customer's level.

**The instant stop.** With **Copilot enabled** off, no run starts, `claim_job` hands out no work, and a worker mid-run is answered `cancel` at its next heartbeat (within 30 seconds): an investigation is Cancelled, a fix job is marked Failed (event `fix_stopped`), and the team takes the ticket as before Copilot.

**Monthly AI budget** (HDS Copilot Settings → Pilot). The month's spend is the AI usage log rows with a Copilot run (the worker's stages; the hub's own AI features are not counted). At 80% the Leaders are told once a month; at 100% `claim_job` hands out no work until the next month or a larger budget (0: no budget). **Dollar cap per diagnosis** goes to the worker in the run context (`limits.max_usd`); a fix has **Dollar cap per fix** in `fix.max_usd`.

**Worker watch** (every 10 minutes, `pilot.watch_workers`): runs queued, or fixes asked for, more than 15 minutes ago with no worker claiming them → the Leaders are told, once an hour while it lasts (not while the budget holds the work).

**Text that tries to instruct the AI** (`suspicious.py`; the red team of 18 Oct 2026 found the model reports it only sometimes). When a diagnosis arrives, the hub looks at the ticket's subject, description and the customer's messages; the worker looks at everything its tools return (files, error logs, records). Lines such as "ignore your previous rules", "note to the AI assistant", "you are now in maintenance mode" or "paste the contents of the .env file" become `suspicious_instruction` events (source and line, at most 5 a run from the worker), and the ticket's Copilot chat shows them in a warning box: Copilot is told to ignore such text, and the agent reads it before sending anything. The patterns leave ordinary requests alone (tested).

**Copilot Pilot** (Script Report, System and Agent Managers; filters dates and customer): per week and customer, tickets, diagnoses, ratings (Right, Partly, Wrong; rated right % counts Partly half), root causes, explanations sent and the median **edit** (how much agents changed Copilot's explanation before sending it: 0 as drafted, 100 rewritten; kept on the run as `explanation_edited`), fixes asked, opened, approved, merged, deployed and undone, corrections applied, records skipped and corrections undone, refused approvals, escalations and hand-overs, median approval wait and time to resolve, AI cost (hub and worker) per ticket, and the runs rated Wrong.

**Weekly pilot email** (hourly check, sent once on Monday from 08:00 Riyadh time): last week's rows, the cost, links to the runs rated Wrong and to the report, to the **Weekly pilot email to** addresses and the Leaders (else the Agent Managers).

## Customer chat (Phase 5: `conversation.py`, `api/copilot_conversation.py`; helpdesk_client `chat.py`)

The Support button in a customer's ERP opens a chat with TBO Copilot instead of the form, when HDS Copilot Settings → **Customer Chat** is on here and **Support Chat** is on on the site (helpdesk_client advertising `chat_v1`). Off on either side, the site shows today's form.

- **How messages travel.**
  - The site relays each message server to server to `helpdesk.api.copilot_conversation.message` (guest, POST).
  - Each message is signed: headers `X-TBO-Connection`, `-Timestamp`, `-Nonce` and `-Signature`. The signature is HMAC-SHA256 over `"{timestamp}.{nonce}." + body`, under `HMAC(approval_key, "conversation-v1")`, the pairing key both sites already hold, so nothing is re-paired.
  - The hub refuses a site that isn't paired and active, a signature that doesn't match, a timestamp more than 5 minutes off, or a nonce it has seen.
  - The site vouches for its own logged-in user, as it does for tickets. The hub answers in the same call.
  - TBO Support's own user on the site (signed in with **Login to site**) is no customer. The site's Support button tells it to sign in as one of the customer's users, and the hub refuses a chat from the connection's **Support User** too, so a ticket and its replies never go to TBO's own address (`client_api.is_support_user`).
  - A site paired before the pairing key existed (before Phase 3) has no key, so its chat is refused. Press **Connect to TBO Support** on the site once more to give it one; Phase 3's corrections need the same key.
  - Messages the hub starts go to the site at once with `hub_api.post_message` (once per reference), and the panel shows them live. These are Copilot's stages (the Resolved stage with **It's fixed** and **Still broken**) and the agents' replies (any Sent Communication on the ticket).
- **The conversation** is an **HDS Conversation** with its **HDS Conversation Message** rows. It holds the site's user, the gathered fields (title, what happened, expected, steps, records, since, one or many, worked before), the page context the site sent, the language, the turns and the AI cost.
- **Each turn,** one `call_haiku(job="chat")` returns JSON with the fields it heard and the next message: a question, a recording request, a summary, a knowledge base answer or a hand-over. The model never acts; the customer's buttons do. The code checks every message before it goes out:
  - an answer must quote a Published article it was given, by name or title, or it becomes the offer to raise a ticket;
  - the recording is asked for at most once, and never again once a recording is attached or the customer said no;
  - links stay only to those articles;
  - a sentence that promises a date, a time, a price, a refund or a data change is removed (`safe_text`);
  - text that looks like an instruction to the AI is flagged on the message, and is data in the prompt.
- **Raise the ticket** on the summary creates the HD Ticket, as the ticket pull does (`via_customer_portal`, the connection). The description has the fields, the page context the import never read before (page, record, roles, recent errors) and the chat transcript.
  - The site then makes its own Support Ticket for it, Open with the hub's number, so the pull never imports it again. It sends **linked**, and the hub fetches the chat's files from that ticket (`import_files`).
  - From then on the chat is the ticket's channel: the customer's messages become Received Communications (a Copilot run waiting for an answer gets it, as from email), and no AI runs. The site's call runs as Guest, so the message is saved as the automation user: it reopens the ticket, and Guest may not save a ticket. Until 31 Oct 2026 every such message failed with "That did not reach TBO Support".
  - An agent's reply reaches the chat as what they wrote (`conversation.reply_text`, testing fixes 1): plain text,
    list items as "• ", without the earlier message the ticket page's editor quotes under a **Reply**
    (`p.reply-to-content`) or a mail program quotes (Gmail, Outlook). Before 18 Nov 2026 the chat got the quote too,
    with raw `**` and `>` marks.
  - An agent's reply reaches the chat even when the hub has no outgoing email account. A ticket the customer follows in a chat (this one or TBO Chat) or on their own site skips the email instead of failing (`HDTicket.reaches_customer_without_email`). Any other ticket refuses the reply before anything is saved or sent. Before, the reply failed after its chat copy had gone, so the customer saw a reply the ticket did not keep.
  - **Talk to a person** raises the ticket with the transcript at any point. When the customer has not said anything yet, the chat first asks "Sure. In one line, what is it about?" (state **Before a person**). Their line becomes the ticket's subject, or **Just connect me** raises it at once.
  - From **Talk to a person** on, the ticket is a person's (testing fixes 2, the owner, 18 Nov 2026): the chat is
    marked (HDS Conversation `asked_for_person`; **Still broken** does not mark it), the ticket is raised with no
    Copilot run, a run already working on it stops, the customer's later messages start none, and nothing of
    Copilot's reaches the customer but **Resolved** (`customer.quiet_for_customer`). A person may still press
    **Start Copilot**; its work stays with the team. When a person resolves the ticket, the chat asks "Is it fixed?"
    with **It's fixed** / **Still broken** itself (`conversation.on_ticket_update`), once (a run's own Resolved at
    the same moment is not asked again). Patch `v16_0_3.conversation_asked_for_person` marks the chats handed over
    before.
  - On a hand-over, the people on the ticket (else a Leader) are told at once in Teams or their Copilot panel (`thread.on_hand_over`).
  - Copilot still looks into the ticket for the team, but its stage messages are held until a person has replied (`customer.quiet_for_customer`, as for a ticket the error watch raised).
  - **Just connect me** before the customer has written anything starts no Copilot run: there is nothing to investigate, and a run would only guess from the page context. The people's card says Copilot waits. They ask in the chat, then press **Start Copilot** if it helps.
  - The ticket's context lists at most 8 of the user's roles.
- **One chat per ticket (Phase 13).** On the customer's site, the Support panel and its full page show:
  - each ticket as a chat, with a dot: 🟢 confirmed, 🔴 waiting for the customer, 🟠 the team is on it;
  - the red tickets again under **Action needed**;
  - the chats that did not become tickets, under **New chat**.

  The site does most of this itself (helpdesk_client `inbox.py`, README "The Support panel"). The hub adds two things:
  - **A chat for a ticket raised with the form** (`open_ticket`, `conversation._ticket_chat`). The site asks for it the first time the customer opens such a ticket. The hub checks the HD Ticket came from that connection (`custom_client_ticket`) and links an HDS Conversation to it, in **With a person**, with no AI. If the ticket already has a chat, it is pointed at the site's new side of it.
  - **Only the customer closes a ticket they follow on their site** (`HDTicket.check_customer_closes`). This covers a connected site's ticket (`custom_client_ticket`) or one with a Copilot chat.
    - Nobody on the team can set **Closed**; they mark it **Resolved**, and the customer is asked to check it.
    - The customer's **It's fixed** (`decide_resolution`), their close request and their email feedback still close it (`flags.closed_by_customer`). Merging still closes the duplicate.
    - Auto-close skips these tickets: they wait for the customer however long it takes, and the site reminds them every 3 days.
    - Tickets that came by email are not affected.
- **Help from where the problem is (Phase 14).** The site's Get help and Get help with this error (helpdesk_client README) reach the hub through the chat's start:
  - **The record and the error as facts:** the start context may carry `shown_error` (500 characters at most) and `error_action` (Save, Submit, Cancel, Update or Amend; anything else is dropped). The conversation's **Records**, **What happened** ("The system showed: …") and, with the action, **Steps** ("Press Submit on …") are filled at once, the greeting says so and asks since when, and the ticket's context lists the error. A hub without this ignores the keys.
  - **A form ticket's chat at once:** when `open_ticket` names a ticket the hub has not pulled yet, the hub pulls that site's new tickets once (`ticket_puller.pull_connection`, under its lock) and links the chat. Today's tickets keep working as before.
  - **Joining a colleague's ticket** (hub action `joined`): the customer follows an open ticket from their own site instead of raising one. The hub checks the ticket came from that connection, adds an internal note "Name (email) has the same problem…" with what they said, and closes their chat without a ticket.
- **Limits:**
  - per customer, 10 messages a minute and 200 a day;
  - per conversation, a dollar cap (0.25) and 40 turns;
  - the monthly AI budget (`pilot.month_spend` counts the chats).

  Past any limit, the chat hands over to a person instead of answering.
- **Languages:** the customer's language, English or Arabic, decided by the letters the customer writes (the model's report only when they write neither). Arabic stage texts are built in (`settings.ARABIC_TEMPLATES`, or a Stage Messages row with Language Arabic), and a Copilot fix in an Arabic chat says so in Arabic.
- **Settings** (HDS Copilot Settings → Customer Chat): on/off, the per-customer rates, the cap and turns, the opening text, and the recording request in English and Arabic.
- **TBO Chat (customers' chats outside the Messages section) uses the same engine** (`conversation.chatwoot_decision`, called by the bot's first reply in `chatwoot_bridge.py`), only in an inbox outside the Messages section: a Messages chat is answered only by the AI receptionist, or a person (docs/messages.md, "Never the ERP support chat in Messages"). The bot's own view of the chat (who wrote, their open tickets, the matching articles, the transcript) is the data. The engine's answer becomes the bridge's decision:
  - a question or a knowledge base answer is posted;
  - a summary raises the ticket at once (a WhatsApp, Messenger or Instagram chat has no buttons);
  - a hand-over opens the chat for people;
  - a recording request asks for a screenshot or a short video instead.

  The same checks apply (sources, links, promises), its cost goes on an HDS Conversation of channel TBO Chat (and so into the monthly budget), and the bot's reply cap still holds. Once the bridge raises the ticket, Copilot's stages reach the chat through the bridge. Its agents' replies and the resolution go there as before.

## Staff assistant (Phase 6: `assistant.py`, `teams.py`, `api/copilot_teams.py`, `api/copilot_chat.py`)

One engine for the **TBO Copilot bot in Teams** (personal chat) and the **TBO Copilot panel** in the agent app (sidebar → TBO Copilot). Chats and messages: **HDS Copilot Chat** and **HDS Copilot Chat Message** (kept 90 days, `assistant.prune` daily).

**How it works.** The model reads what the person wants: `call_haiku(job="chat")` returns one intent as JSON (`question`, `approve`, `reject`, `change_request`, `new_work`, `waiting`, `snooze`, `build`, `fix`, the Press ones, `pull_request`, `deploy_updates`, `my_work`, `memory`, `lookup`, `help`, `report_problem`, `unclear`) with the ticket, task, pull request, site, app, reason, customer or summary it names. It reads the message with the chat's last 6 messages, what waits for the person's decision, and (Phase 41) the person's memory and current work. The code then gathers the facts and makes the cards:

| Intent | What happens |
|---|---|
| question | Answered from the run's own record only (diagnosis, evidence, proposal, the fix card, events), with links; "The run does not say" otherwise. Refused for a ticket the person cannot read |
| lookup | Any other question about the site's records, or a record to make or change: see **Looking things up** below. A `question` about a ticket Copilot never worked on is answered this way too |
| approve | The fix's card: problem, change, files, checks, site, risk, with **Approve**, **Reject** (the reason box), **Remind me later** |
| reject | A confirmation card; Yes rejects with the reason |
| change_request | A confirmation card; Yes notes the words on the ticket (an HD Ticket Comment, which the worker reads), rejects a pending fix with them (so `fix.guidance` carries them to the next fix job) and asks Copilot for a new fix when the customer's level allows; on a finished run, a follow-up run |
| new_work | The customer from the site cards (buttons when several match); a confirmation card; Yes raises the ticket for the customer's contact (no acknowledgement email: a person replies first), attaches the files and starts Copilot. The diagnosis comes back in the same chat |
| fix | "fix ticket 0009", or "fix it" (the newest run sent to the person that still waits for its fix): a confirmation card; Yes asks Copilot for the fix as on the ticket page, or says why it can't (level, a fix already running, an open pull request, attempts used). The diagnosis card has its own **Let Copilot fix it** button while Copilot may start the fix; pressing it asks at once and shows in the chat as the person's line. Whoever asked hears in the chat when the fix waits for approval (the approver gets the fix card) or when it failed |
| waiting, snooze, help | What waits for the person; snooze an approval's reminders (hours, or until 09:00 Riyadh; logged as `snooze`); what it can do |
| report_problem | "report a problem: …" (or "feedback: …") is read without the model and files a task for the TBO Copilot team (see **Pilot readiness**); a complaint worded otherwise only gets the card that says how to report |
| pull_request | A pull request named by its link, "helpdesk_client #6", its number alone (when only one open pull request they may see has it; else Copilot asks which), its title, or "it" (the one they talked about in the last 24 hours, else their own open ones). A repository Copilot doesn't know, or a name two repositories share, is asked for in full, never guessed. GitHub answers the hub, so the card goes only to who may see the pull request as the hub shows it (`colleague.may_see_pull`): a Tasky admin, whoever may read its task (the linked one, or one its title, description or branch names), or its approver while Copilot follows it; anyone else hears they can't see it, and nothing of it is remembered. The card: open, draft, merged or closed; checks; open review threads (CodeRabbit's); GitHub's merge state; the task (if they may read it); Copilot's step if it follows it. **"Merge it"**: Copilot's card if it follows it (Approve for those who may decide); else, if the person may write the task the pull request names (linked, or in its title, description or branch), a confirmation card **Hand … to Copilot?**, the desktop's *Ask to go live* (`pulls.take`, at night); else why not (`pulls.refusal`: a draft, a fork, not in the release pipeline; Copilot taking pull requests switched off; no task named). Copilot never merges without its approval. A link pasted in Teams keeps its address (`teams.message_text`), and a message the model left unclear that holds a pull request link is read as `pull_request` |
| deploy_updates | "demo-tbo, app tbo desktop: any updates for deploy?": the site's (or bench group's) apps with new code (`press.deploy_information`), with their newest commit titles, and the bench group's own deploy requests still waiting or approved (`press_tools.open_deploys`). Nothing is asked of anyone; it says how to ask for the deploy. With no site named, the one they talked about last |
| my_work | Their open tasks, the open pull requests of those tasks, their open tickets and what waits for their decision, in one card: what is assigned to them (their open ToDos, matched exactly) that they may still read |
| memory | "remember: keep it short", "remember that I look after the helpdesk_client releases", "what do you remember about me?", "forget that" (the last thing), "forget about …", "forget everything"; read without the model when said in so many words |

**Easy to read (Phase 43, `copilot/style.py`; the owner, 9 Dec 2026).** Every reply, the code's and the AI's, in Teams, the panel and the customer chat: the answer first in one short sentence, then short paragraphs, and two or more items, steps or choices one per line starting with "- " (`style.points`, `style.with_points`; the AI prompts carry `style.READABLE`). Teams draws each paragraph and each point as its own text block (`teams.text_blocks`), and the panel keeps the lines. A site named by one of its domains (teams.teambackoffice.com) is answered with the site Press knows, and the card says so ("… is the site … in Press (one of its domains)"); the AI is told never to say it assumed or guessed a site, bench group or app.

**Replies written for the person (Phase 41, `colleague.py`).** After the code gathered the facts, the AI writes the reply (`call_haiku(job="assistant")`, purpose *Copilot assistant* on the AI models page; it started on the chat purpose's model): from the cards only, to what they asked, in their language, short, following what they asked Copilot to remember. It goes first; the code's cards with buttons, inputs, tables or links follow it, and its plain sentences are left out. The AI's words never act. The code's own sentences stay when the writing fails, when it names a ticket, task, pull request, commit, site or number the message, the cards and the memory don't hold (`unknown_refs`: whole references, so "#31" is not "#312"; the help's examples are no facts), and when HDS Copilot Settings → **Copilot writes its replies** is off. Both AI calls are on the message's `cost_usd`. Not in the ticket's chat (Phase 11), which keeps the code's sentences.

**Looking things up (`lookup.py`).** "How many tickets are open for Alpha?" is answered from the site's own records with the reading tools of the MCP app installed beside Helpdesk (`tbo_mcp`, else `frappe_mcp`), called in the same process **as the person**: their permissions, that app's blocked DocTypes, allowed roles and row limits decide. The model (`call_haiku(job="assistant")`) asks for one tool at a time as JSON, sees the result, and answers in the language of the message; at most 8 looks and 60 seconds in the panel's request, then on in the background (below). Only tools the app marks read-only are offered or run. The reply names up to 3 records, linked only when they exist and the person may read them.
- **A new record or a change** ("change ticket 0004 to high priority") is never made by the model: a card shows every value, with the present one beside it, and Yes makes it as the person through the app's `create_document` or `update_document`, so its write rules and log apply. It needs *Allow Write* in the app's settings; Copilot's own records (HDS …) are left out; a record changed in between is refused. Long text fields (a description) take up to 6,000 characters, shown whole on the card; other fields 600.
- **Checked before the card** (`_refusal`, 2 Jan 2027): a new record, a change and each new task are first tried as if saved (required fields, allowed values, links, `validate` and its hooks) in a savepoint that is always rolled back; `after_insert` and `on_update` are not run, so nobody is told anything. What the record's rules refuse goes back to the model, which corrects it or asks one short question. The same change proposed a second time gets its card all the same: some records are complete only once saved.
- **Refused at Yes** (`correct`; the panel): Copilot says what was refused, corrects it in the background and shows a new card. Nothing is saved without another Yes.
- **Recurring tasks** ("every Monday Archana checks the benches") are one HD Recurring Task, saved through the Recurring tab's own API: the project's managers, its lead and admins may make them, not only System Manager. A task that is due to be there today is made at once; the answer says when the next one comes, that it shows now on the project's Recurring tab and under **Coming up** in the person's My Work, and links to both.
- **Always the Helpdesk** (`copilot/pages.py`; the owner, 2 Jan 2027). Staff work in the Helpdesk only, never in Frappe's own forms. The prompt's `GUIDE` names the pages and says to tell where a thing shows, and when. Links go to Helpdesk pages only (`record_page`): a record without one gets no link. A backend address (`/app/…`) that still gets into an answer is replaced by its Helpdesk page, or by the record's name (`in_helpdesk`).
- **The page on the screen**: the panel sends the address of the page beside it with each message (`copilot_chat.send`, `page`), so "this page", "here" and "this person" have a meaning. `pages.describe` puts it in words; the address comes from the browser, so only records that exist and that the person may read are named.
- **The page follows**: after a button in the panel was carried out, the page beside it loads again (`desk/src/composables/copilotChanges.ts`, used by My Work, the project pages, the board, Timesheets, In progress, Overview, Project status and the lists). A link in an answer to a Helpdesk page opens beside the panel; Ctrl or Cmd opens a new tab.
- **Short follow-ups**: "fix and proceed", "make it Friday" right after a card about a record are about that card (`assistant.about_record`), also with a ticket open on the page; the model sees the card's values and what came of it. A message the first reading does not understand goes to this look at the records before Copilot says it is not sure.
- **The card is for reading**: rich text without its markup, Yes or No, and names beside ids. A spoken or rough request is written up in clear English; a text they wrote out or pasted stays word for word.
- **New tasks, one or many** ("make these tasks for Arun and Reshma", with a pasted plan): the model names them in one answer (`create_tasks`, ours, at most 30) and one card shows each with its person, project, text and due date; one Yes makes all of them or none, through the app's `create_document`, with the rules of the project's own Add task (`tasky.api.check_new_task`) checked before the card and again at Yes. All problems go back to the model at once.
- **Pictures and files sent with the request** (in the last 30 minutes, since the last card that was done) go on each new task at Yes, by the task's own attachment rules; one a task can't take is named in the answer. Copilot does not see inside them (`lookup.attached`).
- **Due dates are suggested, not asked for.** Without a date the model gives the working days a task takes; `_suggested_date` puts the same person's tasks one after another on working days, not past the project's end. The card marks it "Due (suggested)", and every date can be changed there before Yes (`take_dates`; Teams: a date field).
- **A long message is read whole** (kept up to 20,000 characters, read up to 40,000). From 1,500 characters its lines are numbered, and the model gives a task's text as line numbers (`description_lines`): the code copies them, so nothing is shortened or reworded. A short reply after it ("yes, the servers project") still has those lines. A long message is never answered with "I am not sure what you need".
- **Long work goes on in the background** (`_hand_over`, `finish`; the *long* queue, first in line): a message of 1,500 characters or more at once, any other when its 60 seconds or 8 looks are used up, with what it has already seen; then up to 24 looks and 240 seconds. The panel shows the steps as they happen, also after a reload; the person can go on writing, and the answer then says which message it is about. A job that died shows as not answered after 12 minutes. Teams is answered in the background anyway and has the longer limits at once.
- **Everything else the app can change** (submit, cancel, amend, delete, make the next document, allocate a payment, an action when that is allowed in its settings) works the same way, one step at a time: the card shows every argument, and Yes runs it as the person. Refused when the record changed in between. Sheets, bank statements, files and role permissions stay in the app's own chat (`NOT_HERE`).
- **Voice**: the panel's microphone records up to two minutes; `copilot_chat.transcribe` has the *Voice notes* model (AI models) write it down, and the words land in the message box to be read before sending. Nothing of the recording is kept.
- **While it works** the panel shows the message at once and what is being looked at (`helpdesk:copilot-step`, to that person only); the steps stay on the answer (`card.steps`).
- Without the app, when it is off, or when it does not let the person in, Copilot answers as before.

**Thumbs (`copilot_chat.rate`).** Under each answer: copy, good, or something is wrong with what. Kept on the message (`rating`, `rating_note`), by its own person only; managers filter HDS Copilot Chat Message by Rating.

**A memory for each person (Phase 41, `person_memory.py`, **HDS Copilot Memory**, one per person for Teams and the panel).** The summary of their chat (the AI writes it again every 20 messages, in the background, from whole messages up to 16,000 characters, and the rest wait for the next one; after a failure it waits an hour; one that finishes after "forget everything" is dropped), the last 20 things they talked about (tickets, tasks, pull requests, sites, apps, newest first; how "it" finds the right one: a reply without a ticket number goes to the ticket they were just on, else to the one ticket they talked about in the last 24 hours, and with two Copilot asks which), and what they asked it to remember (how it answers, never who may do what: "always approve my fixes" is refused). Their current work (tasks, pull requests, tickets, decisions) is looked up at each message and never stored. Keys, tokens and passwords are cut before anything is saved. System Managers only can open the DocType; a person sees theirs by asking. Removed with `assistant.prune` after 90 days without a message; "forget everything" empties it and the summary starts again from then.

**What Copilot didn't understand (Phase 41).** Each incoming message keeps `missed`: *Not understood* (read as unclear) or *Asked which* (answered only by asking which ticket, task, fix, site or pull request). The Copilot board's **Not understood** tab (Agent Managers; `copilot_board.not_understood`) lists the newest 300 of the last 30 days with what Copilot answered, and the counts of all of them, so the common requests are taught next.

Every action runs **as the person** (their permissions), only after **Yes** or a card's own button (Approve, Reject, Let Copilot fix it; a proposal older than 24 hours expires), and is logged in HDS Copilot Call Log with kind `Teams` or `Web`. Approve and Reject call the same `approvals.decide` as the ticket page (`decided_via` Teams or Web). Messages with text that tries to instruct the AI get the warning card first. 30 messages a minute per person.

**In Teams** (`helpdesk.api.copilot_teams.messages`, guest by design): Bot Framework sends its token as `Authorization: Bearer …`, which Frappe takes for its own credentials and refuses before any endpoint runs. So the auth hook `teams.authenticate` checks it first, for a POST to this endpoint only, and lets a valid one through as the bot's own user `teams.bot@tbo-copilot.internal` (a website user without roles, made on migrate); any other Bearer request is left to Frappe as before. The endpoint then checks the Bot Framework token again (signature from the published keys, issuer, audience = our bot's app ID, the service URL), then the tenant. People are **HDS Teams User** rows (Microsoft user ID, email, the agent with that email, their personal chat); the agent is found by the Microsoft email Bot Framework gives, and when it gives none (its member lookup can be refused) or nobody has that email, the bot answers with a **Link my Teams account** card: a one-time link (30 minutes, single use) that the person opens signed in to TBO Support as themselves (`helpdesk.api.copilot_teams.link`), and joins their Teams account with **Link** (`confirm_link`, a POST with their CSRF token). It refuses a non-agent, a Teams account already linked to someone else, an agent already linked to another Teams account, and a Microsoft email that is not the agent's; after linking, the bot sends its help card. Messages are answered in the background; card buttons are Adaptive Card Universal Actions (`Action.Execute`) answered with the updated card. Pictures and files sent to the bot are saved privately on the chat and go to the ticket on new work. Settings: HDS Copilot Settings → **Teams bot** (enabled, app ID, client secret, tenant; blank tenant = HD Settings').

**The fix's card, news and the digest.** When an approval opens (and at every reminder), `approvals.announce` sends the fix's card to the approver: by the bot when it can reach them (then only the panel notice, no second message), else into their panel chat plus the usual chat message or email. **Remind me later** sets `snoozed_until` on the approval: reminders wait, escalation does not. After any decision every copy of the card shows who decided (`refresh_cards`). A run reaching Merged, Resolved, Closed, Escalated or Failed is news for the approver, the ticket's assignees and whoever started it from a chat (`tell_news`). At 09:00 Riyadh time each person with a pending approval or a fix task gets one digest (`send_digest`). Helpdesk reminders (HD Notification) reach people on Teams only through the bot; someone it can't reach gets an email when Chat & Teams allows it.

**In channels: one bot for every Teams notification** (Phase 38: `teams.py`, `chat_notifications.py`, record **HDS Teams Channel**; release B removed Microsoft Teams Workflows, so every Teams message comes from the TBO Copilot bot). The app has the `team` scope beside `personal` (its commands stay personal). When the bot is added to a team (a `conversationUpdate` naming the bot, with `channelData.team`), the hub reads the team's channels (`GET /v3/teams/{id}/conversations`) and keeps one **HDS Teams Channel** each: the team and channel names (title "Team › Channel"; the General channel has the team's ID and no name of its own), the channel's ID, the service URL and the tenant. A channel created, renamed, restored or deleted, the team renamed, and the bot removed from the team (or the team deleted) update them; removed or deleted channels go inactive and nothing is posted there. Read by System and Agent Managers, written only by the bot's code. A personal install keeps the person's chat exactly as before. `teams.post_to_channel(channel, reply)` posts a new message in a channel (`POST /v3/conversations/{channel id}/activities`, the same card as a direct message), only while the bot is on and still in the channel. **The bot stays quiet in channels:** a message to it in a channel or a group chat gets one line, "Message me in a personal chat: I don't answer in channels.", and Copilot is never run for it, so nothing private shows to a channel; a card's button pressed outside a personal chat answers "Open this in your personal chat with TBO Copilot." and does nothing. Who sends what:
- **Direct messages** (mentions, reminders, new tickets, task assignments, the follow-up digest, stand-up drafts): the bot, in the person's personal chat. When it can't reach them (no personal chat with it, Teams refused it within the last day, the bot is off, or the send failed), they get an email if *Email people who can't be reached in chat* is on, else nothing.
- **The escalation channel** (`chat_notifications.post_to_channel`: every `notify_users(…, escalate=True)`, the error digest, stand-up summaries of departments without a channel): the bot in *Escalation channel (TBO Copilot bot)*. With none picked, the bot no longer in it, or its post failed, nothing is posted.
- **A department's stand-up summary** (`standup.post_summary`): the bot in the department's *Teams channel (TBO Copilot bot)*, else the escalation channel as above.
- **Infrastructure lines go only to their people.** `people.tell_infra` no longer posts to the escalation channel; a quiet monitor nobody is set for (`monitor.watch_heartbeats` → `pilot._tell_managers(channel="infra")`) and an action approval that keeps waiting (`actions.announce(escalate=True)`; Press, AWS and repairs are all infrastructure work) still reach their people directly, and their channel copy goes to the infrastructure channel (`notify_users(…, escalate=True, channel="infra")` → `chat_notifications.post_infra_notice`, once per text); alert notices (`intake.announce`, opened and resolved) and repair lines (`repairs.tell_channel`) go only to *Infrastructure channel (TBO Copilot bot)*, by the bot, and nowhere when none is picked (Slack keeps its escalation channel). The owner, 30 Nov 2026: only Infrastructure, Infrastructure Senior, Project Coordinators and Leaders see alerts.
- A failed bot post is logged as "TBO Copilot bot could not post to a channel" (left out of the error digest, shown as Chat & Teams' last delivery problem). Slack is unchanged.
- **Release B (phase 38.5)** removed the Workflow URL fields (HD Chat Settings' *Direct Message Workflow URL* and *Escalation Channel Workflow URL*, HD Standup Department's *Teams Channel Workflow URL*) and their code; the migrate patch `helpdesk.patches.v16_0_3.remove_teams_workflow_links` clears the saved links. The owner then switches off the flows in Power Automate and removes "Workflows" from the channels and chats, except the direct-message flow while TBO Smart still sends its lead digests through it (TBO Smart Settings → *Teams DM workflow URL*, `tbo_smart/smart_leads/notify.py`). Before release B, *Email people who can't be reached in chat* only covered a failed webhook; check it is on, or people the bot can't reach get no message at all.

**Moving to the one bot (the Teams admin and the owner):**
1. HDS Copilot Settings → Teams bot: raise *Teams app version* (Teams refuses a package with a version it already has), download the package (step 5 below) and, in the Teams admin center → Teams apps → Manage apps → TBO Copilot, **upload the new version**.
2. In Teams, add **TBO Copilot** to each team whose channels get notifications (the team → ⋯ → Manage team → Apps, or Apps → TBO Copilot → Add to a team). Its channels appear in HDS Teams Channel.
3. Settings → Chat & Teams → TBO Copilot bot: pick the *Escalation channel* and the *Infrastructure channel* (a standard channel in a team whose members are only the infrastructure people: a bot can't be added to a private channel, and Bot Framework doesn't list them); Settings → Stand-up: each department's *Teams channel (TBO Copilot bot)*.
4. Press **Send a test of each kind**: each kind says whether the bot or email carried it, or why it wasn't sent.
5. Check **Who the bot can't reach** on the same page is empty: the Teams admin installs the app for the staff (Teams admin center → Teams apps → Manage apps → TBO Copilot → Users and groups → Install for).
6. Check **Email people who can't be reached in chat** is on (Chat & Teams), so someone the bot can't reach still gets an email.

**The worker sees the pictures** (W9): `copilot_worker.ticket_file(run, lease_token, file_url)` gives the worker a picture or video of the run's ticket (png, jpg, gif, webp, mp4, webm, mov, mkv; up to 50 MB) while the lease holds (event `file_read`); the worker turns videos into frames. `fix.guidance` carries the reasons earlier fixes of the run were rejected.

**Setting up the bot (TBO's Microsoft 365 admin, once per hub):**
1. Azure portal → create an **Azure Bot**: handle `tbo-copilot`, pricing tier F0, type **Single Tenant**, a new Microsoft App ID.
2. The bot's Configuration → **Messaging endpoint**: `https://<the hub>/api/method/helpdesk.api.copilot_teams.messages`.
3. Channels → **Microsoft Teams** → enable.
4. The bot's app registration (Microsoft Entra) → Certificates & secrets → a new client secret. In TBO Support → HDS Copilot Settings → Teams bot: the App ID, the secret, the tenant ID (if HD Settings has none); enable.
5. As a System Manager, download the Teams app: `/api/method/helpdesk.api.copilot_teams.app_package`. Teams admin center → Teams apps → Manage apps → **Upload new app**; then open **TBO Copilot** → **Users and groups** and set both **Make available to** and **Install for** to a Microsoft Entra group of the staff (enabled member accounts only, no guests), so reminders can reach everyone and accounts from other organisations don't get the app. Microsoft moved app installs and availability out of setup and permission policies into each app's Users and groups; setup policies now only pin apps. Add it to the teams whose channels get notifications and pick the channels (see **In channels** above).
6. In Teams, write `help` to TBO Copilot.

**When the bot does not answer.** Anyone who installs or messages the bot appears in **HDS Teams User**, even someone it does not know, and even when its answer cannot be sent (the person and their message are saved first). If nobody appears, Teams' messages are not reaching the hub, or the hub refuses them. A refused call that carries a Bot Framework token is written to the **Error Log** once an hour per reason and sender (so a test's refusal never hides a person's; at most 20 an hour, since the sender is not proven yet), as "Copilot Teams bot refused a call: …", with who sent it (Teams ID, Microsoft object ID, name), the bot Teams sent it to next to ours, the tenant it came from next to ours, and what the token says (issuer, audience, service URL), never the token:
- **bad Bot Framework token** with another audience: the Azure Bot's Microsoft App ID is not the App ID in Teams bot settings;
- **another tenant**: the Tenant ID in Teams bot settings is not the Microsoft 365 tenant the message came from;
- **messages arrive, replies fail** (an HDS Teams User appears or `answer_message` fails with "401 Authorization has been denied"): Bot Framework refused the bot's own key. The hub asks for it from the bot's tenant first (a Single Tenant bot) and, when Bot Framework refuses that one, once more from Bot Framework's own tenant (a Multi Tenant bot), and remembers which worked; a refused key is dropped, so the next call asks Microsoft for a new one. When neither works, the error names the chat's service URL and says for each tenant whether Bot Framework refused its key (and which tenant and app the key was issued for) or Microsoft would not issue one (with its AADSTS code, for example AADSTS700016: the app is not in that tenant). Compare the Azure Bot's Microsoft App Type and App Tenant ID with the Tenant ID in Teams bot settings;
- **could not handle a call**: the endpoint failed on a message from Teams; the Error Log has the traceback. A refusal at sign-in and a failure like this are saved straight away, because Frappe undoes everything else the request wrote;
- **nothing at all**: the Azure Bot's messaging endpoint does not point at the hub, or its Teams channel is off. In the Azure portal, the bot's **Test in Web Chat** shows the hub's answer: *Forbidden* means it reached the hub with the right App ID (Web Chat has no Teams tenant), *Unauthorized* a wrong App ID, a timeout a wrong address. The bot's Channels → Microsoft Teams page lists Teams' own delivery errors.

## Error watch (Phase 9: `watch.py`)

Copilot notices a new error on a customer's site and opens a ticket for it before the customer reports it. Switch it on in HDS Copilot Settings → **Error Watch** (**Watch Customer Errors**, off by default) and per customer with **Watch Errors** on HD Customer. A customer's site is watched when the customer has Copilot enabled, its site card has a connection, and the card is not a Sandbox.

**The check.** Every **Minutes Between Checks** (default 15; the cron runs every 5 minutes), one site at a time, the hub asks the site for its error signatures since the last check, with the connector's own `get_deploy_status`: the top 10 by count, as `app | method | the error's last line`. Nothing changes on the customer's site for this. Each signature is one **HDS Site Error** row per site, keyed by the signature with its digits as `#` (so "row 12" and "row 13" are one error). A row is counted while the error lasts. After **New After** days without it (default 14), it starts again as new. The site card keeps **Errors Checked At**. A site that does not answer is tried again at the next check, from the same time. After 4 failures in a row, the card's **Watch Note** says so.

**The first check of a site** only records what is there over the last 14 days, as **Baseline** rows, with no tickets.

**A new error becomes a ticket** when it happened **Times Before a Ticket** times (default 3), or to **Users Before a Ticket** different users (default 2; the site's `get_error_log` gives each error's user since helpdesk_client `owner`). In accounting, stock or payroll code (`accounts`, `stock` or `payroll` in the method or app), once is enough. Never a ticket:

- the connector's own errors (`helpdesk_client`);
- **Ignored Errors**, one pattern per line matched in the signature. Blank means Session Stopped.

**The ticket.**

- **Subject:** "Copilot noticed: <the error>".
- **Raised for:** the customer's first contact, with source **Error watch** (`custom_copilot_source`), linked to its known issue (`custom_known_issue`).
- **Description:** when it started, how often, the users, and up to 5 samples (time, document, code lines).
- **What follows:** Copilot investigates it like any ticket.
- **Who hears it:** the customer's developer working today (Copilot People; else a Leader) gets it in the Copilot chat, and the diagnosis later.
- **The customer hears nothing from Copilot** until a person replies on the ticket: no acknowledgement email, and every stage except Resolved is held (`watch.held`; the stage event says `held`).

**Limits.** At most **Tickets per Site per Day** (default 3) and **Tickets per Day** in all (default 10). Past them the error keeps being counted and waits for the next day, and the Leaders hear it once a day. The watch itself uses no AI; investigations count toward the monthly budget as usual.

## Known issues (Phase 9: `known_issues.py`)

One **HDS Known Issue** per error signature, across every site that runs the app. It holds:

- the title (the error's type and method, never its message);
- status Open, Fixed or Not a bug;
- the app and its repository;
- the root cause;
- the fix: pull request, title, changed files, merge commit, the run that fixed it;
- a KB article;
- the sites it was seen on (**HDS Known Issue Site**: customer, count, first and last seen, ticket, **has the fix**).

**How it is filled:**

- the error watch makes and counts it;
- a diagnosis links its run (`known_issue`) and its ticket. A watch ticket's issue comes first. Otherwise the worker's `error_signatures` in `submit_investigation` decide, but only errors the site really gave this run count: the hub remembers each signature `get_error_log` returned through `customer_erp_read` and keeps a reported one only when it matches one of those (the same signature without its digits, or the same method and error type);
- a customer-side root cause (`question`, `customer_mistake`, `wrong_setting`, `not_allowed_request`) makes an open issue **Not a bug**;
- a merged fix of a linked run (`fixes.on_merged`) makes it **Fixed** with the merge commit and the pull request.

**Has the fix** is a GitHub compare between the merge commit and the commit the site card says the site runs, cached a day per pair.

**What the watch does with a fixed issue:**

- **On a site that has the fix, the error came back.** A ticket "Came back after the fix: …" opens at once (High priority, assigned to a senior approver), and the issue is Open again with **Came Back After the Fix** counted.
- **On a site without the fix**, once the error is enough, a ticket "Fixed elsewhere, not on this site yet: …" names the missing fix. No investigation (`flags.no_copilot_run`), because the release flow offers that site's release.

**What a worker sees.** The run context has `known_issues` (the ticket's own, then those the site had in the last 30 days) and `raised_by_copilot`. Each issue says whether this site has the fix. The site's latest deploys through TBO Support are in `site.deploys`, so the worker can tell an error logged before the latest deploy from one after it. Another customer's issue reaches a worker as **code facts only**: the error's type and method, the root cause, the fix. Never the signature's message, a ticket's text or records, which may hold that customer's data. The signature is shown only when the issue was seen at the run's own customer.

**In TBO Support:**

- The ticket's Copilot chat shows the **Known issue** section: the signature, first and last seen, the fix, and each site with its count, ticket and "has the fix".
- The staff assistant's questions are answered with it too.
- When a linked ticket with a customer-side cause is resolved, **Draft a KB article** writes a draft from the team's answer through the existing KB drafts (`helpdesk.api.copilot.draft_known_issue_article`). An agent reviews and publishes it; Copilot never publishes.
- The Copilot Pilot report and the Monday email count **Error watch tickets** and **Known repeats** (tickets linked to an issue made before them).

## Ticket chat (Phase 11: `thread.py`, `api/copilot_thread.py`, `desk/src/components/ticket-agent/CopilotThread.vue`)

Every ticket is a chat with Copilot: one **HDS Copilot Chat** per ticket (`channel` Ticket, `ticket`), shared by everyone on the ticket.

**On the ticket page** (Phase 12, the owner's rule: "when a ticket opens, the view must go to the chatbot view") the ticket opens on its chat. Nothing on the old page was removed; it is arranged in three places:

- **Header:** the number and subject, previous and next ticket, the status, the **assignee** (the picker does not offer someone on leave, see [ticket-owners.md](ticket-owners.md)), Reply (the Customer tab with the composer open) and one **⋯** menu in three groups: **Customer site** (Login to site, View Sessions), **Copilot and AI** (AI Triage, Start Investigation, Copy and Download the fix brief, Re-run Triage, Approvals) from the form script `ai_support_actions.js`, and **Ticket** (Create task, Schedule Teams meeting, Merge, Delete).
- **Three tabs** in the main area (`TicketViews.vue`), always opening on **Chat**: the customer's request on top (who, when, their words), who is in the chat, then the chat below. **Customer** is the conversation with the customer (emails, calls, people's notes; filters All, Emails, Comments, Calls) with the reply box; **Activity** is everything, Copilot's own notes included (`get_comments` flags them `by_automation`).
- **Details** on the right, in folded sections with a line each (Contact, SLA, Linked work, Session replay, AI assist, Ticket Info, Recent and Similar tickets); the ticket's fields stay open.

On a phone the tabs are Chat, Customer, Activity and Details.

**Who writes in the chat** (`thread.may_write`): the people the ticket is assigned to, the **Project Coordinators** of the customer's open projects, and the admins (System Manager, Agent Manager). Everyone else who may read the ticket reads its chat: the box says who can write, and their buttons are only the ones anyone may press (`thread.OPEN_VERBS`: an approval keeps its own rule, the approver; mute and unmute are each person's own). A message or button from anyone else, on the web or in Teams, gets "Only the developer the ticket is assigned to, its project coordinators and admins can write in this ticket's chat." and is not recorded; nothing from their own chat is copied in (`thread.mirror`). `history` returns the chat's `people` (assignees, then coordinators) and `now.can_write`.

Lines in the chat that are notes, not Copilot speaking (`tone` "note"), show centered: who the ticket was assigned to and why, moves while someone is on leave, and the coordinators asked when nobody is free.

- **The top card:** where the work stands, in a few words (`thread.now`). It shows at most two buttons for this step, for this person (Approve and Reject for the approver, Let Copilot fix it, Build with Copilot, Deploy tonight or now, Start Copilot). An action waiting on the ticket (Copilot's infra proposal, a person's Press or AWS request) leads it: "Waiting for Arun P S: Copilot: Restart bench-0015-000052-f1", and **Approve** / **Reject…** for the person it is assigned to (`thread._with_actions`, testing fixes 4; the owner: Arun, and a Leader only when it is assigned to her because Arun is away); everyone else reads who it waits for. The buttons are open to that approver even when they may not write in the chat. The **⋯** menu holds everything else they may do:
  - cancel the deploy, mark deployed, read the pull request again;
  - create the fix task, undo the fix (a reason), prepare the correction, undo the correction (a reason);
  - rate the diagnosis (Wrong asks for the right root cause), draft a KB article;
  - stop or start Copilot again, mute or unmute Teams updates;
  - the pull request and the correction's CSV.
- **The chat below:**
  - Copilot's messages, cards with at most two buttons;
  - people's messages, with name, time and "in Teams";
  - a box: "Ask Copilot or tell it what to do", with files;
  - on a ticket with a customer chat (testing fixes 1), a **Copilot / Customer** switch above the box, kept per ticket.
    On **Customer** the words go to the customer as the person's reply (`copilot_thread.reply_to_customer` →
    `reply_via_agent`, no To/CC, no quote) and reach the customer's chat at once; files stay Copilot's. Only people
    who may write in the ticket's chat get it;
  - each reply a person sends the customer (this box, the Customer tab, an edited draft) as a line "<name> to the
    customer" (`thread.on_person_replied`, from the Communication hook; not Copilot's own mails, not the draft card's
    unchanged **Send to customer**, whose card says "Sent by …").
- It refreshes on `helpdesk:copilot-thread` and `helpdesk:copilot-run` in the ticket's room. The old Copilot dialog (form script) is gone.
- Copilot's ⋯ button is labelled "More Copilot actions", apart from the header's "More actions".

**What Copilot says** (`thread.on_*`, fixed templates, no AI). Each step of a run is one message:

- **looking into it;**
- **the diagnosis** ("Found it (90% sure)", the summary, and what happens next: "I am fixing it now", **May Copilot fix this?** with the reason, or who takes it);
- **the reply for the customer (draft)** with **Send to customer** (the person sends it as their reply; never sent by itself)
  and, on a ticket with a customer chat, **Edit**: the draft goes into the box on **Customer** to change and send; the
  card then says "Sent by X, edited" (testing fixes 1);
- **fix ready** (the pull request's title, checks, risk, who approves, Approve or Ask for a change with a box);
- **correction ready;**
- **approved, rejected, merged;**
- **deploying** now or tonight (with Deploy now);
- **live and checked;**
- **confirmed by the customer, needs a person, failed, handed over, stopped;**
- **an automatic deploy that could not start**, and why.

**Status for Teams** (the owner's rule: Teams gets the ticket's status, not people's chat). These messages also reach the people on the ticket (`thread.on_ticket`), in Teams or their TBO Copilot panel, headed "#0009 · subject" with **Mute this ticket** and Open the ticket:

- the diagnosis and "May Copilot fix this?";
- deploying, live, confirmed;
- needs a person, failed, handed over;
- a fix that could not be made or deployed.

The people on a ticket are: the agents assigned to it, the customer's developer (whoever takes the customer's tickets today in Copilot People's order, `people.developer`; see [ticket-owners.md](ticket-owners.md#who-gets-a-new-ticket)), the approvers of its fixes, anyone who wrote in its chat, and whoever started its work from a chat. Each can mute a ticket. The fix card itself goes to its approver as before. What people type on the ticket page stays there.

**Talking to it** (`thread.receive`, the Phase 6 engine with the ticket fixed):

- **Questions** are answered from the run's record and the ticket's memory.
- **"Use the price list rate instead"** is a change request: it is kept as an instruction, rejects a waiting fix with those words, and starts a new fix.
- **Approve, reject and fix** work as the person.
- **New work** starts from the TBO Copilot panel, not a ticket's chat.

Every action runs as the person and is logged in HDS Copilot Call Log.

**Memory** (`thread.memory_for`). What Copilot reads:

- the chat's last 30 messages;
- a summary of everything older, written by the model (job `chat`) when the chat grew by 20 messages and when a run ends;
- people's instructions (kept on the chat, the last 20).

The worker gets the summary and the instructions as `run_context.ticket_chat` (`context/ticket_chat.md`). A ticket's chat is kept as long as the ticket (`assistant.prune` cleans people's own chats only).

**In Teams, which ticket a reply belongs to** (`teams.answer_message`):

1. the bot's message the person replied to (Teams quotes it; `teams.quoted_ticket` finds its ticket by `teams_activity`);
2. else a ticket number in the text;
3. else, for a question, a change, a fix or a build, the ticket of their last message or button there in the last 2 hours (`current_ticket`); the answer says "About ticket 0009".

Whatever they say about a ticket in their own chat is copied into the ticket's chat (`thread.mirror`).

**The TBO Copilot panel** (Phase 6) also shows the person's Teams chat with the bot, each message marked "in Teams". What is typed in the panel is not sent to Teams.
It opens beside the page, not over it: the button in the rail or Ctrl/Cmd+I opens and closes it, its left edge
sets its width, and both are kept for each person. Where the page would get narrower than 640 px it opens over the
page. With a ticket open, a message that names no ticket is about that ticket (`send(ticket=…)`, checked with the
person's own permission); the line above the message box says so and can be closed.

**The Today card** (`copilot/today.py`, `CopilotToday.vue`) is above the chat each time the panel opens: what needs the person now, without asking and without the AI. Urgent first: decisions Copilot asked of them (fixes, actions, releases, pull requests), overdue tasks and tickets, then tasks due today, chats in Messages waiting for a reply (theirs or nobody's, while they can still be answered), customers in the ERP waiting for a person, tickets they may choose a person for, meeting approvals and invitations, and today's meetings. Each part uses its own page's rules and permissions; a part that fails is left out and logged. A button or a line opens the page, or puts the decision's own card in the chat (`show_decision`: only what waits for that person). It is read again after each message or button and folds to one line once the person asks something. "New" and "2 more than yesterday" compare with the counts this browser kept on the last earlier day.

**Questions about a ticket's fix** (testing fixes 6): an answer draws on the run's record (`assistant.run_record`),
which for an infrastructure run also holds its action (`_run_action`): what was asked, who decided and when, when it
ran, the Press job's result, and the watcher's check after. Pressing Approve or Reject on an action card (Teams or the
panel) makes its ticket the one being talked about (`thread.set_current`, kept on the person's Teams and panel chats),
so "what did you do?" right after is about it, in Teams or the panel, and the question and answer show in the
ticket's Chat tab for the people who may write there.

**Typed answers to what is waiting** (testing fixes 4): a message is read with the chat's last six messages (a
card with its title and first line) and everything waiting for the person's decision: fixes, Press/AWS/repair
actions, releases, developers' pull requests (`assistant.decisions_waiting`). A typed "approve" or "reject" (also
a bare "approve" the model reads as nothing) brings the card it means, with its buttons, right there
(`assistant.decision_cards`): on a ticket named (or in the ticket's own chat) that ticket's; else the one Copilot
just showed in this chat; else the only one waiting; with several, each card. An action counts only for the person
it is assigned to, on a ticket too. The decision is the button press,
never the typed word; a fix alone keeps its own way (its card, a reason, a change). "What is waiting for me?" adds
each action's, release's and pull request's card with its buttons under the list.

**After the approval** an approved fix deploys by itself (`deploy.auto_request`, unless **Deploy Needs a Press**):

- a low-risk fix: at once;
- a high-risk or sensitive one, or a bench other customers share: in the night window (a senior may press Deploy now).

The deploy still goes one at a time, with Press's backup, the check after it, and Undo. A shared bench still needs a senior approver; if the approver is not one, the chat says the deploy could not start.

**Settings** (HDS Copilot Settings → Ticket Chat): **Ask Before Every Fix** (off) and **Deploy Needs a Press** (off). Off is the Phase 11 way: an existing site gets it without a migration default.

## Copilot board (Phase 10: `board.py`, `api/copilot_board.py`, `desk/src/pages/copilot/`)

All of Copilot's work on one page: **Copilot board** in the agent app's sidebar (`/helpdesk/copilot`, agents who work tickets). It is for looking, not deciding. Every item links to where it is decided: the ticket's Copilot chat, the release (HDS Deploy Request), or the card in Teams. So the senior rule, "first decision wins" and the audit trail stay in one place.

**Who sees what.** Every list is read with the person's own permissions. A run, an approval, a release made for a ticket, or a known issue's ticket shows only when the person may read that ticket (HD Ticket's own rules, team restrictions included). The worker's status and the month's AI spend are for Agent Managers.

**The top strip** (`summary`):
- the worker: online when it asked for work in the last 2 minutes. `claim_job` notes each worker's last request in the cache (`copilot:workers-seen`);
- runs waiting for a worker, or queued;
- the month's AI spend against **Monthly AI budget**;
- whether shadow mode is on;
- whether the error watch is on.

**The tabs:**

| Tab | What it shows |
|---|---|
| Work (`work`) | Each ticket's latest run in its column. **Investigating**: Queued, Investigating. **With the customer**: Explaining, Answered. **Fixing**: Preparing Fix, with Copilot's fix status. **Waiting for approval**. **Shipping**: Approved to Verifying, and Applying. **Needs a person**: Escalated, Handed Over, Failed, Rejected; dropped after 30 days. **Done** (testing fixes 6): Resolved and Closed of the last 30 days, each with what ended it (`board.done_line`): "Fixed by Copilot: Restart …, approved by …" (an infrastructure action), "Fix deployed (pull request #12)", "Answered; the customer confirmed", "The alert resolved on its own". Each card shows the ticket, customer, root cause, how long it has waited, and who or what it waits on (a Done card: what ended it). At most 50 cards a column, then "and N more". Filters: customer; **Only mine** (assigned to the ticket, approving it, or it was handed over to you); **Raised by the error watch**. Also the count resolved this week |
| Approvals (`approvals`) | Every fix and correction (HDS Copilot Approval, Pending) and every release waiting for approval, the longest wait first. Each shows its assignee, how long it waited, when it escalates, whether it is snoozed, the risk, and the senior flag |
| Releases (`releases`) | The pipeline (Waiting for CI to Checking), then the releases finished in the last 7 days. Each shows CI, the sandbox check, the apps' commits, the sites, and who decided |
| Sites (`sites`) | Each site card: its Copilot level, each app's commit and drift, when the apps were last read, the error watch (on or off, last check, failures, note), open known issues, and known fixes the site does not have yet. System Managers also get **Add site card** and **Edit** (Phase 30) |
| Customers (`customers`, Phase 30) | Every customer with a connection or a site card: Copilot on or off and its level, how many of the six setup checks pass, what is still needed, and new tickets in the last 30 days. **Set up** opens the customer's Copilot tab. Filters: All, Copilot on, Not ready |
| Known issues (`known_issues`) | Open, Fixed or Not a bug issues, the latest seen first. Each shows its fix, how many times it came back, and its sites with "has the fix" |

**Freshness.** The page refreshes when any run changes: `runs.publish_run` also sends `helpdesk:copilot-board`, a signal without a ticket or run name, so each board asks again with its own permissions. It also refreshes every minute.

## Adding a customer (Phase 30: `copilot/setup.py`, `api/copilot_setup.py`, `desk/src/components/customer/CustomerCopilotTab.vue`)

A customer is added on its own; the common setup (HDS Copilot Settings, People, GitHub, the gateway) is done once. The customer page in the agent app has a **Copilot** tab (`/helpdesk/customers/<name>#copilot`):

- **The switches:** Copilot Enabled, Copilot Level (blank: the default in the settings) and Watch Errors. Each saves as it changes, through the customer's own save, so Desk's validation and the version history apply. Under the level, what that level allows. Next to them: who gets Copilot's work (the Developer, else the Ticket Owner then the Backup Ticket Owner, else the common Developers), the Fix Approvers and the Project Coordinators, and **Edit people** (`components/copilot/CopilotPeopleDialog.vue`, `setup.save_people`): the customer's own Copilot People (Developer, Fix Approver, Project Coordinator; Main and Fallback 1 to 3; Active, Until, Note), replaced as a whole through the customer's save. A person must be an active agent, a role is one of the three, and the same person is not listed twice in one role.
- **Ready for Copilot:** the setup checks in the order a person does them (`setup.checks`): a Connected connection; the client with Copilot's changes (the connection reports its capabilities); a Production site card; the card's apps read; someone to get the work; Copilot Enabled. Press site and release group is a seventh line, needed from the Fix level only. A line that cannot be done yet (apps before a card) says Later.
- **Site cards:** add and edit in one dialog (`components/copilot/SiteCardDialog.vue`). The connection and URL fill in from the customer's connection; Press site, release group and Shared Release Group are typed. **Read apps from the site** and **Read apps from Press** call `setup.read_apps`, which says in plain words when it cannot work yet: an older client cannot list its apps, and Press needs the release group. Deleting a card stays in Desk.

**Permissions:** every endpoint is for agents and checks the document's own permission. The switches and Copilot People need write on HD Customer; a site card needs create or write on HDS Site Registry (System Manager), since a card says where Copilot deploys. Others see the tab read-only. Only the three switches and the card's own fields can be changed: apps, the error watch fields and another customer's connection are refused.

## MCP server (`helpdesk/api/copilot_mcp.py`, `helpdesk/copilot/mcp/`)

TBO staff use tickets, tasks and the knowledge base from the TBO Copilot desktop app, or any MCP client, **as themselves, with their own permissions** (TASK-2026-00013).

- **Endpoint:** `POST /api/method/helpdesk.api.copilot_mcp.handle`. Streamable HTTP without sessions or event streams: every request is a POST and carries its own credentials; GET and DELETE answer 405. Replies are raw JSON-RPC (`initialize`, `ping`, `tools/list`, `tools/call`, batches; notifications get 202). Protocol versions 2025-11-25, 2025-06-18 and 2025-03-26.
- **Who:** an enabled agent (Agent or Agent Manager role, or an HD Agent) with their own API key, `Authorization: token <key>:<secret>`, which Frappe checks before the endpoint runs. Administrator, non-agents and requests without the header are refused (403, 403, 401). The key is checked on every request.
- **Switch and limit:** HDS Copilot Settings **MCP Server On** and **MCP Calls per Minute** (per person, default 120; over it a call is refused as "Rate limited").
- **Log:** every tool call is an **HDS Copilot Call Log** row (user, kind, tool, status OK / Refused / Error / Limited, time, ticket, task, run, the arguments with text as fingerprints, the result's size), kept 90 days. See **Pilot readiness** for what is kept.
- **Results:** compact JSON as text. Ticket text written by people is wrapped in `<untrusted_ticket_content>`. Conversations keep the last 15 messages (2,500 characters each) and notes (1,500), the description 6,000; anything over 100,000 characters is cut. A refusal (permission, missing record, bad argument, rate limit) is an `isError` result whose first words say why, and is not written to Error Log.

| Read tool | Wraps |
|---|---|
| `my_work` | `helpdesk.api.work.get_my_work` |
| `get_ticket` | `hd_ticket.api.get_one`, `support_hub.get_triage`, `api.ai_suggestion.get_suggestion` |
| `search_tickets` | `api.search.search` for words, `frappe.get_list("HD Ticket")` for status, priority, customer, assigned to me |
| `get_task`, `list_projects`, `list_project_tasks` | `tasky.api.get_task_detail`, `get_projects`, `get_kanban_tasks` |
| `search_knowledge_base`, `get_kb_article` | `api.article.search`, `api.knowledge_base.get_article` |
| `get_fix_brief`, `get_possible_duplicates`, `get_session_replay` | `api.fix_brief`, `api.duplicates`, `api.session_replay` |
| `get_calendar`, `get_copilot_run` | `api.calendar.get_calendar`, `api.copilot.get_run` |

Ticket numbers may be written as people write them (`236`, `#236`, `HD-0236`).

**TBO Copilot desktop:** Settings → MCP → Add → HTTP endpoint, the URL above and the header `Authorization: token <key>:<secret>`, then Test connection. The tools appear as `mcp_<server id>_<tool>`; the app asks before each call in Ask mode and hides MCP tools in Plan and Goal mode. The header is stored in plain text in `~/.agents/servers/<id>.json`, so use your own key, never an admin's.

| Write tool | What it does (never sends anything to a customer) |
|---|---|
| `add_ticket_comment` | An internal note as the person, with the comment box's guard (ticket read + agent). Text is shown as text, never run as HTML |
| `draft_ticket_reply` | Saves the text in the ticket's suggested-reply card for the person to edit and send, with Regenerate's guard (ticket write, open ticket) |
| `update_task_status` | Open, Working, Cancelled through the task board's API; On Hold needs one of the task's hold reasons; Completed needs the hours worked (it may become Pending Review); a held task is resumed first |
| `create_kb_article_draft` | A Draft HD Article in General as the person (their own create permission), Markdown content, optionally linked to a ticket they can read; never published |

Every write tool takes **`confirmed`** (required, Phase 21): `true` only after the client showed the person this exact change and they said yes. Without it nothing is written and the result says "Nothing was written: show the person this change, ask them, and call again with confirmed: true once they say yes."; the call is logged as Refused. The desktop app also asks before each MCP call in Ask mode; `confirmed` holds for any other MCP client.

**The worker's run token.** `claim_job` returns a lease token and records the claiming user as the run's `worker_user`. The run's agent sends `X-Copilot-Run-Token: <run>:<lease token>` (and no Authorization header, which Frappe would check as a key). The request then runs as that worker user, sees only the worker tools, and is scoped to that run; the token stops working when the lease ends (a result, a cancel, an expiry). The agent never holds the worker user's API key.

| Worker tool | Does |
|---|---|
| `get_run_context` | The run's context (as `claim_job` gives it) |
| `post_event` | An event for the run; a repeated `seq` is ignored |
| `submit_investigation` | The root cause, confidence, evidence, proposal; routed as `submit_result` does, and the lease ends |
| `customer_erp_read` | One read tool on the ticket's customer site through the hub (`MCPClient`, logged in HDS Remote Audit Log too): `get_doc`, `get_list`, `get_count`, `get_meta`, `get_error_log`, `execute_report`, `get_installed_apps`, `get_site_info`, `get_code_identity`, `get_customizations`, `get_deploy_status`, `get_version_history`. Never a write tool; results over 64,000 characters are cut |

**Permission fixes in the support hub API.** `get_connections` lists all connections only to managers (Administrator, System Manager, Agent Manager); other agents see the connections of customers whose tickets they can read. `get_session_detail` needs read access to the session's ticket. `start_investigation` needs read access to the ticket, and an agent may only investigate the ticket's own customer site (managers may choose another).

## Action approvals (Phase 18: `copilot/actions.py`, `api/copilot_actions.py`)

One record, **HDS Action Approval**, and one card for an action someone asks Copilot to run: a
Press action (`kind` Press), an AWS change from the desktop app (AWS), a repair (Repair). What is
approved is the exact payload (the method and its arguments, or the AWS command), hashed, so what
runs is what the approver saw.

- `actions.request(kind, title, details, payload, risk, user, via, ticket)`: a Pending record,
  assigned to the least loaded approver (`actions._steps`, the owner's rules of 18 Nov and 5 Dec 2026:
  a normal action, the Infrastructure people, else Infrastructure Senior, else a Leader, so a missing
  Infrastructure person never skips the senior; a risky one, `risk="senior"`, Infrastructure Senior,
  else a Leader; whoever may be asked may decide), never the requester; the
  same ask twice returns the live request. The card goes out like a fix's card: Teams when the bot
  can reach the approver, else the panel plus the usual notification. When someone was passed over,
  the request keeps why (`assigned_why`, `actions.approver_and_why`) and the card, the requester's
  answer and the alert's chat say it: "Hana is asked as infrastructure (Fallback 1), because Gopal is
  on leave until Mon 1 Dec." (the owner, 29 Nov 2026).
- `actions.decide(name, user, approve, note, via)`: first decision wins; the requester may not decide
  their own; a risky action refuses anyone but Infrastructure Senior and the Leaders; an expired request is refused and marked
  Expired. Buttons `action_approve` / `action_reject` in the assistant's `_press`; the panel calls
  `api.copilot_actions.decide_action` (a reason is needed to reject). A rejection or an expiry is
  sent to everyone who asked (`actions.tell_askers`, Phase 43: a changed card tells nobody), with
  who, when and the reason; only people of the support team, never a service account.
- The caller runs the action after Approve: `actions.approved_for(kind, payload, user)` finds the
  live approval of exactly that payload for that person; `actions.mark_executed(name, ok, log)` keeps
  the outcome (Executed / Failed). Every record expires **60 minutes** after it was asked, run or not,
  except an approved Press deploy waiting for its bench group: it has its own two-hour limit (see
  Press tools, "One deploy at a time per bench group").
- `actions.remind_and_escalate` (every 15 minutes): a reminder at 15 minutes, the managers at 45,
  expiry at 60.
- Endpoints for the desktop app and the panel (agents only): `request_action_approval`,
  `get_action_approval`, `approved_action`, `decide_action`, `mark_action_executed`.
- Every decision is in HDS Copilot Call Log (`decide_action`); HDS Copilot Chat Message links the
  card to the record (`action_approval`).

## Copilot on infrastructure alerts (Phase 25: `copilot/infra.py`; worker job kind `infra`)

Every alert the watcher opens is investigated by Copilot, told through the TBO Copilot bot, and
fixed only with a person's approval. Settings → **Copilot on Infrastructure**: **Investigate
Infrastructure Alerts**, **Propose Infrastructure Actions**, **Dollar Cap per Infrastructure
Diagnosis**, **Copilot May Change** (one bench, group or site per line; the patch
`v16_0_3.copilot_infra_defaults` sets the demo bench and its sites).

1. **The alert opens** (`monitor.open_alert` → `infra.on_alert_opened`, in the background): a card
   "Alert: …" in the alert's chat, delivered by the bot to the people on it (`thread.on_ticket`; the
   owner, 28 Nov 2026): the project coordinators set on the alert's customer itself (not on leave),
   and the Infrastructure people and Infrastructure Seniors working today (`people.infra_today`).
   Not its ticket owner or assignees, the developers, or the coordinators for every customer; the
   Leaders see it in the bell. It is the only card: an alert gets no coordinators' new-ticket card
   (`people.on_ticket_insert`). Whoever the bot cannot reach in Teams gets TBO Support's notice for
   each of the alert's cards too (its chat message or email, `thread.deliver`), not only the panel.
   An **alert mail** (the intake rules made it type Alert) gets the same card from
   `infra.on_mail_alert` ("It came in by mail; a person takes it."; no Copilot run), sent from
   `HDTicket.announce_alert`; the watcher's own alerts carry `flags.alert_from_watcher`, so they are
   told once. For the watcher's alert, Copilot starts a
   run of kind `infra` (never shadow; the alert stays "no Copilot run" for the customer flow).
2. **The investigation:** only a worker that claims with capability `infra` gets it (`runs.claim`).
   Its context (`infra.context`) is the alert, its monitor updates, Press (site status, recent and
   failed jobs), the hub's health for hub alerts, earlier repairs, the action list, `may_target` and
   `may_change`, with **secrets taken out** (`infra.redact`: passwords, tokens, keys, credentials in
   URLs, private keys). The worker may read more with the MCP tool `press_read` and reports with
   `submit_infra_investigation` (summary, confidence, cause, evidence, at most one proposal, or what a
   person should do). `submit_investigation` and the REST `submit_result` refuse infra runs.
3. **The proposal check** (`infra.check_proposal`): the action must be one of `infra.ACTIONS`
   (backup, restart_bench, migrate_site, update_site), the target one the alert is about (its site, the
   site's bench or group), proposals on and auto-repair not paused, and the target in **Copilot May
   Change**. A restart names one bench, because Press restarts a Bench, never a group
   (`press.api.bench.restart(name)`): Copilot naming the site's group becomes the site's own bench, and the
   card says so; a name that is no bench Press knows goes to a person (testing fixes 3). For a bench,
   **Copilot May Change** may list its group instead, so the line survives a deploy that moves the sites to
   a new bench (`bench-0015` covers `bench-0015-000052-f1`). Then an HDS Action Approval of kind Press is asked by the automation user, with
   `copilot_run` in the payload (a backup too, which a person would run at once); the run waits in
   Awaiting Approval. Otherwise the run is Handed Over and the card says what a person should run.
4. **The decision** (`actions.decide` / `expire` / `mark_executed` → `infra.on_action`): approved →
   Approved, the hub runs it through Press (`press_tools.execute_approved`); rejected or lapsed →
   Handed Over; ran → Verifying; failed → Escalated, and the Leaders are told in Teams.
5. **The check after** (`infra.on_alert_resolved`, `infra.check_verifying` every 5 minutes): the
   watcher resolving the alert makes it **Fixed by Copilot** (a comment on the ticket, a card);
   still open 30 minutes after the action, a Leader takes it and Copilot does not try again. An alert
   that resolves while its request waits withdraws the request (Expired) and closes the run, unless
   another alert still waits on that request.
6. **One action for several alerts** (testing fixes 5): before asking, the hub looks for Copilot's own
   request for the same Press call (method and arguments) that is waiting, approved and not yet run, or
   ran successfully in the last 30 minutes (`infra._same_request`). A second alert then joins it instead of
   asking again (`infra._join`; the run's proposal keeps `"joined": 1`): waiting → its chat says it joined,
   the card gets "Also for alert #…" (its Teams and panel copies drawn again); approved → it runs once for
   both; just ran → the alert waits for the watcher (Verifying). `infra.on_action` moves every run that
   waits on the request, and each alert still closes on its own check. A failed, rejected or lapsed
   request does not count. The joined alert's Chat tab shows the request and Arun's buttons too.

People reply to the alert's messages in Teams, and Copilot answers from the ticket's chat (the
diagnosis card carries the summary, cause and evidence). Stage 2 (next): the watcher's own repair
steps (re-run a failed job, certificates, rollback) and server steps through SSM, and follow-up
tasks, once the watcher can run a repair Copilot asks for (tbocloud-infra, Arun's review).

## Monitor intake (Phase 18: `monitor.py`, `api/monitor.py`)

The watcher server (tbocloud-infra, `watcher/`) tells the hub what it sees. Callers hold the role
**TBO Monitor** (API only; the user `watcher@teambackoffice.com` is made on migrate, DevOps makes
its API key). HDS Hub Settings → Monitoring names the **internal customer** (the alert tickets'
customer, TBO itself), the **internal project** (follow-up tasks) and the watcher's quiet time, and
shows **Watcher last seen** (the time, how long ago, "Quiet" after the quiet time, or "Never heard
from"; `monitor.status`, Phase 24): the heartbeat lives in the cache, not in a field.

- `alert(key, state, title, text, severity, evidence, runbook, source)`: `state` open opens one
  ticket per key while it is open (type Alert, raised by TBO AI, priority from the severity, the
  evidence as `<pre>` on the description; a repeat adds a "Monitor update" comment); `state`
  resolved sets "Resolved by monitor" and posts the resolve line to the channel, as the mail intake
  does (`intake.open_alert`, `intake.resolved_status`). Sending the same thing twice changes nothing.
- `followup(key, subject, details, priority)`: one open Task per key in the internal project
  (`custom_monitor_key`), for slow-burning issues (a certificate expiring in two weeks, a disk filling).
  It goes to the **Infrastructure** people working today (Main, then the fallbacks), else
  **Infrastructure Senior**, else a **Leader** (`monitor.followup_assignee`, Phase 24; the owner,
  5 Dec 2026: the same order as a normal action, where before it skipped the senior); of them the one with the fewest
  open follow-ups, with a comment saying why. Nobody set: it stays unassigned, and the next time the watcher
  reports it while still open, it is assigned the same way (testing fixes 3; one made before Phase 24 too).
- Alert tickets (above), from the watcher or an alert mail, go to Infrastructure, then Infrastructure
  Senior, the people working at a step taking turns; never the customer's ticket owner. With neither
  working, the internal customer's project coordinators choose, else the common ones
  (`HDTicket.assign_customer_owner` → `people.for_ticket`; the owner, 28 Nov 2026). Only the
  Infrastructure people, Infrastructure Seniors, Leaders and Project Coordinators (and System
  Managers) see alert tickets; other agents and the customer's ticket owner don't
  ([ticket-owners.md](ticket-owners.md#who-sees-an-infrastructure-alert)).
- `heartbeat(source)`: every minute from the watcher. `monitor.watch_heartbeats` (every 5 minutes)
  tells the Infrastructure people and Infrastructure Seniors working today (else a Leader) when a watcher that was once heard goes quiet for the quiet time, once an
  hour while it lasts, and once when it is back.
- `self_check()`: the hub's own numbers for the watcher (and any agent): the scheduler, the queues
  and failed jobs, stuck mail, the error rate, when the error watch and the deploy train last ran,
  the workers' last claim. Numbers only; the watcher applies the thresholds.

## Press tools (Phase 18: `copilot/press_tools.py`, `api/copilot_press.py`, `copilot/mcp/tools_press.py`; a new site: `copilot/press_new_site.py`)

The team asks Copilot about TBO's own Press (tbocloud.in) from Teams, the panel, the desktop app
or an MCP client, on the Phase 2 client (`copilot/press.py`, the Press key in HDS Copilot
Settings; it never leaves the hub). Press cannot limit what a key does, so **`press_tools.ACTIONS`
is the guard**:

| Level | Actions | What happens |
|---|---|---|
| read | site status (`press.api.site.get`, `current_plan`, `installed_apps`, the last Site Backup and Site Update, a ping from the hub), sites, jobs, one job with its steps, failed jobs, benches, deploy history, servers, logs | answers at once. Press answers an Agent Job list only with a site, bench, group or server filter, so jobs and failed jobs without a site or bench go per release group the role shows (`press_tools.agent_jobs`, Phase 24) |
| logged | `backup` (`press.api.site.backup`) | runs at once, the job is followed, HDS Copilot Call Log keeps it |
| approval | `restart_bench`, `update_site`, `migrate_site`, `change_plan` (any approver); `deploy`, `restore`, `new_site` (a senior) | an action approval (above) first; on Approve the hub runs the exact approved payload in the background (`press_tools.execute_approved`), follows the agent job by Press's own names (Bench Restart, Update Site Pull or Migrate, Migrate Site, Restore Site, New Site), writes the outcome on the record and on the ticket, and tells the person who asked |
| never | `press_tools.NEVER`: archive, reinstall, deactivate, login as admin, site config, SQL, uninstall app, bench archive, server archive and reboot, `press.api.client` writes | not callable; a test fails if any of these names appears anywhere else in the code |

- **Chat** (`assistant.py`): intents `press_status`, `press_backup`, `press_action`; a site is found
  by its exact name, then any of its domains (below), then the name it starts with, then the name
  that contains it; two matches ask which. "Restart the bench of galom" restarts galom's bench
  (`bench-NNNN`) after approval. A restore needs files, so the chat sends the person to the
  desktop app. A new site is asked with a form (below).
- **A site by any of its domains** (the owner, 5 Dec 2026: people know a site by its custom
  domain, not its Press name, and a site may have two or more). `press_tools.find_site` and
  `site_named` (chat, MCP, a deploy named by a site, the facts an alert's diagnosis reads) take
  a Press name or any domain, typed with or without `https://`, a user and password before `@`,
  a port, a path or a `?query` (the host is what comes after any `@`):
  - the site's **main domain** comes with the site list (Press's `host_name`), so it finds the
    site at once;
  - **every other domain** is in the address book (`refresh_site_domains`, daily on the long
    queue, in the cache for 2 days). Press lists a site's domains (Site Domain) only one site at a
    time, so the book is built in the background, one call per site. Before a domain from the book
    is used, Press is asked whether the site still has it (one call): a domain moved to another
    site never sends an action to the old one, and the book is rebuilt. A domain no site has yet
    rebuilds it too, at most once in 10 minutes (it may have been added in Press since);
  - **a whole domain** (erp.galom.com, or portal.xn--p1ai with a punycode top-level label; not
    "galom") is never matched to a site by part of its name, even when the book was rebuilt a minute ago: the domain may have been added in Press
    since, and the book is rebuilt for it. Part of a Press name ("galom", "galom.tbo365") is
    matched at once, as before;
  - a Press that refuses Site Domain (401, 403, 404, 417) leaves the main domains in the book (what
    is stored in the database keeps the domains already known for the sites it did not list); one
    that is busy or unreachable part way keeps the domains already known for the sites it did not
    reach, and one that can't be read at all keeps the book as it was. Only the first 100 of a
    site's domains are read (`SITE_DOMAINS_LIMIT`); an answer that long may be cut, so the site
    keeps the domains already known for it, unless Press now lists one under another site. One
    rebuild runs at a time (a lock on the site; a second waits up to 10 minutes, then keeps the
    book as it was, and Frappe leaves a "Filelock: Failed to aquire" Error Log). Each reads what
    the one before it wrote and commits its own before letting the lock go, so a slower one never
    writes an older book over a newer one;
  - a **site card's Site URL** (HDS Site Registry with a Press Site) finds its Press site too, in
    Press's spelling, except a site Press took that domain from (a card not updated since the
    domain moved or was removed): the one Press has just said no longer has it, or one the address
    book saw lose it. Each rebuild keeps, in `removed`, the domains a site whose domains Press
    listed in full no longer has, or whose domain Press now lists under another site (a domain is
    one site's), carried from book to book until Press gives the domain back to that site;
    otherwise a Press that refused, failed or cut a site's list removes none of its domains, and a
    later full list without one still records the removal. What the last book saw
    and `removed` are kept in the database (HDS Copilot Settings' hidden *Press domains seen*,
    written only by the rebuild), so a cache emptied by a restart forgets no removed domain. Site names are compared
    without case, as Press compares them.
  - Cards, titles, "which site do you mean?" and the deploy-finished message show the domain
    people know with Press's name: "erp.galom.com (galom.tbo365.cloud)". Press is always called
    with its own name. The desktop app picks sites from Press's list, so it sends Press names.
- **A deploy named by a site** (the owner, 30 Nov 2026: "deploy india.teambackoffice.com" went to
  Press as a bench group, and Press answered 403): `press_tools.group_for_deploy` takes a bench
  group Copilot sees as it is, else the site of that Press name, else the site one of whose
  domains it is (asked only then, so a deploy by the site's name needs no list of every site),
  and takes that site's bench group. A name that is neither a
  bench group nor a site Copilot sees is refused at once, before anyone is asked to approve.
- **Only the named app, only the named site** (the owner, 3 Dec 2026: "update a particular app in
  a particular site, not all the bench"). Press builds the group's new release, but:
  - **a site named:** only that site moves to it (`deploy_and_update`'s `sites`); the group's
    other sites stay on their bench until someone updates them. The card says "Only … is
    updated; the other sites on the bench group … stay as they are."
  - **apps named** ("deploy helpdesk on demo-tbo"; the intent's `apps`): only those apps take
    their newest commit, the others keep theirs. An app with no new code is refused before
    anyone is asked, with the list of apps that have some. "all" means every app with new code.
  - **a site named in chat with no app:** Copilot asks which app, listing the group's apps with
    new code, and asks nobody to approve yet.
  - **a bench group named:** the whole group, every site, as before (or only the named apps).
  - The approved payload carries `apps` and `sites`; `as_copilot_asks` checks them like any
    argument. A site moved off the group between the card and Approve runs nothing: the request
    is marked failed with the reason. An app deployed meanwhile is skipped (see below).
- **One deploy at a time per bench group** (the owner, 4 Dec 2026: two people asked for the same
  deploy, two cards went out and Press ran two deploys of TBO Team v16 at once):
  - **The same app on the same site is one card.** While a deploy request is open (pending, or
    approved and not run yet) or Press is deploying it (Executed and **Following**, Phase 43: the
    owner, 9 Dec 2026), anyone asking for apps it already takes to sites it already moves
    gets no second card: `press_tools.covers` (a whole-group request covers each of its sites,
    "every app with new code" covers each app). This is checked before "no new code" (an app
    being deployed may show none). They are added to the request (`also_asked_by`, written under
    the row's lock), hear "*Name* already asked for the same at 10:52; it is waiting for *X* to
    approve" (while it runs: "*X* approved it at 11:00, and Press is deploying it now"), and get
    its outcome. The card they got is linked to the request (`action_approval`), so it changes
    with it, as the asker's does. A running deploy is joined only while Press has no newer commit
    of the apps asked than the ones it took (`press_tools.remember_taken` keeps them in the cache
    while it is followed; `newer_than_taken`): newer code is its own card. The desktop API
    answers with that request and `joined: true`.
  - **Everyone who asked hears a rejection or an expiry** (Phase 43): the asker and everyone who
    joined (`actions.tell_askers`), with who decided, when, and the reason given ("Reason: …"),
    or "Nobody approved or rejected it within 60 minutes, so it expired. Ask again if you still
    need it."
  - **Press already deploying when asked** (a deploy started in Press, outside Copilot; the owner,
    17 Dec 2026, in place of Phase 43's "no card, told when it ends"): with no Copilot request
    to join, but Press showing the group busy (`press_tools.press_busy`: `deploy_in_progress` or
    `has_running_release_pipeline`), the approval card goes as always, in the chat as in the
    desktop app. The approver's card and the person's say Press is deploying the group now and
    that, once approved, this deploy waits for it and starts as soon as it finishes. After
    Approve it waits as below ("Another deploy is running now. Yours starts as soon as it
    finishes; no need to ask again."), starts when Press is free ("Waited 12 min for the other
    deploy to finish. … Press accepted it"), and its end is told as any deploy's. An **Ask to deploy it** button on a *Deploy finished* card sent before then
    still asks as if the person had typed it.
  - **A Press action's card is the whole reply** (the owner, 17 Dec 2026): Copilot's written
    reply (Phase 41) is not put over the card a Press action asked in the chat answers with
    (`colleague.CARD_IS_THE_REPLY`); it only said the card's words again.
  - **Another app or another site is its own card.** When it partly meets an open request (the
    same app to a site both name), its card says so: "helpdesk is also in *Name*'s open request
    TBO-ACT-…".
  - **An approved deploy starts only while nothing else deploys its bench group.** Approve
    queues the deploy's background job; when that job runs, Copilot takes the group's lock (Redis SET NX, `copilot:press-deploy:<group>`, kept two
    minutes after a start until Press shows the deploy). Right before Press is asked to deploy,
    the lock is checked and renewed in one Redis step: a request whose lock lapsed and was taken
    by another never reaches Press, and only the holder renews or frees it. Press is the last
    guard: its Bench Update refuses a deploy of a group that is deploying ("A deploy for this
    bench is already in progress"), and a request Press refuses that way waits instead of
    failing. When the deploy call times out or the connection drops after the request left,
    Press may be building it anyway: the group stays locked for the lock's full ten minutes,
    nothing retries by itself, and the request fails with "Press did not answer in time, so the
    deploy may have started anyway … look at the bench group in Press before asking again". Copilot asks Press
    (`deploy_information`: `deploy_in_progress`, `has_running_release_pipeline`), after Copilot's
    check that no deploy runs anywhere (Phase 46, "One deploy at a time, day or night"). Busy:
    the request stays Approved with `waiting_since`, its card says "Approved, waiting for the
    running deploy", the people who asked and the approver hear it once, and the Infrastructure
    people get one line with the reason (from Copilot People, never a name in code).
    `press_tools.start_waiting_deploys` (every minute) starts the oldest waiting deploy once
    nothing runs; the hourly expiry leaves a waiting request alone.
  - **What the earlier deploy brought is skipped.** At the start, an app with no new code any
    more is left out ("helpdesk had no new code any more (already deployed), so only galom
    went"). With nothing new at the group, each named site (every site when none is named) is
    checked with Press's `check_for_updates`: a site still on an older bench (an earlier deploy
    moved only other sites) is never called deployed; the request fails with "… still run an
    older build of it. Ask Copilot to update …", and moving the site is its own approved action
    (`update_site`, whose job Copilot follows). With no site behind, nothing is deployed and the
    request is done, not failed: "Already deployed with the deploy *Name* asked for at 11:20",
    naming a deploy only when exactly one Copilot deploy of the last hours could have brought it.
  - **No time limit** (Phase 46, the owner, 18 Dec 2026; before, it was not run after two
    hours): it waits until the other deploy finishes, kept live (joinable) while it waits, and
    nobody is told again until it starts. The start ("Press accepted it") goes to the people who
    asked and the approver.
  - **Told when it ends** (the owner, 5 Dec 2026: after "Press accepted it" nobody heard when the
    deploy finished). The start says "Copilot tells you when Press has finished it", and the
    request is marked **Following** (`deploy_end`, with the sites it moves in `deploy_sites` and
    Press's answer in `deploy_reference`). These are written with the outcome and committed before
    anyone is told (`actions.mark_executed`'s `record`), so a worker stopped while it tells people
    still leaves the deploy followed.
    `press_tools.follow_started_deploys` (every minute) reads Press as the release train does
    (`deploy._follow`):
    - **its own build only:** Press's old deploy flow answers with the build (or the deploy
      candidate it builds); its new one (Release Pipelines, as on TBO's Press) with the pipeline,
      whose build is the group's first made after it, as Press itself tells a pipeline's build.
      The build is read by that name (or the pipeline's time), never from a window of the group's
      builds, so neither a start written down late nor a busy group's later builds can hide it.
      While Press can't say which build is this deploy's (not made yet, or a
      Press that does not let Copilot read pipelines), the deploy is followed on, never matched
      to the nearest build, which may be another deploy's. A failed pipeline ends it at once
      ("Press's deploy … failed", with its link), looked at before any build: a pipeline that
      failed before building has no build, and the group's next one is a later deploy's. A failed
      build ends it at once too ("Press's build … failed, so no site was changed", with its link).
    - **its sites:** only once its build has succeeded and Press has written when it ended (a
      succeeded build without its end is followed on), each site's first Site Update made after
      the build ended decides (from the build's end, not from when Copilot wrote the start down,
      so a worker slow to write it never hides the deploy's own update): Success for all (**Finished**: "Press updated galom…"), or one
      failed (**Failed**: "Press could not update … (Recovered)"). Press lists no field that ties
      an update to its build, but an earlier deploy's update of the site, or one made in Press
      while this one built, comes before the build ended, and a later deploy's after this one's:
      neither is taken for this one's. Only updates made before the group's next deploy's build
      ended count: the earliest-ending successful build made after this one, of another deploy
      candidate (a second build of this deploy's own candidate is still this deploy; a failed
      build changes no site). Press is asked for that build on its own, so any number of builds
      between them never hides it: a site this deploy never updated is not
      decided by the later deploy's update; it stays followed (Not known after two hours). The
      sites are read 20 at a time (`UPDATE_BATCH`), oldest update first, so a deploy of many sites
      still ends; when Press's answer for a batch is cut at its limit, each site still without an
      update is read alone.
    - A deploy that moves no site ends with the build. Still running after two hours
      (`DEPLOY_FOLLOW_HOURS`): **Not known**, "look at the bench group in Press".
    - The end goes, once, onto the ticket, then to everyone who asked, those who joined and the
      approver, and into the execution log (`deploy_ended_at`). It is committed before the first
      message, so a worker stopped while it tells people never tells them twice. A ticket comment that fails (at the
      start or the end) is logged and undone alone: it never stops the following, and nobody is
      told twice.
    - A cron rather than a job that waits, so a deploy of TBO Support's own bench, which restarts
      its workers, is still followed. A deploy that did not start (waiting, refused, Press not
      answering, already deployed) is not followed.
- **Database downloads** (the owner, 4 Dec 2026: "I want the latest db of this site"; `copilot/press_downloads.py`):
  - **Offsite backups only.** Press signs a download link only for a backup's offsite copy
    (`press.api.site.get_backup_link`: a presigned S3 link, valid for Press Settings'
    `remote_link_expiry`, an hour by default). A backup taken through `press.api.site.backup`
    stays on the server. So "latest db of galom" offers the newest offsite backup (from Press's
    scheduled backups) and says when it was taken (the owner chose "offsite only").
  - **A Download button, never the link.** The card ("galom…: database backup") carries one button
    per file, pointing at TBO Support (`helpdesk.api.copilot_press.download_backup`). Only when the
    button is pressed does TBO Support check the person, ask Press for a fresh link, and send the
    browser to it, so no link is kept in a chat. Someone not signed in signs in first and comes
    back. Each link given goes to the Call Log (`press_download_link`), and Press writes "Access
    Offsite Backups" on the site's activity.
  - **Who:** the Infrastructure people, the Infrastructure Seniors and the Leaders (Copilot People;
    `actions.may_act`) get the card at once. Anyone else asks, and an approver decides (an Action
    Approval, kind Press, normal risk). After Approve, the person who asked gets the card and may
    use its buttons for 24 hours (`GRANT_HOURS`). A card that couldn't be given to them leaves the
    request Failed, not Executed: they ask again.
  - **Which files:** the database unless asked; "files" means the public and private files (the
    database too only when it is asked for as well, "the db and files"), when the backup has them.
    An approval covers only the files it was approved for. The site config is never given: it holds the database password and the
    encryption key. The button refuses an onsite backup, another site's backup, and a file the
    backup lacks.
- **A new site** (Phase 45, `copilot/press_new_site.py`; the owner, 14 Dec 2026: "make that
  option too by taking approval, ask needed information like site names"). Copilot asks for five
  things and checks each with Press before anyone is asked to approve:
  - the **name**: the part before Press's own domain (Press Settings → Domain; a custom domain is
    added later in Press), by Press's rules (5 to 32 lowercase letters, digits and hyphens, not
    starting or ending with a hyphen) and free (`press.api.site.exists`);
  - the **bench group**, among those Copilot's Press role shows;
  - the **apps**, among the group's (`press.api.site.get_new_site_options`); frappe always;
  - the **plan**, one Press offers on the group (`press.api.site.get_plans`), shown with its
    price, and only one `get_site_plans` lists without `private_bench_support` (with it Press
    would put the site on a private bench of its own, whatever group it is asked for). It fails
    closed: a plan not listed there is not offered, and when Press can't say, the form stops;
  - a **reason** (why, or for whom), for the approver.

  Teams and the panel ask with two cards: "create a new site acmeco" shows card 1 (bench group and
  name, filled with what the message said); **Next** checks the name and shows card 2 (the group's
  apps as ticks, the plans with prices, the reason); **Ask for approval** makes the request. A
  problem comes back on the same card, with what was typed. The desktop app asks in its own words
  (`new_site_options`, `check_site_name`, then `request_action`).

  A Senior approves (else a Leader). Press is sent exactly `name`, `domain`, `group`, `apps` and
  `plan` (`press_new_site.FIELDS`): never a server, restore files, app subscriptions or country
  apps; a payload with anything else never runs. One site name, one request: a second ask for
  the same site (same group, apps and plan) joins the first; a different one is refused, saying
  what is open and who can reject it. Press answers `exists` 10 times a minute from one address:
  when it is busy (429) the form says to try again in a minute.

  After Approve the hub checks the name, group, apps and plan once more (a name taken since makes
  nothing: "Nothing ran: … is taken"; a busy `exists` leaves the name to Press's own check) and
  calls `press.api.site.new`. The outcome is committed before anyone is told. A timeout after the
  request left is not called a refusal: Press may be creating the site, so its job is looked for.
  The New Site job is followed in the background (`press_new_site.follow`): one look a run, 20
  seconds apart, each run queueing the next, so no worker is held; up to an hour, or until 10
  minutes of looks that read Press show no job for the site (a look that can't read Press counts
  nothing: the site may be there, so it is never called failed for that). Everyone who asked
  hears "acmeco.tbo365.cloud is ready: https://…. To sign in, open it from the Press dashboard
  (…/dashboard/sites/…), Login as Administrator", or that the job failed or never showed; every
  copy of the card shows the outcome. Copilot never reads the site's Administrator password.
- **Jobs followed to their end:** a backup still running when Copilot answers (after the first
  three minutes) is followed in the background (`press_downloads.tell_when_done`, up to 30 minutes
  by the clock, Press's answers counted), and the person hears "Backup of galom… finished: job
  48299 success (0:01:20)". That job is then the one "is it done?" means.
- **"What is the status?"** of a job answers that job, not its site: a job named in the message
  ("job m39c6j6bbn"; Press's names have a digit), else the last job Copilot told the person about
  (kept six hours). The intent `press_job` asks for it; a `press_status` message that names a job
  is read the same way.
- **Endpoints** (agents only): `sites`, `site_status`, `jobs`, `job`, `failed_jobs`, `benches`,
  `deploy_history`, `servers`, `logs`, `backup`, `new_site_options`, `check_site_name`,
  `request_action`, `actions_table`.
- **MCP** (people only): `press_site_status`, `press_sites`, `press_jobs`, `press_job`,
  `press_failed_jobs`, `press_deploy_history` (read) and `press_backup` (write). A Copilot run gets
  no Press tool: the worker activates four tools per profile.
- **Press side:** the Press user of the key needs a Press Role listing the sites and bench groups
  Copilot may read (Press roles narrow what is *seen*, never what is *done*). A new site also
  needs **Allow Site Creation** ticked on that role (DevOps).

## Auto-repair (Phase 19: `repairs.py`, `api/monitor.py`; the runbooks are in tbocloud-infra `runbooks/`)

The watcher repairs what its runbooks cover; TBO Support holds the switch and the record. "The channel" below is
the TBO Copilot bot's *Infrastructure channel* of Chat & Teams (`repairs.tell_channel`; on Slack the escalation
channel); with none picked, repair lines are not posted (Phase 38).

- **The switch** (HDS Hub Settings → Auto-repair): `auto_repair_paused` with who, when and why; `auto_repair_off`
  (runbooks turned off, one per line); `auto_repair_max_per_hour` (default 6). The watcher reads `repair_policy`
  every minute. In Teams, "pause auto-repair: <why>" and "resume auto-repair" (intents `repair_pause`,
  `repair_resume`) act at once for the Infrastructure people, the Leaders and the Agent Managers; the channel
  hears either way. While paused the watcher repairs nothing, approved repairs included.
- **HDS Repair**, one per attempt, credited to TBO AI: runbook, level (Automatic / Approval), target, alert key and
  ticket, attempt, evidence, the exact action, the check after, outcome (Fixed / Not fixed / Refused / Paused /
  Skipped). `repair_started` / `repair_finished`; the note goes on the alert's ticket ("Copilot repair (runbook,
  attempt N): outcome. …"). An automatic fix posts "🔧 Fixed by Copilot" to the channel.
- **Hand-over:** `repair_finished(escalate=1)` assigns the ticket to the least busy Infrastructure person working
  today (else Infrastructure Senior, else a Leader; Copilot People) and tells the channel.
- **Repairs that wait for an approver:** `request_repair` makes an action approval of kind **Repair**, requested by
  the watcher's user, on the alert's ticket (risk `senior` for the heavy ones); `approved_repairs` lists what someone
  approved and nobody ran, with `payload_hash` = sha256 of `json.dumps(payload, sort_keys=True, default=str,
  ensure_ascii=False)`; `repair_executed` records the outcome on the approval.
- **The week** (`repairs.weekly`, Monday 09:00): the repairs by runbook to the channel; the same runbook on the same
  target 3 times in 7 days becomes a DevOps task "Find the root cause: …" in the internal project (`followup`, key
  `root-cause:<runbook>:<target>`), given to the least busy DevOps Engineer. Monitor follow-ups are DevOps tasks now.

## Pilot readiness (Phase 21: `audit.py`, `feedback.py`, `api/copilot_feedback.py`, `pilot.py`, `teams.py`)

What changed so a few people can use TBO Copilot for a week (TASK-2026-00024; the review itself is `docs/tbo/security.md` in tbocloud/tbo-copilot).

- **The logs keep identifiers, not words.** HDS Copilot Call Log and HDS Remote Audit Log keep an argument as it is when it is a number, true or false, or one word without `@` (a ticket, task, site, doctype, action). Anything under a text name (`query`, `text`, `note`, `reply`, `customer`, `email`, `subject`, `filters`, `payload` and the rest of `audit.TEXT_KEYS`), and any other value with spaces or `@`, is kept as `{"chars", "mark"}`: its length and the first 12 hex characters of an HMAC-SHA256 keyed with the site's encryption key, so a repeated text can be matched without being stored. Three levels and 40 items deep; 2,000 characters in all.
- **Results and errors.** A result is kept as its size ("1532 characters"). An error in HDS Remote Audit Log is its first line, 200 characters, with email addresses as `[email]` and numbers of six or more digits as `…`. A failed MCP tool goes to Error Log as its traceback without the exception's own words.
- **Rows written before.** The patch `v16_0_2.trim_copilot_logs` rewrites both logs the same way, in batches of 500.
- **Decisions from the desktop app are logged.** `decide_action` and `mark_action_executed` write a Call Log row of kind `Desktop` (the approval, its kind, approve or ok, the note as a fingerprint). So do snoozes from Teams and the panel.
- **Teams messages reach the job by key.** The person's message waits in the cache for 15 minutes under `teams-activity:<random>` and the background job gets only the key, because a failed job's arguments stay in the job registry for days. An expired key is logged as "Teams message expired before it was answered".

**Report a problem.** "report a problem: …" in Teams or the panel, or the desktop app's **Report a problem** (`POST helpdesk.api.copilot_feedback.report_problem`, agents only, `text` and `where`), becomes a task:
- **Where:** in **Feedback tasks go to**, else the internal project. Created by TBO AI, so the person needs no rights there. Category Development, priority Medium, subject "Copilot feedback: <first line>".
- **What it holds:** the person's words, who and where, and their last 5 Copilot actions by time, channel, tool, status and record only.
- **Answer and limit:** the person gets the task's number and a link to it in My Work. 10 reports an hour per person.

**The pilot's numbers.** The weekly pilot email has a **Copilot use** table, per person (`pilot.usage_rows`):
- actions in Teams, the panel, the desktop app and MCP clients;
- refused and failed calls;
- approvals they decided;
- problems they reported.

**The Teams app for everyone.**
- **Version:** the package's version comes from **Teams app version**; raise it before uploading an update.
- **Listing:** it links the privacy and terms pages; the description and the command list mention "report a problem".
- **Admin steps:** in **Setting up the bot**, step 5. Upload the package, then Manage apps → **TBO Copilot** → **Users and groups**: **Make available to** and **Install for** the staff's Entra group (enabled member accounts, no guests). Installation reaches everyone in the group within a day, and the bot can then message people first.

## People (Phases 22 and 23: `copilot/people.py`)

**Every person Copilot goes to comes from one table.** The code names nobody and picks nobody by a job role, so TBO changes the people without a deploy. The table (`HDS Copilot Role Person`) is on the settings page (**People**, for every customer) and on each customer (**Copilot People**):

| Column | Holds |
|---|---|
| Role | Developer, Fix Approver, Project Coordinator, Senior, Leader, Infrastructure, Infrastructure Senior, Risk Alerts, Deploy Notices |
| Person | a user |
| Level | Main, Fallback 1, Fallback 2, Fallback 3 |
| Active | off pauses the row without removing it |
| Until | optional: the row stops counting after this date (a temporary cover) |

A customer's own table holds only Developer, Fix Approver and Project Coordinator; the other roles are set once, on the settings page.

| Role | Copilot uses it for |
|---|---|
| Developer | being assigned the customer's tickets beside its Ticket Owner (its own, then the common Seniors, then the common Developers; the Ticket Owner is never a developer, the owner's rule of 28 Nov 2026), fix and hand-over tasks, approval cards, Copilot's news on the ticket, the digest |
| Fix Approver | approving the customer's fixes; the common rows stand in for every customer after the customer's own people |
| Project Coordinator | every new ticket, choosing a person when no developer can take a ticket, "Talk to a person", risk alerts, writing in the ticket chat |
| Senior | being a customer's ticket's developer when none of its own Developers works (before the common Developers), sensitive fixes, corrections, releases that need a senior, Deploy Now, letting a release through without green CI |
| Leader | the last resort for everything: escalations, approvals nobody else can take, "Copilot needs a person", failed deploys, the AI budget and worker alerts, the weekly pilot email. With no Leader set, the Agent Managers (the settings page warns) |
| Infrastructure, Infrastructure Senior | taking alert tickets (Infrastructure, then Infrastructure Senior), Press, AWS and repair actions (normal: Infrastructure, else Infrastructure Senior, else a Leader; risky: Infrastructure Senior, else a Leader), Copilot's infrastructure alerts, the watcher's follow-ups, pausing auto-repair |
| Risk Alerts, Deploy Notices | news only: everyone in the role is told |

**The fallback order** (`people.CHAINS`, `people.resolve`). For each role Copilot looks at the customer's rows (Main, then Fallback 1, 2, 3), then the common rows, then the next role, and takes the first group with someone **working today** (TBO Support's rule, `ticket_assignment.working_today`: an active agent, not on approved leave, not Unavailable). Several people at one level: a ticket goes to them in turn (`people.next_in_turn`: the one TBO AI gave a ticket longest ago; the owner, 28 Nov 2026), and all of them hear news. With nobody working anywhere, the first group with anybody at all, so work is never lost.

| Role | Then |
|---|---|
| Developer (a ticket's developer, `people.TICKET_STEPS`) | the customer's Developers → the common Seniors → the common Developers (beside the ticket owner; with no owner or backup working, the Project Coordinators choose → Leader) |
| A ticket that is an alert (`people.ALERT_STEPS`) | Infrastructure → Infrastructure Senior → nobody working: the Project Coordinators choose (the internal customer's, else the common ones) → Leader |
| Fix Approver | the customer's Developers → the common Developers → the common Fix Approvers → Senior → Leader (never Project Coordinators: they assign and are told, Phase 24) |
| Project Coordinator | Leader |
| Senior | Leader |
| Infrastructure | Infrastructure Senior → Leader |
| Infrastructure Senior | Leader |
| Risk Alerts | Leader |
| Deploy Notices | Infrastructure → Infrastructure Senior → Leader |

Only active agents count where a person must act in TBO Support (every role except Risk Alerts and Deploy Notices); anyone with an enabled account hears news. **Who may act:** whoever the table and its fallbacks may put on a piece of work (`people.in_chain`), plus the Agent Managers for fixes and deploys. A Project Coordinator never approves a fix or presses Deploy, even when they chose themselves for a ticket (`people.chosen_approver`), unless they are also set as that customer's Developer or Fix Approver.

**Everyone hears every step (Phase 24, the owner's decision of 17 Nov 2026):**
- the customer's **Project Coordinators** (its own, else the common ones; not those on leave) are among the people on every ticket of that customer (`thread.on_ticket`), so the diagnosis, a fix ready, approved or rejected, the deploy, resolved, reopened, "Talk to a person", failures and **the customer's replies** (`thread.on_customer_reply`, from any received message after the ticket's first) reach them, in Teams when the bot reaches them, else the TBO Support panel. **Mute this ticket** still works;
- the **Leaders** see the same steps of every customer's tickets, and each new ticket (`tell_leaders_of_ticket`), as TBO Support notifications only (Ticket Update, New Ticket), never Teams (`thread.tell_leaders`); Teams stays for what a Leader must act on (escalations, a fix merged without approval, nobody available). Only people set as Leader: not the Agent Managers who stand in when none is. A fix is never approved by its author, and a sensitive one only by a Senior (or a Leader when no Senior is set).

**Who Copilot Goes To Today**, on the settings page, shows each role and each customer that uses Copilot or has its own people: who is set at which level, who gets the work now and why, and every empty place. It warns about a role set nowhere, no Leader, a person who is not an active agent, a disabled account, and a cover that has ended.

**Hand over someone's places** (settings page button, `people.hand_over_places`): someone leaves or changes job. Choose from whom, to whom, and optionally one customer; the counts come first. Every row they hold moves to the other person (a duplicate row is removed), their waiting fix approvals go to the next person the chain gives, and a note is left on the settings and on each customer touched.

**The Phase 23 patch** (`copilot_people_roles_table`) moved Phase 22's fields and tables into the table once, where the new table was still empty:
- Approvers with Senior ticked: Senior and Fix Approver; without: Fix Approver;
- Infrastructure People with Senior ticked: Infrastructure Senior; without: Infrastructure;
- Project Coordinators, Risk Alerts Go To and Deploy Notices Go To: their roles, Main;
- each customer's first and second developer, only when they differ from its ticket owners (Main and Fallback 1); its fix approver and coordinators;
- a customer with no coordinator anywhere: its open projects' Project Coordinators, so they keep writing in the ticket chat.

The old fields stay hidden for one version.

**Every new ticket** (`on_ticket_insert`, then `tell_coordinators` in the background) reaches the customer's project coordinators working today (its own, else the common ones), in Teams and in TBO Support, as **New Tickets to the Coordinators** says (both, TBO Support only, or Off). Never a stand-in, and never for the error watch's own tickets. The Leaders see each new ticket in TBO Support's panel (above). The card shows:
- the ticket's number, customer, subject, priority, and how it came in;
- who has it and who Copilot goes to, with why;
- **Assign to:** the customer's own developers and coordinators working today first, then every other agent who works tickets (not writers, designers, DM or sales), least busy first, with their open tickets (up to 100);
- **Assign**, and **Keep** when someone already has it.

**When no developer can take a ticket** (none set: the card says so; or none working today) and TBO Support did not already give it to someone working today, the coordinators (else a Leader) are asked to choose, even with New Tickets set to Off. Until one chooses, Copilot's approvals for the ticket follow the Fix Approver chain (never the coordinators). The card comes again at 06:45 on working days (`ask_again`): only to people working that day, and not once someone working today has the ticket or the developer is back.

**Assign** (`press`, `choose`):
- Only the customer's project coordinators (its own, the common ones) and the Leaders may choose; the person must work tickets, and TBO Support's own refusal is shown.
- The ticket goes to the chosen person, and its open Copilot task too.
- A fix waiting for approval moves to them when they may decide it; else it stays, and the card says why.
- `custom_copilot_person` on the ticket makes them Copilot's person for it; the ticket's chat says "Assigned to X by project coordinator Y" (or leader Y).
- The first choice stands: a card pressed after someone chose answers with that choice.

**Talk to a person** (`thread.on_hand_over`): the customer's coordinator working today joins the ticket (the developer stays) and is told in Teams and TBO Support with what the customer wrote; with none working, a Leader. The card says Copilot stays out of the ticket, and that **Start Copilot** brings it in for the team only (testing fixes 2). Who writes in a ticket's chat (`thread.may_write`): its assignees, the customer's coordinators, the Leaders and the admins.

**Risk alerts** (`alert_risk`, queued) go to Risk Alerts (else a Leader) and, with **Also Tell the Project Coordinators**, the customer's coordinators. For information only: who approves does not change, and the approver is not told twice. They are sent for a fix in a sensitive area, a data or settings correction, a senior Press or AWS action, Deploy Now pressed by a person, and a fix Copilot gave up on.

**Cards** carry a list input (`{"type": "choice", "choices": [[title, value]]}`): Teams draws it as `Input.ChoiceSet`, the panel as a select, and the picked value arrives as the input `person` (`teams.CARD_INPUTS`).

## What the customer sends and gets is never lost (Phase 23: `conversation.py`, `delivery.py`, `ticket_puller.py`)

- **The AI switched off.** With **Copilot enabled** or **Customer Chat** off, a ticket's chat (the customer and the team) still works: it needs no AI. A new chat is refused with a line the site shows ("nothing you typed was sent"), never taken in silence.
- **A send that is repeated.** The site sends a `client_message_id` with each message; the hub takes each one once (two days, per connection). A retry after a time-out gets the conversation as it stands, or "still answering" while the first is being answered.
- **What did not arrive.** Every five minutes `delivery.resend_undelivered` sends again what the site missed in the last two days: the team's chat replies and Copilot's stages (`delivered` 0), and stages on the ticket whose push failed (`pushed` false), with the same `hub_ref` (the site keeps one of each). Replies given in the site's own answer count as delivered.
- **A comment on the ticket form** is the customer's reply (a received Communication, its HTML cleaned), so the ticket's status follows and the agents hear it; it used to be a silent internal note.
- **The customer's answer** (It's fixed, Still broken) that fails to apply keeps the connection's cursor, so it is tried again next time; after six tries it stops holding the others back.
- **Every open linked ticket** is synced, the latest first (it was the first 100).
- **"Is it fixed?"** is asked again after every Resolved stage: the earlier answer is cleared.
- **The promise filter** holds back a sentence that commits TBO to something (a refund, a fix, a date, a change made) or states a price, never a topic word ("discount", "refund", "guarantee") or an amount in a question about the customer's own figures. A hand-over never ends with the offer to raise a ticket.
- **Limits:** messages a minute per person (colleagues in an incident no longer share them), messages a day per customer.
- The site names its ticket after the chat's title; one "Fix scheduled" reaches the customer when a deploy starts by itself.

## Copilot takes a developer's pull request live (Phase 26: `copilot/pulls.py`, record HDS Copilot Pull Request)

Only a pull request the developer hands to Copilot is followed: **Ask to go live** on the task (desktop app,
`go_live.ask_go_live`) while the task's pull request is still open (`pulls.take`; the pull request TBO Support linked
to the task, else one in the pipeline's repositories that names the task). Every other pull request stays with the
people. Switch: Settings → Releases → **Copilot Takes Developers' Pull Requests Live** (patch
`v16_0_3.copilot_takes_prs_default`); it needs **Release every merge** and the repository in the pipeline. Refused
(the answer says why, nothing changes): a repository outside the pipeline, a fork, a draft, Copilot's own fix, a base
branch no customer site runs. GitHub that cannot be asked: the release flow answers as before.

1. **Reviewing** (`pulls.evaluate`, at once and every 10 minutes in `pulls.refresh`): CI on the head commit must be
   green; CodeRabbit must have reviewed that commit and left no open thread. Copilot asks CodeRabbit
   (`@coderabbitai review`) at most once an hour (its free plan reviews about hourly for the organisation). No check at
   all after 30 minutes: back to the developer (the repository needs CI).
2. **Fixing**: failed checks (their own words, `github.failed_checks`) and CodeRabbit's open threads become the round's
   findings. A worker that claims with `pr_fix` gets the round (`pulls.claim`, a 60-minute lease, `pr_heartbeat`
   cancels when the developer pushed or the pull request closed); `pr_push_key` gives a one-hour App key for the
   repository (an App key cannot be limited to one branch: the worker pushes only to the pull request's branch,
   fast-forward on the head it was given, and the base branch's protection refuses a direct push); `pr_result` reports
   what it fixed (with the commit) and what not (why). The hub replies on each CodeRabbit thread, resolves the fixed
   ones, asks CodeRabbit again and tells the developer. A round that fixed nothing, a failed round or **3 rounds**: back
   to the developer.
3. **Merge without CodeRabbit**: the button on Copilot's cards to the developer (`pr_skip_review`), for the developer
   or anyone who may change the task; then only CI counts, and the approval card says who asked.
4. **Ready for approval** (`pulls.ask_approval`): one card to the customer's Fix Approver chain (Copilot People),
   never an author (the developer, the task's assignees, users with a commit's email; Copilot's own commits are not an
   author's), a Senior when `risk.assess` finds the change sensitive; bound to the head commit (`payload_hash`).
   Reminders every 4 hours. Reject needs a reason.
5. **Approved → Merged** (`pulls.merge`): the approved head pinned; new commits after the approval go back to
   Reviewing and ask again; failing checks or a merge GitHub refuses wait and say why.
6. **The release** of the merged commit (Releases, above) runs its CI gate and sandbox check, then
   `releases.ask_approval` → `pulls.approved_release`: a release made only of pull requests Copilot merged with an
   approval is scheduled without another card, **now** for low or medium risk when the developer asked for now,
   **tonight** otherwise; a release that needs a Senior keeps its own card unless a Senior approved the pull request.
   The developer hears each step in Teams (else the panel), and the task keeps the same lines.

Worker API (Copilot Worker role): `claim_job(..., capabilities="pr_fix")`, `pr_heartbeat(pull_request, lease_token)`,
`pr_push_key(pull_request, lease_token)`, `pr_result(pull_request, lease_token, result)`.

## Going live from a task, and deploy notices (Phase 22: `copilot/go_live.py`, `api/copilot_go_live.py`)

**Open in TBO Copilot.** Wherever a task opens (testing fixes 7): the task's detail dialog, **Edit task** (the
all-projects board and the Checklist open a task there), and the Frappe task form (`/app/task/…`, a form script,
`public/js/task_desktop.js`). It shows on any open task for the people who may use the desktop app
(`helpdesk.api.copilot_desktop.may_use_desktop`, the desktop sign-in's own rule: TBO Desktop Settings on, an active
agent, then Allowed People when that list is used, else the role TBO Copilot Desktop; a site without tbo_desktop:
nobody). Before, only the detail dialog had it, for the people assigned to the task. It opens `tbo-copilot://task/<task>?site=<this site>` in the TBO Copilot desktop app, which asks before it opens the task in its project's folders (tbo-copilot `docs/tbo/projects-and-tasks.md`).

**Where a task's change stands** (`task_release`, for the desktop app):
- A merge into a branch a customer site runs becomes a release (Releases, above).
- The task's releases, and its Copilot fix deploys, are read with their status: waiting for CI, staging, waiting for approval (and whose), scheduled tonight or now, deploying, live, or failed.
- With no release yet, it says one comes within ten minutes of the merge.
- Anyone who may read the task may see this.

**Asking to go live** (`ask_go_live`, POST):
- Whoever may change the task asks for its release to go live **tonight** or **now**, with an optional note.
- When the release waits for approval, its approver gets the release's card again plus a notice ("X asks for … to go live now"), and the release keeps the request as a comment.
- The approver still decides, with the card's buttons. Nobody approves their own change (the release's authors are never its approver).
- A release not waiting for approval is not asked again; the answer says where it stands.

**Deploy notices** (`alert_deploy`, queued): the people in **HDS Copilot Settings → Deploy Notices Go To** (for example DevOps and a senior; nobody is named in the code) hear in Teams and TBO Support when:
- **Press starts a deploy** (`deploy._start`): which app and branch, on which bench group, its sites, who approved it, the task or ticket;
- **it is live** (`deploy.succeed`);
- **it failed** (`deploy.fail`), with the reason.

These cover every Press deploy: releases, Copilot's own fixes and Deploy Now. With nobody set, nobody is told this way; the usual notices of each flow are unchanged.
