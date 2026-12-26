"""A Teams meeting's MOM drafted by AI from its transcript (docs/meeting-ai-minutes.md):
recording turned on, the transcript read and translated into a draft, the draft in the
MOM dialog, and only the minutes kept."""

import json
from unittest.mock import patch

import frappe
from frappe.utils import add_days, add_to_date, now_datetime

from helpdesk import meeting_ai_minutes, teams_meetings
from helpdesk.api import meetings
from helpdesk.test_utils import (
    enable_teams_meetings,
    get_meeting_timesheets,
    get_reminder_messages,
    graph_response,
)
from helpdesk.tests.test_meeting_board import BoardCase
from helpdesk.tests.test_team_meetings import COLLEAGUE, ORGANISER, OTHER

JOIN_URL = "https://teams.microsoft.com/l/meetup-join/19%3ameeting_abc%40thread.v2/0"
ONLINE_ID = "MSo1N2Y5ZGFjYy03MWJmLTQ3NDMtYjQxMy01M2EdFGkdRWHJlQ"
# kept before the tests stand in for it
RECORD_AUTOMATICALLY = teams_meetings.record_automatically

# a sample of what Teams writes: Malayalam, Manglish and English, a speaker's cues apart
SAMPLE_VTT = """WEBVTT

1
00:00:01.000 --> 00:00:06.000
<v Anu Joseph>Namaskaram, ഇന്ന് നമ്മൾ ERP rollout-നെ പറ്റി സംസാരിക്കാം.</v>

2
00:00:06.000 --> 00:00:11.000
<v Anu Joseph>Opening balances ellam ready aano?</v>

3
00:00:11.000 --> 00:00:18.000
<v Biju Mathew>ഇല്ല, bank statements ഇനിയും കിട്ടാനുണ്ട്. Friday-ക്കുള്ളിൽ ഞാൻ collect ചെയ്യാം.</v>

4
00:00:18.000 --> 00:00:22.000
<v Anu Joseph>Sheri, appo next Monday 11 manikku veendum kaanam.</v>
"""

AI_ANSWER = {
    "agenda": "Review the readiness of the ERP rollout.",
    "discussion_points": [
        {
            "discussion": "Opening balances are not ready yet.",
            "outcome": "The bank statements are still to come.",
        },
        {"discussion": "   ", "outcome": "dropped: no discussion"},
    ],
    "action_items": [
        {
            "action": "Collect the bank statements",
            "responsible": COLLEAGUE[1],
            "deadline": "2026-12-25",
        },
        {"action": "Share the trial balance", "responsible": "", "deadline": "Friday"},
        {"action": "", "responsible": OTHER[1]},
    ],
    "next_meeting": "Monday, 11:00",
    "extra": "not a field of the minutes",
}


class AIMinutesCase(BoardCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(
            frappe.clear_document_cache, "HD Meeting Settings", "HD Meeting Settings"
        )
        enable_teams_meetings(ai_minutes=1)
        for target, value in (
            ("create_event", {"external_id": "AAMk-1", "join_url": JOIN_URL}),
            ("record_automatically", ONLINE_ID),
        ):
            patcher = patch.object(teams_meetings, target, return_value=value)
            mocked = patcher.start()
            self.addCleanup(patcher.stop)
            setattr(self, target, mocked)

    def held(self, minutes_ago: int = 30, **values) -> str:
        """A Teams meeting that ended `minutes_ago`."""
        name = self.schedule(teams_link=1, **values)["name"]
        end = add_to_date(now_datetime(), minutes=-minutes_ago)
        self.move(name, add_to_date(end, minutes=-30), end)
        return name

    def run_job(self, found=None, answer=None, ai_error=None):
        """One run of the job, with the transcripts Teams has and the AI's answer."""
        transcripts = patch.object(
            teams_meetings,
            "transcripts",
            return_value=[]
            if found is None
            else [
                {
                    "id": "t1",
                    "createdDateTime": "2026-12-22T04:30:05Z",
                    "endDateTime": "2026-12-22T05:01:00Z",
                    "text": found,
                }
            ],
        )
        ai = patch(
            "helpdesk.ai_engine.call_haiku",
            return_value={"response": AI_ANSWER if answer is None else answer},
            side_effect=ai_error,
        )
        with transcripts, ai as call:
            meeting_ai_minutes.draft_minutes()
        return call

    def meeting(self, name):
        return frappe.get_doc("HD Meeting", name)


class TestRecording(AIMinutesCase):
    def test_a_teams_meeting_is_set_to_record_and_transcribe(self):
        name = self.held()

        self.record_automatically.assert_called_once()
        self.assertEqual(self.meeting(name).online_meeting_id, ONLINE_ID)

    def test_the_teams_meeting_is_found_by_its_link_and_patched(self):
        meeting = frappe._dict(organizer="anu@tbo.example", join_url=JOIN_URL)
        token = patch(
            "helpdesk.teams_meetings.requests.post",
            return_value=graph_response({"access_token": "t", "expires_in": 3600}),
        )
        calls = patch(
            "helpdesk.teams_meetings.requests.request",
            side_effect=[
                graph_response({"value": [{"id": ONLINE_ID}]}),
                graph_response({}, 204),
            ],
        )
        # the real function, not the setUp's stand-in
        with token, calls as request:
            self.assertEqual(RECORD_AUTOMATICALLY(meeting), ONLINE_ID)
        find, change = request.call_args_list
        self.assertEqual(find.args[0], "GET")
        self.assertIn("/users/anu%40tbo.example/onlineMeetings?$filter=", find.args[1])
        self.assertIn("JoinWebUrl%20eq%20'https%3A%2F%2Fteams", find.args[1])
        self.assertEqual(change.args[0], "PATCH")
        self.assertTrue(change.args[1].endswith(f"/onlineMeetings/{ONLINE_ID}"))
        self.assertEqual(
            change.kwargs["json"],
            {"recordAutomatically": True, "allowTranscription": True},
        )

    def test_a_missing_permission_still_makes_the_meeting(self):
        self.record_automatically.side_effect = teams_meetings.GraphError(
            "Microsoft Teams refused the request: Forbidden", 403
        )

        name = self.held()

        meeting = self.meeting(name)
        self.assertEqual(meeting.join_url, JOIN_URL)
        self.assertFalse(meeting.online_meeting_id)
        self.assertEqual(meeting.ai_minutes_status, "Failed")
        self.assertIn("record automatically", meeting.ai_minutes_note)

    def test_off_in_the_settings_nothing_records(self):
        enable_teams_meetings(ai_minutes=0)

        name = self.held()

        self.record_automatically.assert_not_called()
        self.assertFalse(self.meeting(name).online_meeting_id)
        # nor is anything drafted
        self.assertFalse(self.run_job(SAMPLE_VTT).called)

    def test_a_meeting_without_a_teams_link_isnt_recorded(self):
        name = self.schedule()["name"]

        self.record_automatically.assert_not_called()
        self.assertFalse(self.meeting(name).online_meeting_id)


class TestDraft(AIMinutesCase):
    def test_the_transcript_becomes_an_english_draft(self):
        name = self.held()

        call = self.run_job(SAMPLE_VTT)

        system, message = call.call_args.args
        self.assertIn("Malayalam", system)
        self.assertIn("English", system)
        self.assertEqual(call.call_args.kwargs["job"], "minutes")
        sent = json.loads(message)
        self.assertEqual(sent["people"], [ORGANISER[1], COLLEAGUE[1]])
        self.assertEqual(sent["planned_agenda"], "Go through the numbers")
        # one line a turn, the speaker's cues joined, no times
        self.assertEqual(
            sent["transcript"].splitlines()[0],
            "Anu Joseph: Namaskaram, ഇന്ന് നമ്മൾ ERP rollout-നെ പറ്റി സംസാരിക്കാം. "
            "Opening balances ellam ready aano?",
        )
        self.assertNotIn("-->", sent["transcript"])

        meeting = self.meeting(name)
        self.assertEqual(meeting.ai_minutes_status, "Ready")
        draft = json.loads(meeting.ai_minutes_draft)
        self.assertEqual(
            draft["discussion_points"],
            [
                {
                    "discussion": "Opening balances are not ready yet.",
                    "outcome": "The bank statements are still to come.",
                }
            ],
        )
        # rows without an action go, and a deadline only when it is a date
        self.assertEqual(
            draft["action_items"],
            [
                {
                    "action": "Collect the bank statements",
                    "responsible": COLLEAGUE[1],
                    "deadline": "2026-12-25",
                },
                {
                    "action": "Share the trial balance",
                    "responsible": "",
                    "deadline": "",
                },
            ],
        )
        self.assertNotIn("extra", draft)
        # held in Teams but never started here: it took place
        self.assertEqual(meeting.status, "Completed")
        self.assertTrue(meeting.started_at)
        # and its people's time is logged, as for a meeting stopped here
        self.assertEqual(
            {s.owner for s in get_meeting_timesheets(name)},
            {ORGANISER[0], COLLEAGUE[0]},
        )
        self.assertTrue(
            any(
                "drafted the MOM" in m
                for m in get_reminder_messages(ORGANISER[0], name)
            )
        )
        # drafted once
        self.assertFalse(self.run_job(SAMPLE_VTT).called)

    def test_it_waits_for_the_transcript_then_gives_up_after_a_day(self):
        name = self.held()

        self.assertFalse(self.run_job(found=None).called)
        meeting = self.meeting(name)
        self.assertFalse(meeting.ai_minutes_status)
        self.assertIn("no transcript", meeting.ai_minutes_note)

        end = add_days(now_datetime(), -2)
        self.move(name, add_to_date(end, minutes=-30), end)
        self.run_job(found=None)
        self.assertEqual(self.meeting(name).ai_minutes_status, "Failed")

    def test_a_meeting_not_over_yet_waits(self):
        name = self.held(minutes_ago=-20)

        self.assertFalse(self.run_job(SAMPLE_VTT).called)
        self.assertFalse(self.meeting(name).ai_minutes_status)

    def test_the_ai_failing_is_tried_again(self):
        name = self.held()

        self.run_job(SAMPLE_VTT, ai_error=frappe.ValidationError("AI isn't set up."))
        meeting = self.meeting(name)
        self.assertFalse(meeting.ai_minutes_status)
        self.assertIn("will try again", meeting.ai_minutes_note)

        self.run_job(SAMPLE_VTT)
        self.assertEqual(self.meeting(name).ai_minutes_status, "Ready")

    def test_teams_refusing_the_transcript_gives_up(self):
        name = self.held()

        with patch.object(
            teams_meetings,
            "transcripts",
            side_effect=teams_meetings.GraphError("Forbidden", 403),
        ):
            meeting_ai_minutes.draft_minutes()

        meeting = self.meeting(name)
        self.assertEqual(meeting.ai_minutes_status, "Failed")
        self.assertIn("Forbidden", meeting.ai_minutes_note)

    def test_a_meeting_with_minutes_already_is_left_alone(self):
        name = self.started(teams_link=1)
        self.as_user(
            ORGANISER[0],
            meetings.save_minutes,
            name,
            json.dumps({"agenda": "x", "attendees": [{"full_name": ORGANISER[1]}]}),
        )
        end = add_to_date(now_datetime(), minutes=-30)
        self.move(name, add_to_date(end, minutes=-30), end)

        self.assertFalse(self.run_job(SAMPLE_VTT).called)

    def test_the_vtt_reads_as_speaker_lines(self):
        self.assertEqual(
            meeting_ai_minutes.plain_text(SAMPLE_VTT).splitlines()[1:],
            [
                "Biju Mathew: ഇല്ല, bank statements ഇനിയും കിട്ടാനുണ്ട്. "
                "Friday-ക്കുള്ളിൽ ഞാൻ collect ചെയ്യാം.",
                "Anu Joseph: Sheri, appo next Monday 11 manikku veendum kaanam.",
            ],
        )
        self.assertEqual(meeting_ai_minutes.plain_text(""), "")


class TestReview(AIMinutesCase):
    def test_the_organizer_reviews_edits_and_saves_it(self):
        name = self.held()
        self.run_job(SAMPLE_VTT)

        detail = self.as_user(ORGANISER[0], meetings.get_meeting, name)
        self.assertTrue(detail["ai_minutes_ready"])
        self.assertTrue(detail["needs_minutes"])
        [row] = [m for m in self.board(view="no_mom")["meetings"] if m["name"] == name]
        self.assertTrue(row["ai_minutes_ready"])

        draft = self.as_user(ORGANISER[0], meetings.get_minutes, name)
        self.assertTrue(draft["ai_draft"])
        self.assertFalse(draft["exists"])
        minutes = draft["minutes"]
        self.assertEqual(minutes["agenda"], "Review the readiness of the ERP rollout.")
        self.assertEqual(minutes["next_meeting"], "Monday, 11:00")
        # the meeting's own attendees; each action item's project is the organizer's to pick
        self.assertEqual(
            [a["full_name"] for a in minutes["attendees"]],
            [ORGANISER[1], COLLEAGUE[1]],
        )
        self.assertEqual(
            [(a["action"], a["project"]) for a in minutes["action_items"]],
            [("Collect the bank statements", None), ("Share the trial balance", None)],
        )
        # without a project it doesn't save
        with self.assertRaises(frappe.ValidationError):
            self.as_user(ORGANISER[0], meetings.save_minutes, name, json.dumps(minutes))

        # edited and saved: the minutes are the MOM, the draft goes. The AI left who
        # shares the trial balance, and by when, for the organizer to fill in
        minutes["agenda"] = "ERP rollout: opening balances"
        minutes["action_items"] = [
            {**a, "project": self.project} for a in minutes["action_items"]
        ]
        minutes["action_items"][1].update(
            responsible=ORGANISER[1], deadline=str(add_days(now_datetime().date(), 3))
        )
        self.as_user(ORGANISER[0], meetings.save_minutes, name, json.dumps(minutes))
        saved = self.as_user(ORGANISER[0], meetings.get_minutes, name)
        self.assertTrue(saved["exists"])
        self.assertFalse(saved.get("ai_draft"))
        self.assertEqual(saved["minutes"]["agenda"], "ERP rollout: opening balances")
        meeting = self.meeting(name)
        self.assertFalse(meeting.ai_minutes_draft)
        self.assertFalse(
            self.as_user(ORGANISER[0], meetings.get_meeting, name)["ai_minutes_ready"]
        )

    def test_only_whoever_writes_the_minutes_sees_the_draft(self):
        name = self.held()
        self.run_job(SAMPLE_VTT)

        # the colleague in it sees the minutes once saved, not the draft
        with self.assertRaises(frappe.ValidationError):
            self.as_user(COLLEAGUE[0], meetings.get_minutes, name)
        self.assertIsNone(
            self.as_user(COLLEAGUE[0], meetings.get_meeting, name)["ai_minutes_note"]
        )

    def test_without_the_ai_the_dialog_starts_as_before(self):
        name = self.started(teams_link=1)

        draft = self.as_user(ORGANISER[0], meetings.get_minutes, name)
        self.assertFalse(draft["ai_draft"])
        self.assertEqual(draft["minutes"]["discussion_points"], [])


class TestPermissionsCheck(AIMinutesCase):
    def test_test_connection_names_the_missing_permissions(self):
        with patch.object(
            teams_meetings, "check_connection", return_value={"mailbox": "a@b.example"}
        ), patch.object(teams_meetings, "access_token", return_value="x"), patch.object(
            teams_meetings, "token_roles", return_value=["Calendars.ReadWrite"]
        ):
            result = meetings.test_connection()

        self.assertEqual(
            result["missing_ai_permissions"],
            ["OnlineMeetings.ReadWrite.All", "OnlineMeetingTranscript.Read.All"],
        )
