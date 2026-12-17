# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""A new site on Press through Copilot (Phase 45): the name, group, apps, plan and reason checked
with Press before a Senior is asked; only those five fields reach Press; after Approve, checked
again, created, followed and told. The form in Teams and the desk panel, and the desktop app's
reads."""

import time
from unittest.mock import patch

import frappe
import requests

from helpdesk.api import copilot_press as api
from helpdesk.copilot import actions, assistant, press_new_site, press_tools, teams
from helpdesk.copilot.press import PressError
from helpdesk.tests.test_copilot_press_tools import FakePress, PressCase

DOMAIN = "tbo365.cloud"
# bench-group-1 as press.api.site.get_new_site_options shows it (its newest active bench's apps)
OPTIONS = {
    "versions": [
        {"name": "Version 14", "group": None},
        {
            "name": "Version 15",
            "group": {
                "name": "bench-group-1",
                "apps": [
                    {"app": "erpnext", "app_title": "ERPNext"},
                    {"app": "frappe", "app_title": "Frappe Framework"},
                    {"app": "hrms", "app_title": "Frappe HR"},
                ],
            },
        },
    ],
    "marketplace_apps": {},
}
PLANS = [
    {"name": "Pro", "plan_title": "Pro", "price_usd": 25, "price_inr": 2000},
    {"name": "Starter", "plan_title": "Starter", "price_usd": 10, "price_inr": 800},
    # with it Press makes a private bench of its own, whatever group it is asked for
    {"name": "Own Bench", "plan_title": "Own Bench", "price_usd": 5, "price_inr": 400},
]


class NewSitePress(FakePress):
    """FakePress, with what a new site needs: Press's domain, a group's apps and plans, whether a
    name is taken, the new site itself and its New Site job."""

    def __init__(self):
        super().__init__()
        self.taken = {"galom"}
        # Press answering press.api.site.exists with 429 (its rate limit), and Press unreachable
        self.busy = False
        self.down = False

    def __call__(self, method, **args):
        if self.down:
            self.calls.append((method, args))
            raise PressError(0, "Press could not be reached: ConnectionError")
        if method == "press.api.site.get_site_plans":
            self.calls.append((method, args))
            return [
                {
                    "name": p["name"],
                    "private_bench_support": int(p["name"] == "Own Bench"),
                }
                for p in PLANS
            ]
        if method == "press.api.site.get_domain":
            self.calls.append((method, args))
            return [DOMAIN]  # frappe.db.get_value with a list of fields
        if method == "press.api.site.get_new_site_options":
            self.calls.append((method, args))
            return OPTIONS if args.get("group") == "bench-group-1" else {"versions": []}
        if method == "press.api.site.get_plans":
            self.calls.append((method, args))
            return PLANS
        if method == "press.api.site.exists":
            self.calls.append((method, args))
            if self.busy:
                raise PressError(429, "Too Many Requests")
            return args["subdomain"] in self.taken
        if method == "press.api.site.new":
            self.calls.append((method, args))
            site = args["site"]
            self.taken.add(site["name"])
            name = f"{site['name']}.{site['domain']}"
            self.jobs.append(
                {
                    "name": "NS-1",
                    "job_type": "New Site",
                    "status": "Running",
                    "site": name,
                    "group": site["group"],
                }
            )
            return {"site": name, "job": "NS-1"}
        return super().__call__(method, **args)

    def get_list(self, args):
        if args["doctype"] == "Agent Job" and (args.get("filters") or {}).get("name"):
            filters = args["filters"]
            return [
                j
                for j in self.jobs
                if j["name"] == filters["name"] and j.get("site") == filters.get("site")
            ]
        return super().get_list(args)


ASK = {
    "group": "bench-group-1",
    "apps": "hrms",
    "plan": "starter",
    "reason": "Acme's ERP, ticket 0312",
}


class NewSiteCase(PressCase):
    def setUp(self):
        super().setUp()
        self.press = NewSitePress()
        self.queued = []
        patcher = patch("helpdesk.copilot.press.call", side_effect=self.press)
        patcher.start()
        self.addCleanup(patcher.stop)

    def enqueue(self, method, **kwargs):
        # recorded first: an approved request's run queues the follow inside super().enqueue
        self.queued.append((method, kwargs))
        super().enqueue(method, **kwargs)

    def ask(self, name="acmeco", user=None, **changes):
        return press_tools.run(
            "new_site", name, user or self.one, "Web", extra={**ASK, **changes}
        )

    def approval(self, name):
        return frappe.get_doc(actions.ACTION, name)

    def told(self, user=None):
        """What `user` (the asker) heard from Copilot, newest last: each card's lines."""
        user = user or self.one
        return [s[1] for s in self.sent if isinstance(s, tuple) and s[0] == user]


class TestTheName(NewSiteCase):
    def test_press_rules_and_a_taken_name(self):
        for typed, problem in (
            ("acmeco", ""),
            ("https://acmeco.tbo365.cloud/app", ""),
            ("ACMECO", ""),  # an address is read in lower case
            ("acm", "too short"),
            ("a" * 33, "too long"),
            ("-acme", "lowercase letters, digits and hyphens"),
            ("ac_me", "lowercase letters, digits and hyphens"),
            ("acme.example.com", "Only the part before .tbo365.cloud"),
            ("galom", "galom.tbo365.cloud is taken"),
            ("", "Which name?"),
        ):
            checked = press_new_site.check_name(typed)
            self.assertEqual(checked["free"], not problem, typed)
            self.assertIn(problem, checked["problem"], typed)
        self.assertEqual(
            press_new_site.check_name("acmeco")["site"], "acmeco.tbo365.cloud"
        )
        # a name already wrong by the rules never reaches Press
        exists = [a["subdomain"] for a in self.calls("press.api.site.exists")]
        self.assertNotIn("acm", exists)

    def test_the_desktop_reads(self):
        frappe.set_user(self.one)
        self.assertEqual(
            api.check_site_name("acmeco"),
            {
                "name": "acmeco",
                "domain": DOMAIN,
                "site": "acmeco.tbo365.cloud",
                "free": True,
                "problem": "",
            },
        )
        self.assertEqual(
            api.new_site_options(),
            {"domain": DOMAIN, "groups": ["bench-group-1"]},
        )
        found = api.new_site_options("bench-group-1")
        self.assertEqual(
            [a["app"] for a in found["apps"]], ["frappe", "erpnext", "hrms"]
        )
        # cheapest first, each with its price
        self.assertEqual(
            [(p["name"], p["price"]) for p in found["plans"]],
            [
                ("Starter", "USD 10 / INR 800 a month"),
                ("Pro", "USD 25 / INR 2000 a month"),
            ],
        )
        with self.assertRaises(frappe.ValidationError) as refused:
            api.new_site_options("bench-group-9")
        self.assertIn("The bench groups: bench-group-1.", str(refused.exception))
        # with Own Bench, Press would make a private bench of its own: never offered, nor asked
        with self.assertRaises(frappe.ValidationError) as refused:
            self.ask(plan="Own Bench")
        self.assertIn("Own Bench is not a plan Press offers", str(refused.exception))

    def test_press_not_saying_which_plans_need_their_own_bench_offers_none(self):
        real = self.press.__call__

        def refuse(method, **args):
            if method == "press.api.site.get_site_plans":
                raise PressError(403, "Not permitted")
            return real(method, **args)

        with patch("helpdesk.copilot.press.call", side_effect=refuse):
            with self.assertRaises(PressError):
                press_new_site.group_plans("bench-group-1")

    def test_a_plan_press_does_not_list_for_the_group_is_never_offered(self):
        real = self.press.__call__
        listed = []

        def site_plans(method, **args):
            if method == "press.api.site.get_site_plans":
                return listed
            return real(method, **args)

        with patch("helpdesk.copilot.press.call", side_effect=site_plans):
            # Pro has no row, Own Bench needs its own bench: only Starter is offered
            listed[:] = [
                {"name": "Starter", "private_bench_support": 0},
                {"name": "Own Bench", "private_bench_support": 1},
            ]
            plans = press_new_site.group_plans("bench-group-1")
            self.assertEqual([p["name"] for p in plans], ["Starter"])
            # an empty answer offers none
            listed[:] = []
            with self.assertRaises(frappe.ValidationError) as refused:
                press_new_site.group_plans("bench-group-1")
            self.assertIn("Press offers no plan", str(refused.exception))

    def test_a_busy_press_says_try_again(self):
        # press.api.site.exists takes 10 calls a minute: the name is not called free or taken
        self.press.busy = True
        checked = press_new_site.check_name("acmeco")
        self.assertFalse(checked["free"])
        self.assertIn("Press is busy checking names", checked["problem"])


class TestTheRequest(NewSiteCase):
    def test_a_senior_is_asked_with_the_five_fields(self):
        asked = self.ask()
        approval = self.approval(asked["approval"])
        self.assertEqual(approval.title, "Create the site acmeco.tbo365.cloud")
        self.assertEqual(approval.risk, "senior")
        self.assertEqual(approval.assigned_to, self.senior)
        payload = frappe.parse_json(approval.payload)
        self.assertEqual(payload["target"], "acmeco.tbo365.cloud")
        # frappe always, then the group's order; the plan as Press names it
        self.assertEqual(
            payload["args"],
            {
                "site": {
                    "name": "acmeco",
                    "domain": DOMAIN,
                    "group": "bench-group-1",
                    "apps": ["frappe", "hrms"],
                    "plan": "Starter",
                }
            },
        )
        for line in (
            "Bench group: bench-group-1",
            "Apps: frappe, hrms",
            "Plan: Starter (USD 10 / INR 800 a month)",
            "Reason: Acme's ERP, ticket 0312",
        ):
            self.assertIn(line, approval.details)
        self.assertFalse(self.calls("press.api.site.new"))  # nothing before Approve

    def test_what_is_not_right_is_refused_before_anyone_is_asked(self):
        for changes, words in (
            ({"server": "f1"}, "not server"),
            ({"files": {"database": "x"}}, "not files"),
            ({"group": "bench-group-9"}, "not a bench group Copilot can see"),
            ({"apps": "hrms, payments"}, "payments: not an app of the bench group"),
            ({"plan": "Gold"}, "Gold is not a plan Press offers"),
            ({"reason": ""}, "Why, or for whom?"),
        ):
            with self.assertRaises(frappe.ValidationError) as refused:
                self.ask(**changes)
            self.assertIn(words, str(refused.exception), changes)
        with self.assertRaises(frappe.ValidationError) as refused:
            self.ask("galom")
        self.assertIn("galom.tbo365.cloud is taken", str(refused.exception))
        self.assertEqual(frappe.db.count(actions.ACTION, {"kind": "Press"}), 0)

    def test_the_desktop_asks_as_teams_does(self):
        # the desktop app's tbo_support_change press_action new_site: apps as a list, in JSON
        frappe.set_user(self.one)
        asked = api.request_action(
            "new_site", "acmeco", frappe.as_json({**ASK, "apps": ["hrms"]})
        )
        self.assertEqual(asked["title"], "Create the site acmeco.tbo365.cloud")
        self.assertFalse(asked["joined"])
        payload = frappe.parse_json(self.approval(asked["name"]).payload)
        self.assertEqual(payload["args"]["site"]["apps"], ["frappe", "hrms"])
        self.assertEqual(payload["args"]["site"]["plan"], "Starter")

    def test_one_site_name_one_request(self):
        first = self.ask()
        # the same site (group, apps, plan): the second asker joins it, whatever their reason
        again = self.ask(user=self.two, reason="for the demo")
        self.assertTrue(again["joined"])
        self.assertEqual(again["approval"], first["approval"])
        # another plan or other apps for the same name: refused, saying what is open
        for changes in ({"apps": "erpnext"}, {"plan": "Pro"}):
            with self.assertRaises(frappe.ValidationError) as refused:
                self.ask(user=self.two, **changes)
            self.assertIn(
                "acmeco.tbo365.cloud is already asked for by", str(refused.exception)
            )
            self.assertIn("plan Starter", str(refused.exception))
        self.assertEqual(frappe.db.count(actions.ACTION, {"kind": "Press"}), 1)

    def test_a_payload_with_more_than_the_five_fields_never_runs(self):
        approval = self.approval(self.ask()["approval"])
        payload = frappe.parse_json(approval.payload)
        payload["args"]["site"]["server"] = "f9"
        self.assertFalse(press_tools.as_copilot_asks(approval, payload))
        del payload["args"]["site"]["server"]
        self.assertTrue(press_tools.as_copilot_asks(approval, payload))
        payload["args"]["site"]["name"] = "other"
        self.assertFalse(press_tools.as_copilot_asks(approval, payload))


class TestAfterApprove(NewSiteCase):
    def test_created_followed_and_told(self):
        name = self.ask()["approval"]
        actions.decide(name, self.senior, True)
        self.assertEqual(
            self.calls("press.api.site.new"),
            [
                {
                    "site": {
                        "name": "acmeco",
                        "domain": DOMAIN,
                        "group": "bench-group-1",
                        "apps": ["frappe", "hrms"],
                        "plan": "Starter",
                    }
                }
            ],
        )
        approval = self.approval(name)
        self.assertEqual(approval.status, actions.EXECUTED)
        self.assertIn(
            "Press is creating acmeco.tbo365.cloud (job NS-1)", approval.execution_log
        )
        self.assertIn("helpdesk.copilot.press_new_site.follow", self.enqueued)
        self.assertIn("Press is creating acmeco.tbo365.cloud", self.told()[-1][0])
        # the New Site job ends well
        self.press.jobs[-1]["status"] = "Success"
        with patch("helpdesk.copilot.actions.refresh_cards") as refreshed:
            press_new_site.follow(name, "acmeco.tbo365.cloud", "NS-1")
        refreshed.assert_called_with(name)  # every copy of the card shows "ready"
        approval = self.approval(name)
        self.assertEqual(approval.status, actions.EXECUTED)
        self.assertIn("acmeco.tbo365.cloud is ready", approval.execution_log)
        last = self.told()[-1][0]
        self.assertIn("is ready: https://acmeco.tbo365.cloud", last)
        self.assertIn(
            "https://press.example.com/dashboard/sites/acmeco.tbo365.cloud", last
        )

    def test_the_job_is_looked_at_again_until_it_ends(self):
        name = self.ask()["approval"]
        actions.decide(name, self.senior, True)
        method, first = self.queued[-1]
        self.assertEqual(method, "helpdesk.copilot.press_new_site.follow")
        self.assertEqual((first["job"], first["seen"]), ("NS-1", 1))
        self.assertLess(first["timeout"], 300)  # one look a run, not the hour
        # still running: the next look is queued, nobody is told yet
        told = len(self.told())
        kwargs = {k: first[k] for k in ("approval", "site", "job", "until")}
        press_new_site.follow(**kwargs)
        method, again = self.queued[-1]
        self.assertEqual(method, "helpdesk.copilot.press_new_site.follow")
        self.assertEqual((again["job"], again["seen"]), ("NS-1", 1))
        self.assertEqual(len(self.told()), told)
        # past the hour, still running: told so, the request stays run
        press_new_site.follow(**{**kwargs, "until": time.time() - 1, "seen": 1})
        self.assertIn("is still being created after 60 minutes", self.told()[-1][0])
        self.assertEqual(self.approval(name).status, actions.EXECUTED)

    def test_a_job_press_named_is_followed_while_press_cannot_be_read(self):
        name = self.ask()["approval"]
        actions.decide(name, self.senior, True)
        _method, first = self.queued[-1]
        self.press.down = True
        queued = len(self.queued)
        kwargs = {k: first[k] for k in ("approval", "site", "job", "until", "seen")}
        # the no-job time used up, nothing read: still followed, never "no job"
        press_new_site.follow(**kwargs, quiet=press_new_site.NO_JOB_MINUTES * 60)
        self.assertEqual(len(self.queued), queued + 1)
        self.assertEqual(self.approval(name).status, actions.EXECUTED)

    def test_press_unreadable_at_the_check_after_approve_runs_nothing(self):
        name = self.ask()["approval"]
        self.press.down = True
        actions.decide(name, self.senior, True)
        approval = self.approval(name)
        self.assertEqual(approval.status, actions.FAILED)
        self.assertIn("Nothing ran: Press could not be read", approval.execution_log)

    def test_no_job_on_press_is_told_after_ten_minutes(self):
        name = self.ask()["approval"]
        actions.decide(name, self.senior, True)
        self.press.jobs = [j for j in self.press.jobs if j["name"] != "NS-1"]
        queued = len(self.queued)
        now = time.time()
        press_new_site.follow(name, "acmeco.tbo365.cloud", "", now + 3000, quiet=40)
        self.assertEqual(len(self.queued), queued + 1)  # a minute in: looked at again
        self.assertEqual(self.queued[-1][1]["quiet"], 40 + press_new_site.FOLLOW_EVERY)
        # ten minutes of looks that read Press and found no job
        press_new_site.follow(
            name,
            "acmeco.tbo365.cloud",
            "",
            now + 3000,
            quiet=press_new_site.NO_JOB_MINUTES * 60 - press_new_site.FOLLOW_EVERY,
        )
        approval = self.approval(name)
        self.assertEqual(approval.status, actions.FAILED)
        self.assertIn("Press shows no New Site job", approval.execution_log)

    def test_no_answer_from_press_after_the_request_left_is_followed(self):
        name = self.ask()["approval"]
        real = self.press.__call__

        def timeout(method, **args):
            if method == "press.api.site.new":
                raise PressError(
                    0, "Press could not be reached"
                ) from requests.ReadTimeout()
            return real(method, **args)

        with patch("helpdesk.copilot.press.call", side_effect=timeout):
            actions.decide(name, self.senior, True)
        approval = self.approval(name)
        self.assertEqual(approval.status, actions.EXECUTED)
        self.assertIn("Press did not answer in time", approval.execution_log)
        method, kwargs = self.queued[-1]
        self.assertEqual(method, "helpdesk.copilot.press_new_site.follow")
        self.assertEqual(kwargs["job"], "")  # looked for by the site

    def test_press_unreadable_after_no_answer_is_never_called_failed(self):
        name = self.ask()["approval"]
        actions.decide(name, self.senior, True)
        self.press.jobs = [j for j in self.press.jobs if j["name"] != "NS-1"]
        self.press.down = True
        queued = len(self.queued)
        now = time.time()
        # Press named no job (it did not answer in time) and can't be read: an outage adds
        # nothing to the no-job time, so it is still looked for
        with patch("helpdesk.copilot.actions.refresh_cards"):
            press_new_site.follow(name, "acmeco.tbo365.cloud", "", now + 3000)
            self.assertEqual(len(self.queued), queued + 1)
            self.assertEqual(self.queued[-1][1]["quiet"], 0)
            self.assertEqual(self.approval(name).status, actions.EXECUTED)
            # Press is back after a long outage: its first look with no job is not the end
            self.press.down = False
            press_new_site.follow(name, "acmeco.tbo365.cloud", "", now + 3000)
            self.assertEqual(len(self.queued), queued + 2)
            self.assertEqual(self.approval(name).status, actions.EXECUTED)
            # the hour is over and Press can't be read: said so, not called failed
            self.press.down = True
            press_new_site.follow(name, "acmeco.tbo365.cloud", "", now - 1)
        approval = self.approval(name)
        self.assertEqual(approval.status, actions.EXECUTED)
        self.assertIn(
            "I can't tell whether acmeco.tbo365.cloud", approval.execution_log
        )
        self.assertIn("Press could not be read", self.told()[-1][0])

    def test_a_busy_press_after_approve_leaves_the_name_to_press(self):
        name = self.ask()["approval"]
        self.press.busy = True
        actions.decide(name, self.senior, True)
        self.assertEqual(len(self.calls("press.api.site.new")), 1)
        self.assertEqual(self.approval(name).status, actions.EXECUTED)

    def test_a_request_expired_while_press_was_asked_says_it_ran(self):
        name = self.ask()["approval"]
        approval = self.approval(name)
        approval.db_set("status", "Expired")
        with patch("helpdesk.copilot.actions.refresh_cards") as refreshed:
            press_new_site.started(approval, {"job": "NS-1"}, "acmeco.tbo365.cloud")
        refreshed.assert_called_with(name)
        approval = self.approval(name)
        self.assertEqual(approval.status, actions.EXECUTED)
        self.assertIn("Press is creating acmeco.tbo365.cloud", approval.execution_log)
        self.assertIn("Press is creating acmeco.tbo365.cloud", self.told()[-1][0])
        self.assertEqual(self.queued[-1][0], "helpdesk.copilot.press_new_site.follow")

    def test_a_failed_job_is_told_and_kept(self):
        name = self.ask()["approval"]
        actions.decide(name, self.senior, True)
        self.press.jobs[-1]["status"] = "Failure"
        with patch("helpdesk.copilot.actions.refresh_cards") as refreshed:
            press_new_site.follow(name, "acmeco.tbo365.cloud", "NS-1")
        refreshed.assert_called_with(name)  # every copy of the card shows it failed
        approval = self.approval(name)
        self.assertEqual(approval.status, actions.FAILED)
        self.assertIn(
            "Press could not create acmeco.tbo365.cloud", approval.execution_log
        )

    def test_a_name_taken_since_the_card_makes_nothing(self):
        name = self.ask()["approval"]
        self.press.taken.add("acmeco")
        actions.decide(name, self.senior, True)
        self.assertFalse(self.calls("press.api.site.new"))
        approval = self.approval(name)
        self.assertEqual(approval.status, actions.FAILED)
        self.assertIn(
            "Nothing ran: acmeco.tbo365.cloud is taken", approval.execution_log
        )

    def test_press_refusing_is_told(self):
        name = self.ask()["approval"]
        real = self.press.__call__

        def refuse(method, **args):
            if method == "press.api.site.new":
                raise PressError(417, "You are not allowed to use this plan")
            return real(method, **args)

        with patch("helpdesk.copilot.press.call", side_effect=refuse):
            actions.decide(name, self.senior, True)
        approval = self.approval(name)
        self.assertEqual(approval.status, actions.FAILED)
        self.assertIn(
            "Press refused: Press 417: You are not allowed", approval.execution_log
        )


class TestTheForm(NewSiteCase):
    def press_button(self, verb, data=None, **inputs):
        return assistant.press(self.one, "Web", verb, data or {}, inputs)["replies"][-1]

    def test_teams_and_the_panel_ask_with_two_cards(self):
        first = self.say(
            "create a new site acmeco",
            {"intent": "press_action", "press_action": "new_site", "site": "acmeco"},
        )[-1]
        self.assertEqual(first["title"], "A new site on Press")
        fields = {f["id"]: f for f in first["inputs"]}
        self.assertEqual(fields["new_site_name"]["value"], "acmeco")
        self.assertEqual(
            fields["new_site_group"]["choices"], [["bench-group-1", "bench-group-1"]]
        )
        self.assertEqual(first["actions"][0]["verb"], "new_site_next")
        # a wrong name comes back on the same card, with what was typed
        again = self.press_button(
            "new_site_next", new_site_group="bench-group-1", new_site_name="galom"
        )
        self.assertIn("galom.tbo365.cloud is taken", again["lines"][0])
        self.assertEqual(
            {f["id"]: f.get("value") for f in again["inputs"]}["new_site_group"],
            "bench-group-1",
        )
        second = self.press_button(
            "new_site_next", new_site_group="bench-group-1", new_site_name="acmeco"
        )
        self.assertEqual(second["title"], "A new site: acmeco.tbo365.cloud")
        fields = {f["id"]: f for f in second["inputs"]}
        # frappe always goes in, so it is no tick
        self.assertEqual(
            fields["new_site_apps"]["choices"],
            [["ERPNext", "erpnext"], ["Frappe HR", "hrms"]],
        )
        self.assertEqual(fields["new_site_apps"]["type"], "multi")
        self.assertEqual(
            fields["new_site_plan"]["choices"][0],
            ["Starter (USD 10 / INR 800 a month)", "Starter"],
        )
        ask = second["actions"][0]
        self.assertEqual(ask["verb"], "new_site_ask")
        # no reason: the same card, saying so
        refused = self.press_button(
            "new_site_ask", ask["data"], new_site_apps="hrms", new_site_plan="Starter"
        )
        self.assertIn("Why, or for whom?", refused["lines"][0])
        done = self.press_button(
            "new_site_ask",
            ask["data"],
            new_site_apps="erpnext,hrms",
            new_site_plan="Starter",
            new_site_reason="Acme",
        )
        self.assertIn("to approve: Create the site acmeco.tbo365.cloud", done["title"])
        approval = frappe.get_last_doc(actions.ACTION)
        self.assertEqual(
            frappe.parse_json(approval.payload)["args"]["site"]["apps"],
            ["frappe", "erpnext", "hrms"],
        )

    def test_the_plan_and_apps_a_message_names_reach_card_2(self):
        first = self.say(
            "new site acmeco on starter with hrms",
            {
                "intent": "press_action",
                "press_action": "new_site",
                "site": "acmeco",
                "plan": "starter",
                "apps": ["hrms", "payments"],
            },
        )[-1]
        data = first["actions"][0]["data"]
        self.assertEqual(data, {"plan": "starter", "apps": "hrms,payments"})
        second = self.press_button(
            "new_site_next",
            data,
            new_site_group="bench-group-1",
            new_site_name="acmeco",
        )
        fields = {f["id"]: f for f in second["inputs"]}
        # Press's own plan name; only the apps the group has
        self.assertEqual(fields["new_site_plan"]["value"], "Starter")
        self.assertEqual(fields["new_site_apps"]["value"], "hrms")
        # "with all apps": every app the group offers is ticked
        second = self.press_button(
            "new_site_next",
            {"apps": "all"},
            new_site_group="bench-group-1",
            new_site_name="acmeco",
        )
        fields = {f["id"]: f for f in second["inputs"]}
        self.assertEqual(fields["new_site_apps"]["value"], "erpnext,hrms")

    def test_press_down_never_breaks_the_form(self):
        self.press.down = True
        reply = self.press_button(
            "new_site_next", new_site_group="bench-group-1", new_site_name="acmeco"
        )
        self.assertEqual(reply["tone"], "warning")
        self.assertIn("Press could not be reached", reply["lines"][0])
        reply = self.press_button(
            "new_site_ask",
            {"site_name": "acmeco", "group": "bench-group-1"},
            new_site_plan="Starter",
            new_site_reason="x",
        )
        self.assertIn("Press could not be reached", reply["lines"][0])

    def test_teams_draws_ticks_and_filled_values(self):
        card = teams.adaptive(
            assistant.card(
                "A new site",
                inputs=[
                    {
                        "id": "new_site_apps",
                        "label": "Apps",
                        "type": "multi",
                        "choices": [("ERPNext", "erpnext")],
                        "value": "erpnext",
                    },
                    {"id": "new_site_name", "label": "Name", "value": "acmeco"},
                ],
            )
        )
        apps, name = [b for b in card["body"] if b["type"].startswith("Input.")]
        self.assertEqual(
            (apps["isMultiSelect"], apps["style"], apps["value"]),
            (True, "expanded", "erpnext"),
        )
        self.assertEqual(name["value"], "acmeco")
        for field in press_new_site.INPUT_IDS.values():
            self.assertIn(field, teams.CARD_INPUTS)
