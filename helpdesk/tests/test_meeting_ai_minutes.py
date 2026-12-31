"""A Teams meeting's MOM drafted by AI from what was said (docs/meeting-ai-minutes.md):
recording turned on, the recording turned into text by Azure Speech (or Teams' own
transcript read) and translated into a draft, the draft in the MOM dialog, and only the
minutes kept."""

import json
import os
import subprocess
from unittest.mock import MagicMock, patch

import frappe
from frappe.utils import add_days, add_to_date, now_datetime

from helpdesk import meeting_ai_minutes, meeting_speech, teams_meetings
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
        # these read Teams' own transcript; TestAzure* turn the recording into text
        enable_teams_meetings(ai_minutes=1, speech_service="Teams transcript")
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

    def fifteen_minutes_on(self, name):
        """The wait after a failed try (or between late looks) is over."""
        frappe.cache.delete_value(meeting_ai_minutes.LOOKED_CACHE_KEY.format(name))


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
                # the organizer's Entra object ID, by their email
                graph_response({"id": "obj-anu"}),
                graph_response({"value": [{"id": ONLINE_ID}]}),
                graph_response({}, 204),
            ],
        )
        cached = teams_meetings.USER_ID_CACHE_KEY.format("anu@tbo.example")
        frappe.cache.delete_value(cached)
        self.addCleanup(frappe.cache.delete_value, cached)
        # the real function, not the setUp's stand-in
        with token, calls as request:
            self.assertEqual(RECORD_AUTOMATICALLY(meeting), ONLINE_ID)
        lookup, find, change = request.call_args_list
        self.assertIn("/users/anu%40tbo.example?$select=id", lookup.args[1])
        self.assertEqual(find.args[0], "GET")
        self.assertIn("/users/obj-anu/onlineMeetings?$filter=", find.args[1])
        self.assertIn("JoinWebUrl%20eq%20'https%3A%2F%2Fteams", find.args[1])
        self.assertEqual(change.args[0], "PATCH")
        self.assertTrue(
            change.args[1].endswith(f"/users/obj-anu/onlineMeetings/{ONLINE_ID}")
        )
        # looked up once: the next call takes the ID from the cache
        self.assertEqual(teams_meetings.user_path("anu@tbo.example"), "/users/obj-anu")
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

        self.addCleanup(self.fifteen_minutes_on, name)
        self.run_job(SAMPLE_VTT, ai_error=frappe.ValidationError("AI isn't set up."))
        meeting = self.meeting(name)
        self.assertFalse(meeting.ai_minutes_status)
        self.assertIn("will try again", meeting.ai_minutes_note)

        # not at the next run, a minute on
        self.assertFalse(self.run_job(SAMPLE_VTT).called)
        self.fifteen_minutes_on(name)
        self.run_job(SAMPLE_VTT)
        self.assertEqual(self.meeting(name).ai_minutes_status, "Ready")

    def test_a_transcript_with_nothing_to_note_says_so(self):
        name = self.held()

        self.run_job(SAMPLE_VTT, answer={"discussion_points": [], "action_items": []})

        meeting = self.meeting(name)
        self.assertEqual(meeting.ai_minutes_status, "Failed")
        self.assertIn("nothing to note", meeting.ai_minutes_note)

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


# --- Azure Speech: the recording turned into text ---

ENDPOINT = "https://centralindia.api.cognitive.microsoft.com"
RECORDING = {
    "id": "rec-1",
    "createdDateTime": "2026-12-22T04:30:05Z",
    "endDateTime": "2026-12-22T05:01:00Z",
}
# what Azure LLM Speech answers: Malayalam and English, voices numbered
PHRASES = [
    {
        "offsetMilliseconds": 1200,
        "durationMilliseconds": 4000,
        "text": "ഇന്ന് നമ്മൾ ERP rollout-നെ പറ്റി സംസാരിക്കാം.",
        "speaker": 1,
        "locale": "ml-IN",
    },
    {
        "offsetMilliseconds": 5200,
        "durationMilliseconds": 3000,
        "text": "Opening balances ready aano?",
        "speaker": 1,
        "locale": "ml-IN",
    },
    {
        "offsetMilliseconds": 65000,
        "durationMilliseconds": 6000,
        "text": "ഇല്ല, bank statements Friday-ക്കുള്ളിൽ collect ചെയ്യാം.",
        "speaker": 2,
        "locale": "ml-IN",
    },
]


class AzureCase(AIMinutesCase):
    def setUp(self):
        super().setUp()
        enable_teams_meetings(
            ai_minutes=1,
            speech_service="Azure Speech",
            azure_speech_endpoint=ENDPOINT + "/",
            azure_speech_key="test-speech-key",
            speech_phrases="Team Back Office\nERPNext",
        )
        self.files = []
        self.addCleanup(self.forget_cached_text)

    def forget_cached_text(self):
        for name in frappe.get_all("HD Meeting", pluck="name"):
            for key in (
                meeting_ai_minutes.TRANSCRIPT_CACHE_KEY,
                meeting_ai_minutes.LOOKED_CACHE_KEY,
                meeting_ai_minutes.HEARD_CACHE_KEY,
            ):
                frappe.cache.delete_value(key.format(name))

    def download(self, meeting, recording_id, path):
        self.files.append(path)
        with open(path, "wb") as file:
            file.write(b"mp4")

    def convert(self, source, target):
        self.files.append(target)
        with open(target, "wb") as file:
            file.write(b"flac")

    def run_azure(
        self,
        found=(RECORDING,),
        phrases=None,
        speech_error=None,
        answer=None,
        ai_error=None,
    ):
        """A run of the job (queuing the meeting) and then the long job itself, with the
        recordings Teams has, Azure's phrases and the AI's answer."""
        recordings = patch.object(
            teams_meetings, "recordings", return_value=list(found)
        )
        download = patch.object(
            teams_meetings, "download_recording", side_effect=self.download
        )
        convert = patch.object(meeting_speech, "to_flac", side_effect=self.convert)
        transcribe = patch.object(
            meeting_speech,
            "transcribe",
            return_value=PHRASES if phrases is None else phrases,
            side_effect=speech_error,
        )
        enqueue = patch.object(meeting_ai_minutes, "_enqueue")
        ai = patch(
            "helpdesk.ai_engine.call_haiku",
            return_value={"response": AI_ANSWER if answer is None else answer},
            side_effect=ai_error,
        )
        with recordings, download, convert, transcribe as heard, enqueue as queued, ai as call:
            meeting_ai_minutes.draft_minutes()
            for job in queued.call_args_list:
                meeting_ai_minutes.transcribe_and_draft(meeting=job.args[0])
        return frappe._dict(queued=queued, heard=heard, call=call)


class TestAzureDraft(AzureCase):
    def test_the_recording_becomes_an_english_draft(self):
        name = self.held()

        run = self.run_azure()

        run.queued.assert_called_once_with(name)
        # Azure hears the meeting's people and client besides the settings' words
        kwargs = run.heard.call_args.kwargs
        self.assertEqual(kwargs["speakers"], 2)
        for phrase in ("Team Back Office", "ERPNext", ORGANISER[1], COLLEAGUE[1]):
            self.assertIn(phrase, kwargs["phrases"])
        sent = json.loads(run.call.call_args.args[1])
        self.assertEqual(
            sent["transcript"],
            "[00:01] Speaker 1: ഇന്ന് നമ്മൾ ERP rollout-നെ പറ്റി സംസാരിക്കാം. Opening balances ready aano?\n"
            "[01:05] Speaker 2: ഇല്ല, bank statements Friday-ക്കുള്ളിൽ collect ചെയ്യാം.",
        )
        self.assertIn("(to confirm)", run.call.call_args.args[0])
        meeting = self.meeting(name)
        self.assertEqual(meeting.ai_minutes_status, "Ready")
        self.assertIn("recording", meeting.ai_minutes_note)
        self.assertEqual(
            meeting_ai_minutes.draft_for(meeting)["agenda"],
            "Review the readiness of the ERP rollout.",
        )
        # held in Teams, never started here: completed with the recording's times
        self.assertEqual(meeting.status, "Completed")
        self.assertEqual(
            meeting.started_at,
            teams_meetings.system_time({"dateTime": "2026-12-22T04:30:05"}),
        )
        # nothing of the recording is left: its files, nor its text
        self.assertTrue(self.files)
        self.assertFalse([f for f in self.files if os.path.exists(f)])
        self.assertIsNone(
            frappe.cache.get_value(meeting_ai_minutes.TRANSCRIPT_CACHE_KEY.format(name))
        )

    def test_without_a_recording_yet_it_waits_then_gives_up_after_a_day(self):
        name = self.held()

        run = self.run_azure(found=())

        run.queued.assert_not_called()
        meeting = self.meeting(name)
        self.assertFalse(meeting.ai_minutes_status)
        self.assertIn("no recording", meeting.ai_minutes_note)

        self.move(name, add_days(now_datetime(), -2), add_days(now_datetime(), -2))
        self.run_azure(found=())
        self.assertEqual(self.meeting(name).ai_minutes_status, "Failed")

    def test_a_refused_key_gives_up_and_says_why(self):
        name = self.held()

        self.run_azure(
            speech_error=meeting_speech.SpeechError(
                "Azure Speech refused the key (401).", status=401
            )
        )

        meeting = self.meeting(name)
        self.assertEqual(meeting.ai_minutes_status, "Failed")
        self.assertIn("refused the key", meeting.ai_minutes_note)

    def test_azure_busy_tries_again_15_minutes_on(self):
        name = self.held()

        self.run_azure(
            speech_error=meeting_speech.SpeechError(
                "Azure Speech is busy.", retryable=True, status=429
            )
        )
        meeting = self.meeting(name)
        self.assertFalse(meeting.ai_minutes_status)
        self.assertIn("busy", meeting.ai_minutes_note)

        # not at the next run, a minute on, downloading the recording again
        self.run_azure().queued.assert_not_called()
        self.fifteen_minutes_on(name)
        self.run_azure()
        self.assertEqual(self.meeting(name).ai_minutes_status, "Ready")

    def test_the_ai_failing_doesnt_pay_for_the_transcription_twice(self):
        name = self.held()

        first = self.run_azure(ai_error=RuntimeError("no model"))
        meeting = self.meeting(name)
        self.assertFalse(meeting.ai_minutes_status)
        self.assertIn("try again", meeting.ai_minutes_note)
        self.assertEqual(first.heard.call_count, 1)

        self.fifteen_minutes_on(name)
        second = self.run_azure()
        second.heard.assert_not_called()
        self.assertEqual(self.meeting(name).ai_minutes_status, "Ready")

    def test_a_silent_recording_drafts_nothing(self):
        name = self.held()

        run = self.run_azure(phrases=[{"text": "Hm.", "offsetMilliseconds": 0}])

        run.call.assert_not_called()
        meeting = self.meeting(name)
        self.assertEqual(meeting.ai_minutes_status, "Failed")
        self.assertIn("almost no speech", meeting.ai_minutes_note)

    def test_the_ai_gets_room_to_think_before_it_writes(self):
        self.held()

        run = self.run_azure()

        self.assertEqual(
            run.call.call_args.kwargs["budgets"],
            meeting_ai_minutes.MINUTES_TOKEN_BUDGETS,
        )
        self.assertGreater(meeting_ai_minutes.MINUTES_TOKEN_BUDGETS[0], 8192)

    def test_a_cut_off_answer_is_tried_again_never_an_empty_draft(self):
        name = self.held()
        cut_off = {"raw_response": '{"agenda": "Review the ERP', "parse_error": True}

        first = self.run_azure(answer=cut_off)

        meeting = self.meeting(name)
        self.assertFalse(meeting.ai_minutes_status)
        self.assertFalse(meeting.ai_minutes_draft)
        self.assertIn("try again", meeting.ai_minutes_note)
        self.assertEqual(first.heard.call_count, 1)

        # 15 minutes on, from the text Azure gave before
        self.fifteen_minutes_on(name)
        second = self.run_azure()
        second.heard.assert_not_called()
        self.assertEqual(self.meeting(name).ai_minutes_status, "Ready")

    def test_an_answer_with_nothing_in_it_says_so_instead_of_an_empty_draft(self):
        name = self.held()

        self.run_azure(
            answer={"agenda": "testing", "discussion_points": [], "action_items": []}
        )

        meeting = self.meeting(name)
        self.assertEqual(meeting.ai_minutes_status, "Failed")
        self.assertFalse(meeting.ai_minutes_draft)
        self.assertIn("nothing to note", meeting.ai_minutes_note)
        # only the MOM is kept, and there is none
        self.assertIsNone(
            frappe.cache.get_value(
                meeting_ai_minutes.TRANSCRIPT_CACHE_KEY.format(name), expires=True
            )
        )

    def test_a_meeting_held_twice_is_one_text_timed_from_the_first(self):
        self.held()
        later = {
            "id": "rec-2",
            "createdDateTime": "2026-12-22T04:40:05Z",
            "endDateTime": "2026-12-22T05:01:00Z",
        }

        run = self.run_azure(found=(RECORDING, later), phrases=PHRASES[:1])

        transcript = json.loads(run.call.call_args.args[1])["transcript"]
        self.assertEqual(transcript.count("Speaker 1"), 2)
        self.assertIn("[10:01] Speaker 1", transcript)

    def test_a_failing_second_recording_doesnt_pay_for_the_first_again(self):
        name = self.held()
        later = {**RECORDING, "id": "rec-2"}
        busy = meeting_speech.SpeechError("Busy.", retryable=True, status=429)

        first = self.run_azure(
            found=(RECORDING, later), speech_error=[PHRASES[:1], busy]
        )
        self.assertEqual(first.heard.call_count, 2)
        self.assertFalse(self.meeting(name).ai_minutes_status)

        self.fifteen_minutes_on(name)
        second = self.run_azure(found=(RECORDING, later))
        self.assertEqual(second.heard.call_count, 1)
        self.assertEqual(self.meeting(name).ai_minutes_status, "Ready")

    def test_a_lost_job_is_queued_again(self):
        name = self.held()
        frappe.db.set_value("HD Meeting", name, "ai_minutes_status", "Transcribing")

        with patch.object(meeting_ai_minutes, "_enqueue") as queued, patch(
            "frappe.utils.background_jobs.is_job_enqueued", return_value=False
        ):
            meeting_ai_minutes.draft_minutes()

        queued.assert_called_once_with(name)


class TestWhenItIsDrafted(AzureCase):
    """Soon after the meeting: a few minutes after Stop here, or after its planned end."""

    def stopped(self, minutes_ago: int) -> str:
        """A meeting planned to run 20 minutes more, stopped here `minutes_ago`."""
        name = self.held(minutes_ago=-20)
        now = now_datetime()
        frappe.db.set_value(
            "HD Meeting",
            name,
            {
                "status": "Completed",
                "started_at": add_to_date(now, minutes=-minutes_ago - 8),
                "completed_at": add_to_date(now, minutes=-minutes_ago),
            },
        )
        return name

    def test_a_meeting_stopped_early_is_drafted_minutes_after_the_stop(self):
        name = self.stopped(minutes_ago=4)

        self.run_azure().queued.assert_called_once_with(name)

    def test_right_after_the_stop_teams_is_given_time_to_save_the_recording(self):
        self.stopped(minutes_ago=1)

        self.run_azure().queued.assert_not_called()

    def test_one_held_only_in_teams_is_drafted_minutes_after_its_planned_end(self):
        self.held(minutes_ago=1)
        name = self.held(minutes_ago=4)

        self.run_azure().queued.assert_called_once_with(name)

    def test_one_never_stopped_waits_until_an_hour_past_its_planned_end(self):
        name = self.held(minutes_ago=20)
        frappe.db.set_value(
            "HD Meeting",
            name,
            {
                "status": "In Progress",
                "started_at": add_to_date(now_datetime(), hours=-1),
            },
        )

        self.run_azure().queued.assert_not_called()

        now = now_datetime()
        self.move(name, add_to_date(now, minutes=-100), add_to_date(now, minutes=-70))
        self.run_azure().queued.assert_called_once_with(name)

    def test_still_waiting_an_hour_on_teams_is_asked_every_15_minutes(self):
        recent = self.held(minutes_ago=30)
        late = self.held(minutes_ago=90)

        with patch.object(teams_meetings, "recordings", return_value=[]) as asked:
            meeting_ai_minutes.draft_minutes()
            meeting_ai_minutes.draft_minutes()
            # 15 minutes on
            frappe.cache.delete_value(meeting_ai_minutes.LOOKED_CACHE_KEY.format(late))
            meeting_ai_minutes.draft_minutes()

        asked_for = [c.args[0].name for c in asked.call_args_list]
        self.assertEqual(asked_for.count(recent), 3)
        self.assertEqual(asked_for.count(late), 2)
        self.assertIn("no recording", self.meeting(late).ai_minutes_note)


class TestWhatWasHeard(AzureCase):
    """While trying it out, the organizer sees what Azure heard next to the AI MOM."""

    def test_the_organizer_sees_what_was_heard_for_a_day(self):
        enable_teams_meetings(ai_minutes_show_heard=1)
        name = self.held()
        self.run_azure()

        draft = self.as_user(ORGANISER[0], meetings.get_minutes, name)
        self.assertIn("Opening balances ready aano?", draft["heard"])
        self.assertIn("[00:01] Speaker 1:", draft["heard"])
        # in the cache for a day, never in the database
        self.assertFalse(
            frappe.db.get_value("HD Meeting", name, "ai_minutes_draft").count(
                "Opening balances ready aano?"
            )
        )

        # saved: still there for the organizer to compare, never for the people in it
        minutes = draft["minutes"]
        minutes["action_items"] = [
            {
                **a,
                "project": self.project,
                "responsible": ORGANISER[1],
                "deadline": str(add_days(now_datetime().date(), 3)),
            }
            for a in minutes["action_items"]
        ]
        self.as_user(ORGANISER[0], meetings.save_minutes, name, json.dumps(minutes))
        self.assertTrue(self.as_user(ORGANISER[0], meetings.get_minutes, name)["heard"])
        self.assertIsNone(
            self.as_user(COLLEAGUE[0], meetings.get_minutes, name)["heard"]
        )

    def test_with_nothing_to_note_the_organizer_can_still_see_what_was_heard(self):
        enable_teams_meetings(ai_minutes_show_heard=1)
        name = self.held()
        # stopped here, so its MOM can be written by hand
        frappe.db.set_value(
            "HD Meeting",
            name,
            {
                "status": "Completed",
                "started_at": add_to_date(now_datetime(), hours=-1),
            },
        )
        self.run_azure(answer={"discussion_points": [], "action_items": []})

        self.assertEqual(self.meeting(name).ai_minutes_status, "Failed")
        self.assertTrue(self.as_user(ORGANISER[0], meetings.get_minutes, name)["heard"])

    def test_unticked_only_the_mom_is_kept(self):
        name = self.held()
        self.run_azure()

        self.assertIsNone(
            self.as_user(ORGANISER[0], meetings.get_minutes, name)["heard"]
        )
        self.assertIsNone(
            frappe.cache.get_value(
                meeting_ai_minutes.HEARD_CACHE_KEY.format(name), expires=True
            )
        )


class TestAzureSettings(AzureCase):
    def test_while_trying_it_only_the_listed_organizers_are_recorded(self):
        enable_teams_meetings(ai_minutes_only_for=f"someone@else.example, {OTHER[0]}")
        self.held()
        self.record_automatically.assert_not_called()

        enable_teams_meetings(
            ai_minutes_only_for=f"someone@else.example\n{ORGANISER[0].upper()}"
        )
        self.held(minutes_ago=90)
        self.record_automatically.assert_called_once()

    def test_the_endpoint_must_be_a_web_address(self):
        with self.assertRaisesRegex(frappe.ValidationError, "https://"):
            enable_teams_meetings(
                azure_speech_endpoint="centralindia.api.cognitive.microsoft.com"
            )

    def test_test_connection_asks_for_the_recording_permission(self):
        with patch.object(
            teams_meetings, "check_connection", return_value={"mailbox": "a@b.example"}
        ), patch.object(teams_meetings, "access_token", return_value="x"), patch.object(
            teams_meetings, "token_roles", return_value=["Calendars.ReadWrite"]
        ):
            result = meetings.test_connection()

        self.assertEqual(
            result["missing_ai_permissions"],
            ["OnlineMeetings.ReadWrite.All", "OnlineMeetingRecording.Read.All"],
        )


class TestSpeech(AzureCase):
    def test_azure_is_asked_with_llm_speech_speakers_and_phrases(self):
        audio = frappe.get_site_path("private", "files", "ai-mom-test.flac")
        with open(audio, "wb") as file:
            file.write(b"flac")
        self.addCleanup(os.remove, audio)
        settings = teams_meetings.get_settings()

        with patch(
            "helpdesk.meeting_speech.requests.post",
            return_value=graph_response({"phrases": PHRASES}),
        ) as post:
            heard = meeting_speech.transcribe(
                audio, settings, speakers=1, phrases=["ERPNext", " ", "ERPNext"]
            )

        self.assertEqual(heard, PHRASES)
        self.assertEqual(
            post.call_args.args[0], ENDPOINT + "/speechtotext/transcriptions:transcribe"
        )
        self.assertEqual(post.call_args.kwargs["params"], {"api-version": "2025-10-15"})
        self.assertEqual(
            post.call_args.kwargs["headers"],
            {"Ocp-Apim-Subscription-Key": "test-speech-key"},
        )
        definition = json.loads(post.call_args.kwargs["files"]["definition"][1])
        self.assertEqual(
            definition["enhancedMode"], {"enabled": True, "task": "transcribe"}
        )
        # at least two voices told apart; Malayalam and English both detected
        self.assertEqual(definition["diarization"], {"enabled": True, "maxSpeakers": 2})
        self.assertNotIn("locales", definition)
        self.assertEqual(definition["phraseList"], {"phrases": ["ERPNext"]})

        enable_teams_meetings(speech_language="Malayalam (ml-IN)")
        with patch(
            "helpdesk.meeting_speech.requests.post",
            return_value=graph_response({"phrases": []}),
        ) as post:
            meeting_speech.transcribe(audio, teams_meetings.get_settings(), speakers=4)
        definition = json.loads(post.call_args.kwargs["files"]["definition"][1])
        self.assertEqual(definition["locales"], ["ml-IN"])

    def test_a_refusal_never_shows_the_key(self):
        audio = frappe.get_site_path("private", "files", "ai-mom-test.flac")
        with open(audio, "wb") as file:
            file.write(b"flac")
        self.addCleanup(os.remove, audio)

        for status, retryable in ((401, False), (429, True), (500, True), (400, False)):
            with patch(
                "helpdesk.meeting_speech.requests.post",
                return_value=graph_response(
                    {"error": {"code": "Bad", "message": "nope"}}, status
                ),
            ), self.assertRaises(meeting_speech.SpeechError) as raised:
                meeting_speech.transcribe(
                    audio, teams_meetings.get_settings(), speakers=2
                )
            self.assertEqual(raised.exception.retryable, retryable)
            self.assertNotIn("test-speech-key", str(raised.exception))

    def test_ffmpeg_takes_out_mono_16khz_flac(self):
        folder = frappe.get_site_path("private", "files")
        video = os.path.join(folder, "ai-mom-test.mp4")
        audio = os.path.join(folder, "ai-mom-test-out.flac")
        self.addCleanup(
            lambda: [os.remove(p) for p in (video, audio) if os.path.exists(p)]
        )
        # a second of stereo tone, as an MP4
        subprocess.run(
            [
                meeting_speech.ffmpeg(),
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=1",
                "-ac",
                "2",
                "-c:a",
                "aac",
                video,
            ],
            check=True,
        )

        meeting_speech.to_flac(video, audio)

        with open(audio, "rb") as file:
            self.assertEqual(file.read(4), b"fLaC")
        with self.assertRaises(meeting_speech.SpeechError):
            meeting_speech.to_flac(audio + ".missing", audio)

    def test_the_recording_streams_to_disk(self):
        meeting = frappe._dict(organizer="anu@tbo.example", online_meeting_id=ONLINE_ID)
        path = frappe.get_site_path("private", "files", "ai-mom-test.mp4")
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        response = MagicMock(status_code=200)
        response.iter_content.return_value = [b"ab", b"cd"]
        response.__enter__.return_value = response

        # the object ID lookup refused: the organizer's email does instead
        refused = patch(
            "helpdesk.teams_meetings.requests.request",
            return_value=graph_response({"error": {"code": "Forbidden"}}, 403),
        )
        with patch.object(teams_meetings, "access_token", return_value="t"), patch(
            "helpdesk.teams_meetings.requests.get", return_value=response
        ) as get, refused:
            teams_meetings.download_recording(meeting, "rec-1", path)

        self.assertTrue(
            get.call_args.args[0].endswith(
                f"/users/anu%40tbo.example/onlineMeetings/{ONLINE_ID}/recordings/rec-1/content"
            )
        )
        self.assertTrue(get.call_args.kwargs["stream"])
        with open(path, "rb") as file:
            self.assertEqual(file.read(), b"abcd")

        response.status_code = 403
        response.json.return_value = {
            "error": {"code": "Forbidden", "message": "No policy"}
        }
        with patch.object(
            teams_meetings, "access_token", return_value="t"
        ), patch.object(
            teams_meetings, "token_roles", return_value=[teams_meetings.RECORDING_ROLE]
        ), patch(
            "helpdesk.teams_meetings.requests.get", return_value=response
        ), refused:
            with self.assertRaisesRegex(teams_meetings.GraphError, "access policy"):
                teams_meetings.download_recording(meeting, "rec-1", path)
