"""Recruitment emails (docs/recruitment-emails.md): HR hears of each new Job Applicant,
applicants and interviewers of their interviews (scheduled, moved, cancelled, and a
reminder), and a new employee is welcomed when HR makes their hub account, as set in
Settings → Recruitment emails. An interview's email can have its own
text per round.

Applications and interviews are the ERP site's records, made on the careers site, in the hub
or on the ERP desk, so the hub reads them every 5 minutes with its own connection rather than
hooking one of the three; an interview saved in the hub has them read at once (`run_soon`).
`applicants_seen` (the last application's creation) and an HD Interview Email per interview
(what its people were last told) keep anything from being sent twice. Interview times are compared in the ERP site's time zone."""

from datetime import datetime, time, timedelta
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import (
    add_days,
    cint,
    formatdate,
    get_datetime,
    get_datetime_in_timezone,
    get_url,
    now_datetime,
    validate_email_address,
)
from frappe.utils.synchronization import filelock

from helpdesk.amc import PLACEHOLDER, cc_addresses, fill_placeholders
from helpdesk.divisions import crm_client
from helpdesk.integrations.crm.client import CRMClient, CRMError
from helpdesk.utils import brand_name

SETTINGS = "HD Recruitment Email Settings"
TOLD = "HD Interview Email"
EVERY, FIRST, CHOSEN = "Every interview", "First interview only", "Chosen rounds"
CANCELLED = "Cancelled"
WAITING = "Pending"
APPLICANT_FIELDS = [
    "name",
    "applicant_name",
    "email_id",
    "phone_number",
    "job_title",
    "source",
    "creation",
]
# applications told of in one run; the rest wait for the next
APPLICATIONS_A_RUN = 50
# how long an interview's row is kept after its time, for one moved after it was missed
KEEP_DAYS = 30
FAILURE_KEY = "hd_recruitment_emails_failed"
TIME_ZONE_KEY = "hd_erp_time_zone"
# seconds a run waits for the one before it
LOCK_WAIT = 120

ABOUT_APPLICATION = (
    "applicant_name",
    "applicant_email",
    "applicant_phone",
    "job_title",
    "company_name",
    "source",
    "application_link",
)
ABOUT_INTERVIEW = (
    "applicant_name",
    "job_title",
    "company_name",
    "interview_round",
    "interview_date",
    "interview_time",
    "interview_place",
)
ABOUT_INTERVIEWER = (
    "interviewer_name",
    *ABOUT_INTERVIEW,
    "applicant_email",
    "applicant_phone",
    "interview_link",
)
PREVIOUS = ("previous_date", "previous_time")
ABOUT_WELCOME = (
    "first_name",
    "employee_name",
    "job",
    "company_name",
    "division",
    "login_email",
    "hub_link",
    "set_password_link",
)
# the work anniversary emails (docs/hr-dashboard.md, "Work anniversary notices")
ABOUT_ANNIVERSARY = (
    "employee_name",
    "first_name",
    "years",
    "department",
    "designation",
    "joined_on",
    "anniversary_date",
    "company_name",
)
TO_HR_ABOUT_ANNIVERSARY = (*ABOUT_ANNIVERSARY, "days_left", "dashboard_link")
# HR Managers can hear of an anniversary up to this many days before
MOST_DAYS_AHEAD = 60
GREETING = "<p>Hello {{ applicant_name }},</p>"
DETAILS = (
    "<p>Round: {{ interview_round }}<br>"
    "Date: <strong>{{ interview_date }}</strong><br>"
    "Time: <strong>{{ interview_time }}</strong><br>"
    "Where: {{ interview_place }}</p>"
)
SIGNED = "<p>Regards,<br>{{ company_name }}</p>"
CANT_COME = "<p>If you can't make it, please reply to this email.</p>"
TO_INTERVIEWER = "<p>Hello {{ interviewer_name }},</p>"
CANDIDATE = (
    "<p>Applicant: <strong>{{ applicant_name }}</strong><br>"
    "Email: {{ applicant_email }}<br>Phone: {{ applicant_phone }}</p>"
)
OPEN_INTERVIEW = '<p><a href="{{ interview_link }}">Open the interview</a></p>'

# each email: who gets it, what it is, what its wording may fill in, and the standard wording
EMAILS = {
    "applicant": {
        "to": "hr",
        "label": "New application",
        "when": "When an application is saved",
        "placeholders": ABOUT_APPLICATION,
        "subject": "New application: {{ applicant_name }} for {{ job_title }}",
        "body": (
            "<p><strong>{{ applicant_name }}</strong> applied for "
            "<strong>{{ job_title }}</strong>.</p>"
            "<p>Email: {{ applicant_email }}<br>Phone: {{ applicant_phone }}<br>"
            "Source: {{ source }}<br>Company: {{ company_name }}</p>"
            '<p><a href="{{ application_link }}">Open the application</a></p>'
        ),
    },
    "scheduled": {
        "to": "applicant",
        "label": "Interview scheduled",
        "when": "When an interview is scheduled",
        "placeholders": ABOUT_INTERVIEW,
        "subject": "Your interview for {{ job_title }} on {{ interview_date }}",
        "body": (
            GREETING
            + "<p>Thank you for applying for <strong>{{ job_title }}</strong>. "
            "We would like to invite you to an interview.</p>"
            + DETAILS
            + CANT_COME
            + SIGNED
        ),
    },
    "moved": {
        "to": "applicant",
        "label": "Interview moved",
        "when": "When its date or time changes",
        "placeholders": (*ABOUT_INTERVIEW, *PREVIOUS),
        "subject": "New time for your {{ job_title }} interview: {{ interview_date }}",
        "body": (
            GREETING + "<p>Your interview for <strong>{{ job_title }}</strong> on "
            "{{ previous_date }} at {{ previous_time }} has a new time.</p>"
            + DETAILS
            + CANT_COME
            + SIGNED
        ),
    },
    "cancelled": {
        "to": "applicant",
        "label": "Interview cancelled",
        "when": "When an interview is cancelled",
        "placeholders": ABOUT_INTERVIEW,
        "subject": "Your {{ job_title }} interview on {{ interview_date }} is cancelled",
        "body": (
            GREETING + "<p>Your interview for <strong>{{ job_title }}</strong> on "
            "{{ interview_date }} at {{ interview_time }} is cancelled. "
            "We will write to you if there is a new date.</p>" + SIGNED
        ),
    },
    "reminder": {
        "to": "applicant",
        "label": "Interview reminder",
        "when": "Before the interview",
        "placeholders": ABOUT_INTERVIEW,
        "subject": "Reminder: your {{ job_title }} interview on {{ interview_date }}",
        "body": (
            GREETING + "<p>This is a reminder of your interview for "
            "<strong>{{ job_title }}</strong>.</p>" + DETAILS + CANT_COME + SIGNED
        ),
    },
    "interviewer_scheduled": {
        "to": "interviewer",
        "label": "Interview scheduled",
        "when": "When an interview is scheduled, or they are added to one",
        "placeholders": ABOUT_INTERVIEWER,
        "subject": "Interview with {{ applicant_name }} on {{ interview_date }}",
        "body": (
            TO_INTERVIEWER + "<p>You are interviewing {{ applicant_name }} for "
            "<strong>{{ job_title }}</strong>.</p>"
            + DETAILS
            + CANDIDATE
            + OPEN_INTERVIEW
            + CANT_COME
        ),
    },
    "interviewer_moved": {
        "to": "interviewer",
        "label": "Interview moved",
        "when": "When its date or time changes",
        "placeholders": (*ABOUT_INTERVIEWER, *PREVIOUS),
        "subject": "New time: interview with {{ applicant_name }}, {{ interview_date }}",
        "body": (
            TO_INTERVIEWER + "<p>Your interview with {{ applicant_name }} for "
            "<strong>{{ job_title }}</strong> on {{ previous_date }} at "
            "{{ previous_time }} has a new time.</p>"
            + DETAILS
            + OPEN_INTERVIEW
            + CANT_COME
        ),
    },
    "interviewer_cancelled": {
        "to": "interviewer",
        "label": "Interview cancelled",
        "when": "When an interview is cancelled",
        "placeholders": ABOUT_INTERVIEWER,
        "subject": "Cancelled: interview with {{ applicant_name }}, {{ interview_date }}",
        "body": (
            TO_INTERVIEWER + "<p>Your interview with {{ applicant_name }} for "
            "<strong>{{ job_title }}</strong> on {{ interview_date }} at "
            "{{ interview_time }} is cancelled.</p>"
        ),
    },
    "interviewer_reminder": {
        "to": "interviewer",
        "label": "Interview reminder",
        "when": "Before the interview",
        "placeholders": ABOUT_INTERVIEWER,
        "subject": "Reminder: interview with {{ applicant_name }}, {{ interview_date }}",
        "body": (
            TO_INTERVIEWER + "<p>This is a reminder of your interview with "
            "{{ applicant_name }} for <strong>{{ job_title }}</strong>.</p>"
            + DETAILS
            + CANDIDATE
            + OPEN_INTERVIEW
        ),
    },
    "welcome": {
        "to": "employee",
        "label": "Welcome onboard",
        "when": "When HR creates their hub account",
        "placeholders": ABOUT_WELCOME,
        "subject": "🎉 Welcome to {{ company_name }}, {{ first_name }}!",
        "body": (
            "<h2>🎉 Welcome to {{ company_name }}, {{ first_name }}!</h2>"
            "<p>We're so happy you're joining us as <strong>{{ job }}</strong>. Your "
            "TBO Teams account is ready: your work, your team and your day, all in one "
            "place.</p>"
            "<p><strong>Sign in in three steps</strong></p>"
            "<ol>"
            '<li><a href="{{ set_password_link }}">Set your password</a>. The link '
            "works once.</li>"
            '<li>Open <a href="{{ hub_link }}">{{ hub_link }}</a>.</li>'
            "<li>Sign in with your company email <strong>{{ login_email }}</strong> and "
            "the password you chose.</li>"
            "</ol>"
            "<p>A little celebration is waiting for you when you first sign in. 🎊</p>"
            "<p>Welcome aboard!<br>{{ company_name }} HR</p>"
        ),
    },
    "anniversary_soon": {
        "to": "hr",
        "label": "Work anniversary coming up",
        "when": "Some days before, to HR Managers",
        "placeholders": TO_HR_ABOUT_ANNIVERSARY,
        "subject": (
            "{{ employee_name }} completes {{ years }} at work in {{ days_left }}"
        ),
        "body": (
            "<p><strong>{{ employee_name }}</strong> ({{ designation }}, "
            "{{ department }}) completes <strong>{{ years }}</strong> at work on "
            "<strong>{{ anniversary_date }}</strong>, in {{ days_left }}.</p>"
            "<p>Joined on {{ joined_on }}. There's time to plan a wish, a cake or "
            "a gift.</p>"
            '<p><a href="{{ dashboard_link }}">Open the HR dashboard</a></p>'
        ),
    },
    "anniversary_today": {
        "to": "hr",
        "label": "Work anniversary today",
        "when": "On the day, to HR",
        "placeholders": TO_HR_ABOUT_ANNIVERSARY,
        "subject": "🎉 {{ employee_name }} completes {{ years }} at work today",
        "body": (
            "<p><strong>{{ employee_name }}</strong> ({{ designation }}, "
            "{{ department }}) completes <strong>{{ years }}</strong> at work "
            "today. They joined on {{ joined_on }}.</p>"
            "<p>Don't forget to wish them!</p>"
            '<p><a href="{{ dashboard_link }}">Open the HR dashboard</a></p>'
        ),
    },
    "anniversary_wish": {
        "to": "employee",
        "label": "Happy work anniversary",
        "when": "On the day, to the employee (if switched on)",
        "placeholders": ABOUT_ANNIVERSARY,
        "subject": "🎉 Happy work anniversary, {{ first_name }}!",
        "body": (
            "<h2>🎉 Happy work anniversary, {{ first_name }}!</h2>"
            "<p>Today you complete <strong>{{ years }}</strong> with "
            "{{ company_name }}. Thank you for everything you bring to the team "
            "since {{ joined_on }}.</p>"
            "<p>Here's to many more!<br>{{ company_name }} HR</p>"
        ),
    },
}


# the emails that can have their own text per interview round
PER_ROUND = ("applicant", "interviewer")
# a new employee's first sign-in shows the celebration while this user default is set
CELEBRATION_KEY = "hd_welcome_celebration"


# --- settings ---


def wording(settings, kind: str, interview_round: str | None = None) -> tuple[str, str]:
    """(subject, message) of an email: the round's own, else what was saved for every
    round, else the standard wording."""
    own = round_wording(settings, kind).get(interview_round) or {}
    return tuple(
        own.get(part) or settings.get(f"{kind}_{part}") or EMAILS[kind][part]
        for part in ("subject", "body")
    )


def round_wording(settings, kind: str) -> dict[str, dict]:
    """{round: {subject, body}} of the rounds with their own text for this email."""
    return {
        row.round: {"subject": row.subject or "", "body": row.body or ""}
        for row in settings.round_wording
        if row.kind == kind
    }


def unknown_placeholders(kind: str, text: str) -> list[str]:
    known = EMAILS[kind]["placeholders"]
    return sorted({n for n in PLACEHOLDER.findall(text) if n not in known})


def chosen_rounds(settings) -> list[str]:
    return [r.strip() for r in (settings.rounds or "").splitlines() if r.strip()]


def sender(settings) -> str | None:
    """The chosen account as "Name <address>". None sends from the default account, also
    once the chosen one no longer sends: an email from there is better than none."""
    account = settings.send_from and frappe.db.exists(
        "Email Account", {"name": settings.send_from, "enable_outgoing": 1}
    )
    return frappe.get_doc("Email Account", account).default_sender if account else None


def check_can_send(settings):
    if not sender(settings) and not frappe.db.exists(
        "Email Account", {"enable_outgoing": 1, "default_outgoing": 1}
    ):
        frappe.throw(
            _(
                "Choose who these emails are sent from, or set a default sending account in Settings → Email Accounts."
            )
        )


# --- what is already there when the emails are switched on ---


def latest_application() -> str:
    """The creation of the ERP site's newest application: only later ones are told of."""
    newest = crm_client().get_page(
        "Job Applicant", ["name", "creation"], order_by="creation desc", page_length=1
    )
    return str(newest[0]["creation"]) if newest else "1900-01-01 00:00:00"


def note_upcoming_interviews(settings, already_on: bool):
    """Interviews already planned are taken as told, so only a change or the reminder is
    emailed. `already_on`: the applicant or the interviewers were being emailed, so the
    times noted are what they know."""
    client = crm_client()
    for interview in upcoming_interviews(client, erp_now(client)):
        starts = starts_at(interview)
        if not starts:
            continue
        name = interview["name"]
        values = {}
        if cint(settings.email_interviewers):
            values["interviewers"] = "\n".join(interviewers_of(client, name))
        if not (already_on and frappe.db.exists(TOLD, name)):
            values.update(
                scheduled_at=starts,
                cancelled=cint(is_cancelled(interview)),
                seen_modified=str(interview.get("modified")),
            )
        keep_told(name, values)


# --- the job ---


def run_soon():
    """An interview was saved in the hub: its emails go now, not at the next 5 minutes."""
    if about_interviews(frappe.get_cached_doc(SETTINGS)):
        frappe.enqueue(
            "helpdesk.recruitment_emails.run", queue="short", enqueue_after_commit=True
        )


def run():
    """Scheduler (every 5 minutes), and `run_soon`. One at a time, or two would send the
    same email."""
    with filelock("hd_recruitment_emails", timeout=LOCK_WAIT):
        # ends the job's transaction, which can't see what the run before this one noted
        frappe.db.commit()  # nosemgrep
        send_due()


def send_due():
    settings = frappe.get_doc(SETTINGS)
    if not (cint(settings.email_hr) or about_interviews(settings)):
        return
    try:
        client = crm_client()
        if cint(settings.email_hr):
            tell_hr(client, settings)
        if about_interviews(settings):
            tell_about_interviews(client, settings)
    except (CRMError, frappe.OutgoingEmailError) as e:
        # what wasn't sent goes in a later run; an outage is logged once an hour
        if not frappe.cache.get_value(FAILURE_KEY):
            frappe.cache.set_value(FAILURE_KEY, 1, expires_in_sec=3600)
            frappe.log_error("Recruitment emails are waiting", str(e))


def tell_hr(client: CRMClient, settings):
    applications = client.get_page(
        "Job Applicant",
        APPLICANT_FIELDS,
        [["creation", ">", settings.applicants_seen or latest_application()]],
        order_by="creation asc",
        page_length=APPLICATIONS_A_RUN,
    )
    for application in applications:
        send(
            settings,
            "applicant",
            cc_addresses(settings.hr_recipients),
            application_values(client, application),
        )
        frappe.db.set_single_value(
            SETTINGS, "applicants_seen", str(application["creation"])
        )
        # sent and noted together, so a later failure doesn't send it again
        frappe.db.commit()  # nosemgrep


def about_interviews(settings) -> bool:
    return bool(cint(settings.email_applicants) or cint(settings.email_interviewers))


def tell_about_interviews(client: CRMClient, settings):
    now = erp_now(client)
    told = {
        row.name: row
        for row in frappe.get_all(
            TOLD,
            fields=[
                "name",
                "scheduled_at",
                "cancelled",
                "reminded",
                "interviewers",
                "seen_modified",
            ],
        )
    }
    for interview in upcoming_interviews(client, now):
        queued = tell_about(
            client, settings, interview, told.get(interview["name"]), now
        )
        # queued and noted together, so a later failure doesn't send it again
        frappe.db.commit()  # nosemgrep
        deliver(queued)
    frappe.db.delete(TOLD, {"scheduled_at": ("<", add_days(now, -KEEP_DAYS))})


def deliver(queued: list):
    """Send the queued emails now rather than at the queue's next turn. One that fails
    stays in the Email Queue with its error, which tries it again."""
    for email in queued:
        try:
            email.send()
        except Exception:
            # the queue has noted the error on the email
            continue


def tell_about(client, settings, interview: dict, told, now: datetime) -> list:
    """Queue the emails this interview needs now, if any, and note what its people then
    know. The queued emails."""
    starts = starts_at(interview)
    if not starts or starts <= now:
        return []
    cancelled = is_cancelled(interview)
    kind = due_email(settings, interview, starts, cancelled, told, now)
    known = (told.interviewers or "").splitlines() if told else []
    interviewers = known
    changed = not told or told.seen_modified != str(interview.get("modified"))
    # its interviewers take a read of their own, so only when they may have changed
    if cint(settings.email_interviewers) and (kind or changed):
        interviewers = interviewers_of(client, interview["name"])

    letters = [(kind, None)] if kind and cint(settings.email_applicants) else []
    for person in interviewers if cint(settings.email_interviewers) else []:
        theirs = kind
        if person not in known and not cancelled and interview["status"] == WAITING:
            theirs = "scheduled" if cint(settings.on_scheduled) else kind
        elif person not in known:
            theirs = None
        if theirs:
            letters.append((f"interviewer_{theirs}", person))
    queued = []
    if letters and in_scope(client, settings, interview):
        queued = send_letters(client, settings, letters, interview, starts, told)

    moved = not told or told.scheduled_at != starts or told.cancelled
    # an email inside the reminder's time is the reminder too
    reminded = bool(kind and reminder_is_due(settings, starts, now)) or bool(
        not moved and told.reminded
    )
    if (
        moved
        or changed
        or cancelled != bool(told.cancelled)
        or reminded != bool(told.reminded)
    ):
        keep_told(
            interview["name"],
            {
                "scheduled_at": starts,
                "cancelled": cint(cancelled),
                "reminded": cint(reminded),
                "interviewers": "\n".join(interviewers),
                "seen_modified": str(interview.get("modified")),
            },
        )
    return queued


def due_email(
    settings, interview: dict, starts: datetime, cancelled: bool, told, now: datetime
) -> str | None:
    if cancelled:
        tell = told and not told.cancelled and cint(settings.on_changed)
        return "cancelled" if tell else None
    if interview.get("status") != WAITING:
        return None
    if not told or told.cancelled:
        if cint(settings.on_scheduled):
            return "scheduled"
    elif told.scheduled_at != starts:
        if cint(settings.on_changed):
            return "moved"
    elif told.reminded:
        return None
    return "reminder" if reminder_is_due(settings, starts, now) else None


def reminder_is_due(settings, starts: datetime, now: datetime) -> bool:
    hours = cint(settings.reminder_hours)
    return bool(hours) and starts - now <= timedelta(hours=hours)


def in_scope(client: CRMClient, settings, interview: dict) -> bool:
    if settings.which_interviews == CHOSEN:
        return round_of(interview) in chosen_rounds(settings)
    if settings.which_interviews == FIRST:
        return not client.get_page(
            "Interview",
            ["name"],
            [
                ["job_applicant", "=", interview["job_applicant"]],
                ["creation", "<", str(interview["creation"])],
                ["status", "!=", CANCELLED],
                ["docstatus", "!=", 2],
            ],
            page_length=1,
        )
    return True


def keep_told(interview: str, values: dict):
    if frappe.db.exists(TOLD, interview):
        if values:
            frappe.db.set_value(TOLD, interview, values)
    else:
        frappe.get_doc({"doctype": TOLD, "interview": interview, **values}).insert(
            ignore_permissions=True
        )


# --- the ERP site's interviews ---


def upcoming_interviews(client: CRMClient, now: datetime) -> list[dict]:
    # every field: HRMS 16 calls the round interview_type, older ones interview_round
    return client.get_page(
        "Interview",
        ["*"],
        [["scheduled_on", ">=", str(now.date())]],
        order_by="scheduled_on asc, name asc",
    )


def interview_rounds() -> list[str]:
    """The rounds to choose from, by the name the ERP site's HRMS has for them."""
    client = crm_client()
    rows = client.get_list("Interview Round", ["name"]) or client.get_list(
        "Interview Type", ["name"]
    )
    return sorted(row["name"] for row in rows)


def interviewers_of(client: CRMClient, name: str) -> list[str]:
    """The addresses of an interview's interviewers (their ERP users)."""
    rows = (client.get_doc("Interview", name) or {}).get("interview_details") or []
    addresses = (validate_email_address(row.get("interviewer") or "") for row in rows)
    return [a for a in dict.fromkeys(addresses) if a]


def round_of(interview: dict) -> str:
    return interview.get("interview_round") or interview.get("interview_type") or ""


def place_of(interview: dict) -> str:
    """Where an interview is held, from TBO Smart's fields on it (an older TBO Smart, or an
    interview made before them, says neither)."""
    mode = interview.get("tbo_interview_mode")
    if mode == "Online":
        link = interview.get("tbo_meeting_link")
        return _("Online: {0}").format(link) if link else _("Online")
    if mode == "Offline":
        return interview.get("tbo_interview_place") or _("At our office")
    return _("to be confirmed")


def is_cancelled(interview: dict) -> bool:
    return cint(interview.get("docstatus")) == 2 or interview.get("status") == CANCELLED


def starts_at(interview: dict) -> datetime | None:
    if not (interview.get("scheduled_on") and interview.get("from_time")):
        return None
    return get_datetime(
        f"{interview['scheduled_on']} {interview['from_time']}"
    ).replace(microsecond=0)


def erp_now(client: CRMClient) -> datetime:
    """The time on the ERP site's clock, which its interviews are written in."""
    zone = frappe.cache.get_value(TIME_ZONE_KEY)
    if not zone:
        zone = (client.call("frappe.client.get_time_zone") or {}).get("time_zone")
        if not zone:
            return now_datetime()
        frappe.cache.set_value(TIME_ZONE_KEY, zone, expires_in_sec=24 * 3600)
    return get_datetime_in_timezone(zone).replace(tzinfo=None)


# --- the emails ---


def send_letters(
    client, settings, letters: list[tuple], interview, starts, told
) -> list:
    """Queue each (email, interviewer or None for the applicant), and return them. All that
    comes from the ERP site is read before the first, so a failed read leaves none sent."""
    applicant = client.get_doc("Job Applicant", interview["job_applicant"]) or {}
    opening = opening_of(
        client, interview.get("job_opening") or applicant.get("job_title")
    )
    email = validate_email_address(applicant.get("email_id") or "")
    values = {
        "applicant_name": applicant.get("applicant_name") or interview["job_applicant"],
        "applicant_email": email or "-",
        "applicant_phone": applicant.get("phone_number") or "-",
        "job_title": opening["title"]
        or interview.get("designation")
        or _("the position"),
        "company_name": opening["company"],
        "interview_round": round_of(interview),
        "interview_date": date_text(starts),
        "interview_time": time_text(starts),
        "interview_place": place_of(interview),
        "interview_link": f"{client.base}/app/interview/{quote(interview['name'])}",
    }
    if told:
        values.update(
            previous_date=date_text(told.scheduled_at),
            previous_time=time_text(told.scheduled_at),
        )
    queued = []
    for kind, interviewer in letters:
        address = interviewer or email
        if not address:
            continue
        if interviewer:
            values["interviewer_name"] = (
                frappe.db.get_value("User", interviewer, "full_name") or interviewer
            )
        email_queue = send(
            settings,
            kind,
            [address],
            values,
            reply_to=settings.reply_to,
            interview_round=round_of(interview),
        )
        if email_queue:
            queued.append(email_queue)
    return queued


def application_values(client: CRMClient, application: dict) -> dict:
    opening = opening_of(client, application.get("job_title"))
    return {
        "applicant_name": application.get("applicant_name") or application["name"],
        "applicant_email": application.get("email_id") or "-",
        "applicant_phone": application.get("phone_number") or "-",
        "job_title": opening["title"] or _("no job opening"),
        "company_name": opening["company"],
        "source": application.get("source") or "-",
        "application_link": get_url(
            f"/helpdesk/hr/record/{quote('Job Applicant')}/{quote(application['name'], safe='')}"
        ),
    }


def opening_of(client: CRMClient, name: str | None) -> dict:
    doc = (client.get_doc("Job Opening", name) if name else None) or {}
    return {
        "title": doc.get("job_title") or "",
        "company": doc.get("company") or brand_name(),
    }


def send(
    settings,
    kind: str,
    recipients: list[str],
    values: dict,
    reply_to: str | None = None,
    interview_round: str | None = None,
):
    subject, body = wording(settings, kind, interview_round)
    return frappe.sendmail(
        sender=sender(settings),
        recipients=recipients,
        reply_to=reply_to or None,
        subject=" ".join(fill_placeholders(subject, values, html=False).split()),
        message=fill_placeholders(body, values, html=True),
    )


def date_text(when: datetime) -> str:
    return formatdate(when, "EEEE, d MMMM yyyy")


def time_text(when: datetime | time) -> str:
    return when.strftime("%I:%M %p").lstrip("0")


# --- a new employee ---


def welcomes(settings) -> bool:
    """Whether a new employee's hub account comes with the Welcome onboard email: on, and
    something can send it (else Frappe's own welcome email goes)."""
    if not cint(settings.welcome_new_employees):
        return False
    return bool(
        sender(settings)
        or frappe.db.exists(
            "Email Account", {"enable_outgoing": 1, "default_outgoing": 1}
        )
    )


def welcome_new_employee(settings, user, job: str, company: str, division: str):
    """Email `user`, a hub account made just now, the Welcome onboard email with the link to
    set their password (`welcomes` said it goes). `company`: the one that employs them, or
    the hub's brand without one; `division`: the hub company they join (India), if any."""
    values = {
        "first_name": user.first_name or "",
        "employee_name": user.full_name or user.first_name or "",
        "job": job,
        "company_name": company or brand_name(),
        "division": division,
        "login_email": user.email,
        "hub_link": get_url("/helpdesk"),
        "set_password_link": password_link(user),
    }
    send(settings, "welcome", [user.email], values)


def password_link(user) -> str:
    """A new link for `user` to set their password. Frappe 16 renamed the method that makes it
    to `_reset_password`; Frappe 15 has only `reset_password`."""
    make_link = getattr(user, "_reset_password", None) or user.reset_password
    return make_link()


def keep_celebration(settings, user: str, job: str, company: str, division: str):
    """The celebration `user` sees when they first sign in, if it is on; its words are the
    welcome email's."""
    if cint(settings.celebrate_first_sign_in):
        frappe.defaults.set_user_default(
            CELEBRATION_KEY,
            frappe.as_json(
                {
                    "job": job,
                    "company": company or brand_name(),
                    "division": division,
                }
            ),
            user,
        )


def sample_values(kind: str, interview_round: str | None = None) -> dict:
    """Made-up values, for a test email."""
    tomorrow = get_datetime(add_days(now_datetime(), 1)).replace(hour=10, minute=30)
    values = {
        "applicant_name": "Asha Rao",
        "applicant_email": "asha@example.com",
        "applicant_phone": "+91 98765 43210",
        "job_title": "Graphic designer",
        "company_name": brand_name(),
        "source": "Website Listing",
        "application_link": get_url("/helpdesk/hr"),
        "interview_round": interview_round or _("First round"),
        "interviewer_name": frappe.utils.get_fullname(),
        "interview_link": get_url("/helpdesk/hr"),
        "interview_date": date_text(tomorrow),
        "interview_time": time_text(tomorrow),
        "interview_place": _("Online: {0}").format("https://meet.example.com/abc"),
        "previous_date": date_text(now_datetime()),
        "previous_time": time_text(tomorrow),
        "first_name": "Asha",
        "division": "India",
        "employee_name": "Asha Rao",
        "job": _("Graphic designer"),
        "login_email": "asha@example.com",
        "hub_link": get_url("/helpdesk"),
        "set_password_link": get_url("/update-password?key=sample"),
        "years": _("3 years"),
        "department": _("Digital Marketing"),
        "designation": _("Content Writer"),
        "joined_on": date_text(get_datetime(add_days(now_datetime(), 7 - 3 * 365))),
        "anniversary_date": date_text(get_datetime(add_days(now_datetime(), 7))),
        "days_left": _("7 days"),
        "dashboard_link": get_url("/helpdesk/reports/hr-dashboard"),
    }
    return {name: values[name] for name in EMAILS[kind]["placeholders"]}
