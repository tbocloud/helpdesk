"""Microsoft Teams meetings through Microsoft Graph.

The hub signs in as the Entra app chosen in HD Meeting Settings (client
credentials, no user sign-in), using the Connected App's client ID, secret and
token URL with the Graph scope. The app needs the Graph *application*
permission Calendars.ReadWrite with admin consent; an Exchange
ApplicationAccessPolicy should limit it to staff mailboxes. Offboarding
(helpdesk.offboarding) reads the directory with the same app and needs
User.Read.All as well.

A meeting is an Outlook calendar event with a Teams link, created in the
organizer's calendar, so Outlook sends the invitations (to customers too) and
handles their replies.
"""

import base64
import json
from datetime import timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo

import frappe
import requests
from frappe import _
from frappe.utils import get_datetime, get_system_timezone

GRAPH = "https://graph.microsoft.com/v1.0"
GRAPH_SCOPE = "https://graph.microsoft.com/.default"
TIMEOUT = 20
TOKEN_CACHE_KEY = "helpdesk:graph_token:{0}"
TOKEN_EARLY_REFRESH_SECONDS = 120
REQUIRED_ROLE = "Calendars.ReadWrite"
# recording automatically, and reading the recording (Azure Speech) or the transcript
# (Teams transcript), for the AI MOM (docs/meeting-ai-minutes.md)
ONLINE_MEETINGS_ROLE = "OnlineMeetings.ReadWrite.All"
RECORDING_ROLE = "OnlineMeetingRecording.Read.All"
TRANSCRIPT_ROLE = "OnlineMeetingTranscript.Read.All"
AI_MINUTES_ROLES = (ONLINE_MEETINGS_ROLE, RECORDING_ROLE, TRANSCRIPT_ROLE)
AZURE_SPEECH = "Azure Speech"
# a person's Entra object ID by their email, for the online meeting calls
USER_READ_ROLE = "User.Read.All"
USER_ID_CACHE_KEY = "helpdesk:graph_user_id:{0}"
USER_ID_CACHE_SECONDS = 24 * 3600
# a recording streamed to disk: a minute to connect, then up to ten for the file
DOWNLOAD_TIMEOUT = (60, 600)
DOWNLOAD_CHUNK = 1024 * 1024


class GraphError(Exception):
    """Graph refused a call; the message is safe to show to the agent."""

    def __init__(self, message: str, status: int | None = None, code: str = ""):
        super().__init__(message)
        self.status = status
        self.code = code

    @property
    def is_global(self) -> bool:
        """A failure every call would hit (sign-in, throttling, an outage), not one mailbox's or event's."""
        return self.status is None or self.status in (401, 429) or self.status >= 500


def get_settings():
    return frappe.get_cached_doc("HD Meeting Settings")


def is_enabled() -> bool:
    settings = get_settings()
    return bool(settings.enabled and settings.connected_app)


def organizer_mailbox(user: str | None = None) -> str:
    settings = get_settings()
    if settings.organizer == "A shared mailbox" and settings.shared_mailbox:
        return settings.shared_mailbox
    return frappe.db.get_value("User", user or frappe.session.user, "email") or (
        user or frappe.session.user
    )


def access_token() -> str:
    app_name = get_settings().connected_app
    key = TOKEN_CACHE_KEY.format(app_name)
    # expires: a miss isn't remembered for the rest of the request, after the token is kept
    cached = frappe.cache.get_value(key, expires=True)
    if cached:
        return cached
    app = frappe.get_doc("Connected App", app_name)
    response = requests.post(
        app.token_uri,
        data={
            "grant_type": "client_credentials",
            "client_id": app.client_id,
            "client_secret": app.get_password("client_secret"),
            "scope": GRAPH_SCOPE,
        },
        timeout=TIMEOUT,
    )
    data = _json(response)
    if response.status_code >= 300 or not data.get("access_token"):
        raise GraphError(
            _("Microsoft sign-in failed: {0}").format(
                data.get("error_description")
                or data.get("error")
                or response.status_code
            )
        )
    lifetime = int(data.get("expires_in") or 3600) - TOKEN_EARLY_REFRESH_SECONDS
    frappe.cache.set_value(key, data["access_token"], expires_in_sec=max(lifetime, 60))
    return data["access_token"]


def forget_token():
    """The next call signs in again, e.g. after a permission was granted in Entra."""
    frappe.cache.delete_value(TOKEN_CACHE_KEY.format(get_settings().connected_app))


def graph(
    method: str,
    path: str,
    payload: dict | None = None,
    required_role: str = REQUIRED_ROLE,
) -> dict:
    """One Graph call. `path` is relative to GRAPH, or a full URL Graph returned (a
    nextLink); anything else is still sent to GRAPH, so the token never leaves it."""
    token = access_token()
    response = requests.request(
        method,
        path if path.startswith(GRAPH + "/") else GRAPH + path,
        json=payload,
        headers={
            "Authorization": f"Bearer {token}",
            # event times come back in UTC, whatever the mailbox's own time zone
            "Prefer": 'outlook.timezone="UTC"',
        },
        timeout=TIMEOUT,
    )
    data = _json(response)
    if response.status_code >= 300:
        error = data.get("error") or {}
        message = _("Microsoft Teams refused the request: {0}").format(
            error.get("message") or error.get("code") or response.status_code
        )
        hint = response.status_code == 403 and access_denied_hint(token, required_role)
        if hint:
            message += " " + hint
        raise GraphError(message, response.status_code, error.get("code") or "")
    return data


def graph_list(path: str, required_role: str) -> list[dict]:
    """Every item of a Graph collection, following its pages. A failure on any page
    raises GraphError, so a caller never acts on part of a list."""
    items = []
    while path:
        data = graph("GET", path, required_role=required_role)
        items.extend(data.get("value") or [])
        path = data.get("@odata.nextLink")
    return items


def access_denied_hint(token: str, required_role: str = REQUIRED_ROLE) -> str:
    """Why Graph said no: the token's own permissions tell a missing grant from a mailbox policy."""
    if required_role not in token_roles(token):
        return _(
            "The Microsoft app has no {0} application permission with admin consent yet. Add it in Entra (API permissions > Microsoft Graph > Application permissions), grant admin consent, wait a few minutes and test again."
        ).format(required_role)
    if required_role in AI_MINUTES_ROLES:
        return _(
            "The app has {0}, so a Teams application access policy is keeping it out of this organizer's meetings. Grant the policy to the organizer (Grant-CsApplicationAccessPolicy) and wait up to 30 minutes."
        ).format(required_role)
    if required_role != REQUIRED_ROLE:
        return ""
    return _(
        "The app has {0}, so an Exchange ApplicationAccessPolicy is keeping it out of this mailbox. Add the mailbox to the policy's group, or check it with Test-ApplicationAccessPolicy."
    ).format(REQUIRED_ROLE)


def token_roles(token: str) -> list[str]:
    """The application permissions inside a Microsoft access token (read only, not verified)."""
    try:
        claims = token.split(".")[1]
        claims += "=" * (-len(claims) % 4)
        roles = json.loads(base64.urlsafe_b64decode(claims)).get("roles")
    except (IndexError, ValueError):
        return []
    return roles if isinstance(roles, list) else []


def event_payload(meeting) -> dict:
    """The Outlook event (with a Teams link) for an HD Meeting."""
    return {
        "subject": meeting.subject,
        "body": {"contentType": "HTML", "content": meeting.invitation_body()},
        "start": graph_time(meeting.starts_on),
        "end": graph_time(meeting.ends_on),
        "attendees": [
            {
                "emailAddress": {"address": a.email, "name": a.full_name or a.email},
                "type": "required",
            }
            for a in meeting.attendees
        ],
        "isOnlineMeeting": True,
        "onlineMeetingProvider": "teamsForBusiness",
        "allowNewTimeProposals": True,
        # makes a retried create return the same event instead of a second one
        "transactionId": meeting.name,
    }


def create_event(meeting) -> dict:
    """Creates the event; returns its Outlook ID and Teams join link."""
    data = graph(
        "POST", f"/users/{quote(meeting.organizer)}/events", event_payload(meeting)
    )
    join_url = (data.get("onlineMeeting") or {}).get("joinUrl")
    if not join_url:
        raise GraphError(
            _(
                "The meeting was created without a Teams link. Check that Teams is enabled for {0}."
            ).format(meeting.organizer)
        )
    return {"external_id": data.get("id"), "join_url": join_url}


def update_event(meeting):
    """Moves or changes the event (its subject, times, agenda and people); Outlook
    sends the attendees the update."""
    payload = event_payload(meeting)
    # the online meeting and its link stay as they were made
    for key in ("isOnlineMeeting", "onlineMeetingProvider", "transactionId"):
        payload.pop(key)
    graph(
        "PATCH",
        f"/users/{quote(meeting.organizer)}/events/{quote(meeting.external_id, safe='')}",
        payload,
    )


def cancel_event(meeting, comment: str = ""):
    """Cancels the event; Outlook tells the attendees."""
    graph(
        "POST",
        f"/users/{quote(meeting.organizer)}/events/{quote(meeting.external_id, safe='')}/cancel",
        {"comment": comment},
    )


# --- the approver's Outlook request (docs/meetings.md, "Approval by the type's approver") ---


def approval_mailbox(meeting) -> str:
    """Whose calendar the approval request is sent from: the meeting's organizer
    mailbox as scheduling would pick it (a shared mailbox, or the person's own)."""
    return organizer_mailbox(meeting.scheduled_by)


def create_approval_event(
    meeting, approver_email: str, approver_name: str, body: str
) -> str:
    """An Outlook meeting request to the approver for the meeting's time, "Approval
    needed: …": Outlook puts it in their inbox and calendar, from the organizer's
    mailbox. It asks for no reply (they answer in TBO Support) and keeps their time
    free. Returns the event's ID, to withdraw it later."""
    data = graph(
        "POST",
        f"/users/{quote(approval_mailbox(meeting))}/events",
        {
            "subject": _("Approval needed: {0}").format(meeting.subject),
            "body": {"contentType": "HTML", "content": body},
            "start": graph_time(meeting.starts_on),
            "end": graph_time(meeting.ends_on),
            "attendees": [
                {
                    "emailAddress": {
                        "address": approver_email,
                        "name": approver_name or approver_email,
                    },
                    "type": "required",
                }
            ],
            "showAs": "free",
            "responseRequested": False,
            "allowNewTimeProposals": False,
            "isReminderOn": True,
            "reminderMinutesBeforeStart": 15,
        },
    )
    return data.get("id") or ""


def cancel_approval_event(meeting, event_id: str, comment: str = ""):
    """Withdraws the approval request (answered, moved, cancelled or deleted);
    Outlook tells the approver and takes it off their calendar."""
    graph(
        "POST",
        f"/users/{quote(approval_mailbox(meeting))}/events/{quote(event_id, safe='')}/cancel",
        {"comment": comment},
    )


def get_event(meeting) -> dict:
    """The meeting as Outlook has it now: subject, times, cancelled and the attendees' replies."""
    return graph(
        "GET",
        f"/users/{quote(meeting.organizer)}/events/{quote(meeting.external_id, safe='')}"
        "?$select=subject,start,end,isCancelled,attendees",
    )


def user_path(mailbox: str) -> str:
    """/users/{id} for Teams' online meeting calls, which Microsoft documents by the
    person's Entra object ID: looked up by their email once a day (User.Read.All, which
    offboarding already needs); the email itself when the lookup is refused."""
    key = USER_ID_CACHE_KEY.format(mailbox.casefold())
    user_id = frappe.cache.get_value(key, expires=True)
    if not user_id:
        try:
            user_id = graph(
                "GET",
                f"/users/{quote(mailbox)}?$select=id",
                required_role=USER_READ_ROLE,
            ).get("id")
        except GraphError as e:
            if e.is_global:
                raise
            user_id = None
        if user_id:
            frappe.cache.set_value(key, user_id, expires_in_sec=USER_ID_CACHE_SECONDS)
    return f"/users/{quote(user_id or mailbox, safe='')}"


def record_automatically(meeting) -> str:
    """Finds the Teams meeting behind the event by its join link and sets it to record
    and transcribe on its own, so nobody has to press Record; returns its ID."""
    path = f"{user_path(meeting.organizer)}/onlineMeetings"
    found = graph(
        "GET",
        f"{path}?$filter=JoinWebUrl%20eq%20'{quote(meeting.join_url, safe='')}'",
        required_role=ONLINE_MEETINGS_ROLE,
    ).get("value")
    if not found:
        raise GraphError(_("Teams didn't find the meeting behind its join link."))
    online_id = found[0]["id"]
    graph(
        "PATCH",
        f"{path}/{quote(online_id, safe='')}",
        {"recordAutomatically": True, "allowTranscription": True},
        required_role=ONLINE_MEETINGS_ROLE,
    )
    return online_id


def recordings(meeting) -> list[dict]:
    """The meeting's recordings (one per time it was held), oldest first: [{id,
    createdDateTime, endDateTime}]."""
    rows = graph_list(_recordings_path(meeting), RECORDING_ROLE)
    rows.sort(key=lambda r: r.get("createdDateTime") or "")
    return [
        {
            "id": row["id"],
            "createdDateTime": row.get("createdDateTime"),
            "endDateTime": row.get("endDateTime"),
        }
        for row in rows
    ]


def download_recording(meeting, recording_id: str, path: str):
    """Streams the recording (an MP4) to `path`, never holding it in memory."""
    token = access_token()
    url = f"{GRAPH}{_recordings_path(meeting)}/{quote(recording_id, safe='')}/content"
    with requests.get(
        url,
        headers={"Authorization": f"Bearer {token}"},
        stream=True,
        timeout=DOWNLOAD_TIMEOUT,
    ) as response:
        if response.status_code >= 300:
            error = _json(response).get("error") or {}
            message = _("Microsoft Teams refused the recording: {0}").format(
                error.get("message") or error.get("code") or response.status_code
            )
            hint = response.status_code == 403 and access_denied_hint(
                token, RECORDING_ROLE
            )
            if hint:
                message += " " + hint
            raise GraphError(message, response.status_code, error.get("code") or "")
        with open(path, "wb") as file:
            for chunk in response.iter_content(DOWNLOAD_CHUNK):
                file.write(chunk)


def _recordings_path(meeting) -> str:
    return (
        f"{user_path(meeting.organizer)}/onlineMeetings/"
        f"{quote(meeting.online_meeting_id, safe='')}/recordings"
    )


def transcripts(meeting) -> list[dict]:
    """The meeting's transcripts (one per time it was held), oldest first: [{id,
    createdDateTime, endDateTime, text}], the text as WebVTT."""
    path = (
        f"{user_path(meeting.organizer)}/onlineMeetings/"
        f"{quote(meeting.online_meeting_id, safe='')}/transcripts"
    )
    rows = graph_list(path, TRANSCRIPT_ROLE)
    rows.sort(key=lambda r: r.get("createdDateTime") or "")
    return [
        {
            "id": row["id"],
            "createdDateTime": row.get("createdDateTime"),
            "endDateTime": row.get("endDateTime"),
            "text": graph_text(
                f"{path}/{quote(row['id'], safe='')}/content?$format=text/vtt",
                TRANSCRIPT_ROLE,
            ),
        }
        for row in rows
    ]


def graph_text(path: str, required_role: str) -> str:
    """A Graph call that answers with text, not JSON (a transcript's WebVTT)."""
    token = access_token()
    response = requests.get(
        GRAPH + path,
        headers={"Authorization": f"Bearer {token}"},
        timeout=TIMEOUT * 3,
    )
    if response.status_code >= 300:
        error = _json(response).get("error") or {}
        message = _("Microsoft Teams refused the request: {0}").format(
            error.get("message") or error.get("code") or response.status_code
        )
        hint = response.status_code == 403 and access_denied_hint(token, required_role)
        if hint:
            message += " " + hint
        raise GraphError(message, response.status_code, error.get("code") or "")
    response.encoding = "utf-8"
    return response.text


def ai_minutes_roles() -> tuple[str, ...]:
    """The permissions the AI MOM needs: recording automatically, and reading the
    recording (Azure Speech) or the transcript (Teams transcript)."""
    if (get_settings().get("speech_service") or AZURE_SPEECH) == AZURE_SPEECH:
        return (ONLINE_MEETINGS_ROLE, RECORDING_ROLE)
    return (ONLINE_MEETINGS_ROLE, TRANSCRIPT_ROLE)


def missing_ai_minutes_roles() -> list[str]:
    """The AI MOM's permissions the app's sign-in doesn't carry yet."""
    roles = token_roles(access_token())
    return [role for role in ai_minutes_roles() if role not in roles]


def check_connection(mailbox: str) -> dict:
    """Reads the mailbox's calendar, which needs the same permission as creating meetings."""
    data = graph("GET", f"/users/{quote(mailbox)}/calendar")
    return {"mailbox": mailbox, "calendar": data.get("name")}


def graph_time(value) -> dict:
    """A system-timezone datetime as Graph wants it: UTC, without an offset."""
    local = get_datetime(value).replace(tzinfo=ZoneInfo(get_system_timezone()))
    utc = local.astimezone(timezone.utc)
    return {"dateTime": utc.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": "UTC"}


def system_time(value: dict | None):
    """A Graph {dateTime, timeZone: UTC} as a naive datetime in the system time zone."""
    if not value or not value.get("dateTime"):
        return None
    # Graph sends seven decimal places; datetime takes six
    stamp = value["dateTime"].split(".")[0]
    utc = get_datetime(stamp).replace(tzinfo=timezone.utc)
    return utc.astimezone(ZoneInfo(get_system_timezone())).replace(tzinfo=None)


def _json(response) -> dict:
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}
