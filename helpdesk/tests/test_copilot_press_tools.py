# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Press tools through Copilot (Phase 18): the reads, the backup that runs at once, the actions
that wait for an approval card and run after Approve, and the never list. The Phase 2 client
itself is tested in test_copilot_press."""

import os
import re
from datetime import timedelta
from unittest.mock import patch

import frappe
import requests
from frappe.tests.utils import FrappeTestCase
from frappe.utils import get_datetime, get_fullname, now_datetime
from frappe.utils.synchronization import filelock

from helpdesk.api import copilot_press as api
from helpdesk.copilot import actions, assistant, build_line, press_tools
from helpdesk.copilot.press import PressError
from helpdesk.test_utils import (
    create_agent,
    hold_commits,
    make_copilot_settings,
    make_site_registry,
    make_ticket,
    press_filters_keep,
)

SITES = [
    {
        "name": "galom.tbo365.cloud",
        "status": "Active",
        "group": "bench-group-1",
        "server": "f1",
        "plan": "Standard",
        "bench": "bench-0020",
    },
    {
        "name": "galom-test.tbo365.cloud",
        "status": "Active",
        "group": "bench-group-1",
        "server": "f1",
        "plan": "Standard",
        "bench": "bench-0020",
    },
    {
        "name": "demoerp.tbo365.cloud",
        "status": "Active",
        "group": "bench-group-1",
        "server": "f1",
        "plan": "Standard",
        "bench": "bench-0020",
    },
]
# the release groups Copilot's Press role shows (a test may add more)
GROUPS = ["bench-group-1"]
# bench-group-1 as press.api.bench.deploy_information shows it: frappe has nothing new, helpdesk
# and galom each have a newer commit; its three sites
DEPLOY_INFO = {
    "apps": [
        {
            "app": "frappe",
            "current_hash": "f1",
            "next_release": "R-F1",
            "releases": [{"name": "R-F1", "hash": "f1"}],
        },
        {
            "app": "galom",
            "current_hash": "g1",
            "next_release": "R-G2",
            "releases": [{"name": "R-G2", "hash": "g2"}],
        },
        {
            "app": "helpdesk",
            "current_hash": "h1",
            "next_release": "R-H2",
            "releases": [{"name": "R-H2", "hash": "h2"}],
        },
    ],
    "sites": [
        {"name": s["name"], "server": s["server"], "bench": s["bench"]} for s in SITES
    ],
}
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def with_newer_helpdesk() -> dict:
    """DEPLOY_INFO once newer helpdesk code (h3) came in after a deploy took h2."""
    apps = [
        {**app, "next_release": "R-H3", "releases": [{"name": "R-H3", "hash": "h3"}]}
        if app["app"] == "helpdesk"
        else app
        for app in DEPLOY_INFO["apps"]
    ]
    return {**DEPLOY_INFO, "apps": apps}


def newest_first(asked: dict) -> bool:
    """Press's order for a list: newest first unless asked otherwise."""
    return (asked.get("order_by") or "creation desc") != "creation asc"


class WorkerStopped(BaseException):
    """A worker stopped mid-job (a deploy of TBO Support's own bench restarts them)."""


class FakePress:
    """Press as the tests see it: the methods Copilot may call, and what they were asked."""

    def __init__(self):
        self.calls = []
        # Press deploying the bench group: set once a deploy starts, as Press shows it
        self.deploying = False
        # what Press answers a deploy or a bench restart while it is set (a PressError): Arun's
        # one-deployment guard, or any other refusal (Phase 46)
        self.refusal = None
        # sites still on an older bench of their group, with the apps a move would change
        self.behind = {}
        # a deploy's end as Press shows it: Press's answer to the deploy (the deploy candidate it
        # builds; with Press's new deploy flow a Release Pipeline), the group's builds (by default
        # this deploy's own, built), its pipelines ({name: row}, or the PressError Press answers),
        # and its site updates (None: the one old update every site has)
        self.answer = "DC-0001"
        self.builds = [
            {
                "name": "DCB-1",
                "status": "Success",
                "deploy_candidate": "DC-0001",
                "build_end": str(now_datetime()),
            }
        ]
        self.pipelines = {}
        self.updates = None
        # custom domains: a site's main one (Site.host_name) and all of them (Site Domain), and
        # whether this Press refuses to list Site Domain
        self.hosts = {}
        self.domains = {}
        self.domains_refused = False
        # a site whose domains Press could not list this time: {site: the PressError}
        self.domain_errors = {}
        self.jobs = [
            {
                "name": "48213",
                "job_type": "Backup Site",
                "status": "Success",
                "creation": "2026-11-12 01:30:00",
                "duration": "0:00:41",
                "site": "demoerp.tbo365.cloud",
                "group": "bench-group-1",
            },
            {
                "name": "48214",
                "job_type": "Bench Restart",  # Press's own name (press/agent.py)
                "status": "Success",
                "creation": "2026-11-12 02:16:00",
                "duration": "0:00:41",
                "bench": "bench-0020",
                "group": "bench-group-1",
            },
            {
                "name": "48215",
                "job_type": "Update Site Migrate",  # Press: "Update Site Pull" or "... Migrate"
                "status": "Success",
                "creation": "2026-11-12 02:20:00",
                "duration": "0:02:10",
                "site": "galom.tbo365.cloud",
                "bench": "bench-0020",
                "group": "bench-group-1",
            },
        ]

    def __call__(self, method, **args):
        self.calls.append((method, args))
        if method == "press.api.client.get_list":
            return self.get_list(args)
        if method == "press.api.site.get":
            return {
                "name": args["name"],
                "status": "Active",
                "group": "bench-group-1",
                "server": "f1",
                "frappe_version": "Version 15",
                "info": {"last_deployed": "2026-11-09 21:10:00"},
            }
        if method == "press.api.site.current_plan":
            return {
                "current_plan": {"name": "Standard", "plan_title": "Standard"},
                "usage_in_percent": {"cpu": 12, "disk": 20, "database": 38},
            }
        if method == "press.api.site.installed_apps":
            return [
                {
                    "app": "frappe",
                    "branch": "version-15",
                    "hash": "a1b2c3d4e5",
                    "tag": "v15.42.0",
                },
                {"app": "galom", "branch": "main", "hash": "0123456789"},
            ]
        if method == "press.api.site.backup":
            return "Site Backup 48213"
        if method == "press.api.bench.restart":
            if self.refusal:
                raise self.refusal
            return None
        if method == "press.api.bench.deploy_information":
            return {**DEPLOY_INFO, "deploy_in_progress": self.deploying}
        if method == "press.api.bench.deploy_and_update":
            if self.refusal:
                raise self.refusal
            if self.deploying:
                # Press's Bench Update refuses a second deploy of a deploying group
                # (validate_pending_updates)
                raise PressError(417, "A deploy for this bench is already in progress")
            self.deploying = True
            return self.answer
        if method == "press.api.site.check_for_updates":
            apps = self.behind.get(args["name"])
            if apps is None:
                return {"update_available": False}
            return {
                "update_available": True,
                "installed_apps": [],
                "apps": [{"app": app, "title": app} for app in apps],
            }
        if method == "press.api.site.update":
            raise AssertionError("a deploy request never moves a site by itself")
        if method in press_tools.NEVER:
            raise AssertionError(f"{method} must never be called")
        return {}

    def get_list(self, args):
        doctype, filters = args["doctype"], args.get("filters") or {}
        if doctype == "Site":
            rows = SITES
            if filters.get("name") and not isinstance(filters["name"], list):
                # Press compares names without case (MariaDB's collation)
                rows = [s for s in rows if s["name"].lower() == filters["name"].lower()]
            if isinstance(filters.get("name"), list):
                needle = filters["name"][1].strip("%")
                rows = [s for s in SITES if needle in s["name"]]
            return [{**r, "host_name": self.hosts.get(r["name"])} for r in rows]
        if doctype == "Site Domain":
            if self.domains_refused:
                raise PressError(403, "Not permitted")
            # Press lists a site's domains only with the site (SiteDomain.get_list_query)
            site = filters.get("site")
            if site in self.domain_errors:
                raise self.domain_errors[site]
            rows = [
                {"domain": d, "site": site}
                for d in self.domains.get(site, [])
                if not filters.get("domain") or d == filters["domain"]
            ]
            return rows[: args.get("limit") or len(rows)]  # Press applies the limit
        if doctype == "Site Backup":
            return [
                {
                    "name": "SB-1",
                    "creation": "2026-11-12 01:30:00",
                    "with_files": 0,
                    "offsite": 1,
                }
            ]
        if doctype == "Site Update":
            if self.updates is not None:
                if isinstance(self.updates, Exception):
                    raise self.updates
                wanted = filters.get("site") or ["in", []]
                wanted = wanted[1] if isinstance(wanted, list) else [wanted]
                since = (filters.get("creation") or [">=", ""])[1]
                rows = [
                    dict(u)
                    for u in self.updates
                    if u["site"] in wanted and str(u["creation"]) >= since
                ]
                rows.sort(key=lambda u: str(u["creation"]), reverse=newest_first(args))
                return rows[: args.get("limit") or len(rows)]  # Press applies the limit
            return [
                {"name": "SU-1", "status": "Success", "creation": "2026-11-09 21:10:00"}
            ]
        if doctype == "Deploy Candidate Build":
            # the tests' builds are all the group's; a build without a time passes ">="
            order = args.get("order_by") or "creation desc"
            rows = [
                dict(b)
                for b in self.builds
                if press_filters_keep(b, filters, skip=("group",))
            ]
            rows.sort(
                key=lambda b: str(b.get(order.split()[0]) or ""),
                reverse=order.endswith("desc"),
            )
            return rows[: args.get("limit") or len(rows)]
        if doctype == "Release Pipeline":
            if isinstance(self.pipelines, Exception):
                raise self.pipelines
            row = self.pipelines.get(filters.get("name"))
            return [{"name": filters["name"], **row}] if row else []
        if doctype == "Agent Job":
            # Press answers an Agent Job list only with a target (AgentJob.get_list_query)
            if not any(filters.get(k) for k in ("site", "bench", "group", "server")):
                raise PressError(
                    403, "Agent Job: a site, bench, group or server is needed"
                )

            def match(job, key, value):
                if isinstance(value, list) and value and value[0] == "in":
                    return job.get(key) in value[1]
                return job.get(key) == value

            rows = [
                j
                for j in self.jobs
                if all(
                    match(j, k, v)
                    for k, v in filters.items()
                    if k in ("site", "bench", "group", "job_type", "status")
                )
            ]
            return rows[: args.get("limit") or 20]
        if doctype == "Release Group":
            # Press compares names without case (MariaDB's collation)
            rows = [{"name": group} for group in GROUPS]
            if filters.get("name"):
                rows = [
                    r for r in rows if r["name"].lower() == str(filters["name"]).lower()
                ]
            return rows[: args.get("limit") or 20]
        return []


class PressCase(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.one = create_agent("press.one@example.com").name
        self.two = create_agent("press.two@example.com").name
        self.senior = create_agent("press.senior@example.com").name
        make_copilot_settings(
            enabled=1,
            press_url="https://press.example.com",
            press_api_key="key",
            press_api_secret="secret",
            # Phase 23: Press actions are decided by the Infrastructure people (Copilot People)
            infrastructure_people=[
                {"user": self.one, "senior": 0, "active": 1},
                {"user": self.two, "senior": 0, "active": 1},
                {"user": self.senior, "senior": 1, "active": 1},
            ],
        )
        self.press = FakePress()
        self.sent, self.enqueued, self.intents = [], [], {}
        for target, kw in (
            ("helpdesk.copilot.press.call", {"side_effect": self.press}),
            (
                "helpdesk.copilot.press_tools.ping",
                {"return_value": {"ok": True, "code": 200, "ms": 310}},
            ),
            ("helpdesk.copilot.press_tools.time.sleep", {"return_value": None}),
            (
                "helpdesk.copilot.actions.send_card",
                {"side_effect": lambda person, approval: self.sent.append(person)},
            ),
            ("helpdesk.work_reminders.notify_users", {"return_value": None}),
            (
                "helpdesk.copilot.assistant.send",
                {
                    "side_effect": lambda user, reply, **links: self.sent.append(
                        (user, reply["lines"])
                    )
                },
            ),
            ("frappe.enqueue", {"side_effect": self.enqueue}),
            ("helpdesk.ai_engine.call_haiku", {"side_effect": self.fake_ai}),
        ):
            patcher = patch(target, **kw)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(frappe.set_user, "Administrator")
        frappe.cache.delete_keys("copilot-chat:")
        # the sites' address book of another test
        frappe.cache().delete_value(press_tools.DOMAINS_KEY)
        self.addCleanup(frappe.cache().delete_value, press_tools.DOMAINS_KEY)
        # what an earlier book saw (rolled back with the test)
        frappe.db.set_single_value(
            "HDS Copilot Settings", press_tools.DOMAINS_SEEN, None
        )
        # what a deploy of another test took (approval names repeat after a rollback)
        frappe.cache.delete_keys("copilot:press-deploy-took:")
        self.addCleanup(frappe.cache.delete_keys, "copilot:press-deploy-took:")
        # a deploy's lock from another test (it is kept a little after a start)
        frappe.cache().delete(press_tools._deploy_lock_key("bench-group-1"))
        self.addCleanup(
            frappe.cache().delete, press_tools._deploy_lock_key("bench-group-1")
        )

    def enqueue(self, method, **kwargs):
        self.enqueued.append(method)
        if isinstance(method, str) and method.endswith("execute_approved"):
            press_tools.execute_approved(kwargs["name"])

    def fake_ai(self, system_prompt, user_message, ticket_name=None, job=None):
        text = user_message.rsplit("<<<\n", 1)[-1].rsplit("\n>>>", 1)[0]
        return {"response": self.intents.get(text, {"intent": "unclear"}), "cost": 0}

    def say(self, text, intent):
        self.intents[text] = intent
        return assistant.receive(self.one, "Web", text)

    def calls(self, method):
        return [args for m, args in self.press.calls if m == method]

    def build_ended(self):
        """Press finished the deploy holding Copilot's build slot (its follow frees it)."""
        build_line.free(build_line.holder() or "-")


class TestReads(PressCase):
    def test_site_status_composes_plan_health_apps_and_backups(self):
        status = press_tools.site_status("galom.tbo365.cloud")
        self.assertEqual(status["status"], "Active")
        self.assertEqual(status["bench"], "bench-0020")
        self.assertEqual(status["plan"]["name"], "Standard")
        self.assertEqual(status["plan"]["database_pct"], 38)
        self.assertEqual(
            status["apps"][0],
            {
                "app": "frappe",
                "branch": "version-15",
                "hash": "a1b2c3d",
                "tag": "v15.42.0",
            },
        )
        self.assertEqual(status["last_backup"]["name"], "SB-1")
        self.assertEqual(status["last_update"]["status"], "Success")
        self.assertTrue(status["ping"]["ok"])

    def test_find_site_prefers_the_exact_name_then_the_prefix(self):
        self.assertEqual(
            [s["name"] for s in press_tools.find_site("galom.tbo365.cloud")],
            ["galom.tbo365.cloud"],
        )
        self.assertEqual(
            [s["name"] for s in press_tools.find_site("galom")], ["galom.tbo365.cloud"]
        )
        self.assertEqual(len(press_tools.find_site("galom-")), 1)
        self.assertEqual(len(press_tools.find_site("tbo365")), 3)
        self.assertEqual(press_tools.find_site("nothing"), [])

    def test_jobs_and_failed_jobs_read_agent_jobs(self):
        self.assertEqual(
            press_tools.jobs(site="demoerp.tbo365.cloud")[0]["job_type"], "Backup Site"
        )
        press_tools.failed_jobs(6)
        args = self.calls("press.api.client.get_list")[-1]
        self.assertEqual(args["doctype"], "Agent Job")
        self.assertEqual(args["filters"]["status"], "Failure")

    def test_job_lists_without_a_site_or_bench_go_per_release_group(self):
        # Phase 24: Press refuses an Agent Job list with no site, bench, group or server (the
        # watcher's PR #9 bug); the hub asked that way for "failed jobs" and for jobs()
        self.press.jobs[0]["status"] = "Failure"
        self.press.jobs[0]["creation"] = str(frappe.utils.now_datetime())
        failed = press_tools.failed_jobs(6)
        self.assertEqual([j["name"] for j in failed], ["48213"])
        recent = press_tools.jobs(limit=10)
        self.assertEqual([j["name"] for j in recent], ["48213", "48215", "48214"])
        for args in self.calls("press.api.client.get_list"):
            if args["doctype"] == "Agent Job":
                self.assertTrue(
                    any(args["filters"].get(k) for k in ("site", "bench", "group")),
                    args["filters"],
                )


class TestActions(PressCase):
    def test_the_levels_are_as_approved(self):
        self.assertEqual(press_tools.ACTIONS["backup"]["level"], press_tools.LOGGED)
        for name in ("restart_bench", "update_site", "migrate_site", "change_plan"):
            self.assertEqual(
                (press_tools.ACTIONS[name]["level"], press_tools.ACTIONS[name]["risk"]),
                (press_tools.APPROVAL, "normal"),
            )
        for name in ("deploy", "restore", "new_site"):
            self.assertEqual(
                (press_tools.ACTIONS[name]["level"], press_tools.ACTIONS[name]["risk"]),
                (press_tools.APPROVAL, "senior"),
            )

    def test_the_never_list_names_no_method_the_code_calls(self):
        sources = ""
        for path in (
            "copilot/press_tools.py",
            "copilot/press_new_site.py",
            "copilot/press.py",
            "copilot/mcp/tools_press.py",
            "api/copilot_press.py",
            "copilot/assistant.py",
        ):
            with open(os.path.join(HERE, path)) as f:
                sources += f.read()
        for method in press_tools.NEVER:
            self.assertEqual(
                sources.count(f'"{method}"'),
                1,
                f"{method} appears outside the NEVER list",
            )
        with self.assertRaises(frappe.ValidationError):
            press_tools.run("archive", "galom.tbo365.cloud", self.one, "Web")

    def test_a_backup_runs_now_and_is_logged(self):
        done = press_tools.run("backup", "demoerp.tbo365.cloud", self.one, "Web")
        self.assertTrue(done["ran"])
        self.assertEqual(
            self.calls("press.api.site.backup"), [{"name": "demoerp.tbo365.cloud"}]
        )
        self.assertIn("job 48213 success", done["text"])
        row = frappe.get_all(
            "HDS Copilot Call Log",
            filters={"user": self.one, "tool": "press_backup"},
            fields=["status", "kind"],
        )
        self.assertEqual((row[0].status, row[0].kind), ("OK", "Web"))
        self.assertEqual(frappe.db.count(actions.ACTION, {"kind": "Press"}), 0)

    def test_the_desktop_backup_answers_once_press_took_it(self):
        # Phase 23 (C5): the job as it stands, read once; no watching for minutes
        with patch.object(press_tools, "follow") as follow:
            done = press_tools.run(
                "backup", "demoerp.tbo365.cloud", self.one, "Desktop", wait=False
            )
        follow.assert_not_called()
        self.assertTrue(done["ran"])
        self.assertTrue(done["job"])

    def test_two_backup_asks_at_once_start_one_backup(self):
        # CodeRabbit on tbo-copilot #28: a per-site guard on TBO Support's side
        from helpdesk.api import copilot_press

        site = "demoerp.tbo365.cloud"
        frappe.cache().delete_value(f"copilot:press-backup:{site}")
        self.addCleanup(frappe.cache().delete_value, f"copilot:press-backup:{site}")
        frappe.set_user(self.one)
        first = copilot_press.backup(site)
        second = copilot_press.backup(site)
        self.assertEqual(len(self.calls("press.api.site.backup")), 1)
        self.assertIn("a moment ago", second["text"])
        self.assertTrue(first["job"])

    def test_a_restart_asks_first_and_runs_after_approve(self):
        asked = press_tools.run("restart_bench", "bench-0020", self.one, "Teams")
        self.assertEqual(self.calls("press.api.bench.restart"), [])
        approval = frappe.get_doc(actions.ACTION, asked["approval"])
        self.assertEqual(
            (approval.kind, approval.status, approval.risk, approval.assigned_to),
            ("Press", "Pending", "normal", self.two),
        )
        self.assertIn('press.api.bench.restart name="bench-0020"', approval.details)
        self.assertEqual(self.sent, [self.two])
        actions.decide(approval.name, self.two, True, via="Teams")
        self.assertEqual(
            self.calls("press.api.bench.restart"), [{"name": "bench-0020"}]
        )
        approval.reload()
        self.assertEqual(approval.status, "Executed")
        self.assertIn("job 48214 success", approval.execution_log)
        told = [s for s in self.sent if isinstance(s, tuple)]
        self.assertEqual(told[0][0], self.one)
        self.assertIn("Restart bench-0020", told[0][1][0])

    def test_an_update_is_followed_by_presss_own_job_names(self):
        # Phase 24: Press names it "Update Site Pull" or "Update Site Migrate", never "Update Site"
        self.assertEqual(
            press_tools.latest_job(
                press_tools.ACTIONS["update_site"], "galom.tbo365.cloud"
            )["name"],
            "48215",
        )
        self.assertEqual(
            press_tools.latest_job(press_tools.ACTIONS["restart_bench"], "bench-0020")[
                "name"
            ],
            "48214",
        )

    def test_a_deploy_needs_a_senior(self):
        asked = press_tools.run("deploy", "bench-group-1", self.one, "Web")
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, asked["approval"], "assigned_to"),
            self.senior,
        )

    def test_a_deploy_named_by_a_site_builds_its_group_and_moves_only_that_site(self):
        # the owner, 30 Nov 2026: a site's name was taken for a bench group, and Press said 403;
        # 3 Dec 2026: only that site is updated, the group's other sites stay
        asked = press_tools.run("deploy", "galom.tbo365.cloud", self.one, "Web")
        approval = frappe.get_doc(actions.ACTION, asked["approval"])
        payload = frappe.parse_json(approval.payload)
        self.assertEqual(
            approval.title,
            "Deploy every update of the bench group bench-group-1 to the site galom.tbo365.cloud only",
        )
        self.assertEqual(
            payload["args"], {"name": "bench-group-1", "sites": ["galom.tbo365.cloud"]}
        )
        self.assertIn(
            "Only galom.tbo365.cloud is updated; the other sites on the bench group bench-group-1 stay as they are.",
            approval.details,
        )
        self.assertEqual(
            (asked["target"], asked["for_site"]),
            ("bench-group-1", "galom.tbo365.cloud"),
        )
        # what the approver reads is still exactly what runs
        self.assertTrue(press_tools.as_copilot_asks(approval, payload))

    def test_one_app_to_one_site_deploys_only_that_app_and_moves_only_that_site(self):
        asked = press_tools.run(
            "deploy",
            "galom.tbo365.cloud",
            self.one,
            "Web",
            extra={"apps": ["helpdesk"]},
        )
        approval = frappe.get_doc(actions.ACTION, asked["approval"])
        payload = frappe.parse_json(approval.payload)
        self.assertEqual(
            approval.title,
            "Deploy helpdesk to the site galom.tbo365.cloud (bench group bench-group-1)",
        )
        self.assertEqual(
            payload["args"],
            {
                "name": "bench-group-1",
                "apps": ["helpdesk"],
                "sites": ["galom.tbo365.cloud"],
            },
        )
        self.assertTrue(press_tools.as_copilot_asks(approval, payload))
        actions.decide(approval.name, self.senior, True)
        (sent,) = self.calls("press.api.bench.deploy_and_update")
        self.assertEqual(
            sent["apps"], [{"app": "helpdesk", "release": "R-H2", "hash": "h2"}]
        )
        self.assertEqual([s["name"] for s in sent["sites"]], ["galom.tbo365.cloud"])

    def test_all_means_every_update_but_still_only_the_named_site(self):
        asked = press_tools.run(
            "deploy", "galom.tbo365.cloud", self.one, "Web", extra={"apps": "all"}
        )
        approval = frappe.get_doc(actions.ACTION, asked["approval"])
        self.assertEqual(
            frappe.parse_json(approval.payload)["args"],
            {"name": "bench-group-1", "sites": ["galom.tbo365.cloud"]},
        )
        actions.decide(approval.name, self.senior, True)
        (sent,) = self.calls("press.api.bench.deploy_and_update")
        self.assertEqual([a["app"] for a in sent["apps"]], ["galom", "helpdesk"])
        self.assertEqual([s["name"] for s in sent["sites"]], ["galom.tbo365.cloud"])

    def test_one_app_on_a_bench_group_updates_all_its_sites(self):
        asked = press_tools.run(
            "deploy", "bench-group-1", self.one, "Web", extra={"apps": "helpdesk"}
        )
        approval = frappe.get_doc(actions.ACTION, asked["approval"])
        self.assertEqual(
            approval.title,
            "Deploy helpdesk on the bench group bench-group-1 and update its sites",
        )
        actions.decide(approval.name, self.senior, True)
        (sent,) = self.calls("press.api.bench.deploy_and_update")
        self.assertEqual([a["app"] for a in sent["apps"]], ["helpdesk"])
        self.assertEqual(len(sent["sites"]), len(SITES))

    def test_a_whole_group_deploy_is_as_before(self):
        asked = press_tools.run("deploy", "bench-group-1", self.one, "Web")
        actions.decide(asked["approval"], self.senior, True)
        (sent,) = self.calls("press.api.bench.deploy_and_update")
        self.assertEqual([a["app"] for a in sent["apps"]], ["galom", "helpdesk"])
        self.assertEqual(len(sent["sites"]), len(SITES))

    def test_an_app_without_new_code_is_refused_before_anyone_is_asked(self):
        before = frappe.db.count(actions.ACTION)
        with self.assertRaises(frappe.ValidationError) as caught:
            press_tools.run(
                "deploy",
                "galom.tbo365.cloud",
                self.one,
                "Web",
                extra={"apps": ["frappe"]},
            )
        # the apps that have new code as points, one per line (the owner, 9 Dec 2026)
        self.assertIn("Apps with new code:\n- galom\n- helpdesk", str(caught.exception))
        self.assertEqual(frappe.db.count(actions.ACTION), before)

    def test_an_approved_app_that_lost_its_update_is_already_deployed(self):
        asked = press_tools.run(
            "deploy",
            "galom.tbo365.cloud",
            self.one,
            "Web",
            extra={"apps": ["helpdesk"]},
        )
        # someone deployed helpdesk meanwhile: it has nothing new any more
        moved = {
            **DEPLOY_INFO,
            "apps": [DEPLOY_INFO["apps"][0], DEPLOY_INFO["apps"][1]],
        }
        with patch(f"{__name__}.DEPLOY_INFO", moved):
            actions.decide(asked["approval"], self.senior, True)
        self.assertEqual(self.calls("press.api.bench.deploy_and_update"), [])
        # the owner, 4 Dec 2026: nothing new any more is done, not a failure
        status, log = frappe.db.get_value(
            actions.ACTION, asked["approval"], ["status", "execution_log"]
        )
        self.assertEqual(status, "Executed")
        self.assertEqual(
            log,
            "Already deployed: nothing new for helpdesk on bench-group-1 any more.",
        )

    def test_a_deploy_of_an_unknown_name_is_refused_before_anyone_is_asked(self):
        before = frappe.db.count(actions.ACTION)
        with self.assertRaises(frappe.ValidationError):
            press_tools.run("deploy", "india.example.com", self.one, "Web")
        self.assertEqual(frappe.db.count(actions.ACTION), before)

    def test_a_group_past_the_first_page_is_found_by_its_name(self):
        # review of #380: 250 groups sort before it, so the first 200 of a list would miss it
        many = [f"aa-group-{i:03d}" for i in range(250)] + ["bench-group-1"]
        patcher = patch(f"{__name__}.GROUPS", many)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.assertNotIn("bench-group-1", press_tools.release_groups())
        self.assertEqual(press_tools.find_group("BENCH-GROUP-1"), "bench-group-1")
        asked = press_tools.run("deploy", "Bench-Group-1", self.one, "Web")
        approval = frappe.get_doc(actions.ACTION, asked["approval"])
        self.assertEqual(
            frappe.parse_json(approval.payload)["args"], {"name": "bench-group-1"}
        )
        self.assertIsNone(press_tools.find_group("bench-group"))

    def test_a_tampered_payload_never_runs(self):
        asked = press_tools.run("restart_bench", "bench-0020", self.one, "Web")
        approval = frappe.get_doc(actions.ACTION, asked["approval"])
        approval.db_set(
            "payload",
            '{"action": "restart_bench", "method": "press.api.site.archive", "args": {"name": "galom.tbo365.cloud"}}',
        )
        actions.decide(approval.name, self.two, True)
        approval.reload()
        self.assertEqual(approval.status, "Failed")
        self.assertEqual(self.calls("press.api.site.archive"), [])
        self.assertEqual(self.calls("press.api.bench.restart"), [])

    def test_a_press_approval_is_never_asked_with_a_card_written_by_hand(self):
        # review of #342: the card shows only its title and details, so a Press payload comes
        # from Copilot's own action, never from whoever asks
        from helpdesk.api import copilot_actions

        frappe.set_user(self.one)
        with self.assertRaises(frappe.PermissionError):
            copilot_actions.request_action_approval(
                "Press",
                "Back up galom.tbo365.cloud",
                "",
                {
                    "action": "restore",
                    "method": "press.api.site.restore",
                    "args": {"name": "galom.tbo365.cloud", "files": {"database": "x"}},
                    "target": "galom.tbo365.cloud",
                },
            )

    def test_an_approval_runs_only_as_copilot_asks_for_it(self):
        # a restore under a backup's card at a plain approver's risk, or a restart with an
        # argument Copilot never adds: approved, and still nothing runs
        for payload in (
            {
                "action": "restore",
                "method": "press.api.site.restore",
                "args": {"name": "galom.tbo365.cloud", "files": {"database": "x"}},
                "target": "galom.tbo365.cloud",
            },
            {
                "action": "restart_bench",
                "method": "press.api.bench.restart",
                "args": {"name": "bench-0020", "force": 1},
                "target": "bench-0020",
            },
        ):
            approval = actions.request(
                "Press", "Back up galom", "", payload, risk="normal", user=self.one
            )
            actions.decide(approval.name, self.two, True)
            approval.reload()
            self.assertEqual(approval.status, "Failed", payload["action"])
        self.assertEqual(self.calls("press.api.site.restore"), [])
        self.assertEqual(self.calls("press.api.bench.restart"), [])

    def test_job_output_and_logs_lose_their_secrets(self):
        # review of #342: a person (and their AI client) reads Press's output as the worker does
        trace = "connect redis://:hunter2@10.0.0.5:6379/0 failed"
        with patch(
            "helpdesk.copilot.press.call",
            return_value={"steps": [{"output": trace}]},
        ):
            output = press_tools.job("48213")["steps"][0]["output"]
        self.assertNotIn("hunter2", output)
        self.assertIn("10.0.0.5", output)
        with patch("helpdesk.copilot.press.call", return_value=trace):
            self.assertNotIn(
                "hunter2", press_tools.site_log("galom.tbo365.cloud", "web.error.log")
            )

    def test_press_refusals_reach_the_record(self):
        asked = press_tools.run("update_site", "galom.tbo365.cloud", self.one, "Web")
        with patch(
            "helpdesk.copilot.press.call", side_effect=PressError(403, "Not permitted")
        ):
            actions.decide(asked["approval"], self.two, True)
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, asked["approval"], "status"), "Failed"
        )

    def test_the_api_refuses_a_logged_action_as_an_approval(self):
        frappe.set_user(self.one)
        with self.assertRaises(frappe.ValidationError):
            api.request_action("backup", "demoerp.tbo365.cloud")
        result = api.request_action(
            "change_plan", "demoerp.tbo365.cloud", extra='{"plan": "Pro"}'
        )
        self.assertEqual(result["status"], "Pending")
        self.assertIn("Pro", result["title"])
        table = api.actions_table()
        self.assertEqual(table["actions"]["deploy"]["risk"], "senior")
        self.assertIn("press.api.site.archive", table["never"])


class TestChat(PressCase):
    def test_status_of_a_site_in_chat(self):
        replies = self.say(
            "what's the status of galom?", {"intent": "press_status", "site": "galom"}
        )
        self.assertIn("galom.tbo365.cloud", replies[0]["title"])
        self.assertIn("answers in 310 ms", replies[0]["title"])
        self.assertIn("Plan Standard", replies[0]["lines"][0])
        self.assertEqual(replies[0]["tone"], "good")

    def test_a_backup_in_chat_runs_at_once(self):
        replies = self.say(
            "take a backup of demoerp", {"intent": "press_backup", "site": "demoerp"}
        )
        self.assertEqual(
            self.calls("press.api.site.backup"), [{"name": "demoerp.tbo365.cloud"}]
        )
        self.assertIn("job 48213 success", replies[0]["lines"][0])

    def test_a_deploy_in_chat_for_a_site_asks_which_app(self):
        replies = self.say(
            "deploy galom",
            {"intent": "press_action", "site": "galom", "press_action": "deploy"},
        )
        self.assertEqual(
            replies[0]["title"], "Which app should go to galom.tbo365.cloud?"
        )
        self.assertEqual(
            replies[0]["lines"][0],
            "Apps with new code on its bench group bench-group-1:\n- galom\n- helpdesk",
        )
        self.assertEqual(
            frappe.db.count(actions.ACTION, {"kind": "Press", "status": "Pending"}), 0
        )

    def test_a_deploy_in_chat_of_one_app_to_one_site(self):
        replies = self.say(
            "deploy helpdesk on galom",
            {
                "intent": "press_action",
                "site": "galom",
                "press_action": "deploy",
                "apps": "helpdesk",
            },
        )
        self.assertIn(
            "Deploy helpdesk to the site galom.tbo365.cloud (bench group bench-group-1)",
            replies[0]["title"],
        )
        self.assertIn(
            "Only galom.tbo365.cloud is updated; the other sites on the bench group bench-group-1 stay as they are.",
            " ".join(replies[0]["lines"]),
        )

    def test_the_asked_card_changes_with_the_request(self):
        # the owner, 9 Dec 2026: the person who asked never saw a rejection
        (reply,) = self.say(
            "deploy helpdesk on galom",
            {
                "intent": "press_action",
                "site": "galom",
                "press_action": "deploy",
                "apps": "helpdesk",
            },
        )
        name = frappe.db.get_value(
            assistant.MESSAGE, reply["message"], "action_approval"
        )
        self.assertTrue(name)
        actions.decide(name, self.senior, False, note="Not tonight.")
        card = frappe.parse_json(
            frappe.db.get_value(assistant.MESSAGE, reply["message"], "card")
        )
        self.assertTrue(card["title"].endswith(": rejected"))
        self.assertIn("Reason: Not tonight.", card["lines"])

    def test_a_deploy_in_chat_of_a_bench_group_is_the_whole_group(self):
        replies = self.say(
            "deploy bench-group-1",
            {
                "intent": "press_action",
                "site": "bench-group-1",
                "press_action": "deploy",
            },
        )
        self.assertIn(
            "Deploy the bench group bench-group-1 and update its sites",
            replies[0]["title"],
        )

    def test_a_deploy_in_chat_for_an_unknown_name_asks_nobody(self):
        replies = self.say(
            "deploy india.teambackoffice.com",
            {
                "intent": "press_action",
                "site": "india.teambackoffice.com",
                "press_action": "deploy",
            },
        )
        self.assertIn("neither a bench group nor a site", " ".join(replies[0]["lines"]))
        self.assertEqual(
            frappe.db.count(actions.ACTION, {"kind": "Press", "status": "Pending"}), 0
        )

    def test_a_restart_in_chat_asks_an_approver(self):
        replies = self.say(
            "restart the bench of galom",
            {
                "intent": "press_action",
                "site": "galom",
                "press_action": "restart_bench",
            },
        )
        self.assertIn("Asked", replies[0]["title"])
        self.assertIn("Restart bench-0020", replies[0]["title"])
        self.assertEqual(
            frappe.db.count(actions.ACTION, {"kind": "Press", "status": "Pending"}), 1
        )
        self.assertEqual(self.calls("press.api.bench.restart"), [])

    def test_an_unknown_site_asks_which(self):
        replies = self.say(
            "status of nothing", {"intent": "press_status", "site": "nothing"}
        )
        self.assertIn("Which site", replies[0]["lines"][0])
        replies = self.say(
            "status of tbo365", {"intent": "press_status", "site": "tbo365"}
        )
        self.assertIn("Which site do you mean", replies[0]["title"])


class TestOneDeployAtATime(PressCase):
    """The owner, 4 Dec 2026: two people asked for the same deploy, two cards went out, and Press
    ran two deploys of one bench group at once. The same app on the same site is one card; a
    bench group deploys once at a time, and an approved deploy waits for the one running."""

    def setUp(self):
        super().setUp()
        self.infra_told = []
        patcher = patch(
            "helpdesk.copilot.people.tell_infra",
            side_effect=lambda subject, *a, **k: self.infra_told.append(subject),
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def ask(self, user, target, apps=None):
        extra = {"apps": apps} if apps is not None else None
        return press_tools.run("deploy", target, user, "Teams", extra=extra)

    def told(self, user):
        return [" ".join(lines) for who, lines in self.sent_lines() if who == user]

    def sent_lines(self):
        return [s for s in self.sent if isinstance(s, tuple)]

    def test_the_same_app_to_the_same_site_from_two_people_is_one_card(self):
        first = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        cards = list(self.sent)
        second = self.ask(self.two, "galom.tbo365.cloud", ["helpdesk"])
        self.assertTrue(second["joined"])
        self.assertEqual(second["approval"], first["approval"])
        self.assertEqual(self.sent, cards)  # no second card to an approver
        approval = frappe.get_doc(actions.ACTION, first["approval"])
        self.assertEqual(actions.also_asked(approval), [self.two])
        # asking again changes nothing, and the person who asked is never added
        self.ask(self.two, "galom.tbo365.cloud", ["helpdesk"])
        self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        approval.reload()
        self.assertEqual(actions.also_asked(approval), [self.two])

    def test_a_whole_bench_request_covers_one_of_its_sites(self):
        first = self.ask(self.one, "bench-group-1", ["helpdesk"])
        second = self.ask(self.two, "galom.tbo365.cloud", ["helpdesk"])
        self.assertEqual(second["approval"], first["approval"])
        # every app with new code covers one app too
        every = self.ask(self.senior, "bench-group-1")
        also = self.ask(self.two, "demoerp.tbo365.cloud", ["galom"])
        self.assertEqual(also["approval"], every["approval"])

    def test_another_app_or_another_site_gets_its_own_card(self):
        first = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        other_app = self.ask(self.two, "galom.tbo365.cloud", ["galom"])
        other_site = self.ask(self.two, "demoerp.tbo365.cloud", ["helpdesk"])
        names = {first["approval"], other_app["approval"], other_site["approval"]}
        self.assertEqual(len(names), 3)
        self.assertFalse(other_app.get("joined") or other_site.get("joined"))
        # one site's request doesn't cover the whole bench
        whole = self.ask(self.two, "bench-group-1", ["helpdesk"])
        self.assertNotIn(whole["approval"], names)

    def test_a_partly_same_request_says_so_on_its_card(self):
        first = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        both = self.ask(self.two, "galom.tbo365.cloud", ["helpdesk", "galom"])
        self.assertNotEqual(both["approval"], first["approval"])
        line = f"helpdesk is also in {get_fullname(self.one)}'s open request {first['approval']}."
        self.assertEqual(both["overlap"], [line])
        self.assertIn(
            line, frappe.db.get_value(actions.ACTION, both["approval"], "details")
        )

    def test_everyone_who_asked_hears_how_it_went(self):
        first = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        self.ask(self.two, "galom.tbo365.cloud", ["helpdesk"])
        actions.decide(first["approval"], self.senior, True)
        self.assertEqual(len(self.calls("press.api.bench.deploy_and_update")), 1)
        for person in (self.one, self.two):
            (said,) = self.told(person)
            self.assertIn("Press accepted it (DC-0001)", said)

    def test_an_approved_deploy_waits_while_press_deploys_the_group(self):
        self.press.deploying = True  # someone deploys bench-group-1 in Press itself
        asked = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        actions.decide(asked["approval"], self.senior, True)
        self.assertEqual(self.calls("press.api.bench.deploy_and_update"), [])
        approval = frappe.get_doc(actions.ACTION, asked["approval"])
        self.assertEqual(approval.status, "Approved")
        self.assertTrue(approval.waiting_since)
        self.assertEqual(approval.execution_log, build_line.waiting_text())
        # the person who asked and the approver, in plain words; the reason to Infrastructure
        for person in (self.one, self.senior):
            (said,) = self.told(person)
            self.assertIn(
                "Another deploy is running now. Yours starts as soon as it finishes; no need to ask again.",
                said,
            )
        expected = (
            "A deploy of bench-group-1 waits until the deploy running now finishes (Press "
            'is already deploying bench-group-1): "Deploy helpdesk to the site '
            'galom.tbo365.cloud (bench group bench-group-1)", asked by '
            f"{get_fullname(self.one)}. It starts by itself."
        )
        self.assertEqual(self.infra_told, [expected])
        # the hourly expiry leaves it alone, and so does a minute with Press still busy
        actions.remind_and_escalate(now=frappe.utils.add_to_date(None, hours=2))
        press_tools.start_waiting_deploys()
        approval.reload()
        self.assertEqual(approval.status, "Approved")
        self.assertEqual(len(self.told(self.one)), 1)  # told once
        self.assertEqual(len(self.infra_told), 1)
        # Press is free: the next minute starts it
        self.press.deploying = False
        press_tools.start_waiting_deploys()
        approval.reload()
        self.assertEqual(approval.status, "Executed")
        (sent,) = self.calls("press.api.bench.deploy_and_update")
        self.assertEqual([a["app"] for a in sent["apps"]], ["helpdesk"])
        self.assertIn(
            "Waited 0 min for the other deploy to finish.",
            approval.execution_log,
        )

    def test_two_approvals_of_one_bench_start_one_deploy(self):
        helpdesk = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        galom = self.ask(self.two, "demoerp.tbo365.cloud", ["galom"])
        actions.decide(helpdesk["approval"], self.senior, True)
        actions.decide(galom["approval"], self.senior, True)
        # the first started, so Press is deploying bench-group-1: the second waits
        self.assertEqual(len(self.calls("press.api.bench.deploy_and_update")), 1)
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, galom["approval"], "status"), "Approved"
        )
        # an approval taking the bench's lock at the same moment waits too
        third = self.ask(self.one, "demoerp.tbo365.cloud", ["helpdesk"])
        self.press.deploying = False
        frappe.cache().delete(press_tools._deploy_lock_key("bench-group-1"))
        self.build_ended()
        self.assertTrue(press_tools._take_deploy_lock("bench-group-1", "someone-else"))
        # never taken twice, not even by the same request
        self.assertFalse(press_tools._take_deploy_lock("bench-group-1", "someone-else"))
        actions.decide(third["approval"], self.senior, True)
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, third["approval"], "execution_log"),
            build_line.waiting_text(),
        )
        self.assertIn(
            "another approved deploy of bench-group-1 is starting", self.infra_told[-1]
        )
        self.assertEqual(len(self.calls("press.api.bench.deploy_and_update")), 1)

    def test_an_app_the_earlier_deploy_brought_is_skipped(self):
        first = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        both = self.ask(self.two, "galom.tbo365.cloud", ["helpdesk", "galom"])
        only = self.ask(self.two, "galom-test.tbo365.cloud", ["helpdesk"])
        actions.decide(first["approval"], self.senior, True)
        actions.decide(both["approval"], self.senior, True)
        actions.decide(only["approval"], self.senior, True)
        # the first deploy finished and brought helpdesk: it has nothing new any more, and the
        # lock kept for a moment after its start has lapsed
        self.press.deploying = False
        frappe.cache().delete(press_tools._deploy_lock_key("bench-group-1"))
        self.build_ended()
        brought = {
            **DEPLOY_INFO,
            "apps": [DEPLOY_INFO["apps"][0], DEPLOY_INFO["apps"][1]],
        }
        with patch(f"{__name__}.DEPLOY_INFO", brought):
            press_tools.start_waiting_deploys()
        sent = self.calls("press.api.bench.deploy_and_update")
        self.assertEqual(len(sent), 2)
        self.assertEqual([a["app"] for a in sent[1]["apps"]], ["galom"])
        self.assertIn(
            "helpdesk had no new code any more (already deployed), so only galom went.",
            frappe.db.get_value(actions.ACTION, both["approval"], "execution_log"),
        )
        # one at a time: the third waits for the second's deploy too
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, only["approval"], "status"), "Approved"
        )
        self.press.deploying = False
        frappe.cache().delete(press_tools._deploy_lock_key("bench-group-1"))
        self.build_ended()
        # the first deploy moved only galom: galom-test still runs the older bench (CodeRabbit,
        # PR #410), so the request is never called deployed; moving it is its own action
        self.press.behind = {"galom-test.tbo365.cloud": ["helpdesk"]}
        with patch(f"{__name__}.DEPLOY_INFO", brought):
            press_tools.start_waiting_deploys()
        self.assertEqual(len(self.calls("press.api.bench.deploy_and_update")), 2)
        status, log = frappe.db.get_value(
            actions.ACTION, only["approval"], ["status", "execution_log"]
        )
        self.assertEqual(status, "Failed")
        self.assertIn(
            "helpdesk has no new code for the bench group bench-group-1 any more, but "
            "galom-test.tbo365.cloud still run an older build of it. Ask Copilot to update "
            "galom-test.tbo365.cloud",
            log,
        )

    def test_already_deployed_names_the_deploy_that_brought_it(self):
        whole = self.ask(self.one, "bench-group-1", ["helpdesk"])
        actions.decide(whole["approval"], self.senior, True)
        # asked for newer code than the running deploy took (no longer open), while Press still
        # deploys: its own request, which waits
        with patch(f"{__name__}.DEPLOY_INFO", with_newer_helpdesk()):
            again = self.ask(self.two, "galom.tbo365.cloud", ["helpdesk"])
        self.assertNotEqual(again["approval"], whole["approval"])
        actions.decide(again["approval"], self.senior, True)
        self.press.deploying = False
        frappe.cache().delete(press_tools._deploy_lock_key("bench-group-1"))
        self.build_ended()
        brought = {**DEPLOY_INFO, "apps": DEPLOY_INFO["apps"][:2]}
        with patch(f"{__name__}.DEPLOY_INFO", brought):
            press_tools.start_waiting_deploys()
        status, log = frappe.db.get_value(
            actions.ACTION, again["approval"], ["status", "execution_log"]
        )
        self.assertEqual(status, "Executed")
        self.assertRegex(
            log,
            rf"Already deployed with the deploy {re.escape(get_fullname(self.one))} asked for at "
            r"\d\d:\d\d: nothing new for helpdesk on bench-group-1 any more\.$",
        )
        self.assertEqual(self.calls("press.api.site.update"), [])

    def test_a_whole_bench_request_with_a_site_left_behind_is_not_called_deployed(self):
        asked = self.ask(self.one, "bench-group-1", ["helpdesk"])
        self.press.behind = {"demoerp.tbo365.cloud": ["helpdesk"]}
        brought = {**DEPLOY_INFO, "apps": DEPLOY_INFO["apps"][:2]}
        with patch(f"{__name__}.DEPLOY_INFO", brought):
            actions.decide(asked["approval"], self.senior, True)
        status, log = frappe.db.get_value(
            actions.ACTION, asked["approval"], ["status", "execution_log"]
        )
        self.assertEqual(status, "Failed")
        self.assertIn("but demoerp.tbo365.cloud still run an older build of it", log)
        self.assertEqual(self.calls("press.api.bench.deploy_and_update"), [])
        # every site of the group was checked, as the request named none
        self.assertEqual(
            sorted(a["name"] for a in self.calls("press.api.site.check_for_updates")),
            sorted(s["name"] for s in SITES),
        )

    def test_a_deploy_whose_lock_was_taken_over_never_reaches_press(self):
        asked = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        key = press_tools._deploy_lock_key("bench-group-1")
        real_plan = press_tools.plan_deploy

        def slow_plan(*args, **kwargs):
            plan = real_plan(*args, **kwargs)
            # the lock lapsed during a pause, and another approval took it
            frappe.cache().set(key, "another-approval")
            return plan

        with patch("helpdesk.copilot.press_tools.plan_deploy", side_effect=slow_plan):
            actions.decide(asked["approval"], self.senior, True)
        self.assertEqual(self.calls("press.api.bench.deploy_and_update"), [])
        approval = frappe.get_doc(actions.ACTION, asked["approval"])
        self.assertEqual(approval.status, "Approved")
        self.assertEqual(approval.execution_log, build_line.waiting_text())
        self.assertIn(
            "another approved deploy of bench-group-1 took over", self.infra_told[-1]
        )
        # neither renewed nor freed by the request that lost it
        held = frappe.cache().get(key)
        self.assertEqual(
            held.decode() if isinstance(held, bytes) else held, "another-approval"
        )

    def test_a_deploy_press_refuses_as_already_deploying_waits(self):
        # CodeRabbit, PR #410: the lock lapses after the renewal check and another approval starts
        # a deploy; this one reaches Press late, Press refuses it, and it waits instead of failing
        asked = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        real_hold = press_tools._hold_deploy_lock

        def then_another_starts(group, owner, seconds):
            held = real_hold(group, owner, seconds)
            if seconds == press_tools.DEPLOY_LOCK_SECONDS:
                self.press.deploying = True
            return held

        with patch(
            "helpdesk.copilot.press_tools._hold_deploy_lock",
            side_effect=then_another_starts,
        ):
            actions.decide(asked["approval"], self.senior, True)
        self.assertEqual(len(self.calls("press.api.bench.deploy_and_update")), 1)
        approval = frappe.get_doc(actions.ACTION, asked["approval"])
        self.assertEqual(approval.status, "Approved")
        self.assertTrue(approval.waiting_since)
        self.assertEqual(approval.execution_log, build_line.waiting_text())
        self.assertIn(
            "Press refused: A deploy for this bench is already in progress",
            self.infra_told[-1],
        )

    def test_a_late_join_after_the_request_ended_gets_its_own_card(self):
        # CodeRabbit, PR #410: the request was open when looked up, and decided before the join
        first = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        stale = frappe.get_doc(actions.ACTION, first["approval"])
        theirs = frappe.parse_json(stale.payload)["args"]
        actions.decide(first["approval"], self.senior, False, note="Not now.")
        with patch(
            "helpdesk.copilot.press_tools.open_deploys",
            return_value=[(stale, theirs)],
        ):
            second = self.ask(self.two, "galom.tbo365.cloud", ["helpdesk"])
        self.assertNotEqual(second["approval"], first["approval"])
        self.assertFalse(second.get("joined"))
        self.assertEqual(
            actions.also_asked(frappe.get_doc(actions.ACTION, first["approval"])), []
        )

    def test_someone_who_joined_may_not_approve_it(self):
        first = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        # the senior asks for the same: joining someone's request is asking for it too
        self.ask(self.senior, "galom.tbo365.cloud", ["helpdesk"])
        with self.assertRaises(frappe.PermissionError) as caught:
            actions.decide(first["approval"], self.senior, True)
        self.assertIn("You asked for this action too", str(caught.exception))
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, first["approval"], "status"), "Pending"
        )

    def test_a_deploy_call_that_times_out_keeps_the_bench_locked(self):
        # CodeRabbit, PR #410: the request left, Press didn't answer in time, and may be building
        first = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        second = self.ask(self.two, "demoerp.tbo365.cloud", ["galom"])

        def timed_out(*args, **kwargs):
            try:
                raise requests.ReadTimeout("Read timed out. (read timeout=30)")
            except requests.ReadTimeout as cause:
                raise PressError(
                    0, "Press could not be reached: Read timed out."
                ) from cause

        with patch("helpdesk.copilot.press.deploy_and_update", side_effect=timed_out):
            actions.decide(first["approval"], self.senior, True)
        status, log = frappe.db.get_value(
            actions.ACTION, first["approval"], ["status", "execution_log"]
        )
        self.assertEqual(status, "Failed")
        self.assertIn(
            "Press did not answer in time, so the deploy may have started anyway", log
        )
        # the bench stays locked: another approval waits instead of starting a second deploy
        actions.decide(second["approval"], self.senior, True)
        status, log = frappe.db.get_value(
            actions.ACTION, second["approval"], ["status", "execution_log"]
        )
        self.assertEqual(status, "Approved")
        self.assertEqual(log, build_line.waiting_text())
        self.assertIn(
            "another approved deploy of bench-group-1 is starting", self.infra_told[-1]
        )
        self.assertEqual(self.calls("press.api.bench.deploy_and_update"), [])

    def test_only_an_answer_or_an_unopened_connection_is_certain(self):
        def failed(cause):
            try:
                raise cause
            except Exception as e:
                try:
                    raise PressError(0, str(e)) from e
                except PressError as error:
                    return error

        self.assertTrue(press_tools.submission_unsure(failed(requests.ReadTimeout())))
        self.assertTrue(
            press_tools.submission_unsure(failed(requests.ConnectionError()))
        )
        self.assertFalse(
            press_tools.submission_unsure(failed(requests.ConnectTimeout()))
        )
        self.assertFalse(press_tools.submission_unsure(PressError(500, "Server error")))

    def test_the_outcome_reaches_a_joiner_the_loaded_copy_does_not_show(self):
        # CodeRabbit, PR #410: on MariaDB's REPEATABLE READ, a plain read in the reporting job can
        # show an older snapshot of the request, from before someone joined
        first = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        self.ask(self.two, "galom.tbo365.cloud", ["helpdesk"])
        real_get_doc = frappe.get_doc

        def older_snapshot(*args, **kwargs):
            doc = real_get_doc(*args, **kwargs)
            if (
                getattr(doc, "doctype", None) == actions.ACTION
                and doc.name == first["approval"]
            ):
                doc.also_asked_by = ""
            return doc

        with patch("frappe.get_doc", side_effect=older_snapshot):
            actions.decide(first["approval"], self.senior, True)
        (said,) = self.told(self.two)
        self.assertIn("Press accepted it (DC-0001)", said)

    def test_two_people_joining_at_once_both_stay_on_it(self):
        first = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        stale = frappe.get_doc(actions.ACTION, first["approval"])
        fresh = frappe.get_doc(actions.ACTION, first["approval"])
        actions.add_asker(fresh, self.two)
        # the other join read the request before the first wrote: it still keeps both
        actions.add_asker(stale, self.senior)
        approval = frappe.get_doc(actions.ACTION, first["approval"])
        self.assertEqual(actions.also_asked(approval), [self.two, self.senior])

    def test_everyone_who_asked_hears_a_rejection_or_an_expiry(self):
        # the owner, 9 Dec 2026: the person who asked first heard nothing of a rejection
        rejected = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        self.ask(self.two, "galom.tbo365.cloud", ["helpdesk"])
        actions.decide(rejected["approval"], self.senior, False, note="Not today.")
        for person in (self.one, self.two):
            (said,) = self.told(person)
            self.assertRegex(
                said,
                rf"^Rejected by {re.escape(get_fullname(self.senior))} at .+\. "
                r"Reason: Not today\.$",
            )
        self.assertEqual(self.told(self.senior), [], "the approver isn't told")
        expired = self.ask(self.one, "demoerp.tbo365.cloud", ["helpdesk"])
        self.ask(self.two, "demoerp.tbo365.cloud", ["helpdesk"])
        actions.remind_and_escalate(now=frappe.utils.add_to_date(None, hours=2))
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, expired["approval"], "status"),
            "Expired",
        )
        for person in (self.one, self.two):
            self.assertEqual(
                self.told(person)[-1],
                "Nobody approved or rejected it within 60 minutes, so it expired. "
                "Ask again if you still need it.",
            )

    def test_an_open_request_is_joined_even_when_its_app_has_no_new_code_any_more(self):
        first = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        brought = {**DEPLOY_INFO, "apps": DEPLOY_INFO["apps"][:2]}
        with patch(f"{__name__}.DEPLOY_INFO", brought):
            second = self.ask(self.two, "galom.tbo365.cloud", ["helpdesk"])
        self.assertEqual(second["approval"], first["approval"])
        self.assertTrue(second["joined"])

    def test_a_deploy_waiting_hours_is_never_given_up_nor_told_again(self):
        # the owner, 18 Dec 2026 (Phase 46): it waits until the other deploy ends, however long;
        # no "not run" after two hours, no second message
        self.press.deploying = True
        asked = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        self.ask(self.two, "galom.tbo365.cloud", ["helpdesk"])
        actions.decide(asked["approval"], self.senior, True)
        for hours in (1, 2, 3, 5):
            press_tools.start_waiting_deploys(
                now=frappe.utils.add_to_date(None, hours=hours)
            )
        approval = frappe.get_doc(actions.ACTION, asked["approval"])
        self.assertEqual(approval.status, "Approved")
        self.assertEqual(self.calls("press.api.bench.deploy_and_update"), [])
        for person in (self.one, self.two, self.senior):
            self.assertEqual(len(self.told(person)), 1, person)
        self.assertEqual(len(self.infra_told), 1)
        # still live: someone asking for the same joins it
        self.assertGreater(
            approval.expires_at, frappe.utils.add_to_date(None, minutes=20)
        )
        # Press is free: it starts
        self.press.deploying = False
        press_tools.start_waiting_deploys()
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, asked["approval"], "status"),
            "Executed",
        )
        self.assertEqual(len(self.calls("press.api.bench.deploy_and_update")), 1)

    def test_a_second_person_in_chat_hears_it_is_asked_already(self):
        first = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        text = "deploy helpdesk on galom"
        self.intents[text] = {
            "intent": "press_action",
            "press_action": "deploy",
            "site": "galom.tbo365.cloud",
            "apps": ["helpdesk"],
        }
        (reply,) = assistant.receive(self.two, "Web", text)
        self.assertEqual(
            reply["title"],
            "Already asked: Deploy helpdesk to the site galom.tbo365.cloud (bench group bench-group-1)",
        )
        self.assertRegex(
            reply["lines"][0],
            rf"^{re.escape(get_fullname(self.one))} already asked for the same at \d\d:\d\d\.$",
        )
        self.assertEqual(
            reply["lines"][1],
            f"It is waiting for {get_fullname(self.senior)} to approve.",
        )
        self.assertEqual(reply["facts"][0][1], first["approval"])

    def test_the_desktop_app_sees_a_joined_request(self):
        first = self.ask(self.one, "galom.tbo365.cloud", ["helpdesk"])
        frappe.set_user(self.two)
        got = api.request_action("deploy", "galom.tbo365.cloud", {"apps": ["helpdesk"]})
        self.assertTrue(got["joined"])
        self.assertEqual(got["name"], first["approval"])
        self.assertEqual(got["also_asked_by"], [self.two])


# Arun's tbo_press_guard, 17 Dec 2026: Press refuses a second deployment across every Press team
GUARD = (
    "Another deployment is in progress (Deploy Candidate DC-0042 of bench-group-9). Only one "
    "deployment can run at a time. Please try again after it finishes."
)


class TestOneBuildAtATime(PressCase):
    """Phase 46, plan v3 (the owner, 18 Dec 2026): after the approval Copilot checks whether any
    deploy is running; if one is, it waits until that finishes, tells the person who asked and the
    approver once (no need to ask again), then starts, and tells them it started and when it
    finished. Press's one-deployment guard means "wait", never "failed"."""

    def setUp(self):
        super().setUp()
        self.infra_told = []
        for target, kw in (
            (
                "helpdesk.copilot.people.tell_infra",
                {
                    "side_effect": lambda subject, *a, **k: self.infra_told.append(
                        subject
                    )
                },
            ),
            (f"{__name__}.GROUPS", {"new": ["bench-group-1", "bench-group-2"]}),
        ):
            patcher = patch(target, **kw)
            patcher.start()
            self.addCleanup(patcher.stop)
        frappe.cache().delete(press_tools._deploy_lock_key("bench-group-2"))
        self.addCleanup(
            frappe.cache().delete, press_tools._deploy_lock_key("bench-group-2")
        )

    def asked(self, user, target, apps):
        return press_tools.run(
            "deploy", target, user, "Teams", extra={"apps": list(apps)}
        )["approval"]

    def approved(self, user, target, apps):
        name = self.asked(user, target, apps)
        actions.decide(name, self.senior, True)
        return frappe.get_doc(actions.ACTION, name)

    def told(self, user):
        return [
            " ".join(s[1]) for s in self.sent if isinstance(s, tuple) and s[0] == user
        ]

    def cards(self):
        return [s for s in self.sent if not isinstance(s, tuple)]

    def deploys(self):
        return self.calls("press.api.bench.deploy_and_update")

    def another_build(self, status="Running"):
        """A build of another bench group on Press: what Copilot's look at Press sees."""
        self.press.builds = [b for b in self.press.builds if b["name"] != "DCB-9"] + [
            {"name": "DCB-9", "group": "bench-group-2", "status": status}
        ]

    def site_updated(self, *sites):
        # a minute after the deploy's build ended
        at = now_datetime() + timedelta(minutes=1)
        self.press.updates = [
            {"name": f"SU-{i}", "site": site, "status": "Success", "creation": str(at)}
            for i, site in enumerate(sites)
        ]

    def test_approved_while_another_deploy_runs_it_waits_then_starts_and_finishes(self):
        self.another_build()
        name = self.asked(self.one, "galom.tbo365.cloud", ["helpdesk"])
        cards = self.cards()
        actions.decide(name, self.senior, True)
        approval = frappe.get_doc(actions.ACTION, name)
        self.assertEqual(approval.status, "Approved")
        self.assertEqual(self.deploys(), [])
        # the person who asked and the approver hear it once, in plain words
        waiting = build_line.waiting_text()
        for person in (self.one, self.senior):
            (said,) = self.told(person)
            self.assertIn(waiting, said)
        expected = (
            "A deploy of bench-group-1 waits until the deploy running now finishes (Press "
            'is building bench-group-2): "Deploy helpdesk to the site galom.tbo365.cloud '
            f'(bench group bench-group-1)", asked by {get_fullname(self.one)}. It starts '
            "by itself."
        )
        self.assertEqual(self.infra_told, [expected])
        # the minutes pass with the other deploy still running: nothing new, no new card
        for _minute in range(3):
            press_tools.start_waiting_deploys()
        self.assertEqual(
            (len(self.told(self.one)), len(self.told(self.senior))), (1, 1)
        )
        self.assertEqual(self.cards(), cards)
        self.assertEqual(self.deploys(), [])
        # the other deploy finished: the next minute starts this one, and both hear it started
        self.another_build("Success")
        press_tools.start_waiting_deploys()
        approval.reload()
        self.assertEqual(approval.status, "Executed")
        self.assertEqual(len(self.deploys()), 1)
        for person in (self.one, self.senior):
            started = self.told(person)[-1]
            self.assertIn("Waited 0 min for the other deploy to finish.", started)
            self.assertIn("Press accepted it", started)
        self.assertEqual(build_line.holder(), build_line.press_deploy(name))
        # Press built it and updated the site: both hear it finished; the slot is free
        self.site_updated("galom.tbo365.cloud")
        press_tools.follow_started_deploys()
        for person in (self.one, self.senior):
            self.assertIn(
                "Finished: Press updated galom.tbo365.cloud.", self.told(person)[-1]
            )
            self.assertEqual(len(self.told(person)), 3)
        self.assertIsNone(build_line.holder())
        self.assertEqual(self.cards(), cards)

    def test_with_nothing_running_it_starts_at_once_and_both_hear_it(self):
        approval = self.approved(self.one, "galom.tbo365.cloud", ["helpdesk"])
        self.assertEqual(approval.status, "Executed")
        self.assertFalse(approval.waiting_since)
        self.assertEqual(len(self.deploys()), 1)
        for person in (self.one, self.senior):
            (started,) = self.told(person)
            self.assertIn("Press accepted it", started)
            self.assertNotIn("Waited", started)
        # the look at Press asked for what is at work on every bench group
        looked = {
            a["doctype"]
            for a in self.calls("press.api.client.get_list")
            if a["filters"].get("status")
        }
        self.assertEqual(
            looked, {"Deploy Candidate Build", "Release Pipeline", "Site Update"}
        )

    def test_another_copilot_deploy_building_holds_it_until_its_build_ends(self):
        first = self.approved(self.one, "galom.tbo365.cloud", ["helpdesk"])
        self.assertEqual(build_line.holder(), build_line.press_deploy(first.name))
        # Press shows the other group free; Copilot's own build still runs
        self.press.deploying = False
        second = self.approved(self.two, "bench-group-2", ["galom"])
        self.assertEqual(second.status, "Approved")
        self.assertEqual(second.execution_log, build_line.waiting_text())
        press_tools.start_waiting_deploys()
        self.assertEqual(len(self.deploys()), 1)
        # the first build ends: the next minute starts the second
        self.site_updated("galom.tbo365.cloud")
        press_tools.follow_started_deploys()
        self.assertIsNone(build_line.holder())
        press_tools.start_waiting_deploys()
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, second.name, "status"), "Executed"
        )
        self.assertEqual(
            [d["name"] for d in self.deploys()], ["bench-group-1", "bench-group-2"]
        )

    def test_the_slot_is_freed_when_the_build_fails(self):
        first = self.approved(self.one, "galom.tbo365.cloud", ["helpdesk"])
        self.press.builds[0]["status"] = "Failure"
        press_tools.follow_started_deploys()
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, first.name, "deploy_end"), "Failed"
        )
        self.assertIsNone(build_line.holder())

    def test_two_waiting_start_oldest_approval_first(self):
        self.another_build()
        older = self.approved(self.one, "galom.tbo365.cloud", ["helpdesk"])
        younger = self.approved(self.two, "demoerp.tbo365.cloud", ["galom"])
        self.assertEqual((older.status, younger.status), ("Approved", "Approved"))
        self.another_build("Success")
        # the younger looks first (a new approval at that moment): the older goes first anyway
        press_tools.execute_approved(younger.name)
        self.assertEqual(self.deploys(), [])
        press_tools.start_waiting_deploys()
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, older.name, "status"), "Executed"
        )
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, younger.name, "status"), "Approved"
        )
        (sent,) = self.deploys()
        self.assertEqual([a["app"] for a in sent["apps"]], ["helpdesk"])
        # each heard of the wait once
        for person in (self.one, self.two):
            self.assertEqual(
                sum(build_line.waiting_text() in said for said in self.told(person)), 1
            )

    def test_a_waiter_its_cron_stopped_looking_at_holds_nobody_up(self):
        build_line.wait("press:TBO-ACT-GONE", frappe.utils.add_to_date(None, hours=-1))
        frappe.cache().delete(build_line._key(build_line.SEEN + "press:TBO-ACT-GONE"))
        approval = self.approved(self.one, "galom.tbo365.cloud", ["helpdesk"])
        self.assertEqual(approval.status, "Executed")

    def test_the_guard_refusal_keeps_it_waiting_silently_then_it_starts(self):
        # told once while Copilot saw the other deploy; it ended, but Press's guard still refuses
        # (a build Copilot cannot see): it keeps waiting, with no new message
        self.another_build()
        approval = self.approved(self.one, "galom.tbo365.cloud", ["helpdesk"])
        self.another_build("Success")
        self.press.refusal = PressError(417, GUARD)
        press_tools.start_waiting_deploys()
        press_tools.start_waiting_deploys()
        approval.reload()
        self.assertEqual(approval.status, "Approved")
        self.assertEqual(len(self.deploys()), 2)  # asked each minute, refused each time
        self.assertIsNone(build_line.holder())  # a refused start holds nobody up
        for person in (self.one, self.senior):
            self.assertEqual(len(self.told(person)), 1, person)
        self.assertEqual(len(self.infra_told), 1)
        # the other deployment ended: Press takes it
        self.press.refusal = None
        press_tools.start_waiting_deploys()
        approval.reload()
        self.assertEqual(approval.status, "Executed")
        self.assertIn("Press accepted it", approval.execution_log)

    def test_the_guard_refusing_at_once_waits_and_tells_once(self):
        # Copilot saw nothing running, but Press's guard refused: it waits as for any deploy
        self.press.refusal = PressError(417, GUARD)
        approval = self.approved(self.one, "galom.tbo365.cloud", ["helpdesk"])
        self.assertEqual(approval.status, "Approved")
        self.assertEqual(approval.execution_log, build_line.waiting_text())
        for person in (self.one, self.senior):
            (said,) = self.told(person)
            self.assertIn(build_line.waiting_text(), said)
        self.assertIn("Press refused: " + GUARD, self.infra_told[0])
        self.press.refusal = None
        press_tools.start_waiting_deploys()
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, approval.name, "status"), "Executed"
        )

    def test_any_other_refusal_still_fails(self):
        self.press.refusal = PressError(417, "This bench group has no apps to deploy")
        approval = self.approved(self.one, "galom.tbo365.cloud", ["helpdesk"])
        self.assertEqual(approval.status, "Failed")
        self.assertIn("Press refused:", approval.execution_log)
        self.assertIsNone(build_line.holder())
        self.assertEqual(frappe.cache().zcard(build_line._key(build_line.LINE)), 0)

    def test_press_not_saying_what_runs_leaves_it_to_presss_own_checks(self):
        # the look at Press fails: the deploy goes to Press, whose guard still refuses a second one
        with patch.object(
            build_line, "_at_work", side_effect=PressError(502, "Bad Gateway")
        ):
            approval = self.approved(self.one, "galom.tbo365.cloud", ["helpdesk"])
        self.assertEqual(approval.status, "Executed")

    def test_another_press_action_the_guard_refuses_waits_too(self):
        # decision 3a: a restart (or a site update, a new site) Press's guard refuses waits and
        # tries again, with the same one message; it takes no place in the build line
        self.press.refusal = PressError(417, GUARD)
        asked = press_tools.run("restart_bench", "bench-0020", self.one, "Teams")
        actions.decide(asked["approval"], self.two, True)
        approval = frappe.get_doc(actions.ACTION, asked["approval"])
        self.assertEqual(approval.status, "Approved")
        self.assertEqual(approval.execution_log, build_line.waiting_text())
        for person in (self.one, self.two):
            (said,) = self.told(person)
            self.assertIn(build_line.waiting_text(), said)
        expected = (
            "A Press action on bench-0020 waits until the deploy running now finishes "
            f'(Press refused: {GUARD}): "Restart bench-0020", asked by '
            f"{get_fullname(self.one)}. It starts by itself."
        )
        self.assertEqual(self.infra_told, [expected])
        self.assertEqual(frappe.cache().zcard(build_line._key(build_line.LINE)), 0)
        press_tools.start_waiting_deploys()
        self.assertEqual(len(self.told(self.one)), 1)
        self.press.refusal = None
        press_tools.start_waiting_deploys()
        approval.reload()
        self.assertEqual(approval.status, "Executed")
        self.assertTrue(
            approval.execution_log.startswith(
                "Waited 0 min for the other deploy to finish."
            ),
            approval.execution_log,
        )
        # the approver heard the wait, so they hear how it went
        self.assertEqual(len(self.told(self.two)), 2)


class TestADeployFollowedToItsEnd(PressCase):
    """The owner, 5 Dec 2026: after a deploy started, nobody heard when it finished. A deploy
    Press took is followed until Press has updated its sites; then everyone who asked and the
    approver are told, once."""

    def setUp(self):
        super().setUp()
        patcher = patch("helpdesk.copilot.people.tell_infra", return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def start(self, target="galom.tbo365.cloud", apps=("helpdesk",)):
        asked = press_tools.run(
            "deploy", target, self.one, "Teams", extra={"apps": list(apps)}
        )
        actions.decide(asked["approval"], self.senior, True)
        return frappe.get_doc(actions.ACTION, asked["approval"])

    def told(self, user):
        return [
            " ".join(sent[1])
            for sent in self.sent
            if isinstance(sent, tuple) and sent[0] == user
        ]

    def site_updates(self, status, *sites, at=None):
        # made a minute after now (after the deploy's start) unless `at` says when
        at = at or now_datetime() + timedelta(minutes=1)
        self.press.updates = [
            {
                "name": f"SU-{i}",
                "site": site,
                "status": status,
                "creation": str(at),
            }
            for i, site in enumerate(sites or ("galom.tbo365.cloud",))
        ]

    def deploy_end(self, approval):
        return frappe.db.get_value(actions.ACTION, approval.name, "deploy_end")

    def site_update_reads(self):
        """The follow's reads of its sites' updates (Copilot's look at what runs on Press before
        a start, build_line.press_busy, names no site)."""
        return [
            a
            for a in self.calls("press.api.client.get_list")
            if a["doctype"] == "Site Update" and "site" in a["filters"]
        ]

    def follow(self, **kw):
        press_tools.follow_started_deploys(**kw)

    def test_everyone_who_asked_and_the_approver_hear_it_finished_once(self):
        approval = self.start()
        self.assertEqual(
            (approval.deploy_end, approval.deploy_sites),
            ("Following", "galom.tbo365.cloud"),
        )
        (started,) = self.told(self.one)
        self.assertIn("Copilot tells you when Press has finished it.", started)
        self.site_updates("Running")
        self.follow()
        self.assertEqual(len(self.told(self.one)), 1, "nothing new while Press runs it")
        self.site_updates("Success")
        self.follow()
        approval.reload()
        self.assertEqual(approval.deploy_end, "Finished")
        self.assertTrue(approval.deploy_ended_at)
        self.assertIn(
            "Finished: Press updated galom.tbo365.cloud.", approval.execution_log
        )
        for person in (self.one, self.senior):
            self.assertIn(
                "Finished: Press updated galom.tbo365.cloud.", self.told(person)[-1]
            )
        self.follow()
        self.assertEqual(len(self.told(self.one)), 2, "told once")

    def test_asked_again_while_the_approved_deploy_runs_joins_it(self):
        # the owner, 9 Dec 2026: approved and running, asked again by another person: the
        # approver got a second card
        approval = self.start()
        cards = [s for s in self.sent if not isinstance(s, tuple)]
        again = press_tools.run(
            "deploy",
            "galom.tbo365.cloud",
            self.two,
            "Teams",
            extra={"apps": ["helpdesk"]},
        )
        self.assertTrue(again["joined"] and again["running"])
        self.assertEqual(again["approval"], approval.name)
        self.assertEqual(again["decided_by"], self.senior)
        self.assertEqual([s for s in self.sent if not isinstance(s, tuple)], cards)
        self.assertEqual(frappe.db.count(actions.ACTION, {"kind": "Press"}), 1)
        card = assistant.already_asked_card(self.two, again, "")
        self.assertRegex(
            card["lines"][1],
            rf"^{re.escape(get_fullname(self.senior))} approved it at \d\d:\d\d, "
            r"and Press is deploying it now\.$",
        )
        self.site_updates("Success")
        self.follow()
        self.assertIn(
            "Finished: Press updated galom.tbo365.cloud.", self.told(self.two)[-1]
        )

    def test_newer_code_than_the_running_deploy_took_is_not_that_deploy(self):
        approval = self.start()
        with patch(f"{__name__}.DEPLOY_INFO", with_newer_helpdesk()):
            again = press_tools.run(
                "deploy",
                "galom.tbo365.cloud",
                self.two,
                "Teams",
                extra={"apps": ["helpdesk"]},
            )
        self.assertFalse(again.get("joined"))
        self.assertNotEqual(again["approval"], approval.name)

    def test_a_running_deploy_that_finished_is_not_joined(self):
        approval = self.start()
        self.site_updates("Success")
        self.follow()
        again = press_tools.run(
            "deploy",
            "galom.tbo365.cloud",
            self.two,
            "Teams",
            extra={"apps": ["helpdesk"]},
        )
        self.assertNotEqual(again["approval"], approval.name)

    def test_people_who_joined_hear_the_end_too(self):
        asked = press_tools.run(
            "deploy",
            "galom.tbo365.cloud",
            self.one,
            "Teams",
            extra={"apps": ["helpdesk"]},
        )
        press_tools.run(
            "deploy",
            "galom.tbo365.cloud",
            self.two,
            "Teams",
            extra={"apps": ["helpdesk"]},
        )
        actions.decide(asked["approval"], self.senior, True)
        self.site_updates("Success")
        self.follow()
        self.assertIn("Finished", self.told(self.two)[-1])

    def test_a_site_press_could_not_update_is_told_in_presss_words(self):
        approval = self.start()
        self.site_updates("Recovered")
        self.follow()
        approval.reload()
        self.assertEqual(approval.deploy_end, "Failed")
        self.assertIn(
            "Press could not update galom.tbo365.cloud (Recovered)",
            self.told(self.one)[-1],
        )

    def test_a_failed_build_ends_it_at_once_with_its_link(self):
        approval = self.start()
        self.press.builds = [
            {"name": "DCB-7", "status": "Failure", "deploy_candidate": "DC-0001"}
        ]
        self.follow()
        approval.reload()
        self.assertEqual(approval.deploy_end, "Failed")
        self.assertIn(
            "https://press.example.com/app/deploy-candidate-build/DCB-7",
            self.told(self.senior)[-1],
        )

    def test_a_whole_bench_deploy_ends_when_every_site_is_updated(self):
        approval = self.start("bench-group-1")
        sites = [s["name"] for s in SITES]
        self.assertEqual(approval.deploy_sites.split("\n"), sites)
        self.site_updates("Success", *sites[:2])
        self.follow()
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, approval.name, "deploy_end"),
            "Following",
        )
        self.site_updates("Success", *sites)
        self.follow()
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, approval.name, "deploy_end"), "Finished"
        )

    def test_press_not_answering_is_asked_again_the_next_minute(self):
        approval = self.start()
        self.press.updates = PressError(502, "Bad gateway")
        self.follow()
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, approval.name, "deploy_end"),
            "Following",
        )
        self.assertEqual(len(self.told(self.one)), 1)

    def test_still_running_after_the_hours_is_told_as_not_known(self):
        approval = self.start()
        self.site_updates("Running")
        self.follow(
            now=now_datetime()
            + timedelta(hours=press_tools.DEPLOY_FOLLOW_HOURS, minutes=1)
        )
        approval.reload()
        self.assertEqual(approval.deploy_end, "Not known")
        self.assertIn(
            "Look at the bench group bench-group-1 in Press", self.told(self.one)[-1]
        )

    def test_site_updates_count_only_once_its_build_is_done_and_after_it(self):
        # an update of the site made in Press while this deploy built is not this deploy's
        # (CodeRabbit, PR #416)
        approval = self.start()
        started = get_datetime(approval.executed_at)
        build = {
            "name": "DCB-8",
            "status": "Running",
            "deploy_candidate": "DC-0001",
            "creation": str(started),
        }
        self.press.builds = [build]
        self.site_updates("Success", at=started + timedelta(minutes=1))
        self.follow()
        self.assertEqual(self.deploy_end(approval), "Following")
        self.press.builds = [
            {
                **build,
                "status": "Success",
                "build_end": str(started + timedelta(minutes=10)),
            }
        ]
        self.follow()
        self.assertEqual(
            self.deploy_end(approval), "Following", "the update made while it built"
        )
        self.press.updates.append(
            {
                "name": "SU-9",
                "site": "galom.tbo365.cloud",
                "status": "Success",
                "creation": str(started + timedelta(minutes=12)),
            }
        )
        self.follow()
        self.assertEqual(self.deploy_end(approval), "Finished")

    def test_its_own_build_is_followed_not_a_later_one_of_the_group(self):
        # CodeRabbit, PR #416: a later deploy of the group (made in Press) failed before this one
        # was looked at; this one's own build succeeded
        approval = self.start()
        self.assertEqual(approval.deploy_reference, "DC-0001")  # Press's answer
        started = get_datetime(approval.executed_at)
        self.press.builds = [
            {
                "name": "DCB-9",
                "status": "Failure",
                "deploy_candidate": "DC-0002",
                "creation": str(started + timedelta(minutes=30)),
            },
            {
                "name": "DCB-8",
                "status": "Success",
                "deploy_candidate": "DC-0001",
                "creation": str(started),
                "build_end": str(started + timedelta(minutes=10)),
            },
        ]
        self.site_updates("Success", at=started + timedelta(minutes=12))
        self.follow()
        self.assertEqual(self.deploy_end(approval), "Finished")

    def test_a_busy_groups_later_builds_never_push_its_own_out_of_the_read(self):
        # CodeRabbit, PR #416: the 20 newest builds of a busy group were read; this one's own
        # dropped out and a later deploy's result was told
        approval = self.start()
        started = get_datetime(approval.executed_at)
        self.press.builds = [
            {
                "name": "DCB-1",
                "status": "Success",
                "deploy_candidate": "DC-0001",
                "creation": str(started),
                "build_end": str(started),
            }
        ] + [
            {
                "name": f"DCB-{n}",
                "status": "Failure",
                "deploy_candidate": f"DC-{n:04}",
                "creation": str(started + timedelta(minutes=n)),
            }
            for n in range(2, 30)
        ]
        self.site_updates("Success")
        self.follow()
        self.assertEqual(self.deploy_end(approval), "Finished")

    def test_the_next_successful_build_bounds_it_however_many_builds_came_between(self):
        # CodeRabbit, PR #416: with 20 builds read, a later deploy's success past them was missed
        # and its update of the site finished this deploy
        approval = self.start()
        started = get_datetime(approval.executed_at)
        self.press.builds = (
            [
                {
                    "name": "DCB-1",
                    "status": "Success",
                    "deploy_candidate": "DC-0001",
                    "creation": str(started),
                    "build_end": str(started + timedelta(minutes=1)),
                }
            ]
            + [
                {
                    "name": f"DCB-{n}",
                    "status": "Failure",
                    "deploy_candidate": f"DC-{n:04}",
                    "creation": str(started + timedelta(minutes=n)),
                }
                for n in range(2, 30)
            ]
            + [
                {
                    "name": "DCB-40",
                    "status": "Success",
                    "deploy_candidate": "DC-0040",
                    "creation": str(started + timedelta(minutes=40)),
                    "build_end": str(started + timedelta(minutes=50)),
                }
            ]
        )
        self.site_updates("Success", at=started + timedelta(minutes=55))
        self.follow()
        self.assertEqual(
            self.deploy_end(approval), "Following", "the later deploy's update"
        )

    def test_a_start_written_down_late_never_hides_its_own_build(self):
        # CodeRabbit, PR #416: builds made over five minutes before the start was written down
        # were never read, so a built and updated deploy ended as Not known
        approval = self.start()
        started = get_datetime(approval.executed_at)
        self.press.builds = [
            {
                "name": "DCB-1",
                "status": "Success",
                "deploy_candidate": "DC-0001",
                "creation": str(started - timedelta(minutes=12)),
                "build_end": str(started - timedelta(minutes=8)),
            }
        ]
        self.site_updates("Success", at=started - timedelta(minutes=7))
        self.follow()
        self.assertEqual(self.deploy_end(approval), "Finished")

    def test_with_presss_new_deploy_flow_its_pipelines_build_is_followed(self):
        # CodeRabbit, PR #416: Press answers with a Release Pipeline. Until the pipeline's build is
        # made, an earlier deploy's failed build (made in Press) is never taken for this one's, and
        # a site's update never finishes it
        self.press.answer, self.press.builds = "RP-1", []
        approval = self.start()
        self.assertEqual(approval.deploy_reference, "RP-1")
        started = get_datetime(approval.executed_at)
        self.press.pipelines = {
            "RP-1": {
                "status": "Running",
                "creation": str(started - timedelta(seconds=5)),
            }
        }
        self.press.builds = [
            {
                "name": "DCB-6",
                "status": "Failure",
                "deploy_candidate": "DC-0000",
                "creation": str(started - timedelta(minutes=1)),
            }
        ]
        self.site_updates("Success", at=started + timedelta(minutes=12))
        self.follow()
        self.assertEqual(
            self.deploy_end(approval), "Following", "its build not made yet"
        )
        self.press.builds.append(
            {
                "name": "DCB-7",
                "status": "Success",
                "deploy_candidate": "DC-0001",
                "creation": str(started + timedelta(minutes=1)),
                "build_end": str(started + timedelta(minutes=10)),
            }
        )
        self.follow()
        self.assertEqual(self.deploy_end(approval), "Finished")

    def test_a_pipeline_that_failed_before_its_build_ends_it_with_its_link(self):
        self.press.answer, self.press.builds = "RP-2", []
        approval = self.start()
        self.press.pipelines = {
            "RP-2": {"status": "Failure", "creation": str(approval.executed_at)}
        }
        self.follow()
        self.assertEqual(self.deploy_end(approval), "Failed")
        self.assertIn(
            "https://press.example.com/app/release-pipeline/RP-2",
            self.told(self.senior)[-1],
        )

    def test_a_failed_pipeline_is_told_not_a_later_deploys_failed_build(self):
        # CodeRabbit, PR #416: this deploy's pipeline failed before building; the group's next
        # build is a later deploy's, and its failure is not this one's
        self.press.answer, self.press.builds = "RP-4", []
        approval = self.start()
        started = get_datetime(approval.executed_at)
        self.press.pipelines = {
            "RP-4": {
                "status": "Failure",
                "creation": str(started - timedelta(seconds=5)),
            }
        }
        self.press.builds = [
            {
                "name": "DCB-12",
                "status": "Failure",
                "deploy_candidate": "DC-0012",
                "creation": str(started + timedelta(minutes=3)),
            }
        ]
        self.follow()
        self.assertEqual(self.deploy_end(approval), "Failed")
        told = self.told(self.senior)[-1]
        self.assertIn("https://press.example.com/app/release-pipeline/RP-4", told)
        self.assertNotIn("DCB-12", told)

    def test_a_site_this_deploy_never_updated_is_not_decided_by_a_later_deploy(self):
        # CodeRabbit, PR #416: the only update of the site was made after the group's next build
        # ended, so it may be that deploy's: the site stays followed, never Finished on it
        approval = self.start()
        started = get_datetime(approval.executed_at)
        self.press.builds = [
            {
                "name": "DCB-1",
                "status": "Success",
                "deploy_candidate": "DC-0001",
                "creation": str(started),
                "build_end": str(started + timedelta(minutes=10)),
            },
            {
                "name": "DCB-2",
                "status": "Success",
                "deploy_candidate": "DC-0002",
                "creation": str(started + timedelta(minutes=20)),
                "build_end": str(started + timedelta(minutes=30)),
            },
        ]
        self.site_updates("Success", at=started + timedelta(minutes=35))
        self.follow()
        self.assertEqual(self.deploy_end(approval), "Following")
        # made between its build's end and the next one's: this deploy's
        self.site_updates("Success", at=started + timedelta(minutes=12))
        self.follow()
        self.assertEqual(self.deploy_end(approval), "Finished")

    def test_an_answer_copilot_cannot_tie_to_a_build_is_followed_never_guessed(self):
        # a Press that does not let Copilot read pipelines: the build made nearest the start may
        # be another deploy's, so none is taken; after the hours it is not known
        self.press.answer = "RP-3"
        self.press.pipelines = PressError(403, "Not permitted")
        approval = self.start()
        started = get_datetime(approval.executed_at)
        self.press.builds = [
            {
                "name": "DCB-5",
                "status": "Failure",
                "deploy_candidate": "DC-0000",
                "creation": str(started),
            }
        ]
        self.site_updates("Success")
        self.follow()
        self.assertEqual(self.deploy_end(approval), "Following")
        self.follow(
            now=now_datetime()
            + timedelta(hours=press_tools.DEPLOY_FOLLOW_HOURS, minutes=1)
        )
        self.assertEqual(self.deploy_end(approval), "Not known")

    def test_a_later_deploys_update_of_a_site_never_decides_this_ones(self):
        # CodeRabbit, PR #416: Press ties no update to its build; this deploy's update of the site
        # is its first after the build, and one a later deploy made after it does not count
        approval = self.start()
        started = get_datetime(approval.executed_at)
        self.press.updates = [
            {
                "name": "SU-1",
                "site": "galom.tbo365.cloud",
                "status": "Recovered",
                "creation": str(started + timedelta(minutes=1)),
            },
            {
                "name": "SU-2",
                "site": "galom.tbo365.cloud",
                "status": "Success",
                "creation": str(started + timedelta(minutes=30)),
            },
        ]
        self.follow()
        self.assertEqual(self.deploy_end(approval), "Failed")
        self.assertIn("(Recovered)", self.told(self.one)[-1])

    def test_a_built_build_without_its_end_is_followed_on(self):
        # CodeRabbit, PR #416: with no build end, an update made while it built would finish it
        approval = self.start()
        started = get_datetime(approval.executed_at)
        build = {
            "name": "DCB-1",
            "status": "Success",
            "deploy_candidate": "DC-0001",
            "creation": str(started),
        }
        self.press.builds = [build]
        self.site_updates("Success", at=started + timedelta(minutes=1))
        self.follow()
        self.assertEqual(self.deploy_end(approval), "Following")
        self.press.builds = [{**build, "build_end": str(started)}]
        self.follow()
        self.assertEqual(self.deploy_end(approval), "Finished")

    def test_its_own_update_counts_however_late_the_start_was_written(self):
        # CodeRabbit, PR #416: a worker slow to write the start down; its build ended and its site
        # was updated before that
        approval = self.start()
        started = get_datetime(approval.executed_at)
        self.press.builds = [
            {
                "name": "DCB-1",
                "status": "Success",
                "deploy_candidate": "DC-0001",
                "creation": str(started - timedelta(minutes=3)),
                "build_end": str(started - timedelta(minutes=2)),
            }
        ]
        self.site_updates("Success", at=started - timedelta(minutes=1))
        self.follow()
        self.assertEqual(self.deploy_end(approval), "Finished")

    def test_a_later_build_that_failed_never_cuts_its_own_updates_off(self):
        # a fresh-eyes review of PR #416: a later deploy's build failed (changing no site) before
        # Press updated this deploy's site; that update is still this deploy's
        approval = self.start()
        started = get_datetime(approval.executed_at)
        self.press.builds = [
            {
                "name": "DCB-1",
                "status": "Success",
                "deploy_candidate": "DC-0001",
                "creation": str(started),
                "build_end": str(started + timedelta(minutes=10)),
            },
            {
                "name": "DCB-2",
                "status": "Failure",
                "deploy_candidate": "DC-0002",
                "creation": str(started + timedelta(minutes=11)),
                "build_end": str(started + timedelta(minutes=13)),
            },
        ]
        self.site_updates("Success", at=started + timedelta(minutes=15))
        self.follow()
        self.assertEqual(self.deploy_end(approval), "Finished")

    def test_the_end_is_kept_before_anyone_is_told(self):
        # CodeRabbit, PR #416: a worker stopped after the first message must not leave the deploy
        # Following, to be told again the next minute
        approval = self.start()
        self.site_updates("Success")
        events = []

        def committed():
            events.append(self.deploy_end(approval))

        def stopped(user, reply, **links):
            events.append("told")
            raise WorkerStopped

        with patch.object(frappe.db, "commit", side_effect=committed), patch(
            "helpdesk.copilot.assistant.send", side_effect=stopped
        ), self.assertRaises(WorkerStopped):
            self.follow()
        self.assertEqual(events[: events.index("told")][-1:], ["Finished"])

    def test_the_follow_is_kept_before_anyone_is_told(self):
        # CodeRabbit, PR #416: a deploy of TBO Support's own bench restarts its workers; one
        # stopped while it tells people the deploy started still leaves the deploy followed
        events = []

        def committed():
            events.append(
                frappe.db.get_value(
                    actions.ACTION,
                    asked["approval"],
                    [
                        "status",
                        "deploy_end",
                        "executed_at",
                        "deploy_reference",
                        "deploy_sites",
                    ],
                    as_dict=True,
                )
            )

        def stopped(user, reply, **links):
            events.append("told")
            raise WorkerStopped

        asked = press_tools.run(
            "deploy",
            "galom.tbo365.cloud",
            self.one,
            "Teams",
            extra={"apps": ["helpdesk"]},
        )
        with patch.object(frappe.db, "commit", side_effect=committed), patch(
            "helpdesk.copilot.assistant.send", side_effect=stopped
        ), self.assertRaises(WorkerStopped):
            actions.decide(asked["approval"], self.senior, True)
        kept = events[: events.index("told")]
        self.assertTrue(kept, "committed before the first message")
        following = kept[-1]
        self.assertEqual(
            (following.status, following.deploy_end), (actions.EXECUTED, "Following")
        )
        self.assertTrue(following.executed_at)
        self.assertEqual(following.deploy_reference, "DC-0001")
        # the sites too: without them the follow takes it for a deploy that moves no site
        self.assertEqual(following.deploy_sites, "galom.tbo365.cloud")

    def test_every_site_is_read_however_many_the_deploy_moves(self):
        # CodeRabbit, PR #416: one read of 50 updates never finished a deploy of more sites
        approval = self.start("bench-group-1")
        sites = approval.deploy_sites.split("\n")
        self.site_updates("Success", *sites)
        with patch.object(press_tools, "UPDATE_BATCH", 2):
            self.follow()
        reads = [a["filters"]["site"][1] for a in self.site_update_reads()]
        self.assertEqual(reads, [sites[:2], sites[2:]])
        self.assertEqual(self.deploy_end(approval), "Finished")

    def test_one_sites_many_updates_never_hide_anothers(self):
        # CodeRabbit, PR #416: the batch's limit is for all its sites; one site updated again and
        # again (made in Press) must not hide the other's update
        approval = self.start("bench-group-1")
        sites = approval.deploy_sites.split("\n")
        at = now_datetime() + timedelta(minutes=1)
        self.press.updates = [
            {
                "name": f"SU-{i}",
                "site": sites[0],
                "status": "Success",
                "creation": str(at + timedelta(seconds=i)),
            }
            for i in range(12)
        ] + [
            {
                "name": f"SU-{s}",
                "site": s,
                "status": "Success",
                "creation": str(at + timedelta(minutes=1)),
            }
            for s in sites[1:]
        ]
        with patch.object(press_tools, "UPDATE_BATCH", 2):
            self.follow()
        self.assertEqual(self.deploy_end(approval), "Finished")
        alone = [
            a["filters"]["site"]
            for a in self.site_update_reads()
            if isinstance(a["filters"]["site"], str)
        ]
        self.assertEqual(alone, [sites[1]], "read alone only when the batch was cut")

    def test_a_ticket_comment_that_fails_neither_stops_the_follow_nor_tells_twice(self):
        # CodeRabbit, PR #416: the comment failed at the start (never followed) or at the end
        # (everyone told again each minute)
        ticket = make_ticket("The deploy of galom").name
        asked = press_tools.run(
            "deploy",
            "galom.tbo365.cloud",
            self.one,
            "Teams",
            extra={"apps": ["helpdesk"]},
            ticket=ticket,
        )
        no_comment = patch(
            "helpdesk.intake.add_comment",
            side_effect=frappe.ValidationError("no comment"),
        )
        with no_comment, patch("frappe.log_error") as logged:
            actions.decide(asked["approval"], self.senior, True)
            approval = frappe.get_doc(actions.ACTION, asked["approval"])
            self.assertEqual(
                (approval.status, approval.deploy_end), (actions.EXECUTED, "Following")
            )
            self.site_updates("Success")
            self.follow()
            self.follow()
        self.assertEqual(self.deploy_end(approval), "Finished")
        self.assertEqual(
            len([t for t in self.told(self.one) if "Finished" in t]), 1, "told once"
        )
        self.assertEqual(logged.call_count, 2)  # the start's comment, the end's

    def test_site_updates_are_read_from_its_builds_end_on(self):
        self.start()
        self.site_updates("Running")
        self.follow()
        (args,) = self.site_update_reads()
        self.assertEqual(
            args["filters"]["creation"], [">=", self.press.builds[0]["build_end"]]
        )

    def test_a_deploy_that_did_not_start_is_not_followed(self):
        self.press.deploying = True  # it waits for the deploy running in Press
        approval = self.start()
        self.assertFalse(approval.deploy_end)


class TestASiteByAnyOfItsDomains(PressCase):
    """The owner, 5 Dec 2026: a site's address is not its Press name, and a site may have two or
    more custom domains. Any of them finds it, and messages show the one people know."""

    def setUp(self):
        super().setUp()
        self.press.hosts = {"galom.tbo365.cloud": "erp.galom.com"}
        self.press.domains = {
            "galom.tbo365.cloud": ["erp.galom.com", "galom.example.org"],
            "demoerp.tbo365.cloud": ["demo.example.org"],
        }

    def test_the_main_domain_finds_the_site_at_once(self):
        found = press_tools.find_site("erp.galom.com")
        self.assertEqual([s["name"] for s in found], ["galom.tbo365.cloud"])
        self.assertEqual(press_tools.site_named("ERP.galom.com."), "galom.tbo365.cloud")

    def test_every_other_domain_finds_it_once_the_address_book_is_built(self):
        self.assertEqual(press_tools.find_site("galom.example.org"), [])
        self.assertIn(
            "helpdesk.copilot.press_tools.refresh_site_domains", self.enqueued
        )
        book = press_tools.refresh_site_domains()
        self.assertEqual(
            book["domains"],
            {
                "erp.galom.com": "galom.tbo365.cloud",
                "galom.example.org": "galom.tbo365.cloud",
                "demo.example.org": "demoerp.tbo365.cloud",
            },
        )
        for typed in ("galom.example.org", "https://galom.example.org/app/home"):
            self.assertEqual(
                [s["name"] for s in press_tools.find_site(typed)],
                ["galom.tbo365.cloud"],
            )
        self.assertEqual(
            press_tools.site_named("demo.example.org"), "demoerp.tbo365.cloud"
        )

    def test_an_unknown_domain_rebuilds_the_book_at_most_every_few_minutes(self):
        press_tools.refresh_site_domains()
        self.enqueued.clear()
        self.assertEqual(press_tools.find_site("new.example.org"), [])
        self.assertEqual(self.enqueued, [], "built a minute ago")

    def test_a_press_that_refuses_site_domains_keeps_the_main_ones(self):
        self.press.domains_refused = True
        book = press_tools.refresh_site_domains()
        self.assertEqual(book["domains"], {"erp.galom.com": "galom.tbo365.cloud"})

    def test_a_site_cards_url_finds_its_press_site(self):
        card = frappe.get_doc(
            {
                "doctype": "HDS Site Registry",
                "site_url": "https://portal.galom.example/",
                "press_site": "galom-test.tbo365.cloud",
            }
        )
        card.insert(ignore_permissions=True, ignore_mandatory=True)
        self.assertEqual(
            press_tools.site_named("portal.galom.example"), "galom-test.tbo365.cloud"
        )

    def test_a_deploy_asked_by_a_domain_runs_on_the_press_site_and_says_both(self):
        press_tools.refresh_site_domains()
        asked = press_tools.run(
            "deploy",
            "galom.example.org",
            self.one,
            "Teams",
            extra={"apps": ["helpdesk"]},
        )
        approval = frappe.get_doc(actions.ACTION, asked["approval"])
        args = frappe.parse_json(approval.payload)["args"]
        self.assertEqual(
            (args["name"], args["sites"]), ("bench-group-1", ["galom.tbo365.cloud"])
        )
        self.assertIn("erp.galom.com (galom.tbo365.cloud)", approval.title)
        actions.decide(approval.name, self.senior, True)
        self.press.updates = [
            {
                "name": "SU-1",
                "site": "galom.tbo365.cloud",
                "status": "Success",
                "creation": str(now_datetime() + timedelta(minutes=1)),
            }
        ]
        press_tools.follow_started_deploys()
        (ended,) = [
            " ".join(lines)
            for who, lines in [x for x in self.sent if isinstance(x, tuple)]
            if who == self.one and "Finished" in " ".join(lines)
        ]
        self.assertIn("Press updated erp.galom.com (galom.tbo365.cloud).", ended)

    def test_which_site_lists_the_domains_people_know(self):
        self.assertEqual(
            press_tools.site_choice(
                {"name": "galom.tbo365.cloud", "host_name": "erp.galom.com"}
            ),
            "erp.galom.com (galom.tbo365.cloud)",
        )
        self.assertEqual(
            press_tools.site_choice(
                {"name": "demoerp.tbo365.cloud", "host_name": None}
            ),
            "demoerp.tbo365.cloud",
        )

    def test_without_press_the_daily_rebuild_does_nothing(self):
        with patch("helpdesk.copilot.press.configured", return_value=False):
            self.assertEqual(press_tools.refresh_site_domains(), {})
        self.assertEqual(self.calls("press.api.client.get_list"), [])

    def test_a_domain_moved_to_another_site_is_not_used_until_the_book_knows(self):
        # CodeRabbit, PR #416: the book may be a day old; a backup runs without approval
        press_tools.refresh_site_domains()
        self.press.domains["galom.tbo365.cloud"].remove("galom.example.org")
        self.press.domains["demoerp.tbo365.cloud"].append("galom.example.org")
        self.assertIsNone(press_tools.site_named("galom.example.org"))
        self.assertEqual(press_tools.find_site("galom.example.org"), [])
        press_tools.refresh_site_domains()
        self.assertEqual(
            press_tools.site_named("galom.example.org"), "demoerp.tbo365.cloud"
        )

    def test_a_whole_domain_is_never_guessed_from_part_of_a_name(self):
        # CodeRabbit, PR #416: "tbo365.cloud" reads as a whole domain; it matches no site by part
        # of its name, before the book is built or after, and the book is rebuilt
        self.assertEqual(press_tools.find_site("tbo365.cloud"), [])
        self.assertIn(
            "helpdesk.copilot.press_tools.refresh_site_domains", self.enqueued
        )
        # part of a Press name is still found at once
        self.assertEqual(len(press_tools.find_site("galom.tbo365")), 1)
        press_tools.refresh_site_domains()
        self.assertEqual(press_tools.find_site("tbo365.cloud"), [])

    def test_a_domain_added_just_after_a_rebuild_is_not_guessed(self):
        # CodeRabbit, PR #416: the book was built a minute ago, then the domain was added in
        # Press; the three sites whose names contain it are not it
        press_tools.refresh_site_domains()
        self.press.domains["demoerp.tbo365.cloud"].append("tbo365.cloud")
        self.assertEqual(press_tools.find_site("tbo365.cloud"), [])
        press_tools.refresh_site_domains()
        self.assertEqual(
            [s["name"] for s in press_tools.find_site("tbo365.cloud")],
            ["demoerp.tbo365.cloud"],
        )

    def test_an_exact_miss_rebuilds_the_book_too(self):
        self.assertIsNone(press_tools.site_named("galom.example.org"))
        self.assertIn(
            "helpdesk.copilot.press_tools.refresh_site_domains", self.enqueued
        )

    def test_press_busy_part_way_keeps_the_domains_known(self):
        # CodeRabbit, PR #416: a 502 is not "this Press lists no domains"
        press_tools.refresh_site_domains()
        self.press.domain_errors = {
            "galom.tbo365.cloud": PressError(502, "Bad gateway")
        }
        book = press_tools.refresh_site_domains()
        self.assertEqual(book["domains"].get("galom.example.org"), "galom.tbo365.cloud")
        self.press.domain_errors = {}
        self.assertEqual(
            press_tools.site_named("galom.example.org"), "galom.tbo365.cloud"
        )

    def test_a_query_or_fragment_after_the_domain_is_not_part_of_it(self):
        # CodeRabbit, PR #416
        for typed in ("https://erp.galom.com?view=home", "erp.galom.com#top"):
            self.assertEqual(
                [s["name"] for s in press_tools.find_site(typed)],
                ["galom.tbo365.cloud"],
            )
            self.assertEqual(press_tools.site_named(typed), "galom.tbo365.cloud")

    def test_a_punycode_domain_is_never_guessed_from_part_of_a_name(self):
        # CodeRabbit, PR #416: portal.xn--p1ai is a whole domain (a Cyrillic top-level label)
        sites = [{"name": "portal.xn--p1ai.tbo365.cloud", "host_name": None}]
        with patch.object(press_tools, "list_sites", return_value=sites):
            self.assertEqual(press_tools.find_site("portal.xn--p1ai"), [])
            self.assertEqual(len(press_tools.find_site("portal.xn--p1ai.tbo365")), 1)

    def test_a_site_card_never_gives_back_the_site_press_said_no_to(self):
        # CodeRabbit, PR #416: the domain moved to another site in Press; galom's card still
        # names it as its Site URL, and a backup would run there without approval
        press_tools.refresh_site_domains()
        frappe.get_doc(
            {
                "doctype": "HDS Site Registry",
                "site_url": "https://galom.example.org/",
                "press_site": "galom.tbo365.cloud",
            }
        ).insert(ignore_permissions=True, ignore_mandatory=True)
        self.press.domains["galom.tbo365.cloud"].remove("galom.example.org")
        self.press.domains["demoerp.tbo365.cloud"].append("galom.example.org")
        self.assertIsNone(press_tools.site_named("galom.example.org"))

    def test_a_deploy_by_the_sites_press_name_needs_no_list_of_every_site(self):
        # CodeRabbit, PR #416: Press could not list every site this time; the site's own name
        # still finds its bench group
        with patch.object(
            press_tools, "list_sites", side_effect=PressError(502, "Bad gateway")
        ):
            self.assertEqual(
                press_tools.group_for_deploy("galom.tbo365.cloud"),
                ("bench-group-1", "galom.tbo365.cloud"),
            )

    def test_a_deploy_named_in_other_capitals_moves_presss_own_name(self):
        # a fresh-eyes review of PR #416: Press finds the site whatever the case; the deploy
        # must carry Press's spelling, or it finds no such site on the group when it runs
        self.assertEqual(
            press_tools.group_for_deploy("Galom.TBO365.cloud"),
            ("bench-group-1", "galom.tbo365.cloud"),
        )

    def test_a_domain_press_removed_stays_off_its_old_sites_card_after_a_rebuild(self):
        # CodeRabbit, PR #416: once the book was rebuilt without the domain, the card's old Site
        # URL sent it back to the site Press had taken it from
        press_tools.refresh_site_domains()
        make_site_registry(
            None,
            site_url="https://galom.example.org/",
            press_site="galom.tbo365.cloud",
            ignore_mandatory=True,
        )
        self.press.domains["galom.tbo365.cloud"].remove("galom.example.org")
        self.assertIsNone(press_tools.site_named("galom.example.org"))
        book = press_tools.refresh_site_domains()
        self.assertEqual(book["removed"], {"galom.example.org": ["galom.tbo365.cloud"]})
        self.assertIsNone(press_tools.site_named("galom.example.org"))
        press_tools.refresh_site_domains()  # kept from book to book
        self.assertIsNone(press_tools.site_named("galom.example.org"))
        # given back to the site in Press: found again, and no longer kept as removed
        self.press.domains["galom.tbo365.cloud"].append("galom.example.org")
        book = press_tools.refresh_site_domains()
        self.assertEqual(book["removed"], {})
        self.assertEqual(
            press_tools.site_named("galom.example.org"), "galom.tbo365.cloud"
        )

    def test_a_removed_domain_is_remembered_when_the_cache_is_emptied(self):
        # a fresh-eyes review of PR #416: the removals lived only in the cache, which a restart
        # empties, and the card then sent the domain back to its old site
        press_tools.refresh_site_domains()
        make_site_registry(
            None,
            site_url="https://galom.example.org/",
            press_site="galom.tbo365.cloud",
            ignore_mandatory=True,
        )
        self.press.domains["galom.tbo365.cloud"].remove("galom.example.org")
        press_tools.refresh_site_domains()
        frappe.cache().delete_value(
            press_tools.DOMAINS_KEY
        )  # a restart empties the cache
        self.assertIsNone(press_tools.site_named("galom.example.org"))
        self.assertEqual(
            press_tools.refresh_site_domains()["removed"],
            {"galom.example.org": ["galom.tbo365.cloud"]},
        )

    def test_a_press_that_could_not_list_domains_removes_none(self):
        press_tools.refresh_site_domains()
        self.press.domains_refused = True
        self.assertEqual(press_tools.refresh_site_domains()["removed"], {})

    def test_a_refused_list_keeps_who_had_a_domain_for_a_later_removal(self):
        # CodeRabbit, PR #420: a refused list dropped the site's domains from what is stored, so
        # a later list without one no longer showed who had lost it, and the card sent it there
        press_tools.refresh_site_domains()
        make_site_registry(
            None,
            site_url="https://galom.example.org/",
            press_site="galom.tbo365.cloud",
            ignore_mandatory=True,
        )
        self.press.domains_refused = True
        book = press_tools.refresh_site_domains()
        self.assertEqual(book["domains"], {"erp.galom.com": "galom.tbo365.cloud"})
        self.assertEqual(
            press_tools.domains_seen()["domains"]["galom.example.org"],
            "galom.tbo365.cloud",
        )
        self.press.domains_refused = False
        self.press.domains["galom.tbo365.cloud"].remove("galom.example.org")
        book = press_tools.refresh_site_domains()
        self.assertEqual(book["removed"], {"galom.example.org": ["galom.tbo365.cloud"]})
        self.assertIsNone(press_tools.site_named("galom.example.org"))

    def test_a_list_cut_at_its_limit_removes_none_of_the_sites_domains(self):
        # CodeRabbit, PR #420: Press gives at most the limit; a domain past it is not gone
        press_tools.refresh_site_domains()
        with patch.object(press_tools, "SITE_DOMAINS_LIMIT", 1):
            book = press_tools.refresh_site_domains()
        self.assertEqual(book["removed"], {})
        self.assertEqual(book["domains"]["galom.example.org"], "galom.tbo365.cloud")
        self.assertEqual(
            press_tools.domains_seen()["domains"]["galom.example.org"],
            "galom.tbo365.cloud",
        )

    def test_a_domain_moved_off_a_cut_list_goes_to_the_site_press_lists_it_under(self):
        # a fresh-eyes review of PR #420: a cut list kept its old domains before later sites were
        # read, so a domain moved to one of them stayed with the old site
        press_tools.refresh_site_domains()
        self.press.domains["galom.tbo365.cloud"] = ["erp.galom.com", "extra.galom.com"]
        self.press.domains["demoerp.tbo365.cloud"] = ["galom.example.org"]
        with patch.object(press_tools, "SITE_DOMAINS_LIMIT", 2):  # galom's list is cut
            book = press_tools.refresh_site_domains()
        self.assertEqual(book["domains"]["galom.example.org"], "demoerp.tbo365.cloud")
        self.assertEqual(
            book["removed"],
            {
                "demo.example.org": ["demoerp.tbo365.cloud"],
                "galom.example.org": ["galom.tbo365.cloud"],
            },
        )

    def test_a_domain_another_site_has_now_is_lost_by_one_press_did_not_list(self):
        # a fresh-eyes review of PR #420: Press lists a domain under one site only, so the site
        # that had it lost it, even when Press could not list that site this time
        press_tools.refresh_site_domains()
        self.press.domains["demoerp.tbo365.cloud"].remove("demo.example.org")
        self.press.domains["galom.tbo365.cloud"].append("demo.example.org")
        self.press.domain_errors = {
            "demoerp.tbo365.cloud": PressError(502, "Bad gateway")
        }
        book = press_tools.refresh_site_domains()
        self.assertEqual(book["domains"]["demo.example.org"], "galom.tbo365.cloud")
        self.assertEqual(
            book["removed"], {"demo.example.org": ["demoerp.tbo365.cloud"]}
        )

    def test_a_rebuild_reads_and_writes_the_database_as_it_stands_under_its_lock(self):
        # a fresh-eyes review of PR #420: a waiting job still saw the database as it was before
        # it waited, and could write the older book back
        steps = []
        read, write = press_tools.domains_seen, frappe.db.set_single_value

        def reading():
            steps.append("read")
            return read()

        def writing(*args, **kwargs):
            steps.append("write")
            return write(*args, **kwargs)

        with patch.object(
            frappe.db, "commit", side_effect=lambda: steps.append("commit")
        ):
            with patch.object(press_tools, "domains_seen", side_effect=reading):
                with patch.object(frappe.db, "set_single_value", side_effect=writing):
                    press_tools.refresh_site_domains()
        self.assertEqual(steps, ["commit", "read", "write", "commit"])

    def test_a_second_rebuild_waits_for_the_one_running(self):
        # CodeRabbit, PR #420: two rebuilds at once could write an older book over a newer one
        book = press_tools.refresh_site_domains()
        self.press.domains["galom.tbo365.cloud"].remove("galom.example.org")
        with filelock(press_tools.DOMAINS_LOCK, timeout=1):  # one is running
            with patch.object(press_tools, "DOMAINS_LOCK_WAIT_SECONDS", 0):
                # waited, and gave up: the book as it was, Press not asked
                self.assertEqual(press_tools.refresh_site_domains(), book)
        self.assertEqual(
            press_tools.refresh_site_domains()["removed"],
            {"galom.example.org": ["galom.tbo365.cloud"]},
        )

    def test_a_card_spelt_otherwise_is_still_the_site_press_said_no_to(self):
        # CodeRabbit, PR #416: the card's capitals made the rejected site look like another one
        press_tools.refresh_site_domains()
        make_site_registry(
            None,
            site_url="https://galom.example.org/",
            press_site="Galom.TBO365.cloud",
            ignore_mandatory=True,
        )
        self.press.domains["galom.tbo365.cloud"].remove("galom.example.org")
        self.assertIsNone(press_tools.site_named("galom.example.org"))

    def test_a_card_spelt_otherwise_gives_presss_spelling(self):
        # CodeRabbit, PR #416: the approval carried the card's spelling, and the deploy then
        # found no such site on the group
        make_site_registry(
            None,
            site_url="https://portal.galom.example/",
            press_site="Galom.TBO365.cloud",
            ignore_mandatory=True,
        )
        self.assertEqual(
            press_tools.site_named("portal.galom.example"), "galom.tbo365.cloud"
        )
        with patch.object(press_tools, "site_named", return_value="Galom.TBO365.cloud"):
            self.assertEqual(
                press_tools.group_for_deploy("portal.galom.example"),
                ("bench-group-1", "galom.tbo365.cloud"),
            )

    def test_the_host_comes_after_a_user_and_password(self):
        # CodeRabbit, PR #416: the text before @ is a user, not the site
        for typed in (
            "https://erp.galom.com:x@other.example/app",
            "erp.galom.com@other.example",
        ):
            self.assertEqual(press_tools.site_address(typed), "other.example")
        self.assertEqual(
            press_tools.site_address("https://erp.galom.com:8443/app"), "erp.galom.com"
        )
        self.assertIsNone(
            press_tools.site_named("https://erp.galom.com:x@other.example/app")
        )


class TestADeployAskedWhilePressDeploys(PressCase):
    """The owner, 17 Dec 2026 (in place of 9 Dec's "no card; told when it ends, with a button to
    ask again"): while Press deploys a bench group (a deploy started in Press, not through
    Copilot), a deploy asked in the chat gets its approval card all the same. Once approved, it
    waits for that deploy and starts when it ends, and the person hears both."""

    def setUp(self):
        super().setUp()
        self.press.deploying = True
        patcher = patch("helpdesk.copilot.people.tell_infra")
        patcher.start()
        self.addCleanup(patcher.stop)

    def ask(self, text="deploy helpdesk on galom", apps="helpdesk"):
        return self.say(
            text,
            {
                "intent": "press_action",
                "site": "galom",
                "press_action": "deploy",
                "apps": apps,
            },
        )

    def told(self, user):
        # the approvers' cards are names in the same list
        return [
            " ".join(s[1]) for s in self.sent if isinstance(s, tuple) and s[0] == user
        ]

    def test_the_card_goes_and_says_the_deploy_waits(self):
        (reply,) = self.ask()
        self.assertTrue(reply["title"].startswith("Asked "), reply["title"])
        self.assertEqual(
            reply["lines"][-1],
            "Press is deploying bench-group-1 now: once they approve, this deploy waits for it and starts as soon as it finishes. I will tell you when it starts and how it went. The request expires in an hour.",
        )
        (name,) = frappe.get_all(
            actions.ACTION, {"kind": "Press", "status": "Pending"}, pluck="name"
        )
        self.assertIn(
            "Press is deploying bench-group-1 now: once approved, this deploy waits for it and starts as soon as it finishes.",
            frappe.db.get_value(actions.ACTION, name, "details"),
        )
        self.assertTrue(
            [s for s in self.sent if not isinstance(s, tuple)], "an approver's card"
        )
        # nothing is followed for the person outside the request
        self.assertFalse(
            frappe.db.get_value(assistant.MESSAGE, reply["message"], "action")
        )

    def test_approved_it_waits_then_starts_and_the_person_hears_both(self):
        self.ask()
        (name,) = frappe.get_all(
            actions.ACTION, {"kind": "Press", "status": "Pending"}, pluck="name"
        )
        actions.decide(name, self.senior, True)
        self.assertEqual(self.calls("press.api.bench.deploy_and_update"), [])
        (waiting,) = self.told(self.one)
        self.assertIn(build_line.waiting_text(), waiting)
        press_tools.start_waiting_deploys()
        self.assertEqual(len(self.told(self.one)), 1, "told once while it waits")
        self.press.deploying = False
        press_tools.start_waiting_deploys()
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, name, "status"), "Executed"
        )
        self.assertEqual(len(self.calls("press.api.bench.deploy_and_update")), 1)
        started = self.told(self.one)[-1]
        self.assertIn("Waited 0 min for the other deploy to finish.", started)
        self.assertIn("Press accepted it", started)

    def test_a_button_on_an_older_deploy_finished_card_still_asks(self):
        # "Ask to deploy it", on a card sent before 17 Dec 2026
        pressed = assistant.press(
            self.one,
            "Web",
            "press_deploy",
            {"target": "galom.tbo365.cloud", "apps": ["helpdesk"]},
        )
        self.assertTrue(pressed["replies"][0]["title"].startswith("Asked "))
        self.assertEqual(
            frappe.db.count(actions.ACTION, {"kind": "Press", "status": "Pending"}), 1
        )

    def test_the_desktop_app_still_gets_a_card_that_waits(self):
        # its request_action answers with the request; it learns of this behaviour later
        asked = press_tools.run(
            "deploy",
            "galom.tbo365.cloud",
            self.one,
            "Web",
            extra={"apps": ["helpdesk"]},
        )
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, asked["approval"], "status"), "Pending"
        )


class TestTheSiteTheyNamed(PressCase):
    """The owner, 9 Dec 2026: asked for teams.teambackoffice.com, Copilot raised the card for
    teams.tbocloud.in (its Press name) and said it "assumed". The address they wrote is the one
    asked for, and the card says which Press site it is."""

    def setUp(self):
        super().setUp()
        self.press.domains = {"galom.tbo365.cloud": ["galom.example.org"]}
        press_tools.refresh_site_domains()

    def test_the_address_they_wrote_wins_over_another_reading(self):
        self.assertEqual(
            assistant.named_site(
                "galom-test.tbo365.cloud",
                "https://galom.example.org , app helpdesk- deploy",
            ),
            "galom.example.org",
        )
        # their own word, or nothing to go by ("deploy it"), keeps the reading
        self.assertEqual(
            assistant.named_site("galom", "deploy helpdesk on galom"), "galom"
        )
        self.assertEqual(
            assistant.named_site("galom.tbo365.cloud", "deploy it"),
            "galom.tbo365.cloud",
        )
        self.assertEqual(
            assistant.named_site(
                "galom.example.org", "deploy on https://galom.example.org/app"
            ),
            "galom.example.org",
        )

    def test_a_deploy_asked_by_a_domain_says_which_press_site_it_is(self):
        (reply,) = self.say(
            "https://galom.example.org , app helpdesk- deploy",
            {
                "intent": "press_action",
                "site": "galom-test.tbo365.cloud",
                "press_action": "deploy",
                "apps": "helpdesk",
            },
        )
        self.assertEqual(
            reply["lines"][0],
            "galom.example.org is the site galom.tbo365.cloud in Press (one of its domains).",
        )
        name = frappe.db.get_value(
            assistant.MESSAGE, reply["message"], "action_approval"
        )
        args = frappe.parse_json(frappe.db.get_value(actions.ACTION, name, "payload"))[
            "args"
        ]
        self.assertEqual(args["sites"], ["galom.tbo365.cloud"])

    def test_no_line_when_they_named_the_site_itself(self):
        self.assertEqual(
            assistant.alias_line("galom.tbo365.cloud", "galom.tbo365.cloud"), []
        )
        self.assertEqual(assistant.alias_line("galom", "galom.tbo365.cloud"), [])
