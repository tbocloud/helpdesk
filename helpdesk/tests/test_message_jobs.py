"""Phase 36.1: message jobs on their own queue, each event worked once, and nothing left behind
(docs/messages.md, "Phase 36")."""

import json
import os
from unittest.mock import patch

import frappe
from frappe.utils import add_to_date, now_datetime

from helpdesk import chat_messages, chatwoot_bridge, hooks
from helpdesk.test_utils import (
    SHAPED,
    TEST_CHANNEL_SOURCE,
    enable_chatwoot_bridge,
    get_chat_conversation,
    make_agent,
    make_chat_conversation,
    make_chatwoot_payload,
    make_team,
    make_ticket,
)
from helpdesk.tests.test_chat_messages import (
    DOWNLOAD,
    FakeDownload,
    MessagesCase,
    TicketsCase,
    kept,
)
from helpdesk.tests.test_chatwoot_bridge import AI_CONFIGURED, ChatwootCase

# a customer's file on Meta's servers (Messenger, Instagram: chat_messages.may_fetch)
META_CDN = "https://cdn.fbsbx.com/v/t59"

EVENT = "HD Chatwoot Event"
QUEUES = "helpdesk.chat_messages.get_queues_timeout"
IN_RQ = "helpdesk.chatwoot_bridge.is_job_enqueued"
QUEUE_EVENT = "helpdesk.chatwoot_bridge.queue_event"
HANDLE = "handle"
WITHOUT_MESSAGES = {"short": 300, "default": 300, "long": 1500}
WITH_MESSAGES = {**WITHOUT_MESSAGES, "messages": 600}


def make_event(
    conversation_id: int,
    status: str = "Queued",
    minutes_ago: float = 15,
    tries: int = 1,
    idle_minutes: float | None = None,
) -> str:
    """An HD Chatwoot Event (a conversation_created delivery) made `minutes_ago`, last changed
    `idle_minutes` ago (by default when it was made)."""
    name = f"conversation_created:{conversation_id}:{frappe.generate_hash(length=10)}"
    payload = make_chatwoot_payload(
        "conversation_created", conversation_id=conversation_id
    )
    frappe.get_doc(
        {
            "doctype": EVENT,
            "event_key": name,
            "event": "conversation_created",
            "source": TEST_CHANNEL_SOURCE,
            "conversation_id": conversation_id,
            "status": status,
            "tries": tries,
            # the test channel's delivery (test_utils.use_test_channel)
            "payload": json.dumps({SHAPED: payload}),
        }
    ).insert(ignore_permissions=True)
    now = now_datetime()
    idle = minutes_ago if idle_minutes is None else idle_minutes
    frappe.db.set_value(
        EVENT,
        name,
        {
            "creation": add_to_date(now, minutes=-minutes_ago),
            "modified": add_to_date(now, minutes=-idle),
        },
        update_modified=False,
    )
    return name


def queued_jobs(enqueue) -> dict:
    """{method: queue} of every frappe.enqueue call a wrapping mock saw."""
    return {
        (call.args[0] if call.args else call.kwargs.get("method")): call.kwargs.get(
            "queue"
        )
        for call in enqueue.call_args_list
    }


def event(name: str) -> dict:
    return frappe.db.get_value(EVENT, name, ["status", "tries", "error"], as_dict=True)


class TestTheMessagesQueue(ChatwootCase):
    def test_short_while_the_server_runs_no_messages_workers(self):
        with patch(QUEUES, return_value=WITHOUT_MESSAGES):
            self.assertEqual(chat_messages.job_queue(), "short")

    def test_messages_once_the_server_runs_its_workers(self):
        with patch(QUEUES, return_value=WITH_MESSAGES):
            self.assertEqual(chat_messages.job_queue(), "messages")

    def test_an_event_is_queued_once_under_its_own_job_id(self):
        with patch(QUEUES, return_value=WITH_MESSAGES), patch(
            "frappe.enqueue"
        ) as enqueue:
            chatwoot_bridge.queue_event("message:1", now=False)
        self.assertEqual(
            enqueue.call_args.args, ("helpdesk.chatwoot_bridge.process_event",)
        )
        kwargs = enqueue.call_args.kwargs
        self.assertEqual(kwargs["queue"], "messages")
        self.assertEqual(kwargs["event_name"], "message:1")
        self.assertEqual(kwargs["job_id"], chatwoot_bridge.event_job_id("message:1"))
        self.assertTrue(kwargs["deduplicate"])
        self.assertTrue(kwargs["enqueue_after_commit"])
        self.assertFalse(kwargs["now"])
        self.assertEqual(kwargs["timeout"], chatwoot_bridge.AI_JOB_TIMEOUT)

    def test_without_the_workers_the_event_stays_on_short(self):
        with patch(QUEUES, return_value=WITHOUT_MESSAGES), patch(
            "frappe.enqueue"
        ) as enqueue:
            chatwoot_bridge.queue_event("message:1", now=False)
        self.assertEqual(enqueue.call_args.kwargs["queue"], "short")

    def test_the_webhook_queues_its_event_there_and_the_event_is_processed(self):
        with patch(QUEUES, return_value=WITH_MESSAGES), patch(
            "frappe.enqueue", wraps=frappe.enqueue
        ) as enqueue:
            queued = self.conversation_event("conversation_created").get("queued")
        self.assertEqual(
            queued_jobs(enqueue)["helpdesk.chatwoot_bridge.process_event"], "messages"
        )
        self.assertEqual((event(queued).status, event(queued).tries), ("Processed", 1))
        self.assertTrue(self.row())


class TestRepliesUseTheMessagesQueue(ChatwootCase):
    def setUp(self):
        super().setUp()
        self.ticket = make_ticket(
            subject="Chat: payroll export fails",
            raised_by=f"chat-{self.cid}@chat.invalid",
        )
        make_chat_conversation(self.cid, hd_ticket=self.ticket.name)

    def test_a_staff_reply_and_the_resolution_go_on_the_messages_queue(self):
        frappe.db.set_single_value("HD Settings", "enable_reply_email_via_agent", 1)
        with patch(QUEUES, return_value=WITH_MESSAGES), patch(
            "frappe.enqueue", wraps=frappe.enqueue
        ) as enqueue:
            self.ticket.reply_via_agent(
                message="<p>It works again.</p>", to=self.placeholder()
            )
            self.ticket.reload()
            self.ticket.status = "Resolved"
            self.ticket.save()
        jobs = queued_jobs(enqueue)
        self.assertEqual(jobs["helpdesk.chatwoot_bridge.post_agent_reply"], "messages")
        self.assertEqual(
            jobs["helpdesk.chatwoot_bridge.announce_resolution"], "messages"
        )
        self.assertIn("It works again.", self.api.posted())
        self.assertIn(chatwoot_bridge.resolved_text(), self.api.posted())


class TestFilesUseTheMessagesQueue(MessagesCase):
    def test_a_files_copy_goes_on_the_messages_queue(self):
        picture = {
            "id": 1,
            "file_type": "image",
            "data_url": f"{META_CDN}/rails/active_storage/blobs/redirect/x/receipt.png",
        }
        with patch(QUEUES, return_value=WITH_MESSAGES), patch(
            DOWNLOAD, FakeDownload()
        ), patch(AI_CONFIGURED, return_value=False), patch(
            "frappe.enqueue", wraps=frappe.enqueue
        ) as enqueue:
            self.send(content="", attachments=[picture])
        self.assertEqual(
            queued_jobs(enqueue)["helpdesk.chat_messages.copy_files"], "messages"
        )
        row = kept(self.mid).files[0]
        self.assertTrue(row.file)
        path = frappe.get_doc("File", {"file_url": row.file}).get_full_path()
        # the copy on disk outlives the rolled-back test: remove it
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))


class TestEachEventOnce(ChatwootCase):
    def test_a_second_job_for_the_same_event_does_nothing(self):
        name = make_event(self.cid, minutes_ago=0)
        with patch.object(
            chatwoot_bridge.ChatwootEvent, HANDLE, return_value=True
        ) as handle:
            chatwoot_bridge.process_event(name)
            chatwoot_bridge.process_event(name)
        self.assertEqual(handle.call_count, 1)
        self.assertEqual(event(name).status, "Processed")

    def test_a_job_for_an_event_another_job_holds_does_nothing(self):
        name = make_event(self.cid, status="Processing", minutes_ago=1)
        with patch.object(chatwoot_bridge.ChatwootEvent, HANDLE) as handle:
            chatwoot_bridge.process_event(name)
        handle.assert_not_called()
        self.assertEqual(event(name).status, "Processing")

    def test_only_a_queued_event_can_be_claimed_and_only_once(self):
        name = make_event(self.cid, minutes_ago=0)
        self.assertTrue(chatwoot_bridge.claim_event(name))
        self.assertFalse(chatwoot_bridge.claim_event(name))
        self.assertEqual(event(name).status, "Processing")
        for status in ("Processed", "Ignored", "Failed"):
            other = make_event(self.cid, status=status, minutes_ago=0)
            with self.subTest(status=status):
                self.assertFalse(chatwoot_bridge.claim_event(other))
                self.assertEqual(event(other).status, status)

    def test_the_claim_is_committed_before_any_work(self):
        name = make_event(self.cid, minutes_ago=0)
        seen = {}
        commits = frappe.db.commit.call_count

        def handle():
            seen["status"] = frappe.db.get_value(EVENT, name, "status")
            seen["committed"] = frappe.db.commit.call_count > commits
            return True

        with patch.object(chatwoot_bridge.ChatwootEvent, HANDLE, side_effect=handle):
            chatwoot_bridge.process_event(name)
        self.assertEqual(seen, {"status": "Processing", "committed": True})


class TestNothingLeftBehind(ChatwootCase):
    def sweep(self, in_rq=False):
        """One run of the 5-minute check; RQ holds every job when `in_rq`. Returns the mocks."""
        with patch(IN_RQ, return_value=in_rq) as rq, patch(QUEUE_EVENT) as queue:
            chatwoot_bridge.requeue_lost_events()
        return rq, queue

    def queued_again(self, queue) -> list[str]:
        return [call.args[0] for call in queue.call_args_list]

    def test_the_check_runs_every_five_minutes(self):
        self.assertIn(
            "helpdesk.chatwoot_bridge.requeue_lost_events",
            hooks.scheduler_events["cron"]["*/5 * * * *"],
        )

    def test_a_lost_queued_event_is_queued_again(self):
        name = make_event(self.cid)
        rq, queue = self.sweep()
        self.assertIn(name, self.queued_again(queue))
        rq.assert_any_call(chatwoot_bridge.event_job_id(name))
        self.assertEqual((event(name).status, event(name).tries), ("Queued", 2))

    def test_a_job_lost_while_processing_is_queued_again(self):
        # claimed 15 minutes ago: well past the job's time limit (6 minutes)
        name = make_event(self.cid, status="Processing")
        _rq, queue = self.sweep()
        self.assertIn(name, self.queued_again(queue))
        self.assertEqual((event(name).status, event(name).tries), ("Queued", 2))

    def test_an_event_whose_job_rq_still_holds_is_left_alone(self):
        # a burst: the job waits its turn in a long queue
        queued = make_event(self.cid)
        running = make_event(self.cid, status="Processing")
        rq, queue = self.sweep(in_rq=True)
        rq.assert_any_call(chatwoot_bridge.event_job_id(queued))
        self.assertEqual(self.queued_again(queue), [])
        self.assertEqual((event(queued).status, event(queued).tries), ("Queued", 1))
        self.assertEqual(event(running).status, "Processing")

    def test_recent_events_and_jobs_within_their_time_limit_are_left_alone(self):
        recent = make_event(self.cid, minutes_ago=5)
        working = make_event(
            self.cid, status="Processing", minutes_ago=15, idle_minutes=2
        )
        _rq, queue = self.sweep()
        for name in (recent, working):
            self.assertNotIn(name, self.queued_again(queue))
        self.assertEqual(event(recent).tries, 1)
        self.assertEqual(event(working).status, "Processing")

    def test_events_older_than_a_day_are_left_alone(self):
        name = make_event(self.cid, minutes_ago=25 * 60)
        _rq, queue = self.sweep()
        self.assertNotIn(name, self.queued_again(queue))
        self.assertEqual(event(name).status, "Queued")

    def test_finished_events_are_never_touched(self):
        names = {
            status: make_event(self.cid, status=status, minutes_ago=30)
            for status in ("Processed", "Ignored", "Failed")
        }
        rq, queue = self.sweep()
        asked = [call.args[0] for call in rq.call_args_list]
        for status, name in names.items():
            with self.subTest(status=status):
                self.assertNotIn(name, self.queued_again(queue))
                self.assertNotIn(chatwoot_bridge.event_job_id(name), asked)
                self.assertEqual(event(name).status, status)

    def test_after_three_tries_it_fails_with_an_error_log(self):
        name = make_event(self.cid)
        # Error Log is a MyISAM table: a rollback never removes its rows
        self.addCleanup(
            frappe.db.delete,
            "Error Log",
            {"reference_doctype": EVENT, "reference_name": name},
        )
        for tries in (2, 3):
            _rq, queue = self.sweep()
            self.assertIn(name, self.queued_again(queue))
            self.assertEqual((event(name).status, event(name).tries), ("Queued", tries))
        _rq, queue = self.sweep()
        self.assertNotIn(name, self.queued_again(queue))
        self.assertEqual(event(name).status, "Failed")
        self.assertIn("3", event(name).error)
        self.assertTrue(
            frappe.db.exists(
                "Error Log", {"reference_doctype": EVENT, "reference_name": name}
            )
        )

    def test_an_event_from_before_the_tries_counter_counts_as_one_try(self):
        name = make_event(self.cid, tries=0)
        _rq, queue = self.sweep()
        self.assertIn(name, self.queued_again(queue))
        self.assertEqual(event(name).tries, 2)

    def test_nothing_while_the_bridge_is_off(self):
        name = make_event(self.cid)
        enable_chatwoot_bridge(enabled=0)
        rq, queue = self.sweep()
        rq.assert_not_called()
        queue.assert_not_called()
        self.assertEqual(event(name).tries, 1)

    def test_the_event_queued_again_is_processed(self):
        name = make_event(self.cid)
        with patch(IN_RQ, return_value=False):
            chatwoot_bridge.requeue_lost_events()
        self.assertEqual((event(name).status, event(name).tries), ("Processed", 2))
        self.assertTrue(get_chat_conversation(self.cid))


class TestFailedEventsShown(TicketsCase):
    def failed(self):
        from helpdesk.api import messages

        return messages.get_failed_events()["failed"]

    def test_admins_see_this_weeks_failed_deliveries(self):
        before = self.failed()
        make_event(self.cid, status="Failed", minutes_ago=60)
        make_event(self.cid, status="Failed", minutes_ago=8 * 24 * 60)
        make_event(self.cid, status="Processed", minutes_ago=60)
        self.assertEqual(self.failed(), before + 1)

    def test_others_who_use_messages_see_nothing(self):
        make_event(self.cid, status="Failed", minutes_ago=60)
        member = make_agent(f"front-{self.cid}@example.com")
        make_team(self.team, members=[member])
        frappe.set_user(member)
        self.assertEqual(self.failed(), 0)
