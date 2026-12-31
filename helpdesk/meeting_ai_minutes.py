# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""The MOM of a Teams meeting, drafted by AI from what was said (docs/meeting-ai-minutes.md).

1. A Teams meeting made in TBO Support is set to record on its own (`prepare_recording`,
   from `HD Meeting.schedule_in_teams`); while trying it out, only the listed organizers'.
2. Every 15 minutes, `draft_minutes` looks at the Teams meetings that have ended, have no
   minutes and no draft yet:
   - Azure Speech (the default; Teams has no Malayalam): once Teams has the recording, a
     long job (`transcribe_and_draft`) downloads it, takes out the sound and has Azure LLM
     Speech turn it into text (`helpdesk.meeting_speech`);
   - Teams transcript: reads Teams' own transcript.
   The AI ("Meeting minutes" job) translates the text (mostly Malayalam) and writes the MOM
   in English.
3. Only the draft is kept, on the meeting (`ai_minutes_draft`): the recording's files are
   deleted at once and the text is held in the cache only until the draft is written. The
   organizer is told, opens it in the MOM dialog (`get_minutes` gives the draft), corrects
   it, picks each action item's project and saves it as the minutes.

Off until HD Meeting Settings → "Record Teams meetings and draft the MOM with AI" is on.
"""

import json
import os
import re
import tempfile

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, getdate, now_datetime

from helpdesk import meeting_speech, teams_meetings
from helpdesk.helpdesk.doctype.hd_meeting.hd_meeting import (
    CANCELLED,
    COMPLETED,
    IN_PROGRESS,
    SCHEDULED,
)

MINUTES = "HD Meeting Minutes"
JOB = "minutes"
READY = "Ready"
FAILED = "Failed"
TRANSCRIBING = "Transcribing"
# Teams saves the recording and the transcript a minute or two after the meeting; look
# from then. A meeting stopped here ends when it was stopped, any other at its planned end
WAIT_AFTER_END_MINUTES = 3
# one started here but never stopped: taken as over an hour after its planned end
FORGOTTEN_STOP_MINUTES = 60
# looked at every run for an hour after it ended; still waiting then, every 15 minutes.
# A failed try (Azure busy, the AI down) also waits 15 minutes before the next
LOOK_OFTEN_FOR_MINUTES = 60
LOOK_LATER_EVERY_MINUTES = 15
LOOKED_CACHE_KEY = "helpdesk:ai_mom_looked:{0}"
# and give up a day after it ended (nothing to read: not recorded, or nobody spoke)
GIVE_UP_AFTER_HOURS = 24
# the long job: downloading an hour's recording and transcribing it takes minutes
JOB_TIMEOUT_SECONDS = 3600
# Azure's text, held until the draft is written, so a failed AI call doesn't pay for it twice
TRANSCRIPT_CACHE_KEY = "helpdesk:ai_mom_transcript:{0}"
# what was heard, kept a day for the organizer to check the draft against, while
# "Show What Was Heard, For A Day" is ticked (otherwise only the MOM is kept)
HEARD_CACHE_KEY = "helpdesk:ai_mom_heard:{0}"
HEARD_KEPT_HOURS = 24
# what was said in one recording, of a meeting held more than once
RECORDING_CACHE_KEY = "helpdesk:ai_mom_recording:{0}:{1}"
# less said than this: nobody really spoke, and there is nothing to draft from
MIN_TRANSCRIPT_CHARS = 40
# meetings drafted per run, so one run stays short
BATCH = 10
# the answer's room: a model that thinks first (DeepSeek, translating Malayalam) used all
# of the usual 8,192 on an 8-minute meeting and was cut off before the MOM
MINUTES_TOKEN_BUDGETS = (16384, 32768)
# an hour's talk is about 60,000 characters; a much longer one is cut, its end kept out
MAX_TRANSCRIPT_CHARS = 150_000
SAVEPOINT = "ai_meeting_minutes"

SYSTEM_PROMPT = """You write the Minutes of Meeting (MOM) of a meeting held on Microsoft Teams by TBO (Team Back Office: ERPNext implementation, mobile apps, websites, digital marketing), from the meeting's transcript.

The transcript was made by speech-to-text. The people mostly speak Malayalam, written in Malayalam script, in Latin letters (Manglish), or mixed with English, and the speech-to-text makes mistakes. Work out what was said and write everything in clear, plain English. Never copy Malayalam into the MOM.

A line may start with the time it was said, as [mm:ss], and then who said it: a name, or a number (Speaker 1) when the voices were only told apart. Work out who a numbered speaker is from what they say and the people given; use a name only when it is clear.

Answer with JSON only, in this shape:
{"agenda": "...", "discussion_points": [{"discussion": "...", "outcome": "..."}], "action_items": [{"action": "...", "responsible": "...", "deadline": "YYYY-MM-DD or empty"}], "next_meeting": "..."}

Rules:
- agenda: one or two sentences on what the meeting was for; start from the planned agenda given, and correct it by what was actually discussed.
- discussion_points: each topic discussed, in order, as a short sentence; outcome: what was decided or agreed, or empty when nothing was.
- action_items: each thing someone agreed to do, starting with a verb. responsible: exactly one of the people's names given, or the client's name, or "Client" for someone on the client's side; empty when it isn't clear who. deadline: the date it is due as YYYY-MM-DD, worked out from the meeting date (for example "by Friday"); empty when none was said.
- next_meeting: when the next meeting was agreed, in words (for example "Monday 4 January 2027, 11:00"); empty when none was.
- discussion: when the transcript has times, end it with the time the topic came up, as (at mm:ss), so the organizer can check it against the recording. Never put times in action items.
- Use only what was said in the meeting. Never invent names, dates, amounts or decisions; leave a field empty when it wasn't discussed. Leave out small talk and greetings.
- A name, number, amount or date that isn't clear in the transcript: write it as best you can, followed by "(to confirm)".
- Keep each sentence short. No Markdown."""


# --- 1. recording ---


def is_enabled() -> bool:
    return teams_meetings.is_enabled() and bool(
        teams_meetings.get_settings().get("ai_minutes")
    )


def uses_azure() -> bool:
    """Azure Speech turns the recording into text (the default), not Teams' transcript."""
    service = teams_meetings.get_settings().get("speech_service")
    return (service or teams_meetings.AZURE_SPEECH) == teams_meetings.AZURE_SPEECH


def records(meeting) -> bool:
    """Whether the meeting is recorded for the AI MOM: every Teams meeting, or while it is
    tried out, only those organized or scheduled by the people listed in the settings."""
    listed = {
        email.casefold()
        for email in re.split(
            r"[\s,;]+", teams_meetings.get_settings().get("ai_minutes_only_for") or ""
        )
        if email
    }
    if not listed:
        return True
    people = {(meeting.get(f) or "").casefold() for f in ("organizer", "scheduled_by")}
    return bool(listed & people)


def prepare_recording(meeting):
    """Sets a new Teams meeting to record and transcribe on its own; the caller saves. A
    failure (a missing permission, say) never stops the meeting being made: it is noted
    on the meeting and logged, and that meeting gets no AI draft."""
    if not is_enabled() or not records(meeting):
        return
    try:
        meeting.online_meeting_id = teams_meetings.record_automatically(meeting)
    except teams_meetings.GraphError as e:
        meeting.ai_minutes_status = FAILED
        meeting.ai_minutes_note = _(
            "Couldn't set the meeting to record automatically: {0}"
        ).format(e)
        frappe.log_error(
            title=_("Teams recording not turned on for {0}").format(meeting.name),
            message=str(e),
        )


# --- 2. the draft, after the meeting ---


def draft_minutes():
    """Every scheduler run (a few minutes apart): drafts the MOM of the Teams meetings
    that ended a few minutes ago (with Azure Speech, hands each one with a recording to
    the long job), so it is there soon after the meeting."""
    if not is_enabled():
        return
    azure = uses_azure()
    if azure:
        _requeue_lost_jobs()
    names = _due_meetings(now_datetime())
    for name in names:
        frappe.db.savepoint(SAVEPOINT)
        try:
            if azure:
                queue_transcription(name)
            else:
                draft_one(name)
        except teams_meetings.GraphError as e:
            frappe.db.rollback(save_point=SAVEPOINT)
            if e.is_global:
                # sign-in, throttling or an outage: every other meeting would fail too
                frappe.log_error(title=_("AI MOM: Teams unavailable"), message=str(e))
                return
            what = _("the recording") if azure else _("the transcript")
            _give_up(name, _("Teams refused {0}: {1}").format(what, e))
        except Exception:
            # the AI failed (a key, a limit, an outage): try again in a while, until the
            # day is out
            frappe.db.rollback(save_point=SAVEPOINT)
            frappe.log_error(title=_("AI MOM failed for {0}").format(name))
            _maybe_give_up(name, _("The AI couldn't write the MOM. It will try again."))
            _rest(name)
        frappe.db.commit()


def _due_meetings(now) -> list[str]:
    """The Teams meetings to draft now, newest first: ended WAIT_AFTER_END_MINUTES ago
    (stopped here, or past their planned end) and without a MOM; one still waiting an
    hour after it ended only every LOOK_LATER_EVERY_MINUTES, so it doesn't crowd out the
    rest nor ask Teams every few minutes all day; one whose last try failed (`_rest`)
    not until that wait is over."""
    Meeting = frappe.qb.DocType("HD Meeting")
    Minutes = frappe.qb.DocType(MINUTES)
    looked_from = add_to_date(now, minutes=-WAIT_AFTER_END_MINUTES)
    stopped_here = (Meeting.status == COMPLETED) & Meeting.completed_at.isnotnull()
    not_stopped_here = (Meeting.status != COMPLETED) | Meeting.completed_at.isnull()
    ended = (
        (stopped_here & (Meeting.completed_at <= looked_from))
        | (
            not_stopped_here
            & (Meeting.status != IN_PROGRESS)
            & (Meeting.ends_on <= looked_from)
        )
        | (
            (Meeting.status == IN_PROGRESS)
            & (Meeting.ends_on <= add_to_date(now, minutes=-FORGOTTEN_STOP_MINUTES))
        )
    )
    rows = (
        frappe.qb.from_(Meeting)
        .select(Meeting.name, Meeting.status, Meeting.ends_on, Meeting.completed_at)
        .where(Meeting.online_meeting_id.isnotnull())
        .where(Meeting.online_meeting_id != "")
        .where(Meeting.status != CANCELLED)
        .where(Meeting.ai_minutes_status.isnull() | (Meeting.ai_minutes_status == ""))
        .where(ended)
        .where(Meeting.name.notin(frappe.qb.from_(Minutes).select(Minutes.meeting)))
        .orderby(Meeting.ends_on, order=frappe.qb.desc)
        .limit(BATCH * 5)
        .run(as_dict=True)
    )
    long_ago = add_to_date(now, minutes=-LOOK_OFTEN_FOR_MINUTES)
    names = []
    for row in rows:
        if len(names) == BATCH:
            break
        ended_at = (
            row.completed_at
            if row.status == COMPLETED and row.completed_at
            else row.ends_on
        )
        if frappe.cache.get_value(LOOKED_CACHE_KEY.format(row.name), expires=True):
            continue
        if get_datetime(ended_at) <= long_ago:
            _rest(row.name)
        names.append(row.name)
    return names


def _rest(name: str):
    """The meeting isn't looked at again for LOOK_LATER_EVERY_MINUTES."""
    frappe.cache.set_value(
        LOOKED_CACHE_KEY.format(name), 1, expires_in_sec=LOOK_LATER_EVERY_MINUTES * 60
    )


def draft_one(name: str):
    """Reads the meeting's transcript and stores the AI's MOM as its draft; without a
    transcript yet, waits (and gives up a day after the meeting)."""
    meeting = frappe.get_doc("HD Meeting", name)
    found = teams_meetings.transcripts(meeting)
    text = "\n\n".join(t for t in (plain_text(r["text"]) for r in found) if t)
    keep_heard(name, text)
    if not text:
        _maybe_give_up(
            name,
            _(
                "Teams has no transcript of this meeting: it wasn't recorded, or nobody spoke."
            ),
        )
        return
    draft = write_minutes(meeting, text)
    if not has_content(draft):
        _give_up(name, nothing_to_note())
        return
    _keep_draft(meeting, draft, _("the Teams transcript"), found)


def _keep_draft(meeting, draft: dict, source: str, held: list[dict]):
    """Stores the AI's draft on the meeting and tells the organizer. A meeting held in
    Teams but never started here is marked Completed, with the times Teams gives for
    `held` (its transcripts or recordings), and its people's time is logged."""
    values = {
        "ai_minutes_status": READY,
        "ai_minutes_note": _("Drafted by AI from {0} on {1}.").format(
            source, frappe.utils.format_datetime(now_datetime(), "d MMM yyyy, HH:mm")
        ),
        "ai_minutes_draft": json.dumps(draft),
    }
    if meeting.status == SCHEDULED:
        values.update(
            status=COMPLETED,
            started_at=_teams_time(held[0].get("createdDateTime")) or meeting.starts_on,
            completed_at=_teams_time(held[-1].get("endDateTime")) or meeting.ends_on,
        )
    frappe.db.set_value("HD Meeting", meeting.name, values, update_modified=False)
    if values.get("status") == COMPLETED:
        # completed from Teams: its people's time is logged as if stopped here
        frappe.get_doc("HD Meeting", meeting.name).log_timesheets()
    _tell_organizer(meeting)


# --- 2b. Azure Speech: the recording, turned into text in a long job ---


def queue_transcription(name: str):
    """Once Teams has the meeting's recording, the long job takes it from here; until
    then the meeting waits (and gives up a day after it ended)."""
    meeting = frappe.get_doc("HD Meeting", name)
    if not teams_meetings.recordings(meeting):
        _maybe_give_up(
            name,
            _(
                "Teams has no recording of this meeting: it wasn't recorded, or Teams is still saving it."
            ),
        )
        return
    frappe.db.set_value(
        "HD Meeting",
        name,
        {
            "ai_minutes_status": TRANSCRIBING,
            "ai_minutes_note": _("Turning the recording into text."),
        },
        update_modified=False,
    )
    _enqueue(name)


def _job_id(name: str) -> str:
    return f"ai-mom-{name}"


def _enqueue(name: str):
    frappe.enqueue(
        "helpdesk.meeting_ai_minutes.transcribe_and_draft",
        queue="long",
        timeout=JOB_TIMEOUT_SECONDS,
        job_id=_job_id(name),
        deduplicate=True,
        enqueue_after_commit=True,
        meeting=name,
    )


def _requeue_lost_jobs():
    """A meeting left Transcribing with no job behind it (a worker restarted, the job
    timed out): queued again, or given up a day after the meeting."""
    from frappe.utils.background_jobs import is_job_enqueued

    for name in frappe.get_all(
        "HD Meeting",
        filters={"ai_minutes_status": TRANSCRIBING},
        pluck="name",
        limit=BATCH,
    ):
        if is_job_enqueued(_job_id(name)):
            continue
        if _past_give_up(name):
            _give_up(name, _("Turning the recording into text didn't finish."))
        else:
            _enqueue(name)


def transcribe_and_draft(meeting: str):
    """The long job: the meeting's recordings turned into text by Azure Speech, and the
    MOM drafted from it. What may pass (Azure busy, Teams down, the AI failing) waits for
    the next run, until the day is out; anything else gives up with the reason."""
    name = meeting
    if frappe.db.get_value("HD Meeting", name, "ai_minutes_status") != TRANSCRIBING:
        return
    frappe.db.savepoint(SAVEPOINT)
    try:
        draft_from_recording(name)
    except teams_meetings.GraphError as e:
        frappe.db.rollback(save_point=SAVEPOINT)
        frappe.log_error(
            title=_("AI MOM: Teams refused {0}").format(name), message=str(e)
        )
        if e.is_global:
            _try_later(name, _("Teams couldn't be reached. It will try again."))
        else:
            _give_up(name, _("Teams refused the recording: {0}").format(e))
    except meeting_speech.SpeechError as e:
        frappe.db.rollback(save_point=SAVEPOINT)
        frappe.log_error(
            title=_("AI MOM: Azure Speech failed for {0}").format(name), message=str(e)
        )
        if e.retryable:
            _try_later(name, str(e))
        else:
            _give_up(name, str(e))
    except Exception:
        frappe.db.rollback(save_point=SAVEPOINT)
        frappe.log_error(title=_("AI MOM failed for {0}").format(name))
        _try_later(name, _("The AI couldn't write the MOM. It will try again."))


def draft_from_recording(name: str):
    """Azure's text of the meeting's recordings (from the cache when a try before got that
    far), then the AI's draft from it."""
    meeting = frappe.get_doc("HD Meeting", name)
    found = teams_meetings.recordings(meeting)
    if not found:
        _try_later(name, _("Teams has no recording of this meeting any more."))
        return
    key = TRANSCRIPT_CACHE_KEY.format(name)
    # expires: read from Redis, not from what this request remembers of the key
    text = frappe.cache.get_value(key, expires=True)
    if text is None:
        text = transcribe_recordings(meeting, found)
        frappe.cache.set_value(key, text, expires_in_sec=GIVE_UP_AFTER_HOURS * 3600)
        for recording in found:
            frappe.cache.delete_value(RECORDING_CACHE_KEY.format(name, recording["id"]))
    keep_heard(name, text)
    if len(text.strip()) < MIN_TRANSCRIPT_CHARS:
        frappe.cache.delete_value(key)
        _give_up(
            name,
            _(
                "The recording has almost no speech in it (silent, or the sound was poor), so no MOM was drafted."
            ),
        )
        return
    draft = write_minutes(meeting, text)
    # only the MOM is kept
    if not has_content(draft):
        frappe.cache.delete_value(key)
        _give_up(name, nothing_to_note())
        return
    _keep_draft(meeting, draft, _("the meeting's recording"), found)
    frappe.cache.delete_value(key)


def transcribe_recordings(meeting, found: list[dict]) -> str:
    """Each recording downloaded, its sound taken out and sent to Azure Speech, one at a
    time; the files are deleted as soon as they are used. A meeting held more than once is
    one text, its times counted from the first recording's start. Each recording's words are
    kept until all are done: one failing doesn't pay for the others again."""
    settings = teams_meetings.get_settings()
    people = meeting_people(meeting)
    phrases = (settings.get("speech_phrases") or "").splitlines() + people
    if meeting.client:
        phrases.append(meeting.client)
    first = _teams_time(found[0].get("createdDateTime"))
    parts = []
    with tempfile.TemporaryDirectory(prefix="ai-mom-") as folder:
        for i, recording in enumerate(found):
            kept = RECORDING_CACHE_KEY.format(meeting.name, recording["id"])
            phrases_said = frappe.cache.get_value(kept, expires=True)
            if phrases_said is None:
                video = os.path.join(folder, f"{i}.mp4")
                audio = os.path.join(folder, f"{i}.flac")
                teams_meetings.download_recording(meeting, recording["id"], video)
                meeting_speech.to_flac(video, audio)
                os.remove(video)
                phrases_said = meeting_speech.transcribe(
                    audio, settings, speakers=len(people), phrases=phrases
                )
                os.remove(audio)
                frappe.cache.set_value(
                    kept, phrases_said, expires_in_sec=GIVE_UP_AFTER_HOURS * 3600
                )
            start = _teams_time(recording.get("createdDateTime"))
            offset = (
                int((start - first).total_seconds() * 1000) if start and first else 0
            )
            parts.append(meeting_speech.as_text(phrases_said, max(offset, 0)))
    return "\n\n".join(p for p in parts if p)


def _try_later(name: str, note: str):
    """Back to waiting, tried again in LOOK_LATER_EVERY_MINUTES (not at the next run, a
    minute on, downloading the recording again); given up a day after the meeting."""
    if _past_give_up(name):
        _give_up(name, note)
        return
    frappe.db.set_value(
        "HD Meeting",
        name,
        {"ai_minutes_status": "", "ai_minutes_note": note},
        update_modified=False,
    )
    _rest(name)


def meeting_people(meeting) -> list[str]:
    """The names of whoever scheduled the meeting and the people in it."""
    people = [
        frappe.utils.get_fullname(meeting.scheduled_by) if meeting.scheduled_by else ""
    ] + [a.full_name or a.email for a in meeting.attending()]
    return [p for p in dict.fromkeys(people) if p]


def write_minutes(meeting, transcript: str) -> dict:
    """The AI's MOM for the meeting, from its transcript, checked into the minutes' shape."""
    from helpdesk.ai_engine import call_haiku

    message = {
        "meeting": meeting.subject,
        "date": str(getdate(meeting.starts_on)),
        "weekday": getdate(meeting.starts_on).strftime("%A"),
        "client": meeting.client or "",
        "planned_agenda": meeting.agenda or "",
        "people": meeting_people(meeting),
        "transcript": transcript[:MAX_TRANSCRIPT_CHARS],
    }
    answer = call_haiku(
        SYSTEM_PROMPT,
        json.dumps(message, ensure_ascii=False),
        job=JOB,
        budgets=MINUTES_TOKEN_BUDGETS,
    )
    response = answer.get("response")
    if not isinstance(response, dict) or response.get("parse_error"):
        # cut off (out of room) or not the JSON asked for: an AI failure, tried again in a
        # while, never an empty draft
        raise AIAnswerError(
            _(
                "The AI's answer wasn't a MOM: it was cut off, or not in the form asked for."
            )
        )
    return clean_draft(response)


def keep_heard(name: str, text: str):
    """What was heard, kept HEARD_KEPT_HOURS for the organizer to check the draft against,
    while the settings say so; in the cache only, never in the database."""
    if text and teams_meetings.get_settings().get("ai_minutes_show_heard"):
        frappe.cache.set_value(
            HEARD_CACHE_KEY.format(name), text, expires_in_sec=HEARD_KEPT_HOURS * 3600
        )


def heard(name: str) -> str | None:
    """What was heard in the meeting, while it is kept and the settings show it."""
    if not teams_meetings.get_settings().get("ai_minutes_show_heard"):
        return None
    return frappe.cache.get_value(HEARD_CACHE_KEY.format(name), expires=True)


class AIAnswerError(Exception):
    """The AI answered, but not with a MOM that can be read."""


def has_content(draft: dict) -> bool:
    """A draft worth reviewing: something discussed, or something to do."""
    return bool(draft["discussion_points"] or draft["action_items"])


def nothing_to_note() -> str:
    return _(
        "The AI found nothing to note in what was said (no discussion, no actions), so no MOM was drafted. Write it with Create MOM."
    )


def clean_draft(response) -> dict:
    """The AI's answer as the minutes take it: only the fields they have, text trimmed,
    rows without text dropped, a deadline only when it is a real date."""
    data = response if isinstance(response, dict) else {}

    def text(value) -> str:
        return str(value or "").strip()

    def rows(key):
        value = data.get(key)
        return (
            [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []
        )

    def date(value) -> str:
        value = text(value)
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return ""
        try:
            return str(getdate(value))
        except Exception:
            return ""

    return {
        "agenda": text(data.get("agenda")),
        "next_meeting": text(data.get("next_meeting")),
        "discussion_points": [
            {"discussion": text(r.get("discussion")), "outcome": text(r.get("outcome"))}
            for r in rows("discussion_points")
            if text(r.get("discussion"))
        ],
        "action_items": [
            {
                "action": text(r.get("action")),
                "responsible": text(r.get("responsible")),
                "deadline": date(r.get("deadline")),
            }
            for r in rows("action_items")
            if text(r.get("action"))
        ],
    }


def plain_text(vtt: str) -> str:
    """A WebVTT transcript as "Speaker: what they said" lines, one per turn: no times,
    no cue numbers, and a speaker's cues in a row joined."""
    turns: list[list[str]] = []
    for line in (vtt or "").splitlines():
        line = line.strip()
        if (
            not line
            or line == "WEBVTT"
            or "-->" in line
            or line.isdigit()
            or line.startswith(("NOTE", "STYLE", "REGION"))
        ):
            continue
        match = re.match(r"<v\s+([^>]*)>(.*?)(?:</v>)?$", line)
        speaker, said = (
            (match.group(1).strip(), match.group(2)) if match else ("", line)
        )
        said = re.sub(r"<[^>]+>", "", said).strip()
        if not said:
            continue
        if turns and turns[-1][0] == speaker:
            turns[-1][1] += " " + said
        else:
            turns.append([speaker, said])
    return "\n".join(f"{who}: {said}" if who else said for who, said in turns)


def _teams_time(value: str | None):
    if not value:
        return None
    return teams_meetings.system_time({"dateTime": value.rstrip("Z")})


def _past_give_up(name: str) -> bool:
    ends_on = frappe.db.get_value("HD Meeting", name, "ends_on")
    return now_datetime() >= add_to_date(
        get_datetime(ends_on), hours=GIVE_UP_AFTER_HOURS
    )


def _maybe_give_up(name: str, note: str):
    """Waits for the next run, or gives up a day after the meeting ended."""
    if _past_give_up(name):
        _give_up(name, note)
    else:
        frappe.db.set_value(
            "HD Meeting", name, "ai_minutes_note", note, update_modified=False
        )


def _give_up(name: str, note: str):
    frappe.db.set_value(
        "HD Meeting",
        name,
        {"ai_minutes_status": FAILED, "ai_minutes_note": note},
        update_modified=False,
    )


def _tell_organizer(meeting):
    if not meeting.scheduled_by:
        return
    meeting.notify(
        [meeting.scheduled_by],
        lambda zone: _(
            "The AI has drafted the MOM of the meeting on {0}: {1}. Check it, pick each action item's project and save it."
        ).format(meeting.when_label(zone), meeting.subject),
        once=True,
    )


# --- 3. the draft, in the MOM dialog ---


def draft_for(meeting) -> dict | None:
    """The AI's draft of the meeting's MOM, while its minutes aren't saved yet."""
    if meeting.get("ai_minutes_status") != READY or not meeting.get("ai_minutes_draft"):
        return None
    try:
        draft = json.loads(meeting.ai_minutes_draft)
    except ValueError:
        return None
    return draft if isinstance(draft, dict) else None


def forget_draft(meeting_name: str):
    """Once the minutes are saved they are the MOM: the draft goes."""
    frappe.db.set_value(
        "HD Meeting", meeting_name, "ai_minutes_draft", None, update_modified=False
    )
