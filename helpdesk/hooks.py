app_name = "helpdesk"
app_title = "TBO Support"
app_publisher = "Frappe Technologies"
app_description = "Customer Service Software"
app_icon = "octicon octicon-file-directory"
app_color = "grey"
app_email = "hello@frappe.io"
app_license = "AGPLv3"
require_type_annotated_api_methods = True

add_to_apps_screen = [
    {
        "name": "helpdesk",
        "logo": "/assets/helpdesk/desk/favicon.svg",
        "title": "TBO Support",
        "route": "/helpdesk",
        "has_permission": "helpdesk.api.permission.has_app_permission",
    }
]

get_site_info = "helpdesk.activation.get_site_info"

before_install = "helpdesk.install.before_install"
after_install = "helpdesk.setup.install.after_install"

# only System Managers use the Frappe desk; everyone else is sent to /helpdesk
update_website_context = ["helpdesk.desk_access.redirect_desk_to_helpdesk"]
after_migrate = [
    "helpdesk.search.build_index_in_background",
    "helpdesk.search.download_corpus",
    "helpdesk.setup.after_migrate",
]

# a lead photo's bytes are cached by the browser, for that person only
after_request = [
    "helpdesk.api.leads.cache_lead_photo",
    "helpdesk.api.careers.allow_website",
]

# Full Text Search
# ------------------

sqlite_search = ["helpdesk.search_sqlite.HelpdeskSearch"]

scheduler_events = {
    "all": [
        "helpdesk.search.build_index_if_not_exists",
        "helpdesk.search.download_corpus",
    ],
    "cron": {
        # every minute: new customer tickets arrive quickly (sites also ping on raise)
        "* * * * *": [
            "helpdesk.tasks.pull_client_tickets",
            # a Teams meeting's MOM drafted by AI a few minutes after it ends
            # (docs/meeting-ai-minutes.md)
            "helpdesk.meeting_ai_minutes.draft_minutes",
            # a website chat's staff reply the visitor hasn't seen for 2 minutes goes by email (36.5)
            "helpdesk.channels.website.email_missed_replies",
            # approved WhatsApp outreach waiting for TBO Chat (docs/whatsapp-outreach.md)
            "helpdesk.whatsapp_outreach.send_pending",
            # the local copy of the ERP's leads, while it is on (docs/lead-mirror.md)
            "helpdesk.lead_mirror.sync_lead_changes",
            # meeting reminders, and the organizer's at the start and when one runs over
            "helpdesk.helpdesk.doctype.hd_meeting.hd_meeting.send_reminders",
            # approved Press deploys waiting while their bench group deploys (one at a time)
            "helpdesk.copilot.press_tools.start_waiting_deploys",
            # a deploy Press took, followed until it ends; then the people are told
            "helpdesk.copilot.press_tools.follow_started_deploys",
            # a Messages chat nobody opened a minute after the person wrote again: its people told
            "helpdesk.messages_notices.tell_due",
            # a Messages chat still waiting for a person: late, or its reply window closes soon
            "helpdesk.messages_late.run",
        ],
        # every 15 minutes: follow-ups and escalation for tasks and tickets, and the
        # digests at their times (docs/follow-ups.md)
        "*/15 * * * *": [
            "helpdesk.follow_ups.run",
            # the async stand-up: drafts, the reminder and the summaries (docs/standup.md)
            "helpdesk.standup.run",
            "helpdesk.helpdesk.doctype.hd_meeting.hd_meeting.sync_with_outlook",
            # Copilot fix approvals: remind the approver, then hand to a senior
            "helpdesk.copilot.approvals.remind_and_escalate",
            # action approvals (Press, AWS, repairs): remind, escalate, expire (Phase 18)
            "helpdesk.copilot.actions.remind_and_escalate",
            # each ERP site whose sync interval has passed (docs/companies.md, "ERP sites")
            "helpdesk.crm_dashboard.sync.sync_due_sources",
            # employees HR set to Left on the ERP site lose the hub (docs/tbo-crm-integration.md)
            "helpdesk.integrations.crm.leavers.run",
            # nothing from WhatsApp, Messenger or Instagram for a whole work day
            "helpdesk.messages_silence.run",
        ],
        # mid-morning: the one reminder for a sign-off unanswered for two working days
        # (docs/project-signoff.md, Reminders)
        "30 10 * * *": [
            "helpdesk.helpdesk.doctype.hd_project_signoff.hd_project_signoff.send_signoff_reminders",
        ],
        # each salesperson's target, achieved, pending and days left (docs/sales-targets.md)
        "30 10 1,11,21 * *": [
            "helpdesk.sales_motivation.send_motivation_mails",
        ],
        "*/5 * * * *": [
            # the watcher's heartbeat: the Infrastructure people hear when it goes quiet (Phase 18)
            "helpdesk.monitor.watch_heartbeats",
            # new applications to HR, and interviews to applicants (docs/recruitment-emails.md)
            "helpdesk.recruitment_emails.run",
            # Copilot's infrastructure actions: fixed once the alert is healthy, else a Leader (Phase 25)
            "helpdesk.copilot.infra.check_verifying",
            # Copilot deploys through Press: start, follow, check (helpdesk.copilot.deploy)
            "helpdesk.copilot.deploy.run_due",
            # what did not reach the customer's site (a chat reply, a stage) goes again (Phase 23)
            "helpdesk.copilot.delivery.resend_undelivered",
            # releases of every merge: the CI gate and approval reminders (off by default)
            "helpdesk.copilot.releases.run_due",
            # customer sites' new errors become tickets (off by default; docs/tbo-copilot.md, Error watch)
            "helpdesk.copilot.watch.run_due",
            # pauses every running timer once the work day (or the morning, with a lunch
            # break set) has closed
            "helpdesk.tasky.time_sessions.stop_timers_outside_work_hours",
            # running timers against the time their task should take (docs/task-time.md)
            "helpdesk.task_time.watch",
            "helpdesk.tasks.push_ticket_statuses",
            "helpdesk.tasks.sync_conversations",
            "helpdesk.content_sync.sync_content_approvals",
            # posts the content calendar scheduled, through Meta or Postiz
            # (docs/meta-publishing.md, docs/postiz-publishing.md)
            "helpdesk.integrations.publishing.publish_due",
            # whether what Postiz has is live yet (the webhook only runs it sooner)
            "helpdesk.integrations.postiz.poll.poll_sent",
            "helpdesk.copilot.runs.expire_stale_leases",
            # the TBO AI gateway while every AI call goes through it (Phase 37): the managers are
            # told when it stops answering and when it answers again
            "helpdesk.ai_gateway.watch",
            # a voice note or file whose reading never finished: the AI answers the chat anyway
            "helpdesk.inbox_media.finish_stale",
            # a TBO Chat delivery whose job was lost (a restart, the time limit) is queued again,
            # up to 3 tries, then Failed (docs/messages.md, phase 36.1)
            "helpdesk.chatwoot_bridge.requeue_lost_events",
        ],
        # every 10 minutes: new hub errors to the team's chat channel
        "*/10 * * * *": [
            "helpdesk.error_alerts.post_error_digest",
            # Copilot fixes read their pull requests, so a missed webhook never strands an approval
            "helpdesk.copilot.fixes.refresh_open",
            # developers' pull requests Copilot takes live: reviews, CI, merges (Phase 26)
            "helpdesk.copilot.pulls.refresh",
            # Copilot runs waiting with no worker claiming them: the Agent Managers hear hourly
            "helpdesk.copilot.pilot.watch_workers",
            # every merge into a branch a customer site runs becomes a release (off by default)
            "helpdesk.copilot.releases.watch",
            # a customer's new ticket nobody could take goes to its coordinators
            "helpdesk.ticket_assignment.ask_for_unassigned",
        ],
        # every 10 minutes, off the error digest's minutes: ask GitHub to run the org
        # merge bot, whose own schedule doesn't fire (off by default; docs/github-sync.md)
        "2-59/10 * * * *": [
            "helpdesk.merge_bot.scheduled_run",
        ],
        # 09:00: from the planning day on, next month's content plans
        "0 9 * * *": [
            "helpdesk.helpdesk.doctype.hd_content_package.hd_content_package.plan_upcoming_months",
            # HR people hear of each work anniversary today (docs/hr-dashboard.md)
            "helpdesk.api.hr_dashboard.notify_work_anniversaries",
        ],
        # 11:00: remind clients about posts waiting for approval, then alert the team
        "0 11 * * *": [
            "helpdesk.content_follow_up.send_client_follow_ups",
        ],
        # 18:00: the day's team report to the Sales Managers and System Managers, on
        # working days (docs/leads.md, "Daily report")
        "0 18 * * *": [
            "helpdesk.daily_sales_report.run",
        ],
        # hourly at :15: holidays and approved leave from the CRM site, so leave HR approves
        # during the day shows within the hour; the 06:15 run lands before the 06:30 one below
        "15 * * * *": [
            "helpdesk.integrations.crm.holidays.sync_holidays_job",
        ],
        # 06:30, after the leave sync: tickets of people on leave today move along the
        # assignment chain, and come back to whoever returned (docs/ticket-owners.md)
        "30 6 * * *": [
            "helpdesk.ticket_assignment.daily",
        ],
        # 06:45, after that: tickets whose coordinators have not chosen who takes them yet are
        # asked again (Phase 22, copilot/people.py)
        "45 6 * * *": [
            "helpdesk.copilot.people.ask_again",
        ],
        # hourly at :40: disable people TBO removed from Microsoft (off by default;
        # docs/tbo-smart-api.md, "Offboarding")
        "40 * * * *": [
            "helpdesk.offboarding.run",
            # open tasks nobody estimated get their expected hours (docs/task-time.md)
            "helpdesk.task_time.queue_fill",
        ],
        # hourly at :20: the AI gateway's usage as totals per day, for AI models (Phase 31; off
        # until a gateway address and read-only key are set)
        "20 * * * *": [
            "helpdesk.ai_gateway.sync",
            # a model failing, or the fallback answering, more than the limit in the last hour
            "helpdesk.ai_models.watch",
        ],
        # 00:30: champions of every period that ended yesterday (team dashboard)
        "30 0 * * *": [
            "helpdesk.team_dashboard.close_periods",
        ],
        # the work report by email (docs/work-report.md): the day at 18:45 on working days;
        # last week on Monday and last month on the 1st at 08:45
        "45 18 * * *": [
            "helpdesk.work_report.send_daily",
        ],
        "45 8 * * *": [
            "helpdesk.work_report.send_closed",
        ],
        # the weekly performance reviews (docs/performance-review.md): each person's on Monday
        # at 08:35, weak weeks in a row to their lead and management on Tuesday at 10:00
        "35 8 * * 1": [
            "helpdesk.performance_review.make_weekly",
        ],
        "0 10 * * 2": [
            "helpdesk.performance_review.tell_leads",
        ],
        # Friday 17:00: the project status report to its recipients (docs/project-status-report.md)
        "0 17 * * 5": [
            "helpdesk.project_status.send_weekly_report",
        ],
        # Monday 09:00: the week's adoption findings to management (docs/adoption.md)
        "0 9 * * 1": [
            "helpdesk.adoption.send_weekly_digest",
            # the week's repairs by the watcher, and root-cause tasks for repeats (Phase 19)
            "helpdesk.repairs.weekly",
        ],
        # Monday 08:00: last week's summary per customer
        "0 8 * * 1": [
            "helpdesk.work_summary.send_weekly_summaries",
        ],
    },
    "daily_long": [
        # the sites' custom domains on Press, so Copilot finds a site by any of them: one Press
        # call per site (at most press_tools.MAX_SITES), so on the long queue (CodeRabbit, PR #416)
        "helpdesk.copilot.press_tools.refresh_site_domains",
    ],
    "daily": [
        "helpdesk.helpdesk.doctype.hd_ticket.hd_ticket.close_tickets_after_n_days",
        # website chat visitors' uploads once copied, and visitors forgotten long ago (36.5)
        "helpdesk.channels.website.clean_up",
        # the copies of files sent on Instagram, a day after (36.4)
        "helpdesk.channels.messenger_platform.clean_up",
        "helpdesk.tasks.health_check_connections",
        "helpdesk.tasks.retry_pending_triages",
        # Copilot chats (Teams and the panel) are kept 90 days
        "helpdesk.copilot.assistant.prune",
        "helpdesk.helpdesk.doctype.hd_content_post.hd_content_post.send_due_reminders",
        "helpdesk.work_calendar.sync_saturdays_off",
        "helpdesk.helpdesk.doctype.hd_github_delivery.hd_github_delivery.clear_old_deliveries",
        "helpdesk.helpdesk.doctype.hd_chatwoot_event.hd_chatwoot_event.clear_old_events",
        "helpdesk.support_contracts.send_support_hours_alerts",
        # a week and a day before an AMC contract ends (Settings → Tasks → AMC)
        "helpdesk.amc.send_amc_expiry_reminders",
        "helpdesk.helpdesk.doctype.hd_recurring_task.hd_recurring_task.create_recurring_tasks",
        # nightly: the lead copy against the ERP's index of every lead
        "helpdesk.lead_mirror.check_drift",
        # each company's rate to the reporting currency, from the ERP site (docs/companies.md)
        "helpdesk.helpdesk.doctype.hd_division.hd_division.update_exchange_rates",
        # nightly: every lead of every ERP site, which drops deleted ones
        "helpdesk.crm_dashboard.sync.full_sync_all",
        # nightly: each client's Facebook and Instagram reach (docs/meta-insights.md)
        "helpdesk.integrations.meta.insights.sync_all",
        # expired company knowledge drops out; new sources and missing vectors are indexed
        "helpdesk.company_knowledge.refresh",
        # customers' files and voice notes past the months kept are deleted; the text stays
        # (off by default; docs/messages.md, phase 35)
        "helpdesk.inbox_media.clean_up_files",
        # the approved WhatsApp templates from Meta, while outreach sends from a WhatsApp account
        # connected directly (docs/messages.md, phase 36.3)
        "helpdesk.whatsapp_outreach.refresh_templates",
    ],
    "hourly": [
        "helpdesk.triage.fail_stuck_triages",
        # the monthly WhatsApp warning counts people's replies and templates too (phase 34)
        "helpdesk.ai_receptionist.check_whatsapp_month",
        "helpdesk.integrations.crm.users.sync_users_job",
        "helpdesk.helpdesk.doctype.hd_content_post.hd_content_post.send_missed_post_alerts",
        # Monday from 08:00 Riyadh time, once: the Copilot pilot's weekly email
        "helpdesk.copilot.pilot.send_weekly_email",
        # 09:00 Riyadh time, once a day: what waits for each person, in Teams or the Copilot panel
        "helpdesk.copilot.assistant.send_digest",
        # spend, reach and status of running boosts (docs/meta-publishing.md)
        "helpdesk.integrations.meta.ads.sync_active_boosts",
        # lead ads leads that failed (ERP site or Meta down), tried again
        "helpdesk.integrations.meta.lead_ads.retry_failed",
        # Instagram Stories, whose numbers are gone a day after posting
        "helpdesk.integrations.meta.insights.sync_stories",
    ],
    "hourly_long": [
        "helpdesk.helpdesk.doctype.hd_ticket.hd_ticket.update_sla_status_in_ticket"
    ],
    "weekly": [
        "helpdesk.tasks.sync_model_pricing",
    ],
}


website_route_rules = [
    {
        "from_route": "/helpdesk/<path:app_path>",
        "to_route": "helpdesk",
    },
    # one job of the public careers site (docs/careers-site.md)
    {"from_route": "/careers/<opening>", "to_route": "careers"},
]

user_invitation = {
    "allowed_roles": {
        "Agent Manager": [
            "Agent",
            "Agent Manager",
            "HD Customer",
            "HD Customer Manager",
        ],
        "System Manager": [
            "Agent",
            "Agent Manager",
            "System Manager",
            "HD Customer",
            "HD Customer Manager",
        ],
    },
    "after_accept": "helpdesk.helpdesk.hooks.user_invitation.after_accept",
    "extra_invite_params": ["customer", "contact"],
}

# the Frappe task form: "Open in TBO Copilot" (testing fixes 7)
doctype_js = {
    "Task": "public/js/task_desktop.js",
    # Connect with Microsoft 365 for support@ and other mailboxes (phase 44)
    "Email Account": "public/js/email_account.js",
}

doc_events = {
    # a disabled user keeps no OAuth tokens (helpdesk/offboarding.py)
    "User": {
        "on_update": "helpdesk.offboarding.revoke_tokens_of_disabled_user",
    },
    "Project": {
        # content tasks made before the customer had a content project join it
        "on_update": "helpdesk.helpdesk.doctype.hd_content_post.hd_content_post.attach_content_tasks",
    },
    "ToDo": {
        # nobody is given a task in a department their team keeps out of
        "validate": [
            "helpdesk.tasky.permissions.check_assignment_department",
            # an infrastructure alert only goes to the people who may see it (review of 30 Nov)
            "helpdesk.helpdesk.doctype.hd_ticket.hd_ticket.refuse_alert_to_outsider",
        ],
        "after_insert": [
            # the person given a task hears about it (docs/workspace-pages.md, "New tasks")
            "helpdesk.tasky.new_assignments.notify_assignee",
            # a ticket given to someone else by hand ends a coordinator's choice (Phase 23, A15)
            "helpdesk.copilot.people.on_ticket_assigned",
            # a Messages chat given to someone: a Teams notice (docs/messages.md, "Teams notices")
            "helpdesk.messages_notices.on_todo_insert",
            # a task or ticket no project places takes its assignee's company (docs/companies.md)
            "helpdesk.divisions.follow_assignee",
        ],
        # In progress and Overview reload when a task changes hands
        "on_update": "helpdesk.tasky.api.notify_task_assignment",
    },
    "File": {
        "after_insert": "helpdesk.storage.s3.after_insert",
    },
    # a new or re-activated agent gets their TBO CRM user (helpdesk/integrations/crm)
    "HD Agent": {
        "after_insert": "helpdesk.integrations.crm.users.on_agent_change",
        "on_update": "helpdesk.integrations.crm.users.on_agent_change",
    },
    "Assignment Rule": {
        "on_trash": "helpdesk.extends.assignment_rule.on_assignment_rule_trash",
        "validate": "helpdesk.extends.assignment_rule.on_assignment_rule_validate",
    },
    "Customer": {
        "after_insert": "helpdesk.integrations.erpnext.customer.after_insert",
        "on_update": "helpdesk.integrations.erpnext.customer.on_update",
        "before_rename": "helpdesk.integrations.erpnext.customer.before_rename",
        "after_rename": "helpdesk.integrations.erpnext.customer.after_rename",
        "on_trash": "helpdesk.integrations.erpnext.customer.on_trash",
    },
    "User Permission": {
        "before_validate": "helpdesk.integrations.erpnext.user_permission.before_validate",
        "after_insert": "helpdesk.integrations.erpnext.user_permission.after_insert",
        "on_update": "helpdesk.integrations.erpnext.user_permission.on_update",
        "on_trash": "helpdesk.integrations.erpnext.user_permission.on_trash",
    },
    "DocShare": {
        "before_validate": "helpdesk.integrations.erpnext.doc_share.before_validate",
        "after_insert": "helpdesk.integrations.erpnext.doc_share.after_insert",
        "on_update": "helpdesk.integrations.erpnext.doc_share.on_update",
        "on_trash": "helpdesk.integrations.erpnext.doc_share.on_trash",
    },
    "Notification Log": {
        "before_insert": "helpdesk.extends.notification_log.before_insert",
    },
    "HD Ticket": {
        # a new mail to an address in Messages is a Messages ticket from the start (phase 44)
        "before_insert": "helpdesk.channels.email.on_ticket_before_insert",
        "after_insert": [
            "helpdesk.triage.auto_triage_ticket",
            "helpdesk.copilot.runs.on_ticket_insert",
            # the project coordinators hear of every new ticket (Phase 22, copilot/people.py)
            "helpdesk.copilot.people.on_ticket_insert",
            # a general address's email is routed by its purpose (phase 34, docs/messages.md)
            "helpdesk.inbox_purposes.on_ticket_insert",
        ],
        "on_update": [
            # a chat only its team sees isn't given back to anyone else (before the "*" hooks'
            # assignment rule; docs/messages.md)
            "helpdesk.inbox_purposes.on_ticket_update",
            "helpdesk.chatwoot_bridge.on_ticket_update",
            # a chat closed or reopened starts its "wrote again" notices afresh
            "helpdesk.messages_notices.on_ticket_update",
            # a ticket the customer gave to a person: its chat asks "Is it fixed?" (testing fixes 2)
            "helpdesk.copilot.conversation.on_ticket_update",
            "helpdesk.kb_drafts.on_ticket_update",
            # the customer came back: counts against the tasks made from the ticket
            "helpdesk.helpdesk.doctype.task.task.count_ticket_comeback",
        ],
    },
    "Communication": {
        "after_insert": [
            "helpdesk.chatwoot_bridge.on_communication_insert",
            "helpdesk.copilot.customer.on_communication_insert",
            "helpdesk.copilot.conversation.on_communication_insert",
            # an agent's reply beside the AI draft made for it (AI models, Phase 31)
            "helpdesk.ai_models.on_communication_insert",
            # a customer's reply to a sign-off's mail (docs/project-signoff.md)
            "helpdesk.helpdesk.doctype.hd_project_signoff.hd_project_signoff.on_communication_insert",
        ],
        # a mail of a thread in Messages is kept there once it is saved whole (phase 44)
        "on_update": "helpdesk.channels.email.on_communication_update",
    },
    # a mailbox signed in by Connect Mailbox comes back to our address, not Frappe's (phase 44)
    "Connected App": {
        "validate": "helpdesk.channels.mail_signin.keep_redirect_uri",
    },
    # customer health (helpdesk/customer_health.py) is cached for 10 minutes; a
    # manager's change to these shows at once, tickets and tasks within the 10
    "HD Customer": {
        "validate": "helpdesk.copilot.people.validate_customer",
        "after_insert": "helpdesk.customer_health.clear_health_cache",
        "after_rename": [
            "helpdesk.customer_health.clear_health_cache",
            "helpdesk.helpdesk.doctype.hd_customer.hd_customer.clear_domain_cache",
        ],
        "on_trash": [
            "helpdesk.customer_health.clear_health_cache",
            "helpdesk.helpdesk.doctype.hd_customer.hd_customer.clear_domain_cache",
        ],
        # new tickets find their customer by domain (docs/ticket-intake.md)
        "on_update": "helpdesk.helpdesk.doctype.hd_customer.hd_customer.clear_domain_cache",
    },
    "HD Support Contract": {
        "on_update": "helpdesk.customer_health.clear_health_cache",
        "on_trash": "helpdesk.customer_health.clear_health_cache",
    },
    "HD Project Signoff": {
        "on_update": "helpdesk.customer_health.clear_health_cache",
        "on_trash": "helpdesk.customer_health.clear_health_cache",
    },
    "HDS Support Connection": {
        "on_update": "helpdesk.customer_health.clear_health_cache",
        "on_trash": "helpdesk.customer_health.clear_health_cache",
    },
    # published articles are searched by meaning beside company knowledge (phase 33)
    "HD Article": {
        "on_update": "helpdesk.company_knowledge.on_article_change",
        "on_trash": "helpdesk.company_knowledge.on_article_trash",
    },
}

# For List View
permission_query_conditions = {
    # their own records only, where the company role says so (docs/companies.md)
    "*": "helpdesk.company_roles.record_query",
    "HD Ticket": "helpdesk.helpdesk.doctype.hd_ticket.hd_ticket.permission_query",
    "HD Saved Reply": "helpdesk.helpdesk.doctype.hd_saved_reply.hd_saved_reply.permission_query",
    "HD Customer": "helpdesk.helpdesk.doctype.hd_customer.hd_customer.permission_query",
    "Project": "helpdesk.tasky.permissions.project_query",
    "Task": "helpdesk.tasky.permissions.task_query",
    "Timesheet": "helpdesk.tasky.permissions.timesheet_query",
    "HD Pull Request": "helpdesk.tasky.permissions.pull_request_query",
    "HD Task Template": "helpdesk.tasky.permissions.template_query",
    "HD Content Post": "helpdesk.helpdesk.doctype.hd_content_post.hd_content_post.permission_query",
    "HD Content Campaign": "helpdesk.helpdesk.doctype.hd_content_campaign.hd_content_campaign.permission_query",
    "HD Work Summary": "helpdesk.helpdesk.doctype.hd_work_summary.hd_work_summary.permission_query",
    "HD Project Status Update": "helpdesk.helpdesk.doctype.hd_project_status_update.hd_project_status_update.permission_query",
    "HD Meeting": "helpdesk.helpdesk.doctype.hd_meeting.hd_meeting.permission_query",
    # Messages' chats: managers and the Messages team only (docs/messages.md)
    "HD Chat Conversation": "helpdesk.chat_messages.permission_query",
    "HD Chat Message": "helpdesk.chat_messages.message_permission_query",
    # company knowledge: its editors and the people who work Messages (docs/messages.md)
    "HD Company Knowledge": "helpdesk.company_knowledge.permission_query",
}

has_permission = {
    "*": "helpdesk.company_roles.record_has_permission",
    "HD Ticket": "helpdesk.helpdesk.doctype.hd_ticket.hd_ticket.has_permission",
    "HD Saved Reply": "helpdesk.helpdesk.doctype.hd_saved_reply.hd_saved_reply.has_permission",
    "HD Customer": "helpdesk.helpdesk.doctype.hd_customer.hd_customer.has_permission",
    "Project": "helpdesk.tasky.permissions.project_has_permission",
    "Task": "helpdesk.tasky.permissions.task_has_permission",
    "Timesheet": "helpdesk.tasky.permissions.timesheet_has_permission",
    "HD Pull Request": "helpdesk.tasky.permissions.pull_request_has_permission",
    "HD Task Template": "helpdesk.tasky.permissions.template_has_permission",
    "HD Content Post": "helpdesk.helpdesk.doctype.hd_content_post.hd_content_post.has_permission",
    "HD Content Campaign": "helpdesk.helpdesk.doctype.hd_content_campaign.hd_content_campaign.has_permission",
    "HD Work Summary": "helpdesk.helpdesk.doctype.hd_work_summary.hd_work_summary.has_permission",
    "HD Project Status Update": "helpdesk.helpdesk.doctype.hd_project_status_update.hd_project_status_update.has_permission",
    "HD Meeting": "helpdesk.helpdesk.doctype.hd_meeting.hd_meeting.has_permission",
    "HD Chat Conversation": "helpdesk.chat_messages.has_permission",
    "HD Chat Message": "helpdesk.chat_messages.has_permission",
    "HD Company Knowledge": "helpdesk.company_knowledge.has_permission",
}


# DocType Class
# ---------------
# Override standard doctype classes
override_doctype_class = {  # Frappe v15 has no extend_doctype_class; only helpdesk overrides File here - nosemgrep
    "Email Account": "helpdesk.overrides.email_account.CustomEmailAccount",
    "Assignment Rule": "helpdesk.overrides.assignment_rule.HelpdeskAssignmentRule",
    "User Invitation": "helpdesk.overrides.user_invitation.HelpdeskUserInvitation",
    "File": "helpdesk.overrides.file.HelpdeskFile",
}

ignore_links_on_delete = [
    "HD Notification",
    # a meeting stays in Outlook after its ticket is deleted
    "HD Meeting",
    "HD Ticket Comment",
    # why a deleted task or ticket was late no longer matters
    "HD Escalation Answer",
    # why a deleted task took long no longer matters
    "HD Task Time Warning",
    # who opened a deleted task when no longer matters
    "HD Task Seen",
    # AI cost records are an audit trail; they keep the old ticket number
    "HDS AI Usage Log",
    # deleting a project deletes its files, and each File takes its HD Project File along
    "HD Project File",
]

# setup wizard
# setup_wizard_requires = "assets/helpdesk/js/setup_wizard.js"
# setup_wizard_stages = "helpdesk.setup.setup_wizard.get_setup_stages"
setup_wizard_complete = "helpdesk.setup.setup_wizard.setup_complete"


# Testing
# ---------------

before_tests = "helpdesk.test_utils.before_tests"
auth_hooks = [
    "helpdesk.auth.authenticate",
    # Bot Framework's token for the Teams bot's endpoint, which Frappe would take for its own
    "helpdesk.copilot.teams.authenticate",
]

default_log_clearing_doctypes = {
    "HDS AI Usage Log": 90,
    "HDS Site Login Log": 180,
    "HDS Remote Audit Log": 365,
    "HDS Copilot Event": 90,
    "HDS Copilot Call Log": 90,
    "HD Intake Log": 30,
}
