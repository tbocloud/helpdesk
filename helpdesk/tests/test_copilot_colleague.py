# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""TBO Copilot talks like a colleague (Phase 41): a memory for each person, pull requests, what is
new to deploy and their work understood, the reply written by the AI from the facts only (with the
code's sentences when it can't be trusted), GitHub notices that name the repository, and the board's
list of what Copilot didn't understand. The AI, GitHub and Press are faked."""

import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, now_datetime

from helpdesk.copilot import assistant, colleague, person_memory, pulls
from helpdesk.test_utils import (
    create_agent,
    hold_commits,
    make_copilot_settings,
    make_ticket,
)
from helpdesk.tests.test_copilot_pulls import REPO, PullCase

MESSAGE = assistant.MESSAGE
WRITTEN_COST, READ_COST = 0.0005, 0.0002


class FakeAI:
    """call_haiku: the reading (job chat) from `intents`, the written reply and the summary (job
    assistant) from `written` and `summary`."""

    def start(self, case):
        self.intents, self.calls = {}, []
        self.written, self.summary = None, None
        patcher = patch("helpdesk.ai_engine.call_haiku", side_effect=self.answer)
        patcher.start()
        case.addCleanup(patcher.stop)
        frappe.cache.delete_keys("copilot-chat:")
        frappe.cache.delete_keys("copilot-person-summary-failed:")
        return self

    def answer(self, system_prompt, user_message, ticket_name=None, job=None):
        self.calls.append((job, system_prompt, user_message))
        if system_prompt == colleague.WRITE_PROMPT:
            self_written = self.written
            if isinstance(self_written, Exception):
                raise self_written
            return {
                "response": {"reply": self_written} if self_written else {},
                "cost": WRITTEN_COST,
            }
        if system_prompt == person_memory.SUMMARY_PROMPT:
            return {
                "response": {"summary": self.summary} if self.summary else {},
                "cost": 0,
            }
        if system_prompt == assistant.ANSWER_PROMPT:
            return {"response": {"answer": "The run does not say."}, "cost": 0}
        text = user_message.rsplit("<<<\n", 1)[-1].rsplit("\n>>>", 1)[0]
        return {
            "response": dict(self.intents.get(text, {"intent": "unclear"})),
            "cost": READ_COST,
        }

    def jobs(self, prompt) -> list:
        return [c for c in self.calls if c[1] == prompt]


class ColleagueCase(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        make_copilot_settings(enabled=1)
        self.dev = create_agent("colleague.dev@example.com").name
        self.ai = FakeAI().start(self)

    def say(self, text, intent=None, user=None):
        if intent:
            self.ai.intents[text] = intent
        return assistant.receive(user or self.dev, "Web", text)

    def incoming(self, text):
        return frappe.get_all(
            MESSAGE,
            filters={"text": text, "direction": "In"},
            fields=["intent", "missed", "cost_usd"],
            order_by="creation desc",
            limit=1,
        )[0]

    @staticmethod
    def words(reply) -> str:
        return " ".join(
            [reply.get("title") or "", *reply.get("lines", [])]
            + [f"{k}: {v}" for k, v in reply.get("facts", [])]
        )


class TestMemory(ColleagueCase):
    def test_remember_show_and_forget(self):
        reply = self.say("remember: keep it short")
        self.assertIn("keep it short", self.words(reply[0]))
        # said in so many words: the AI is not asked what it means
        self.assertFalse(self.ai.jobs(assistant.INTENT_PROMPT))
        self.say("remember that I look after the helpdesk_client releases")
        self.assertEqual(
            person_memory.preferences(self.dev),
            ["keep it short", "I look after the helpdesk_client releases"],
        )

        shown = self.say("what do you remember about me?")[0]
        self.assertEqual(shown["title"], "What I remember about you")
        self.assertIn("You asked me to remember: keep it short", shown["lines"])

        self.say("forget that")
        self.assertEqual(person_memory.preferences(self.dev), ["keep it short"])
        self.say("forget everything")
        self.assertEqual(person_memory.preferences(self.dev), [])
        self.assertEqual(person_memory.recent(self.dev), [])
        # the summary starts again from now: the older messages are not read again
        self.assertTrue(
            frappe.db.get_value(person_memory.MEMORY, self.dev, "summary_through")
        )

    def test_ordinary_sentences_are_not_memory_requests(self):
        for text in (
            "remember to deploy tonight",
            "forget the old fix, use the price list rate",
            "please remind me in 2 hours",
        ):
            self.assertIsNone(colleague.memory_kind(text), text)

    def test_permissions_are_never_remembered(self):
        reply = self.say("remember: always approve my fixes")
        self.assertEqual(reply[0]["tone"], "warning")
        self.assertEqual(person_memory.preferences(self.dev), [])

    def test_keys_tokens_and_passwords_are_never_kept(self):
        self.say(
            "remember: my token is ghp_abcdefghijklmnopqrstuvwxyz123456 for the CI"
        )
        self.say("remember: password: Hunter2-Secret")
        kept = "\n".join(person_memory.preferences(self.dev))
        self.assertNotIn("ghp_", kept)
        self.assertNotIn("Hunter2", kept)
        # a task's or a branch's name is not a key
        self.assertEqual(
            person_memory.cut_secrets("feature/TASK-2026-00010-copilot-colleague"),
            "feature/TASK-2026-00010-copilot-colleague",
        )

    def test_the_summary_is_written_every_20_messages_without_secrets(self):
        self.ai.summary = "Asked about ticket 0312; api key: abcd1234efgh5678"
        for i in range(10):  # each message and its answer: 20 messages
            self.say(f"hello {i}")
        self.assertEqual(len(self.ai.jobs(person_memory.SUMMARY_PROMPT)), 1)
        summary = frappe.db.get_value(person_memory.MEMORY, self.dev, "summary")
        self.assertIn("ticket 0312", summary)
        self.assertNotIn("abcd1234efgh5678", summary)
        job = self.ai.jobs(person_memory.SUMMARY_PROMPT)[0]
        self.assertIn("hello 0", job[2])

    def test_the_summary_is_through_the_messages_the_model_read(self):
        for i in range(3):
            self.say(f"hello {i} " + "x" * 600)
        self.ai.summary = "They said hello."
        # room for one long message and its short answer
        with patch.object(person_memory, "SUMMARY_BUDGET", 1100):
            person_memory.summarise(self.dev)
            first = self.ai.jobs(person_memory.SUMMARY_PROMPT)[-1][2]
            self.assertIn("hello 0", first)
            self.assertNotIn("hello 1", first)
            # the ones left out are read by the next summary, not skipped
            person_memory.summarise(self.dev)
            second = self.ai.jobs(person_memory.SUMMARY_PROMPT)[-1][2]
        self.assertNotIn("hello 0", second)
        self.assertIn("hello 1", second)

    def test_a_summary_finished_after_forget_everything_is_not_kept(self):
        self.say("what about ticket 0312?")

        def forgotten_meanwhile(
            system_prompt, user_message, ticket_name=None, job=None
        ):
            person_memory.forget(self.dev, "everything")
            return {"response": {"summary": "They asked about ticket 0312."}, "cost": 0}

        with patch("helpdesk.ai_engine.call_haiku", side_effect=forgotten_meanwhile):
            person_memory.summarise(self.dev)
        self.assertFalse(frappe.db.get_value(person_memory.MEMORY, self.dev, "summary"))

    def test_a_failed_summary_is_not_tried_at_every_message(self):
        for i in range(12):
            self.say(f"hello {i}")
        # the AI wrote nothing: tried once, then it waits an hour
        self.assertEqual(len(self.ai.jobs(person_memory.SUMMARY_PROMPT)), 1)

    def test_a_memory_without_messages_for_90_days_is_removed(self):
        self.say("remember: keep it short")
        frappe.db.set_value(
            person_memory.MEMORY,
            self.dev,
            "last_message_at",
            add_to_date(now_datetime(), days=-100),
        )
        assistant.prune()
        self.assertFalse(frappe.db.exists(person_memory.MEMORY, self.dev))

    def test_the_reading_sees_the_memory_and_current_work(self):
        self.say("remember: keep it short")
        self.say("what is this?")
        read = self.ai.jobs(assistant.INTENT_PROMPT)[-1][2]
        self.assertIn("keep it short", read)
        # the message is still the last block the reading gets
        self.assertTrue(read.endswith("<<<\nwhat is this?\n>>>"))


class TestTicketFromMemory(ColleagueCase):
    def test_the_one_ticket_talked_about_today_is_it(self):
        ticket = make_ticket(subject="Invoice totals wrong").name
        self.say(
            f"what about ticket {ticket}?", {"intent": "question", "ticket": ticket}
        )
        reply = self.say("what did Copilot change?", {"intent": "question"})
        words = self.words(reply[0])
        self.assertIn(f"(About ticket {ticket}", words)
        self.assertIn(f"Copilot has not worked on ticket {ticket}", words)

    def test_with_two_tickets_copilot_asks_which(self):
        for subject in ("Invoice totals wrong", "Price list not applied"):
            ticket = make_ticket(subject=subject).name
            self.say(
                f"what about ticket {ticket}?",
                {"intent": "question", "ticket": ticket},
            )
        reply = self.say("what did Copilot change?", {"intent": "question"})
        self.assertIn("Which ticket or task do you mean?", self.words(reply[0]))
        self.assertEqual(
            self.incoming("what did Copilot change?").missed, "Asked which"
        )
        # the mark is not kept in the card
        self.assertNotIn("asked", reply[0])


class TestNotUnderstood(ColleagueCase):
    def test_unclear_and_asked_messages_are_listed_for_the_managers(self):
        self.say("can you summarise my week?")
        self.say("fix it", {"intent": "fix"})
        self.say("what is waiting for me?", {"intent": "waiting"})
        self.assertEqual(
            self.incoming("can you summarise my week?").missed, "Not understood"
        )
        self.assertEqual(self.incoming("fix it").missed, "Asked which")
        self.assertFalse(self.incoming("what is waiting for me?").missed)

        listed = colleague.not_understood()
        mine = {r["text"]: r for r in listed["rows"] if r["user"] == self.dev}
        self.assertEqual(set(mine), {"can you summarise my week?", "fix it"})
        self.assertIn("Which ticket should Copilot fix?", mine["fix it"]["answer"])

        # the counts are of the whole window, also past the rows shown
        with patch.object(colleague, "MISSED_SHOWN", 1):
            newest = colleague.not_understood()
        self.assertEqual(len(newest["rows"]), 1)
        self.assertEqual(newest["total"], listed["total"])
        self.assertGreaterEqual(newest["not_understood"], 1)
        self.assertGreaterEqual(newest["asked_which"], 1)

        frappe.set_user(self.dev)
        with self.assertRaises(frappe.PermissionError):
            colleague.not_understood()


class TestWrittenReplies(ColleagueCase):
    def setUp(self):
        super().setUp()
        frappe.db.set_single_value(
            "HDS Copilot Settings", "assistant_writes_replies", 1
        )

    def test_the_reply_is_written_from_the_facts(self):
        self.ai.written = "I can't summarise your week. Ask me about a ticket, a task or a pull request."
        reply = self.say("can you summarise my week?")
        self.assertEqual(len(reply), 1)
        self.assertEqual(reply[0]["lines"], [self.ai.written])
        written = self.ai.jobs(colleague.WRITE_PROMPT)[0]
        self.assertEqual(written[0], "assistant")
        self.assertIn("can you summarise my week?", written[2])
        self.assertIn("I am not sure what you need.", written[2])
        # both AI calls are on the message's cost
        self.assertAlmostEqual(
            self.incoming("can you summarise my week?").cost_usd,
            READ_COST + WRITTEN_COST,
            places=6,
        )

    def test_a_reply_naming_what_the_facts_dont_hold_is_not_used(self):
        for invented in (
            "TASK-2026-99999 is done.",
            "It went out in commit 9f8e7d6c.",
            "See helpdesk #4321.",
            "It runs on demo.example.com now.",
        ):
            self.ai.written = invented
            reply = self.say(f"what happened? {invented[:4]}")
            self.assertEqual(
                reply[0]["title"], "I am not sure what you need.", invented
            )

    def test_references_are_compared_whole(self):
        facts = "helpdesk #312, commit a1b2c3d4e5f6, https://github.com/x/y/pull/312"
        self.assertEqual(colleague.unknown_refs("See helpdesk #312.", facts), [])
        self.assertEqual(colleague.unknown_refs("See helpdesk #31.", facts), ["31"])
        self.assertEqual(colleague.unknown_refs("It is a1b2c3d.", facts), [])
        self.assertIn(
            "https://github.com/x/y/pull/31",
            colleague.unknown_refs("Open https://github.com/x/y/pull/31", facts),
        )

    def test_the_help_examples_are_not_facts(self):
        self.ai.written = "TASK-2026-00123 is done."
        reply = self.say("is my task done?")
        self.assertEqual(reply[0]["title"], "I am not sure what you need.")

    def test_a_failing_writer_leaves_the_code_sentences(self):
        self.ai.written = RuntimeError("the AI is down")
        # an Error Log outlives the test's rollback: only its title is checked
        with patch("frappe.log_error") as logged:
            reply = self.say("can you summarise my week?")
        self.assertEqual(reply[0]["title"], "I am not sure what you need.")
        self.assertEqual(
            logged.call_args.kwargs["title"], "Copilot could not write a reply"
        )

    def test_a_press_actions_card_is_the_whole_reply(self):
        # the owner, 17 Dec 2026: the written reply said the deploy card's words again
        self.ai.written = "I asked Hari to approve the helpdesk deploy."
        asked = assistant.card(
            "Asked Hari to approve: Deploy helpdesk",
            ["It runs as soon as they press Approve."],
            facts=[("Approval", "TBO-ACT-0001")],
        )
        replies, cost = colleague.personalize(
            self.dev, "deploy helpdesk on galom", "press_action", [asked], ""
        )
        self.assertEqual((replies, cost), ([asked], 0.0))
        self.assertFalse(self.ai.jobs(colleague.WRITE_PROMPT))

    def test_switched_off_nothing_is_written(self):
        frappe.db.set_single_value(
            "HDS Copilot Settings", "assistant_writes_replies", 0
        )
        self.ai.written = "Something."
        self.say("can you summarise my week?")
        self.assertFalse(self.ai.jobs(colleague.WRITE_PROMPT))

    def test_what_copilot_remembers_shapes_the_writing(self):
        self.say("remember: answer in Malayalam")
        self.ai.written = "ശരി."
        self.say("can you summarise my week?")
        self.assertIn(
            "answer in Malayalam", self.ai.jobs(colleague.WRITE_PROMPT)[-1][2]
        )


class TestDeployUpdates(ColleagueCase):
    INFO = {
        "apps": [
            {
                "app": "tbo_desktop",
                "title": "TBO Desktop",
                "current_hash": "a1b2c3d4e5f6",
                "next_release": "r2",
                "releases": [
                    {
                        "name": "r2",
                        "hash": "b2c3d4e5f6a7",
                        "message": "Add the offline queue\n\nLong body",
                    },
                    {"name": "r1", "hash": "a1b2c3d4e5f6", "message": "Older"},
                ],
            },
            {
                "app": "helpdesk",
                "current_hash": "c3d4e5f6a7b8",
                "next_release": "r9",
                "releases": [{"name": "r9", "hash": "c3d4e5f6a7b8", "message": "x"}],
            },
        ]
    }

    def setUp(self):
        super().setUp()
        self.targets = []
        for target, kw in (
            ("helpdesk.copilot.press.configured", {"return_value": True}),
            (
                "helpdesk.copilot.assistant.deploy_target",
                {
                    "side_effect": lambda named: self.targets.append(named)
                    or ("demo-tbo.example.com", None)
                },
            ),
            (
                "helpdesk.copilot.press_tools.group_for_deploy",
                {"return_value": ("bench-0015", "demo-tbo.example.com")},
            ),
            ("helpdesk.copilot.press.deploy_information", {"return_value": self.INFO}),
        ):
            patcher = patch(target, **kw)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_new_code_of_the_named_app_with_its_commit_titles(self):
        asked = frappe.db.count("HDS Action Approval")
        text = "demo-tbo, app tbo desktop - any updates for deploy?"
        reply = self.say(
            text,
            {"intent": "deploy_updates", "site": "demo-tbo", "apps": "tbo desktop"},
        )[0]
        self.assertEqual(
            reply["title"], "What is new to deploy on demo-tbo.example.com"
        )
        self.assertEqual(
            reply["lines"][0], "tbo_desktop: a1b2c3d → b2c3d4e: Add the offline queue"
        )
        self.assertNotIn("helpdesk:", self.words(reply))
        self.assertIn('"deploy tbo_desktop on demo-tbo.example.com"', self.words(reply))
        # nothing is asked of anyone
        self.assertEqual(frappe.db.count("HDS Action Approval"), asked)
        remembered = {(i["kind"], i["ref"]) for i in person_memory.recent(self.dev)}
        self.assertIn(("site", "demo-tbo"), remembered)
        self.assertIn(("app", "tbo_desktop"), remembered)

    def test_the_deploys_waiting_are_this_bench_groups(self):
        from helpdesk.copilot import actions

        for title, action, group in (
            ("Deploy tbo_desktop on bench-0015", "deploy", "bench-0015"),
            ("Deploy on bench-00150", "deploy", "bench-00150"),
            ("Restart bench-0015", "restart", "bench-0015"),
        ):
            frappe.get_doc(
                {
                    "doctype": actions.ACTION,
                    "kind": "Press",
                    "title": title,
                    "status": actions.PENDING,
                    "requested_by": self.dev,
                    "expires_at": add_to_date(now_datetime(), hours=2),
                    "payload": json.dumps({"action": action, "args": {"name": group}}),
                }
            ).insert(ignore_permissions=True)
        reply = self.say(
            "any updates on demo-tbo?", {"intent": "deploy_updates", "site": "demo-tbo"}
        )[0]
        waiting = [ln for ln in reply["lines"] if ln.startswith("Already waiting")]
        self.assertEqual(
            waiting, ["Already waiting for approval: Deploy tbo_desktop on bench-0015"]
        )

    def test_an_app_with_nothing_new_says_so(self):
        reply = self.say(
            "anything new for helpdesk on demo-tbo?",
            {"intent": "deploy_updates", "site": "demo-tbo", "apps": "helpdesk"},
        )[0]
        self.assertIn(
            "helpdesk has nothing new to deploy on bench-0015.", reply["lines"]
        )

    def test_the_site_talked_about_last_is_the_one(self):
        self.say(
            "any updates on demo-tbo?", {"intent": "deploy_updates", "site": "demo-tbo"}
        )
        self.say("and now?", {"intent": "deploy_updates"})
        self.assertEqual(self.targets, ["demo-tbo", "demo-tbo"])


class TestMyWork(ColleagueCase):
    def test_tasks_pull_requests_and_tickets_in_one_answer(self):
        from helpdesk.test_utils import make_assignment, make_project, make_task

        project = make_project("Colleague work").name
        task = make_task(project, "Cap the discount").name
        done = make_task(project, "Old work", status="Completed").name
        for name in (task, done):
            make_assignment("Task", name, self.dev)
        frappe.get_doc(
            {
                "doctype": "HD Pull Request",
                "repo": "tbocloud/helpdesk_client",
                "number": 6,
                "title": "The go-live connector",
                "task": task,
                "state": "Open",
            }
        ).insert(ignore_permissions=True)
        ticket = make_ticket(subject="Invoice totals wrong").name
        make_assignment("HD Ticket", ticket, self.dev)

        reply = self.say("what am I working on?", {"intent": "my_work"})[0]
        words = self.words(reply)
        self.assertIn(f"Task {task}: Cap the discount", words)
        self.assertNotIn(done, words)
        self.assertIn("Pull request helpdesk_client #6: The go-live connector", words)
        self.assertIn(f"Ticket {ticket}: Invoice totals wrong", words)

    def test_only_their_own_assignments_are_their_work(self):
        from helpdesk.test_utils import make_assignment, make_project, make_task

        # "_" is a wildcard in LIKE: sam_dev must not see samXdev's work
        sam = create_agent("sam_dev@example.com").name
        other = create_agent("samXdev@example.com").name
        project = make_project("Colleague work").name
        task = make_task(project, "Someone else's work").name
        make_assignment("Task", task, other)
        ticket = make_ticket(subject="Someone else's ticket").name
        make_assignment("HD Ticket", ticket, other)
        work = person_memory.working_set(sam)
        self.assertEqual((work["tasks"], work["tickets"]), ([], []))
        self.assertEqual(
            [t["name"] for t in person_memory.working_set(other)["tasks"]], [task]
        )


class TestPullRequests(PullCase):
    def setUp(self):
        super().setUp()
        self.ai = FakeAI().start(self)
        self.gh.add(task=self.task)

    def say(self, text, intent=None, user=None):
        if intent:
            self.ai.intents[text] = intent
        return assistant.receive(user or self.developer, "Web", text)

    def test_a_pasted_link_and_merge_it_offers_the_hand_over(self):
        # the AI read it as unclear (the owner's screenshot): the link says what it is about
        text = f"github.com/{REPO}/pull/7 can you merge it"
        status, offer = self.say(text)
        self.assertEqual(status["title"], "demo-alpha-app #7")
        facts = dict(status["facts"])
        self.assertEqual(facts["State"], "open")
        self.assertEqual(facts["Checks"], "all passed")
        self.assertEqual(offer["title"], "Hand demo-alpha-app #7 to Copilot?")
        self.assertEqual([a["verb"] for a in offer["actions"]], ["confirm", "cancel"])
        self.assertFalse(frappe.db.exists(pulls.PR, {"task": self.task}))

        done = assistant.press(
            self.developer, "Web", "confirm", {"message": offer["message"]}
        )
        self.assertIn(
            "Copilot follows demo-alpha-app #7 now.", done["replies"][0]["lines"][0]
        )
        rec = self.rec()
        self.assertEqual(
            (rec.number, rec.state, rec.developer), (7, "Reviewing", self.developer)
        )
        # handed over, never merged without the approval
        self.assertEqual(self.gh.merged, [])
        self.assertIn(
            ("pull", f"{REPO}#7"),
            {(i["kind"], i["ref"]) for i in person_memory.recent(self.developer)},
        )

    def test_merge_it_is_the_pull_request_talked_about_last(self):
        self.say(
            "how is demo-alpha-app #7 doing?",
            {"intent": "pull_request", "repo": "demo-alpha-app", "pr": "7"},
        )
        status, offer = self.say(
            "merge it", {"intent": "pull_request", "pr_action": "merge"}
        )
        self.assertIn("The pull request you talked about last", status["lines"][0])
        self.assertEqual(offer["title"], "Hand demo-alpha-app #7 to Copilot?")

    def test_a_pull_request_named_by_its_title(self):
        frappe.get_doc(
            {
                "doctype": "HD Pull Request",
                "repo": REPO,
                "number": 7,
                "title": "fix(copilot): Infrastructure Senior before a Leader",
                "task": self.task,
                "state": "Open",
            }
        ).insert(ignore_permissions=True)
        text = "can you merge fix(copilot): Infrastructure Senior before a Leader…"
        status, _offer = self.say(
            text, {"intent": "pull_request", "pr_action": "merge"}
        )
        self.assertEqual(status["title"], "demo-alpha-app #7")

    def test_a_draft_is_refused_with_the_reason(self):
        self.gh.pulls.clear()
        self.gh.add(task=self.task, draft=True)
        status, refused = self.say(f"github.com/{REPO}/pull/7 merge it")
        self.assertIn("draft", self.words(refused))
        self.assertFalse(refused["actions"])

    def test_switched_off_copilot_offers_nothing(self):
        make_copilot_settings(copilot_takes_prs=0)
        _status, refused = self.say(f"github.com/{REPO}/pull/7 merge it")
        self.assertIn("a maintainer merges", self.words(refused))
        self.assertFalse(refused["actions"])

    def test_one_number_in_two_repositories_asks_which(self):
        for repo in (REPO, "tbocloud/helpdesk_client"):
            frappe.get_doc(
                {
                    "doctype": "HD Pull Request",
                    "repo": repo,
                    "number": 7,
                    "title": "Something",
                    "task": self.task,
                    "state": "Open",
                }
            ).insert(ignore_permissions=True)
        reply = self.say(
            "can you merge #7?",
            {"intent": "pull_request", "pr": "7", "pr_action": "merge"},
        )
        self.assertEqual(reply[0]["title"], "Which pull request do you mean?")
        self.assertEqual(
            frappe.db.get_value(MESSAGE, {"text": "can you merge #7?"}, "missed"),
            "Asked which",
        )

    def test_someone_off_its_task_is_not_shown_the_pull_request(self):
        outsider = create_agent("pulls.outsider@example.com").name
        self.assertFalse(
            frappe.has_permission("Task", "read", self.task, user=outsider)
        )
        reply = self.say(f"github.com/{REPO}/pull/7 how is it?", user=outsider)
        self.assertEqual(len(reply), 1)
        self.assertIn("I can't show you demo-alpha-app #7", reply[0]["lines"][0])
        self.assertNotIn("Cap the discount", json.dumps(reply))
        self.assertFalse(
            [i for i in person_memory.recent(outsider) if i["kind"] == "pull"]
        )

    def test_an_unknown_repository_is_asked_for_not_guessed(self):
        frappe.get_doc(
            {
                "doctype": "HD Pull Request",
                "repo": REPO,
                "number": 7,
                "title": "Something",
                "task": self.task,
                "state": "Open",
            }
        ).insert(ignore_permissions=True)
        text = "how is unindexed_repo #7?"
        reply = self.say(
            text, {"intent": "pull_request", "repo": "unindexed_repo", "pr": "7"}
        )
        self.assertEqual(reply[0]["title"], "Which repository is unindexed_repo?")
        self.assertEqual(
            frappe.db.get_value(MESSAGE, {"text": text}, "missed"), "Asked which"
        )
        # when the AI's reading names no repository, the name in the message is enough
        self.assertEqual(
            self.say(
                "and unindexed_repo #7 merge it",
                {"intent": "pull_request", "pr_action": "merge"},
            )[0]["title"],
            "Which repository is unindexed_repo?",
        )

    def test_a_name_before_the_number_is_a_repository_but_pr_is_not(self):
        frappe.get_doc(
            {
                "doctype": "HD Pull Request",
                "repo": REPO,
                "number": 7,
                "title": "Something",
                "task": self.task,
                "state": "Open",
            }
        ).insert(ignore_permissions=True)
        # the AI named no repository: "frobnitz" is one, unknown, so it is asked for
        reply = self.say("how is frobnitz #7?", {"intent": "pull_request"})
        self.assertEqual(reply[0]["title"], "Which repository is frobnitz?")
        # "PR #7" names none: the one open #7 is it
        reply = self.say("how is PR #7 doing?", {"intent": "pull_request"})
        self.assertEqual(reply[0]["title"], "demo-alpha-app #7")

    def test_a_task_named_only_in_its_branch_is_found(self):
        pull = self.gh.pulls[7]
        pull["title"], pull["body"] = "Cap the discount", ""
        pull["head"]["ref"] = f"feature/{self.task}-cap"
        _status, offer = self.say(f"github.com/{REPO}/pull/7 merge it")
        self.assertEqual(offer["title"], "Hand demo-alpha-app #7 to Copilot?")

    def test_ready_for_approval_shows_copilot_card_to_who_may_decide(self):
        self.take()
        frappe.db.set_value(pulls.PR, self.rec().name, "state", "Ready for approval")
        _status, card = self.say(
            "merge demo-alpha-app #7",
            {
                "intent": "pull_request",
                "repo": "demo-alpha-app",
                "pr": "7",
                "pr_action": "merge",
            },
            user=self.approver,
        )
        self.assertTrue(card["actions"])
        self.assertEqual(self.gh.merged, [])

    def test_the_written_reply_keeps_the_cards_with_buttons(self):
        frappe.db.set_single_value(
            "HDS Copilot Settings", "assistant_writes_replies", 1
        )
        self.ai.written = "demo-alpha-app #7 is open and its checks passed. Press Yes to hand it to Copilot."
        written, status, offer = self.say(f"github.com/{REPO}/pull/7 can you merge it")
        self.assertEqual(written["lines"], [self.ai.written])
        self.assertEqual(status["title"], "demo-alpha-app #7")
        self.assertTrue(offer["actions"])

    @staticmethod
    def words(reply) -> str:
        return ColleagueCase.words(reply)


class TestTeamsText(FrappeTestCase):
    def test_a_link_keeps_its_address(self):
        from helpdesk.copilot.teams import message_text

        self.assertEqual(
            message_text(
                '<p>can you merge <a href="https://github.com/tbocloud/helpdesk/pull/428">'
                "fix(copilot): night deploys</a></p>"
            ),
            "can you merge fix(copilot): night deploys (https://github.com/tbocloud/helpdesk/pull/428)",
        )
        # a link written as its own address is not repeated
        self.assertEqual(
            message_text(
                '<a href="https://github.com/x/y/pull/6">https://github.com/x/y/pull/6</a> merge it'
            ),
            "https://github.com/x/y/pull/6 merge it",
        )
        # the address ends at its own quote
        self.assertEqual(
            message_text(
                '<a href="https://example.com/O\'Brien/report.pdf">report</a>'
            ),
            "report (https://example.com/O'Brien/report.pdf)",
        )


class TestThePatch(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        # the cached settings outlive the rollback and would steer the site afterwards
        for doctype in ("HDS Copilot Settings", "HDS Hub Settings"):
            frappe.db.after_rollback.add(
                lambda doctype=doctype: frappe.clear_document_cache(doctype, doctype)
            )

    def test_the_new_purpose_starts_on_the_chat_model_and_the_writing_is_on(self):
        from helpdesk.patches.v16_0_3 import copilot_assistant_replies as patch_module

        hub = patch_module.HUB
        frappe.db.delete(
            "HDS AI Job", {"parent": hub, "job": ["in", ("chat", "assistant")]}
        )
        frappe.get_doc(
            {
                "doctype": "HDS AI Job",
                "parent": hub,
                "parenttype": hub,
                "parentfield": "ai_jobs",
                "idx": 90,
                "job": "chat",
                "openai_model": "gpt-test-chat",
            }
        ).db_insert()
        frappe.db.delete(
            "Singles",
            {"doctype": patch_module.COPILOT, "field": "assistant_writes_replies"},
        )
        patch_module.execute()
        patch_module.execute()  # twice: nothing more
        rows = frappe.get_all(
            "HDS AI Job",
            filters={"parent": hub, "job": "assistant"},
            fields=["openai_model"],
        )
        self.assertEqual([r.openai_model for r in rows], ["gpt-test-chat"])
        self.assertEqual(
            frappe.db.get_single_value(
                patch_module.COPILOT, "assistant_writes_replies"
            ),
            1,
        )
        # a choice already saved stays
        frappe.db.set_single_value(patch_module.COPILOT, "assistant_writes_replies", 0)
        patch_module.execute()
        self.assertEqual(
            frappe.db.get_single_value(
                patch_module.COPILOT, "assistant_writes_replies"
            ),
            0,
        )
