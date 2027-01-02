# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Copilot on infrastructure alerts (Phase 25): the bot tells the alert's people, Copilot
investigates with secrets taken out, proposes at most one listed action on a place it may change,
nothing runs before a DevOps person approves, and the watcher's next check says whether it worked."""

import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, now_datetime

from helpdesk import intake, monitor
from helpdesk.api.copilot_worker import WORKER_ROLE, claim_job, ensure_role
from helpdesk.automation import automation_user, create_automation_user
from helpdesk.consts import ALERT_TICKET_TYPE
from helpdesk.copilot import actions, assistant, infra, people, press_tools, runs
from helpdesk.copilot.mcp import registry
from helpdesk.copilot.mcp.auth import identify_from
from helpdesk.copilot.press import PressError
from helpdesk.test_utils import (
    create_agent,
    create_customer,
    create_user,
    hold_commits,
    make_copilot_settings,
    make_project,
    make_ticket,
    mcp_tool_result,
    set_customer_people,
)

KEY = "site-down:demo-alpha.tbocloud.in"
SITE = "demo-alpha.tbocloud.in"
WORKER_USER = "infra-worker@example.com"
FACTS = {
    "available": True,
    "site": {"name": SITE, "bench": "bench-0015-000001", "group": "bench-0015"},
    "jobs": [],
    "failed_jobs": [],
}


class InfraCase(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        intake.ensure_intake_defaults()
        self.ai = create_automation_user("infra.ai@example.com", "TBO AI")
        self.customer = create_customer("Team Back Office International LLP").name
        self.project = make_project("Team Back Office Internal").name
        frappe.db.set_single_value(
            "HDS Hub Settings",
            {
                "automation_user": self.ai,
                "internal_customer": self.customer,
                "internal_project": self.project,
                "monitor_quiet_minutes": 3,
            },
        )
        frappe.clear_document_cache("HDS Hub Settings", "HDS Hub Settings")
        self.devops = create_agent("infra.devops@example.com").name
        self.leader = create_agent("infra.leader@example.com").name
        self.settings()
        frappe.db.set_value(
            "HDS Copilot Run", {"state": "Queued"}, "state", "Cancelled"
        )
        self.delivered, self.cards = [], []
        for target, side_effect in (
            (
                "helpdesk.copilot.assistant.send",
                lambda person, reply, **k: self.delivered.append((person, reply)),
            ),
            (
                "helpdesk.copilot.actions.send_card",
                lambda person, approval: self.cards.append(person),
            ),
            ("helpdesk.work_reminders.notify_users", lambda *a, **k: None),
            ("helpdesk.intake.announce", lambda *a, **k: None),
        ):
            patcher = patch(target, side_effect=side_effect)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(infra, "press_facts", return_value=FACTS)
        patcher.start()
        self.addCleanup(patcher.stop)

    def settings(self, more_people=(), **values):
        values.setdefault("infra_investigate", 1)
        values.setdefault("infra_propose", 1)
        values.setdefault("infra_may_change", "bench-0015\n" + SITE)
        make_copilot_settings(
            enabled=1,
            mcp_enabled=1,
            mcp_calls_per_minute=1000,
            copilot_people=[
                {
                    "role": "Infrastructure",
                    "person": self.devops,
                    "level": "Main",
                    "active": 1,
                },
                {"role": "Leader", "person": self.leader, "level": "Main", "active": 1},
                *(
                    {"role": role, "person": person, "level": "Main", "active": 1}
                    for role, person in more_people
                ),
            ],
            **values,
        )

    def open_alert(self, text="demo-alpha does not answer: 502 from nginx", key=KEY):
        return monitor.alert(key, "open", f"Site down: {SITE}", text, "critical")[
            "ticket"
        ]

    def run_of(self, ticket):
        name = frappe.db.get_value(
            "HDS Copilot Run", {"ticket": ticket, "kind": "infra"}, "name"
        )
        return frappe.get_doc("HDS Copilot Run", name) if name else None

    def claimed(self, ticket):
        """The run as a worker that can investigate infrastructure claims it."""
        run, _token = runs.claim("w1", "investigate,infra")
        self.assertEqual(run.ticket, ticket)
        return run

    def report(self, run, **proposal):
        return infra.on_report(
            run.name,
            {
                "summary": "The site's web workers on bench-0015 stopped after the 03:10 restart.",
                "confidence": 0.8,
                "cause": "web workers down",
                "evidence": [
                    "nginx 502 for 12 minutes",
                    "no Bench Restart job since 03:10",
                ],
                "proposal": proposal,
            },
        )

    def said_to(self, person) -> list[str]:
        return [
            " ".join([reply.get("title") or "", *reply.get("lines", [])])
            for who, reply in self.delivered
            if who == person
        ]


class TestWhoHearsAnAlert(InfraCase):
    """The owner, 28 Nov 2026: an alert reaches the project coordinators set on its customer
    itself and the Infrastructure people and Seniors; nobody else set for the customer or for every
    customer."""

    def setUp(self):
        super().setUp()
        self.senior = create_agent("infra.senior@example.com").name
        self.owner_of = create_agent("infra.owner@example.com").name
        self.own_coordinator = create_agent("infra.coordinator@example.com").name
        self.every_coordinator = create_agent("every.coordinator@example.com").name
        self.every_developer = create_agent("every.developer@example.com").name
        self.settings(
            more_people=(
                ("Infrastructure Senior", self.senior),
                ("Project Coordinator", self.every_coordinator),
                ("Developer", self.every_developer),
            )
        )
        frappe.db.set_value("HD Customer", self.customer, "ticket_owner", self.owner_of)

    def told(self) -> set[str]:
        return {who for who, _reply in self.delivered}

    def test_its_customers_coordinators_and_infrastructure_and_seniors_only(self):
        set_customer_people(self.customer, coordinators=[self.own_coordinator])
        with patch("helpdesk.work_reminders.notify_users") as notify:
            ticket = self.open_alert()
        told = self.told()
        for person in (self.devops, self.senior, self.own_coordinator):
            self.assertIn(person, told)
        for person in (self.owner_of, self.every_coordinator, self.every_developer):
            self.assertNotIn(person, told)
        # the Infrastructure person working today takes it, not the customer's ticket owner,
        # who is not even told of the assignment
        self.assertEqual(
            json.loads(frappe.db.get_value("HD Ticket", ticket, "_assign") or "[]"),
            [self.devops],
        )
        noticed = {p for c in notify.call_args_list for p in c.args[0]}
        self.assertNotIn(self.owner_of, noticed)
        # one card each: Copilot's alert card, no coordinators' new-ticket card besides it
        cards = self.said_to(self.own_coordinator)
        self.assertEqual(len(cards), 1, cards)
        self.assertIn("Alert: Site down", cards[0])
        # nobody here is reachable in Teams (send is patched): TBO Support's notice reaches
        # each of them too, not only the panel
        about_it = {
            p
            for c in notify.call_args_list
            if c.args[2] == ticket and "Alert: Site down" in c.args[3]
            for p in c.args[0]
        }
        self.assertEqual(
            about_it & {self.devops, self.senior, self.own_coordinator},
            {self.devops, self.senior, self.own_coordinator},
        )

    def test_an_alert_mail_reaches_the_same_people(self):
        set_customer_people(self.customer, coordinators=[self.own_coordinator])
        ticket = (
            frappe.get_doc(
                {
                    "doctype": "HD Ticket",
                    "subject": "[FIRING:1] Disk almost full (bench-0015)",
                    "raised_by": "grafana@monitoring.example",
                    "customer": self.customer,
                    "ticket_type": ALERT_TICKET_TYPE,
                }
            )
            .insert(ignore_permissions=True)
            .name
        )
        told = self.told()
        for person in (self.devops, self.senior, self.own_coordinator):
            self.assertTrue(
                any(
                    "Alert: [FIRING:1] Disk almost full" in t and "by mail" in t
                    for t in self.said_to(person)
                ),
                person,
            )
        for person in (self.owner_of, self.every_coordinator, self.every_developer):
            self.assertNotIn(person, told)
        self.assertEqual(
            json.loads(frappe.db.get_value("HD Ticket", ticket, "_assign") or "[]"),
            [self.devops],
        )
        # Copilot looks only into the watcher's alerts
        self.assertIsNone(self.run_of(ticket))

    def test_only_its_people_see_an_alert(self):
        # the owner, 28 Nov 2026: Infrastructure, Infrastructure Senior, Leaders and Project
        # Coordinators; no other agent, and not the customer's ticket owner
        set_customer_people(self.customer, coordinators=[self.own_coordinator])
        ticket = self.open_alert()
        allowed = (
            self.devops,
            self.senior,
            self.leader,
            self.own_coordinator,
            self.every_coordinator,
        )
        for user in (*allowed, self.every_developer, self.owner_of):
            with self.subTest(user=user):
                sees = user in allowed
                self.assertEqual(
                    frappe.has_permission("HD Ticket", doc=ticket, user=user), sees
                )
                frappe.set_user(user)
                listed = frappe.get_list(
                    "HD Ticket", filters={"name": ticket}, pluck="name"
                )
                frappe.set_user("Administrator")
                self.assertEqual(listed == [ticket], sees)

    def test_an_alert_is_only_given_to_its_people(self):
        # review of 30 Nov: a coordinator could give an alert to anyone, who then kept a share
        set_customer_people(self.customer, coordinators=[self.own_coordinator])
        ticket = self.open_alert()
        offered = [value for _title, value in people.choices(self.customer, alert=True)]
        for user in (self.devops, self.senior, self.own_coordinator):
            self.assertIn(user, offered)
        for user in (self.every_developer, self.owner_of):
            self.assertNotIn(user, offered)
        with self.assertRaises(frappe.ValidationError):
            people.choose(ticket, self.every_developer, self.own_coordinator)
        from helpdesk.utils import add_assignment

        with self.assertRaises(frappe.ValidationError):
            add_assignment(
                {
                    "assign_to": [self.every_developer],
                    "doctype": "HD Ticket",
                    "name": ticket,
                },
                ignore_permissions=True,
            )
        # a person who may see it can be given it
        people.choose(ticket, self.senior, self.own_coordinator)
        self.assertIn(
            self.senior,
            json.loads(frappe.db.get_value("HD Ticket", ticket, "_assign") or "[]"),
        )

    def test_an_alert_todo_opened_again_or_moved_to_an_alert_is_checked_too(self):
        # CodeRabbit on PR #380: only a new ToDo or another person was checked
        ticket = self.open_alert()
        closed = frappe.get_doc(
            {
                "doctype": "ToDo",
                "allocated_to": self.every_developer,
                "reference_type": "HD Ticket",
                "reference_name": ticket,
                "status": "Closed",
                "description": "Site down",
            }
        ).insert(ignore_permissions=True)
        closed.status = "Open"
        with self.assertRaises(frappe.ValidationError):
            closed.save(ignore_permissions=True)

        other = str(make_ticket(subject="Invoice total is wrong").name)
        moved = frappe.get_doc(
            {
                "doctype": "ToDo",
                "allocated_to": self.every_developer,
                "reference_type": "HD Ticket",
                "reference_name": other,
                "status": "Open",
                "description": "Invoice total is wrong",
            }
        ).insert(ignore_permissions=True)
        moved.reference_name = ticket
        with self.assertRaises(frappe.ValidationError):
            moved.save(ignore_permissions=True)

        # someone who may see alerts may still have one opened again
        allowed = frappe.get_doc(
            {
                "doctype": "ToDo",
                "allocated_to": self.senior,
                "reference_type": "HD Ticket",
                "reference_name": ticket,
                "status": "Closed",
                "description": "Site down",
            }
        ).insert(ignore_permissions=True)
        allowed.status = "Open"
        allowed.save(ignore_permissions=True)

    def test_without_its_own_coordinators_no_coordinator_hears_it(self):
        self.open_alert()
        told = self.told()
        self.assertEqual(told & {self.devops, self.senior}, {self.devops, self.senior})
        self.assertNotIn(self.every_coordinator, told)
        self.assertNotIn(self.leader, told)


class TestTheAlertOpens(InfraCase):
    def test_the_bot_tells_the_owner_and_infrastructure_and_copilot_starts(self):
        ticket = self.open_alert()
        run = self.run_of(ticket)
        self.assertEqual((run.state, run.shadow), ("Queued", 0))
        told = self.said_to(self.devops)
        self.assertTrue(
            any("Alert: Site down" in t and "looking into it" in t for t in told), told
        )

    def test_with_investigation_off_nobody_starts_and_the_card_says_so(self):
        self.settings(infra_investigate=0)
        ticket = self.open_alert()
        self.assertIsNone(self.run_of(ticket))
        self.assertTrue(any("not looking" in t for t in self.said_to(self.devops)))

    def test_only_a_worker_that_says_infra_gets_the_alert(self):
        ticket = self.open_alert()
        self.assertEqual(runs.claim("old-worker", "investigate,fix"), (None, None))
        self.assertEqual(self.claimed(ticket).state, "Investigating")


class TestTheContext(InfraCase):
    def test_the_worker_sees_the_alert_the_list_and_where_it_may_act_and_no_secrets(
        self,
    ):
        ticket = self.open_alert(
            "backup failed: redis://:S3cretPass@10.0.0.5:6379/0 password=hunter22 "
            "Authorization: Bearer abcdefghijklmnop1234"
        )
        context = runs.run_context(self.claimed(ticket))
        text = json.dumps(context)
        self.assertEqual(context["kind"], "infra")
        self.assertEqual(context["target"], SITE)
        self.assertEqual(
            [a["name"] for a in context["actions"]],
            ["backup", "restart_bench", "migrate_site", "update_site"],
        )
        self.assertIn("bench-0015", context["may_target"])
        self.assertIn(SITE, context["may_change"])
        for secret in ("S3cretPass", "hunter22", "abcdefghijklmnop1234"):
            self.assertNotIn(secret, text)
        self.assertNotIn("api_key", text)

    def test_redact_takes_out_every_kind_of_secret(self):
        out = infra.redact(
            {
                "log": "postgres://app:pw123@db/x sk-abcdefghijklmnopqrstu AKIAABCDEFGHIJKLMNOP "
                "-----BEGIN RSA PRIVATE KEY-----\nabc\n-----END RSA PRIVATE KEY-----",
                "nested": [{"api_key": "k-1"}, "token: t0k3n-value"],
            }
        )
        text = json.dumps(out)
        for secret in (
            "pw123",
            "sk-abcdefghijklmnopqrstu",
            "AKIAABCDEFGHIJKLMNOP",
            "abc\\n",
            "k-1",
            "t0k3n-value",
        ):
            self.assertNotIn(secret, text)
        self.assertIn("postgres://app:[hidden]@db/x", text)


class TestTheProposal(InfraCase):
    def test_an_action_in_scope_asks_devops_and_runs_nothing(self):
        ticket = self.open_alert()
        run = self.report(
            self.claimed(ticket),
            action="restart_bench",
            target="bench-0015",
            why="workers down",
        )
        self.assertEqual(run.state, "Awaiting Approval")
        approval_name = (frappe.parse_json(run.proposal) or {})["approval"]
        approval = frappe.get_doc(actions.ACTION, approval_name)
        self.assertEqual(
            (
                approval.status,
                approval.assigned_to,
                approval.requested_by,
                approval.risk,
            ),
            ("Pending", self.devops, automation_user(), "normal"),
        )
        payload = frappe.parse_json(approval.payload)
        # testing fixes 3: Copilot named the group; Press restarts one bench, the site's own
        self.assertEqual(
            (
                payload["action"],
                payload["target"],
                payload["args"],
                payload["copilot_run"],
            ),
            (
                "restart_bench",
                "bench-0015-000001",
                {"name": "bench-0015-000001"},
                run.name,
            ),
        )
        self.assertIn("named the bench group bench-0015", approval.details)
        self.assertEqual(self.cards, [self.devops])
        told = self.said_to(self.devops)
        self.assertTrue(
            any("What Copilot found" in t and "Copilot proposes" in t for t in told),
            told,
        )

    def test_a_backup_also_waits_for_approval(self):
        ticket = self.open_alert()
        with patch("helpdesk.copilot.press.call") as press_call:
            run = self.report(self.claimed(ticket), action="backup", target=SITE)
            press_call.assert_not_called()
        self.assertEqual(run.state, "Awaiting Approval")

    def test_a_place_copilot_may_not_change_goes_to_a_person(self):
        self.settings(infra_may_change="bench-0015")
        ticket = self.open_alert()
        run = self.report(self.claimed(ticket), action="migrate_site", target=SITE)
        self.assertEqual(run.state, "Handed Over")
        self.assertFalse(frappe.db.exists(actions.ACTION, {"ticket": ticket}))
        self.assertTrue(any("A person runs it" in t for t in self.said_to(self.devops)))

    def test_an_action_off_the_list_or_a_target_off_the_alert_goes_to_a_person(self):
        for proposal in (
            {"action": "archive_site", "target": SITE},
            {"action": "restart_bench", "target": "bench-0020"},
        ):
            ticket = self.open_alert(key=f"site-down:{SITE}-{proposal['action']}")
            frappe.db.set_value("HD Ticket", ticket, "alert_key", KEY)
            run = self.report(self.claimed(ticket), **proposal)
            self.assertEqual(run.state, "Handed Over", proposal)
        self.assertFalse(
            frappe.db.exists(actions.ACTION, {"requested_by": automation_user()})
        )

    def test_proposals_off_or_auto_repair_paused_means_a_person_acts(self):
        self.settings(infra_propose=0)
        ticket = self.open_alert()
        self.assertEqual(
            self.report(
                self.claimed(ticket), action="restart_bench", target="bench-0015"
            ).state,
            "Handed Over",
        )
        self.settings(infra_propose=1)
        frappe.db.set_single_value("HDS Hub Settings", "auto_repair_paused", 1)
        frappe.clear_document_cache("HDS Hub Settings", "HDS Hub Settings")
        ticket = self.open_alert(key=f"{KEY}-2")
        frappe.db.set_value("HD Ticket", ticket, "alert_key", KEY)
        self.assertEqual(
            self.report(
                self.claimed(ticket), action="restart_bench", target="bench-0015"
            ).state,
            "Handed Over",
        )

    def test_no_proposal_hands_over_with_what_a_person_should_do(self):
        ticket = self.open_alert()
        run = infra.on_report(
            self.claimed(ticket).name,
            {
                "summary": "Disk on the workload is filling with old logs.",
                "confidence": 0.6,
                "person_steps": "Clear /var/log/old on the workload.",
            },
        )
        self.assertEqual(run.state, "Handed Over")
        self.assertTrue(
            any("What a person should do" in t for t in self.said_to(self.devops))
        )


class TestBenchNames(InfraCase):
    """Testing fixes 3: a restart names one bench (Press restarts a Bench, never a group), and
    Copilot May Change may name a bench group, so a deploy's new bench stays in scope."""

    def asked_for(self, run):
        approval = (frappe.parse_json(run.proposal) or {}).get("approval")
        return (
            frappe.parse_json(frappe.db.get_value(actions.ACTION, approval, "payload"))[
                "target"
            ]
            if approval
            else None
        )

    def test_the_sites_own_bench_named_directly_is_asked_for(self):
        ticket = self.open_alert()
        run = self.report(
            self.claimed(ticket), action="restart_bench", target="bench-0015-000001"
        )
        self.assertEqual(run.state, "Awaiting Approval")
        self.assertEqual(self.asked_for(run), "bench-0015-000001")

    def test_a_group_on_the_list_covers_a_new_bench_in_it(self):
        self.settings(infra_may_change="bench-0015\n" + SITE)
        ticket = self.open_alert()
        run = self.report(
            self.claimed(ticket), action="restart_bench", target="bench-0015-000001"
        )
        self.assertEqual(run.state, "Awaiting Approval")

    def test_a_bench_on_the_list_by_name_still_works(self):
        self.settings(infra_may_change="bench-0015-000001")
        ticket = self.open_alert()
        run = self.report(
            self.claimed(ticket), action="restart_bench", target="bench-0015-000001"
        )
        self.assertEqual(run.state, "Awaiting Approval")

    def test_a_bench_whose_group_is_not_listed_goes_to_a_person(self):
        self.settings(infra_may_change="bench-0099\n" + SITE)
        ticket = self.open_alert()
        run = self.report(
            self.claimed(ticket), action="restart_bench", target="bench-0015-000001"
        )
        self.assertEqual(run.state, "Handed Over")
        self.assertTrue(
            any("Copilot May Change" in t for t in self.said_to(self.devops))
        )

    def test_a_target_that_is_not_a_bench_is_never_restarted(self):
        # the alert is about a group (the benches check), not a site: no bench to restart
        ticket = self.open_alert(key="bench-jobs:bench-0015")
        with patch.object(
            infra, "press_facts", return_value={"available": True}
        ), patch("helpdesk.copilot.press.configured", return_value=True), patch(
            "helpdesk.copilot.press.get_list", return_value=[]
        ):
            run = self.report(
                self.claimed(ticket), action="restart_bench", target="bench-0015"
            )
        self.assertEqual(run.state, "Handed Over")
        self.assertTrue(
            any("not a bench Press can restart" in t for t in self.said_to(self.devops))
        )

    def test_a_site_action_still_needs_the_site_on_the_list(self):
        self.settings(infra_may_change="bench-0015")
        ticket = self.open_alert()
        run = self.report(self.claimed(ticket), action="migrate_site", target=SITE)
        self.assertEqual(run.state, "Handed Over")


class TestOneActionForSeveralAlerts(InfraCase):
    """Testing fixes 5 (DevOps's Test 1, 18 Nov 2026): two alerts on one bench asked twice and the
    bench restarted twice. A second alert joins the request for the same action: one decision,
    one run, each alert closed by its own check."""

    BETA = "site-down:demo-beta.tbocloud.in"

    def approval_of(self, run):
        return (frappe.parse_json(run.proposal) or {})["approval"]

    def first_alert(self):
        ticket = self.open_alert()
        run = self.report(
            self.claimed(ticket), action="restart_bench", target="bench-0015"
        )
        return ticket, run

    def second_alert(self, **proposal):
        ticket = self.open_alert(key=self.BETA)
        run = self.report(
            self.claimed(ticket),
            **(proposal or {"action": "restart_bench", "target": "bench-0015"}),
        )
        return ticket, run

    def asked(self):
        return frappe.db.count(actions.ACTION, {"requested_by": automation_user()})

    def said_in(self, ticket) -> str:
        from helpdesk.copilot import thread

        return json.dumps(thread.history(ticket))

    def test_a_second_alert_joins_the_waiting_request(self):
        _first, run1 = self.first_alert()
        # Arun's copy of the card in his chat (Teams and the panel show this message)
        copy = assistant.record(
            assistant.chat_for(self.devops, "Web"),
            "Out",
            "card",
            actions.card(self.approval_of(run1)),
            action_approval=self.approval_of(run1),
        )
        second, run2 = self.second_alert()
        self.assertIn(
            f"Also for alert {second}",
            frappe.db.get_value(assistant.MESSAGE, copy.name, "card"),
        )
        self.assertEqual(run2.state, "Awaiting Approval")
        self.assertEqual(self.approval_of(run2), self.approval_of(run1))
        self.assertEqual(self.asked(), 1)
        self.assertIn(
            f"Also for alert {second}",
            frappe.db.get_value(actions.ACTION, self.approval_of(run1), "details"),
        )
        self.assertIn("one decision for both", self.said_in(second))

    def test_one_approve_runs_once_and_each_alert_closes_on_its_own_check(self):
        first, run1 = self.first_alert()
        second, run2 = self.second_alert()
        approval = self.approval_of(run1)
        actions.decide(approval, self.devops, True, via="Teams")
        self.assertEqual(
            {
                frappe.db.get_value("HDS Copilot Run", r.name, "state")
                for r in (run1, run2)
            },
            {"Approved"},
        )
        actions.mark_executed(approval, True, "restart bench: job J1 success")
        self.assertEqual(
            {
                frappe.db.get_value("HDS Copilot Run", r.name, "state")
                for r in (run1, run2)
            },
            {"Verifying"},
        )
        monitor.alert(KEY, "resolved", "", "answers again")
        monitor.alert(self.BETA, "resolved", "", "answers again")
        for ticket, run in ((first, run1), (second, run2)):
            self.assertEqual(
                frappe.db.get_value("HDS Copilot Run", run.name, "state"), "Resolved"
            )
            notes = frappe.get_all(
                "HD Ticket Comment",
                filters={"reference_ticket": ticket},
                pluck="content",
            )
            self.assertTrue(any("Fixed by Copilot" in (n or "") for n in notes))

    def test_a_reject_hands_both_over(self):
        _first, run1 = self.first_alert()
        _second, run2 = self.second_alert()
        actions.decide(self.approval_of(run1), self.devops, False, note="not now")
        for run in (run1, run2):
            self.assertEqual(
                frappe.db.get_value("HDS Copilot Run", run.name, "state"),
                "Handed Over",
            )

    def test_an_alert_after_a_restart_that_just_ran_waits_for_the_watcher(self):
        _first, run1 = self.first_alert()
        approval = self.approval_of(run1)
        actions.decide(approval, self.devops, True)
        actions.mark_executed(approval, True, "restart bench: job J1 success")
        second, run2 = self.second_alert()
        self.assertEqual(run2.state, "Verifying")
        self.assertEqual(self.asked(), 1)
        self.assertIn("does not run it again", self.said_in(second))

    def test_after_a_failed_restart_it_asks_again(self):
        _first, run1 = self.first_alert()
        approval = self.approval_of(run1)
        actions.decide(approval, self.devops, True)
        actions.mark_executed(approval, False, "Press refused: bench busy")
        _second, run2 = self.second_alert()
        self.assertEqual(run2.state, "Awaiting Approval")
        self.assertNotEqual(self.approval_of(run2), approval)
        self.assertEqual(self.asked(), 2)

    def test_the_first_alert_resolving_keeps_the_request_for_the_second(self):
        _first, run1 = self.first_alert()
        second, run2 = self.second_alert()
        monitor.alert(KEY, "resolved", "", "answers again")
        self.assertEqual(
            frappe.db.get_value("HDS Copilot Run", run1.name, "state"), "Closed"
        )
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, self.approval_of(run1), "status"),
            actions.PENDING,
        )
        self.assertEqual(
            frappe.db.get_value("HDS Copilot Run", run2.name, "state"),
            "Awaiting Approval",
        )

    def test_a_different_action_asks_separately(self):
        self.first_alert()
        _second, run2 = self.second_alert(action="backup", target=SITE)
        self.assertEqual(self.asked(), 2)
        self.assertEqual(run2.state, "Awaiting Approval")

    def test_the_second_tickets_chat_offers_the_approver_its_buttons(self):
        from helpdesk.copilot import thread

        _first, run1 = self.first_alert()
        second, _run2 = self.second_alert()
        now = thread.now(second, self.devops)
        self.assertEqual(
            [(a["verb"], a["data"].get("approval")) for a in now["actions"]][:1],
            [("action_approve", self.approval_of(run1))],
        )


class TestAfterTheDecision(InfraCase):
    def asked(self):
        ticket = self.open_alert()
        run = self.report(
            self.claimed(ticket), action="restart_bench", target="bench-0015"
        )
        return ticket, run, (frappe.parse_json(run.proposal) or {})["approval"]

    def test_approve_run_and_the_watcher_sees_it_healthy_is_fixed_by_copilot(self):
        ticket, run, approval = self.asked()
        actions.decide(approval, self.devops, True, via="Teams")
        self.assertEqual(
            frappe.db.get_value("HDS Copilot Run", run.name, "state"), "Approved"
        )
        actions.mark_executed(approval, True, "Restart bench-0015: job J1 success")
        self.assertEqual(
            frappe.db.get_value("HDS Copilot Run", run.name, "state"), "Verifying"
        )
        monitor.alert(KEY, "resolved", "", "answers again")
        self.assertEqual(
            frappe.db.get_value("HDS Copilot Run", run.name, "state"), "Resolved"
        )
        notes = frappe.get_all(
            "HD Ticket Comment", filters={"reference_ticket": ticket}, pluck="content"
        )
        self.assertTrue(any("Fixed by Copilot" in (n or "") for n in notes), notes)

    def test_an_answer_about_the_fix_knows_what_ran(self):
        # testing fixes 6: "what did you do?" is answered from the action itself
        _ticket, run, approval = self.asked()
        actions.decide(approval, self.devops, True, via="Teams")
        actions.mark_executed(approval, True, "restart bench: job J1 success (0:00:05)")
        record = assistant.run_record(frappe.get_doc("HDS Copilot Run", run.name))
        self.assertEqual(
            (
                record["action"]["title"],
                record["action"]["decided_by"],
                record["action"]["result"],
                record["action"]["after"],
            ),
            (
                frappe.db.get_value(actions.ACTION, approval, "title"),
                frappe.utils.get_fullname(self.devops),
                "restart bench: job J1 success (0:00:05)",
                "waiting for the watcher's next checks",
            ),
        )

    def test_a_failed_action_goes_to_a_leader(self):
        _ticket, run, approval = self.asked()
        actions.decide(approval, self.devops, True)
        actions.mark_executed(approval, False, "Press refused: bench busy")
        self.assertEqual(
            frappe.db.get_value("HDS Copilot Run", run.name, "state"), "Escalated"
        )
        self.assertTrue(
            any("A Leader is needed" in t for t in self.said_to(self.leader))
        )

    def test_rejected_goes_to_a_person(self):
        _ticket, run, approval = self.asked()
        actions.decide(approval, self.devops, False, note="not during the demo")
        self.assertEqual(
            frappe.db.get_value("HDS Copilot Run", run.name, "state"), "Handed Over"
        )

    def test_still_failing_half_an_hour_after_goes_to_a_leader(self):
        _ticket, run, approval = self.asked()
        actions.decide(approval, self.devops, True)
        actions.mark_executed(approval, True, "done")
        infra.check_verifying(
            add_to_date(now_datetime(), minutes=infra.VERIFY_MINUTES + 1)
        )
        self.assertEqual(
            frappe.db.get_value("HDS Copilot Run", run.name, "state"), "Escalated"
        )

    def test_the_alert_resolving_before_anyone_decides_withdraws_the_request(self):
        _ticket, run, approval = self.asked()
        monitor.alert(KEY, "resolved", "", "answers again")
        self.assertEqual(
            frappe.db.get_value("HDS Copilot Run", run.name, "state"), "Closed"
        )
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, approval, "status"), "Expired"
        )

    def test_the_approved_payload_is_what_press_receives(self):
        _ticket, _run, approval = self.asked()
        actions.decide(approval, self.devops, True)
        calls = []

        def fake(method, **args):
            calls.append((method, args))
            if method == "press.api.client.get_list":
                return [
                    {
                        "name": "J1",
                        "status": "Success",
                        "creation": "2026-11-18 03:00:00",
                    }
                ]
            return None

        with patch("helpdesk.copilot.press.call", side_effect=fake), patch.object(
            press_tools.time, "sleep"
        ):
            press_tools.execute_approved(approval)
        # testing fixes 3: Press restarts one bench, the site's own (Copilot named the group)
        self.assertEqual(
            calls[0], ("press.api.bench.restart", {"name": "bench-0015-000001"})
        )
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, approval, "status"), "Executed"
        )


class TestTheWorkerTools(InfraCase):
    def setUp(self):
        super().setUp()
        ensure_role()
        create_user(WORKER_USER).add_roles(WORKER_ROLE)
        self.ticket = self.open_alert()
        frappe.set_user(WORKER_USER)
        job = claim_job("w1", capabilities="investigate,infra")
        self.assertEqual(job["context"]["kind"], "infra")
        self.caller = identify_from(None, f"{job['run']}:{job['lease_token']}", "Guest")

    def call(self, tool, **arguments):
        result = registry.call(self.caller, tool, arguments)
        return result["isError"], mcp_tool_result(result)

    def test_the_worker_reports_with_its_own_tool_and_not_the_old_one(self):
        is_error, text = self.call(
            "submit_investigation", root_cause_category="bug", confidence=0.9
        )
        self.assertTrue(is_error)
        self.assertIn("submit_infra_investigation", text)
        is_error, result = self.call(
            "submit_infra_investigation",
            summary="Workers down after the restart.",
            confidence=0.7,
            proposal={"action": "restart_bench", "target": "bench-0015"},
        )
        self.assertFalse(is_error, result)
        self.assertEqual(
            (result["state"], result["decision"]), ("Awaiting Approval", "ask")
        )

    def test_press_reads_are_read_only_and_redacted(self):
        with patch.object(
            press_tools,
            "job",
            return_value={"steps": [{"output": "mysql://root:Pa55@db failed"}]},
        ):
            is_error, result = self.call("press_read", what="job", job="J1")
        self.assertFalse(is_error, result)
        self.assertNotIn("Pa55", json.dumps(result))
        # a name Press doesn't have is an answer for the worker, not a fault in our log
        before = frappe.db.count("Error Log")
        with patch.object(
            press_tools, "site_logs", side_effect=PressError(403, "Not Permitted")
        ):
            is_error, text = self.call("press_read", what="site_logs", site="hub")
        self.assertTrue(is_error)
        self.assertIn("full name", str(text))
        self.assertEqual(frappe.db.count("Error Log"), before)
        is_error, text = self.call("press_read", what="restart")
        self.assertTrue(is_error)
