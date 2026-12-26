# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""The MOM of a Teams meeting, drafted by AI from its transcript (docs/meeting-ai-minutes.md).

1. A Teams meeting made in TBO Support is set to record and transcribe on its own
   (`prepare_recording`, from `HD Meeting.schedule_in_teams`).
2. Every 15 minutes, `draft_minutes` looks at the Teams meetings that have ended, have no
   minutes and no draft yet: it reads the transcript from Teams, and the AI ("Meeting
   minutes" in AI models) translates it (mostly Malayalam) and writes the MOM in English.
3. Only the draft is kept, on the meeting (`ai_minutes_draft`); the transcript is never
   stored. The organizer is told, opens it in the MOM dialog (`get_minutes` gives the
   draft), corrects it, picks each action item's project and saves it as the minutes.

Off until HD Meeting Settings → "Record Teams meetings and draft the MOM with AI" is on.
"""

import json
import re

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, getdate, now_datetime

from helpdesk import teams_meetings
from helpdesk.helpdesk.doctype.hd_meeting.hd_meeting import (
    CANCELLED,
    COMPLETED,
    SCHEDULED,
)

MINUTES = "HD Meeting Minutes"
JOB = "minutes"
READY = "Ready"
FAILED = "Failed"
# Teams writes the transcript a few minutes after the meeting; look from then
WAIT_AFTER_END_MINUTES = 10
# and give up a day after it ended (no transcript: not recorded, or nobody spoke)
GIVE_UP_AFTER_HOURS = 24
# meetings drafted per run, so one run stays short
BATCH = 10
# an hour's talk is about 60,000 characters; a much longer one is cut, its end kept out
MAX_TRANSCRIPT_CHARS = 150_000
SAVEPOINT = "ai_meeting_minutes"

SYSTEM_PROMPT = """You write the Minutes of Meeting (MOM) of a meeting held on Microsoft Teams by TBO (Team Back Office: ERPNext implementation, mobile apps, websites, digital marketing), from the meeting's transcript.

The transcript was made by Teams' speech-to-text. The people mostly speak Malayalam, written in Malayalam script, in Latin letters (Manglish), or mixed with English, and the speech-to-text makes mistakes. Work out what was said and write everything in clear, plain English. Never copy Malayalam into the MOM.

Answer with JSON only, in this shape:
{"agenda": "...", "discussion_points": [{"discussion": "...", "outcome": "..."}], "action_items": [{"action": "...", "responsible": "...", "deadline": "YYYY-MM-DD or empty"}], "next_meeting": "..."}

Rules:
- agenda: one or two sentences on what the meeting was for; start from the planned agenda given, and correct it by what was actually discussed.
- discussion_points: each topic discussed, in order, as a short sentence; outcome: what was decided or agreed, or empty when nothing was.
- action_items: each thing someone agreed to do, starting with a verb. responsible: exactly one of the people's names given, or the client's name, or "Client" for someone on the client's side; empty when it isn't clear who. deadline: the date it is due as YYYY-MM-DD, worked out from the meeting date (for example "by Friday"); empty when none was said.
- next_meeting: when the next meeting was agreed, in words (for example "Monday 4 January 2027, 11:00"); empty when none was.
- Use only what was said in the meeting. Never invent names, dates, amounts or decisions. Leave out small talk and greetings.
- Keep each sentence short. No Markdown."""


# --- 1. recording ---


def is_enabled() -> bool:
    return teams_meetings.is_enabled() and bool(
        teams_meetings.get_settings().get("ai_minutes")
    )


def prepare_recording(meeting):
    """Sets a new Teams meeting to record and transcribe on its own; the caller saves. A
    failure (a missing permission, say) never stops the meeting being made: it is noted
    on the meeting and logged, and that meeting gets no AI draft."""
    if not is_enabled():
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
    """Every 15 minutes: drafts the MOM of the Teams meetings that have ended."""
    if not is_enabled():
        return
    now = now_datetime()
    Meeting = frappe.qb.DocType("HD Meeting")
    Minutes = frappe.qb.DocType(MINUTES)
    names = (
        frappe.qb.from_(Meeting)
        .select(Meeting.name)
        .where(Meeting.online_meeting_id.isnotnull())
        .where(Meeting.online_meeting_id != "")
        .where(Meeting.status != CANCELLED)
        .where(Meeting.ai_minutes_status.isnull() | (Meeting.ai_minutes_status == ""))
        .where(Meeting.ends_on <= add_to_date(now, minutes=-WAIT_AFTER_END_MINUTES))
        .where(Meeting.name.notin(frappe.qb.from_(Minutes).select(Minutes.meeting)))
        .orderby(Meeting.ends_on)
        .limit(BATCH)
        .run(pluck=True)
    )
    for name in names:
        frappe.db.savepoint(SAVEPOINT)
        try:
            draft_one(name)
        except teams_meetings.GraphError as e:
            frappe.db.rollback(save_point=SAVEPOINT)
            if e.is_global:
                # sign-in, throttling or an outage: every other meeting would fail too
                frappe.log_error(title=_("AI MOM: Teams unavailable"), message=str(e))
                return
            _give_up(name, _("Teams refused the transcript: {0}").format(e))
        except Exception:
            # the AI failed (a key, a limit, an outage): try again next run, until the day is out
            frappe.db.rollback(save_point=SAVEPOINT)
            frappe.log_error(title=_("AI MOM failed for {0}").format(name))
            _maybe_give_up(name, _("The AI couldn't write the MOM. It will try again."))
        frappe.db.commit()


def draft_one(name: str):
    """Reads the meeting's transcript and stores the AI's MOM as its draft; without a
    transcript yet, waits (and gives up a day after the meeting)."""
    meeting = frappe.get_doc("HD Meeting", name)
    found = teams_meetings.transcripts(meeting)
    text = "\n\n".join(t for t in (plain_text(r["text"]) for r in found) if t)
    if not text:
        _maybe_give_up(
            name,
            _(
                "Teams has no transcript of this meeting: it wasn't recorded, or nobody spoke."
            ),
        )
        return
    draft = write_minutes(meeting, text)
    values = {
        "ai_minutes_status": READY,
        "ai_minutes_note": _("Drafted by AI from the Teams transcript on {0}.").format(
            frappe.utils.format_datetime(now_datetime(), "d MMM yyyy, HH:mm")
        ),
        "ai_minutes_draft": json.dumps(draft),
    }
    # held in Teams but never started here: the transcript says it took place
    if meeting.status == SCHEDULED:
        values.update(
            status=COMPLETED,
            started_at=_teams_time(found[0].get("createdDateTime"))
            or meeting.starts_on,
            completed_at=_teams_time(found[-1].get("endDateTime")) or meeting.ends_on,
        )
    frappe.db.set_value("HD Meeting", name, values, update_modified=False)
    if values.get("status") == COMPLETED:
        # completed from its transcript: its people's time is logged as if stopped here
        frappe.get_doc("HD Meeting", name).log_timesheets()
    _tell_organizer(meeting)


def write_minutes(meeting, transcript: str) -> dict:
    """The AI's MOM for the meeting, from its transcript, checked into the minutes' shape."""
    from helpdesk.ai_engine import call_haiku

    people = [
        frappe.utils.get_fullname(meeting.scheduled_by) if meeting.scheduled_by else ""
    ] + [a.full_name or a.email for a in meeting.attending()]
    message = {
        "meeting": meeting.subject,
        "date": str(getdate(meeting.starts_on)),
        "weekday": getdate(meeting.starts_on).strftime("%A"),
        "client": meeting.client or "",
        "planned_agenda": meeting.agenda or "",
        "people": [p for p in dict.fromkeys(people) if p],
        "transcript": transcript[:MAX_TRANSCRIPT_CHARS],
    }
    answer = call_haiku(SYSTEM_PROMPT, json.dumps(message, ensure_ascii=False), job=JOB)
    return clean_draft(answer.get("response"))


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


def _maybe_give_up(name: str, note: str):
    """Waits for the next run, or gives up a day after the meeting ended."""
    ends_on = frappe.db.get_value("HD Meeting", name, "ends_on")
    if now_datetime() >= add_to_date(get_datetime(ends_on), hours=GIVE_UP_AFTER_HOURS):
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
    from helpdesk.work_reminders import notify_users

    if not meeting.scheduled_by:
        return
    notify_users(
        [meeting.scheduled_by],
        meeting.doctype,
        meeting.name,
        _(
            "The AI has drafted the MOM of the meeting on {0}: {1}. Check it, pick each action item's project and save it."
        ).format(meeting.when_label(), meeting.subject),
        chat_or_email=False,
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
