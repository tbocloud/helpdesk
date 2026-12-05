# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""A hosted site's database to download, and Press jobs followed to their end (the owner, 4 Dec
2026: "I want the latest db of this site").

Press signs a download link only for an offsite copy of a backup (press.api.site.get_backup_link:
a presigned S3 link that works for Press Settings' remote_link_expiry, an hour by default). A
backup taken through press.api.site.backup stays on the server, with no link. So Copilot offers
the newest offsite backup and says when it was taken (the owner chose "offsite only").

The card carries a Download button to TBO Support, never the link itself. The link is made only
when the button is pressed, for someone allowed, and is never kept in a chat. The Infrastructure
people, the Infrastructure Seniors and the Leaders (Copilot People) may download. Anyone else
asks, and an approver decides with an Action Approval (kind Press); the person who asked may then
use the button for GRANT_HOURS. The site config is never given: it holds the database password
and the encryption key (docs/tbo-copilot.md, Database downloads).
"""

import re
import time
from urllib.parse import urlencode

import frappe
from frappe import _
from frappe.utils import add_to_date, format_datetime, get_url, now_datetime

from helpdesk.copilot import actions, press, press_tools

ACTION = "download_backup"
METHOD = "press.api.site.get_backup_link"
FILES = ("database", "public", "private")
# what each name a person may use stands for; the site config is never one of them
FILE_WORDS = {
    "database": ("database",),
    "db": ("database",),
    "sql": ("database",),
    "public": ("public",),
    "private": ("private",),
    "files": ("public", "private"),
}
CONFIG_WORDS = ("config", "site config", "site_config", "site_config.json")
GRANT_HOURS = 24  # an approved download stays open to the person who asked this long
# a job is followed in the background for up to FOLLOW_MINUTES, looked at every FOLLOW_EVERY
# seconds, under its own RQ time limit: the whole watch, one Press call at its longest and a
# minute (the long queue's 1500 s would end a 30-minute follow before it reports; CodeRabbit,
# PR #412)
FOLLOW_MINUTES = 30
FOLLOW_SECONDS = FOLLOW_MINUTES * 60
FOLLOW_EVERY = 20
FOLLOW_TIMEOUT = FOLLOW_SECONDS + press.TIMEOUT + 60
CARD_SAVEPOINT = "press_download_card"
DONE = ("Success", "Failure", "Delivery Failure", "Cancelled")
# "job m39c6j6bbn" in a message: Press's Agent Job names have a digit, so "job status" is no name
JOB_RE = re.compile(r"\bjob\s*#?\s*((?=[a-z0-9]*\d)[a-z0-9]{5,})\b", re.I)
LAST_JOB_KEY = "copilot-press-job:"
LAST_JOB_SECONDS = 6 * 3600


# --- which files ------------------------------------------------------------------------------


def wanted_files(value) -> list[str]:
    """The files a person asked for, in Press's names; the database when they named none. The site
    config is refused, whatever it is called."""
    names = [n.lower() for n in press_tools.names_of(value)]
    if any(n in CONFIG_WORDS for n in names):
        frappe.throw(
            _(
                "Copilot never gives a site's config: it holds the database password and the encryption key."
            )
        )
    found = []
    for name in names:
        for file in FILE_WORDS.get(name, ()):
            if file not in found:
                found.append(file)
    unknown = [n for n in names if n not in FILE_WORDS]
    if unknown:
        frappe.throw(
            _("{0}: not a backup file Copilot gives. It gives: {1}.").format(
                ", ".join(unknown), ", ".join(FILES)
            )
        )
    return found or ["database"]


# --- the backup and who may have it -------------------------------------------------------------


def may_download(user: str) -> bool:
    """The Infrastructure people, the Infrastructure Seniors and the Leaders (Copilot People)."""
    return actions.may_act(user, "normal")


def newest_offsite(site: str) -> dict | None:
    """The site's newest offsite backup whose files Press still has (press.api.site.backups lists
    only those, newest first), or None."""
    for row in press.call("press.api.site.backups", name=site) or []:
        if (
            isinstance(row, dict)
            and row.get("offsite")
            and (row.get("status") or "Success") == "Success"
            and row.get("remote_database_file")
        ):
            return row
    return None


def granted(user: str, site: str, file: str) -> bool:
    """Whether an approver let `user` download this file of the site's backup in the last
    GRANT_HOURS: an approval for the database gives the database only (CodeRabbit, PR #412)."""
    for row in frappe.get_all(
        actions.ACTION,
        filters={
            "kind": press_tools.KIND,
            "status": actions.EXECUTED,
            "requested_by": user,
            "executed_at": [">", add_to_date(now_datetime(), hours=-GRANT_HOURS)],
        },
        fields=["payload"],
    ):
        payload = frappe.parse_json(row.payload or "{}") or {}
        args = payload.get("args") or {}
        if (
            payload.get("action") == ACTION
            and args.get("name") == site
            and file in (args.get("files") or [])
        ):
            return True
    return False


def _size(value) -> str:
    try:
        size = float(value or 0)
    except (TypeError, ValueError):
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit in ("B", "KB") else f"{size:.1f} {unit}"
        size /= 1024
    return ""


def _when(value) -> str:
    return format_datetime(value, "d MMM, HH:mm") if value else ""


# --- asking -----------------------------------------------------------------------------------


def request(
    site: str,
    files,
    user: str,
    channel: str,
    ticket: str | None = None,
) -> dict:
    """A person asks for a site's newest offsite backup. Someone allowed gets the card at once
    ({"card": …}); anyone else asks an approver ({"approval": …, "title": …, "approver": …})."""
    from helpdesk.copilot.assistant import log_action

    files = wanted_files(files)
    backup = newest_offsite(site)
    if not backup:
        frappe.throw(
            _(
                "{0} has no offsite backup in Press yet. Offsite copies come from Press's scheduled backups; Press gives no download link for a backup kept only on the server."
            ).format(site)
        )
    arguments = {"name": site, "files": files}
    if may_download(user):
        log_action(
            user,
            channel,
            "press_download",
            "OK",
            {**arguments, "backup": backup.get("name")},
            "card",
            ticket=ticket,
        )
        return {"card": card(site, backup, files)}
    what = ", ".join(files)
    approval = actions.request(
        press_tools.KIND,
        _("Download the {0} of {1}").format(what, site),
        "\n".join(
            [
                _("The newest offsite backup, taken {0} ({1}).").format(
                    _when(backup.get("creation")), backup.get("name")
                ),
                _(
                    "After Approve, {0} gets a Download button for {1} hours. Each press makes a fresh Press link; no link is kept in a chat."
                ).format(frappe.utils.get_fullname(user), GRANT_HOURS),
                _("Never the site config."),
            ]
        ),
        {"action": ACTION, "method": METHOD, "args": arguments, "target": site},
        risk="normal",
        user=user,
        via=channel,
        ticket=ticket,
    )
    log_action(
        user,
        channel,
        "press_download",
        "OK",
        arguments,
        f"asked: {approval.name}",
        ticket=ticket,
    )
    return {
        "approval": approval.name,
        "title": approval.title,
        "approver": approval.assigned_to,
        "why": approval.get("assigned_why") or "",
    }


def as_asked(approval, payload: dict) -> bool:
    """Whether an approved payload is exactly what `request` asks for: this method, a site and
    files Copilot gives, at normal risk."""
    args = payload.get("args")
    return (
        payload.get("action") == ACTION
        and payload.get("method") == METHOD
        and approval.risk == "normal"
        and isinstance(args, dict)
        and set(args) == {"name", "files"}
        and bool(args.get("name"))
        and payload.get("target") == args.get("name")
        and isinstance(args.get("files"), list)
        and bool(args["files"])
        and all(f in FILES for f in args["files"])
    )


def execute_approved(approval, payload: dict):
    """After Approve (press_tools.execute_approved): the person who asked gets the card."""
    from helpdesk.copilot import assistant

    if not as_asked(approval, payload):
        actions.mark_executed(
            approval.name,
            False,
            _("The approved request is not one Copilot asks for, so nothing ran."),
        )
        return
    site, files = payload["args"]["name"], payload["args"]["files"]
    try:
        backup = newest_offsite(site)
    except press.PressError as e:
        backup, problem = None, _("Press refused: {0}").format(str(e)[:300])
    else:
        problem = (
            None
            if backup
            else _("{0} has no offsite backup in Press any more.").format(site)
        )
    if problem:
        ok, log = False, problem
        reply = assistant.text_card(
            _("{0}: {1}").format(approval.title, problem), "warning"
        )
    else:
        ok, log = True, _("Download button sent: backup {0} of {1}, taken {2}.").format(
            backup.get("name"), site, _when(backup.get("creation"))
        )
        reply = card(site, backup, files)
    # the outcome first: it redraws every card of the approval (actions.refresh_cards), which
    # would replace the Download buttons if the card came before it. A card that couldn't be
    # stored undoes the outcome, so the approval is never Executed without its card
    # (CodeRabbit, PR #412)
    frappe.db.savepoint(CARD_SAVEPOINT)
    actions.mark_executed(approval.name, ok, log)
    try:
        assistant.send(
            approval.requested_by,
            reply,
            action_approval=approval.name,
            ticket=approval.ticket,
        )
    except Exception:
        frappe.db.rollback(save_point=CARD_SAVEPOINT)
        frappe.log_error(
            title=f"Copilot could not send the download of {approval.name}"
        )
        actions.mark_executed(
            approval.name,
            False,
            _(
                "The card with the Download button could not be given to {0}, so nothing was given: ask again."
            ).format(frappe.utils.get_fullname(approval.requested_by)),
        )


# --- the card and its button --------------------------------------------------------------------


def button_url(site: str, backup: str, file: str) -> str:
    return get_url(
        "/api/method/helpdesk.api.copilot_press.download_backup?"
        + urlencode({"site": site, "backup": backup, "file": file})
    )


def card(site: str, backup: dict, files: list[str]) -> dict:
    """The newest offsite backup with a Download button per file; the buttons go to TBO Support,
    which makes Press's link only when one is pressed."""
    from helpdesk.copilot.assistant import card as make_card

    labels = {
        "database": _("Download the database"),
        "public": _("Download the public files"),
        "private": _("Download the private files"),
    }
    names = {
        "database": _("Database"),
        "public": _("Public files"),
        "private": _("Private files"),
    }
    sizes = {
        "database": backup.get("database_size"),
        "public": backup.get("public_size"),
        "private": backup.get("private_size"),
    }
    available = [f for f in files if f == "database" or backup.get(f"remote_{f}_file")]
    missing = [f for f in files if f not in available]
    lines = [
        _("The newest offsite backup, taken {0}.").format(
            _when(backup.get("creation"))
        ),
        _(
            "Each button asks Press for a fresh download link when you press it; the link works for about an hour, and none is kept in this chat."
        ),
    ]
    if missing:
        lines.append(
            _("This backup has no {0}: it was taken without files.").format(
                ", ".join(missing)
            )
        )
    return make_card(
        _("{0}: database backup").format(site),
        lines,
        facts=[
            (_("Backup"), backup.get("name")),
            *[(names[f], _size(sizes[f])) for f in available if sizes.get(f)],
        ],
        links=[(labels[f], button_url(site, backup.get("name"), f)) for f in available],
    )


def link(site: str, backup: str, file: str, user: str) -> str:
    """The Download button, pressed: a fresh Press link for a backup of `site`, for someone
    allowed, written to the Call Log."""
    from helpdesk.copilot.assistant import log_action

    if file not in FILES:
        frappe.throw(
            _(
                "Copilot never gives a site's config: it holds the database password and the encryption key."
            )
            if file in CONFIG_WORDS
            else _("{0} is not a backup file Copilot gives.").format(file),
            frappe.PermissionError,
        )
    if not (may_download(user) or granted(user, site, file)):
        frappe.throw(
            _(
                "Only the Infrastructure people and the Leaders download backups; ask Copilot for it, and an approver decides."
            ),
            frappe.PermissionError,
        )
    rows = press.call("press.api.site.backups", name=site) or []
    row = next(
        (r for r in rows if isinstance(r, dict) and r.get("name") == backup), None
    )
    if not row or not row.get("offsite") or not row.get(f"remote_{file}_file"):
        frappe.throw(
            _(
                "{0} is not an offsite backup of {1} with that file that Press still has."
            ).format(backup, site)
        )
    url = press.call(METHOD, name=site, backup=backup, file=file)
    if not isinstance(url, str) or not url.startswith("https://"):
        frappe.throw(_("Press gave no download link for this backup."))
    log_action(
        user,
        "Web",
        "press_download_link",
        "OK",
        {"site": site, "backup": backup, "file": file},
        "link made",
    )
    return url


# --- jobs followed to their end, and asked about -------------------------------------------------


def remember_job(user: str, job: dict | None, site: str):
    """The last Press job Copilot told this person about, for "what is the status?"."""
    if job and job.get("name"):
        frappe.cache().set_value(
            LAST_JOB_KEY + user,
            {"name": job.get("name"), "site": site, "job_type": job.get("job_type")},
            expires_in_sec=LAST_JOB_SECONDS,
        )


def follow_later(user: str, job: dict | None, site: str, job_type: str) -> bool:
    """A job still running when Copilot answered: followed in the background, and the person told
    when it ends (the owner, 4 Dec 2026). Whether it is followed."""
    if not job or not job.get("name") or job.get("status") in DONE:
        return False
    frappe.enqueue(
        "helpdesk.copilot.press_downloads.tell_when_done",
        queue="long",
        timeout=FOLLOW_TIMEOUT,
        user=user,
        job=job["name"],
        site=site,
        job_type=job_type,
        enqueue_after_commit=True,
    )
    return True


def tell_when_done(user: str, job: str, site: str, job_type: str):
    """Background: the job, watched every FOLLOW_EVERY seconds until it ends or FOLLOW_MINUTES
    have passed; then the person who asked hears how it went."""
    from helpdesk.copilot import assistant

    # a deadline, not a number of looks: Press's answers take time too (CodeRabbit, PR #412)
    deadline = time.monotonic() + FOLLOW_SECONDS
    row = None
    while True:
        try:
            rows = press.get_list(
                "Agent Job",
                {"site": site, "name": job},
                ["name", "job_type", "status", "duration", "end"],
                limit=1,
            )
        except press.PressError:
            rows = []
        row = rows[0] if rows else row
        if row and row.get("status") in DONE:
            break
        # the next look, its wait and its request (at most press.TIMEOUT), ends by the deadline
        left = deadline - time.monotonic() - press.TIMEOUT
        if left <= 0:
            break
        time.sleep(min(FOLLOW_EVERY, left))
    status = (row or {}).get("status") or _("unknown")
    done = status in DONE
    text = (
        _("{0} of {1} finished: job {2} {3}{4}.").format(
            job_type,
            site,
            job,
            status.lower(),
            f" ({row.get('duration')})" if row and row.get("duration") else "",
        )
        if done
        else _(
            '{0} of {1} is still {2} after {3} minutes (job {4}). Ask "status of job {4}" later.'
        ).format(
            job_type,
            site,
            status.lower(),
            FOLLOW_MINUTES,
            job,
        )
    )
    try:
        assistant.send(
            user,
            assistant.text_card(text, "good" if status == "Success" else "warning"),
        )
    except Exception:
        frappe.log_error(title=f"Copilot could not tell the end of the Press job {job}")
        return
    # the job just told about is the one "is it done?" means next (CodeRabbit, PR #412)
    remember_job(
        user, {"name": job, "job_type": (row or {}).get("job_type") or job_type}, site
    )


def job_name(user: str, intent: dict, text: str) -> str | None:
    """The job a person asks about: the one they name, else the last one Copilot told them about."""
    named = (intent.get("job") or "").strip()
    if named:
        return named
    found = JOB_RE.search(text or "")
    if found:
        return found.group(1)
    last = frappe.cache().get_value(LAST_JOB_KEY + user) or {}
    return last.get("name")


def job_reply(user: str, intent: dict, text: str) -> dict:
    """ "What is the status?" of a Press job: that job, not the site (the owner, 4 Dec 2026)."""
    from helpdesk.copilot.assistant import card as make_card
    from helpdesk.copilot.assistant import text_card

    name = job_name(user, intent, text)
    if not name:
        return text_card(
            _('Which Press job? Name it, like "status of job m39c6j6bbn".')
        )
    doc = press_tools.job(name) or {}
    if not doc.get("name"):
        return text_card(
            _("Press has no job {0} that Copilot can see.").format(name), "warning"
        )
    # the job asked about by name is the one "is it done?" means next (CodeRabbit, PR #412)
    remember_job(user, doc, doc.get("site") or doc.get("bench") or "")
    status = doc.get("status") or _("unknown")
    return make_card(
        _("{0} job {1}: {2}").format(doc.get("job_type") or _("Press"), name, status),
        [
            _("On {0}.").format(
                doc.get("site") or doc.get("bench") or doc.get("server")
            )
            if doc.get("site") or doc.get("bench") or doc.get("server")
            else "",
            _("Started {0}, ended {1}.").format(
                _when(doc.get("start")), _when(doc.get("end"))
            )
            if doc.get("end")
            else (
                _("Started {0}; not ended yet.").format(_when(doc.get("start")))
                if doc.get("start")
                else _("Waiting to start.")
            ),
        ],
        facts=[(_("Duration"), doc.get("duration"))],
        tone="good"
        if status == "Success"
        else "warning"
        if status in DONE
        else "default",
    )
