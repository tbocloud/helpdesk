# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""A site's newest offsite backup to download, and Press jobs followed to their end (the owner,
4 Dec 2026): who gets the Download button, what the button checks, the site config never given,
a backup followed until it ends, and "what is the status?" answering the job."""

from unittest.mock import patch

import frappe
from frappe.utils import add_to_date, now_datetime

from helpdesk.api import copilot_press as api
from helpdesk.copilot import actions, assistant, press_downloads
from helpdesk.test_utils import create_agent
from helpdesk.tests.test_copilot_press_tools import FakePress, PressCase

SITE = "galom.tbo365.cloud"


class FakeClock:
    """time.monotonic and time.sleep for a watch that would take half an hour."""

    def __init__(self):
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float):
        self.now += seconds


# galom's backups as press.api.site.backups lists them, newest first: one kept only on the server
# (a backup taken through Press's API), then an offsite one with files, then an older offsite one
BACKUPS = [
    {
        "name": "SB-ONSITE",
        "creation": "2026-12-04 12:19:00",
        "offsite": 0,
        "status": "Success",
        "with_files": 0,
        "database_size": 90_000_000,
        "remote_database_file": None,
    },
    {
        "name": "SB-OFFSITE",
        "creation": "2026-12-04 03:00:00",
        "offsite": 1,
        "status": "Success",
        "with_files": 1,
        "database_size": 88_080_384,
        "public_size": 1_048_576,
        "private_size": 2_097_152,
        "remote_database_file": "RF-DB",
        "remote_public_file": "RF-PUB",
        "remote_private_file": "RF-PRIV",
        "remote_config_file": "RF-CONF",
    },
    {
        "name": "SB-OFFSITE-OLD",
        "creation": "2026-12-03 03:00:00",
        "offsite": 1,
        "status": "Success",
        "with_files": 0,
        "database_size": 87_000_000,
        "remote_database_file": "RF-DB-OLD",
    },
]


class DownloadPress(FakePress):
    """Press with backups, their signed links and one job's read."""

    def __init__(self):
        super().__init__()
        self.backups = {SITE: [dict(b) for b in BACKUPS]}

    def __call__(self, method, **args):
        if method == "press.api.site.backups":
            self.calls.append((method, args))
            return self.backups.get(args["name"], [])
        if method == "press.api.site.get_backup_link":
            self.calls.append((method, args))
            return (
                f"https://backups.example/{args['backup']}/{args['file']}"
                "?X-Amz-Expires=3600&X-Amz-Signature=abc"
            )
        if method == "press.api.site.job":
            self.calls.append((method, args))
            found = [j for j in self.jobs if j["name"] == args["job"]]
            return dict(found[0]) if found else {}
        return super().__call__(method, **args)


class DownloadCase(PressCase):
    def setUp(self):
        super().setUp()
        self.press = DownloadPress()
        patcher = patch("helpdesk.copilot.press.call", side_effect=self.press)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.queued = []
        # an agent who is neither Infrastructure nor a Leader
        self.helper = create_agent("press.helper@example.com").name
        frappe.cache().delete_value(press_downloads.LAST_JOB_KEY + self.one)
        self.addCleanup(
            frappe.cache().delete_value, press_downloads.LAST_JOB_KEY + self.one
        )

    def enqueue(self, method, **kwargs):
        self.queued.append((method, kwargs))
        super().enqueue(method, **kwargs)

    def press_button(self, user, backup="SB-OFFSITE", file="database", site=SITE):
        frappe.set_user(user)
        frappe.local.response = frappe._dict()
        api.download_backup(site, backup, file)
        frappe.set_user("Administrator")
        return frappe.local.response

    def links(self, card):
        return [url for _label, url in card.get("links") or []] or [
            link.get("url")
            for link in card.get("links") or []
            if isinstance(link, dict)
        ]


class TestTheDownloadCard(DownloadCase):
    def test_an_infrastructure_person_gets_a_button_for_the_newest_offsite_backup(self):
        got = press_downloads.request(SITE, None, self.one, "Teams")
        card = got["card"]
        self.assertEqual(card["title"], f"{SITE}: database backup")
        self.assertIn("The newest offsite backup, taken 4 Dec, 03:00.", card["lines"])
        # the button goes to TBO Support for the offsite backup, never the newer onsite one
        flat = frappe.as_json(card)
        self.assertIn("helpdesk.api.copilot_press.download_backup", flat)
        self.assertIn("backup=SB-OFFSITE", flat)
        self.assertNotIn("SB-ONSITE", flat)
        # no signed link in the chat, and Press was not asked for one
        self.assertNotIn("backups.example", flat)
        self.assertEqual(self.calls("press.api.site.get_backup_link"), [])
        self.assertIn(["Backup", "SB-OFFSITE"], card["facts"])
        self.assertIn(["Database", "84.0 MB"], card["facts"])

    def test_files_only_when_asked_and_the_site_config_never(self):
        got = press_downloads.request(SITE, "database, files", self.one, "Teams")
        flat = frappe.as_json(got["card"])
        for file in ("database", "public", "private"):
            self.assertIn(f"file={file}", flat)
        for asked in ("config", "site config", ["database", "site_config.json"]):
            with self.assertRaises(frappe.ValidationError) as caught:
                press_downloads.request(SITE, asked, self.one, "Teams")
            self.assertIn("never gives a site's config", str(caught.exception))

    def test_no_offsite_backup_is_said_plainly(self):
        self.press.backups[SITE] = [BACKUPS[0]]
        with self.assertRaises(frappe.ValidationError) as caught:
            press_downloads.request(SITE, None, self.one, "Teams")
        self.assertIn(
            f"{SITE} has no offsite backup in Press yet", str(caught.exception)
        )

    def test_someone_else_asks_and_gets_the_button_after_approval(self):
        before = len(self.sent)
        got = press_downloads.request(SITE, None, self.helper, "Teams")
        self.assertNotIn("card", got)
        approval = frappe.get_doc(actions.ACTION, got["approval"])
        self.assertEqual(approval.title, f"Download the database of {SITE}")
        self.assertEqual(approval.risk, "normal")
        self.assertIn(approval.assigned_to, (self.one, self.two))
        self.assertIn("Never the site config.", approval.details)
        self.assertEqual(len(self.sent), before + 1)  # the approver's card
        actions.decide(approval.name, approval.assigned_to, True)
        approval.reload()
        self.assertEqual(approval.status, "Executed")
        (to_helper,) = [
            s for s in self.sent if isinstance(s, tuple) and s[0] == self.helper
        ]
        self.assertIn("The newest offsite backup, taken 4 Dec, 03:00.", to_helper[1])

    def test_a_card_that_could_not_be_given_leaves_no_executed_approval(self):
        def refuse(user, reply, **links):
            if user == self.helper:
                raise RuntimeError("the chat could not be stored")
            self.sent.append((user, reply["lines"]))

        got = press_downloads.request(SITE, None, self.helper, "Teams")
        title = f"Copilot could not send the download of {got['approval']}"
        self.addCleanup(frappe.db.delete, "Error Log", {"method": title})
        approval = frappe.get_doc(actions.ACTION, got["approval"])
        with patch("helpdesk.copilot.assistant.send", side_effect=refuse):
            actions.decide(approval.name, approval.assigned_to, True)
        approval.reload()
        self.assertEqual(approval.status, "Failed")
        self.assertIn("could not be given", approval.execution_log)
        self.assertNotIn("Download button sent", approval.execution_log)
        self.assertTrue(frappe.db.exists("Error Log", {"method": title}))
        # no grant: the button refuses until someone approves again
        self.assertFalse(press_downloads.granted(self.helper, SITE, "database"))

    def test_a_payload_not_as_asked_runs_nothing(self):
        got = press_downloads.request(SITE, None, self.helper, "Teams")
        frappe.db.set_value(
            actions.ACTION,
            got["approval"],
            "payload",
            frappe.as_json(
                {
                    "action": press_downloads.ACTION,
                    "method": press_downloads.METHOD,
                    "args": {"name": SITE, "files": ["config"]},
                    "target": SITE,
                }
            ),
        )
        approval = frappe.get_doc(actions.ACTION, got["approval"])
        actions.decide(approval.name, approval.assigned_to, True)
        self.assertEqual(
            frappe.db.get_value(actions.ACTION, got["approval"], "status"), "Failed"
        )


class TestTheDownloadButton(DownloadCase):
    def test_it_makes_a_fresh_link_for_someone_allowed_and_logs_it(self):
        before = frappe.db.count(
            "HDS Copilot Call Log", {"tool": "press_download_link"}
        )
        frappe.local.flags.commit = False
        self.addCleanup(setattr, frappe.local.flags, "commit", False)
        response = self.press_button(self.one)
        # the button is a GET: Frappe keeps its Call Log row only when told to commit
        self.assertTrue(frappe.local.flags.commit)
        self.assertEqual(response["type"], "redirect")
        self.assertEqual(
            response["location"],
            "https://backups.example/SB-OFFSITE/database?X-Amz-Expires=3600&X-Amz-Signature=abc",
        )
        self.assertEqual(
            self.calls("press.api.site.get_backup_link"),
            [{"name": SITE, "backup": "SB-OFFSITE", "file": "database"}],
        )
        self.assertEqual(
            frappe.db.count("HDS Copilot Call Log", {"tool": "press_download_link"}),
            before + 1,
        )

    def test_it_refuses_someone_not_allowed_until_an_approver_lets_them(self):
        with self.assertRaises(frappe.PermissionError):
            self.press_button(self.helper)
        frappe.set_user("Administrator")
        got = press_downloads.request(SITE, None, self.helper, "Teams")
        approver = frappe.db.get_value(actions.ACTION, got["approval"], "assigned_to")
        actions.decide(got["approval"], approver, True)
        self.assertEqual(self.press_button(self.helper)["type"], "redirect")
        # approved for the database only: the private files stay closed
        with self.assertRaises(frappe.PermissionError):
            self.press_button(self.helper, file="private")
        frappe.set_user("Administrator")
        # the approval lets them for a day, then no longer
        frappe.db.set_value(
            actions.ACTION,
            got["approval"],
            "executed_at",
            add_to_date(now_datetime(), hours=-(press_downloads.GRANT_HOURS + 1)),
        )
        with self.assertRaises(frappe.PermissionError):
            self.press_button(self.helper)
        frappe.set_user("Administrator")

    def test_it_gives_only_offsite_backups_of_that_site_and_never_the_config(self):
        for backup, file in (
            ("SB-ONSITE", "database"),  # kept only on the server
            ("SB-ELSEWHERE", "database"),  # not one of this site's backups
            ("SB-OFFSITE-OLD", "public"),  # taken without files
        ):
            with self.assertRaises(frappe.ValidationError):
                self.press_button(self.one, backup=backup, file=file)
            frappe.set_user("Administrator")
        with self.assertRaises(frappe.PermissionError) as caught:
            self.press_button(self.one, file="config")
        frappe.set_user("Administrator")
        self.assertIn("never gives a site's config", str(caught.exception))
        self.assertEqual(self.calls("press.api.site.get_backup_link"), [])

    def test_someone_not_signed_in_signs_in_and_comes_back(self):
        response = self.press_button("Guest")
        self.assertEqual(response["type"], "redirect")
        self.assertTrue(response["location"].startswith("/login?redirect-to="))
        self.assertIn("download_backup", response["location"])
        self.assertEqual(self.calls("press.api.site.get_backup_link"), [])


class TestInChat(DownloadCase):
    def ask(self, user, text, intent):
        self.intents[text] = intent
        return assistant.receive(user, "Web", text)

    def test_the_latest_db_in_chat_gets_the_card(self):
        (reply,) = self.ask(
            self.one,
            "i want latest db of galom",
            {"intent": "press_download", "site": "galom", "files": ""},
        )
        self.assertEqual(reply["title"], f"{SITE}: database backup")
        self.assertIn("backup=SB-OFFSITE", frappe.as_json(reply))

    def test_someone_else_in_chat_is_told_who_decides(self):
        (reply,) = self.ask(
            self.helper,
            "download the db of galom",
            {"intent": "press_download", "site": "galom", "files": ""},
        )
        self.assertTrue(reply["title"].startswith("Asked "))
        self.assertIn(f"Download the database of {SITE}", reply["title"])
        self.assertNotIn(
            "helpdesk.api.copilot_press.download_backup", frappe.as_json(reply)
        )

    def test_a_long_backup_is_followed_and_told_when_it_ends(self):
        self.press.jobs.insert(
            0,
            {
                "name": "48299",
                "job_type": "Backup Site",
                "status": "Running",
                "creation": "2026-12-04 12:19:00",
                "site": SITE,
                "group": "bench-group-1",
            },
        )
        with patch("helpdesk.copilot.press_tools.FOLLOW_SECONDS", 0):
            (reply,) = self.ask(
                self.one,
                "take a backup of galom",
                {"intent": "press_backup", "site": "galom"},
            )
        self.assertIn("job 48299 running", reply["lines"][0])
        self.assertIn("I will tell you when it ends.", reply["lines"][0])
        ((method, kwargs),) = [
            q for q in self.queued if q[0].endswith("tell_when_done")
        ]
        self.assertEqual(
            kwargs | {"enqueue_after_commit": True},
            {
                "queue": "long",
                "timeout": press_downloads.FOLLOW_TIMEOUT,
                "user": self.one,
                "job": "48299",
                "site": SITE,
                "job_type": "Backup",
                "enqueue_after_commit": True,
            },
        )
        # the job ends a minute later; the background follow tells the person
        self.press.jobs[0].update(status="Success", duration="0:01:20")
        with patch("helpdesk.copilot.press_downloads.time.sleep"):
            press_downloads.tell_when_done(self.one, "48299", SITE, "Backup")
        self.assertEqual(
            self.sent[-1],
            (self.one, [f"Backup of {SITE} finished: job 48299 success (0:01:20)."]),
        )

    def test_a_job_still_running_after_the_follow_says_so(self):
        self.press.jobs.insert(
            0,
            {
                "name": "48300",
                "job_type": "Backup Site",
                "status": "Running",
                "site": SITE,
            },
        )
        # a clock of its own: each wait moves it, and each answer of Press takes 5 seconds
        clock = FakeClock()
        answer = self.press.__call__

        def slow_press(method, **args):
            clock.sleep(5)
            return answer(method, **args)

        with patch("helpdesk.copilot.press.call", side_effect=slow_press), patch(
            "helpdesk.copilot.press_downloads.time.monotonic", clock.monotonic
        ), patch("helpdesk.copilot.press_downloads.time.sleep", clock.sleep):
            press_downloads.tell_when_done(self.one, "48300", SITE, "Backup")
        self.assertIn(
            "is still running after 30 minutes (job 48300)", self.sent[-1][1][0]
        )
        # the 30 minutes hold, Press's own time counted (CodeRabbit, PR #412)
        self.assertLessEqual(clock.now, press_downloads.FOLLOW_SECONDS)
        self.assertGreater(clock.now, press_downloads.FOLLOW_SECONDS - 60)

    def test_the_job_told_about_in_the_background_is_the_one_asked_about_next(self):
        self.ask(self.one, "status of job 48213", {"intent": "press_job", "job": ""})
        self.press.jobs.insert(
            0,
            {
                "name": "48299",
                "job_type": "Backup Site",
                "status": "Success",
                "site": SITE,
            },
        )
        press_downloads.tell_when_done(self.one, "48299", SITE, "Backup")
        (again,) = self.ask(self.one, "is it done?", {"intent": "press_job", "job": ""})
        self.assertEqual(again["title"], "Backup Site job 48299: Success")

    def test_what_is_the_status_answers_the_job_not_the_site(self):
        # the owner's own message: Copilot's line pasted back with a question, read as a status ask
        text = "backup on demoerp.tbo365.cloud: job 48213 pending - what is the status?"
        (reply,) = self.ask(
            self.one, text, {"intent": "press_status", "site": "demoerp.tbo365.cloud"}
        )
        self.assertEqual(reply["title"], "Backup Site job 48213: Success")
        self.assertIn(["Duration", "0:00:41"], reply["facts"])
        # the follow outlives the whole watch (the long queue's own 1500 s would end it first)
        self.assertGreater(
            press_downloads.FOLLOW_TIMEOUT, press_downloads.FOLLOW_SECONDS
        )
        # the job asked about by name is the one "is it done?" means next
        (again,) = self.ask(self.one, "is it done?", {"intent": "press_job", "job": ""})
        self.assertEqual(again["title"], "Backup Site job 48213: Success")

    def test_status_without_a_job_name_is_the_last_job_copilot_told_about(self):
        press_downloads.remember_job(
            self.one, {"name": "48214", "job_type": "Bench Restart"}, "bench-0020"
        )
        (reply,) = self.ask(self.one, "is it done?", {"intent": "press_job", "job": ""})
        self.assertEqual(reply["title"], "Bench Restart job 48214: Success")
        (unknown,) = self.ask(
            self.two, "status of job zzzzzz9", {"intent": "press_job", "job": ""}
        )
        self.assertIn("Press has no job zzzzzz9", " ".join(unknown["lines"]))
