# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Action approvals (Phase 18): one record and one card for an action someone asks Copilot to
run: a Press action, an AWS change, a repair.

What is approved is the exact payload (the method and its arguments, or the AWS command),
hashed, so what runs is what the approver saw. Nobody approves their own request; the heavy
actions take a senior; every record expires. The caller executes after Approve and marks the
record executed, so the record is the audit trail (docs/tbo-copilot.md, Action approvals).
"""

import hashlib
import json

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, get_url, now_datetime

from helpdesk.copilot import approvals

ACTION = "HDS Action Approval"
KINDS = ("Press", "AWS", "Repair")
# devops: a deploy now in the day, which only DevOps approves, for an emergency (Phase 40)
RISKS = ("normal", "senior", "devops")
DEVOPS = "devops"
PENDING, APPROVED, REJECTED, EXPIRED, EXECUTED, FAILED = (
    "Pending",
    "Approved",
    "Rejected",
    "Expired",
    "Executed",
    "Failed",
)
EXPIRES_MINUTES = 60  # an approval not acted on in an hour is void: ask again
REMIND_MINUTES = 15
ESCALATE_MINUTES = 45
LOG_CHARS = 2000
# kinds the hub runs itself right after Approve (a background job); the others are run by
# whoever asked (the desktop app, the watcher) once they see the approval
EXECUTORS = {"Press": "helpdesk.copilot.press_tools.execute_approved"}


def payload_hash(payload) -> str:
    canonical = json.dumps(payload, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def waited_minutes(approval, now=None) -> float:
    since = approval.assigned_at or approval.creation
    return ((now or now_datetime()) - get_datetime(since)).total_seconds() / 60


def is_expired(approval, now=None) -> bool:
    return bool(
        approval.expires_at
        and get_datetime(approval.expires_at) <= (now or now_datetime())
    )


# --- asking -------------------------------------------------------------------------------


def locked(approval, *fields):
    """`approval` with `fields` as the database holds them now, read under the row's lock. On
    MariaDB (REPEATABLE READ, Frappe's default there) a plain read later in a transaction can see
    the transaction's older snapshot; a locking read sees the newest committed row (CodeRabbit,
    PR #410). Returns `approval`."""
    row = frappe.db.get_value(
        ACTION, approval.name, list(fields), as_dict=True, for_update=True
    )
    for field in fields:
        approval.set(field, (row or {}).get(field))
    return approval


def also_asked(approval) -> list[str]:
    """The people who asked for the same thing while this request was open (one per line)."""
    return [u for u in (approval.get("also_asked_by") or "").splitlines() if u.strip()]


def add_asker(approval, user: str) -> bool | None:
    """`user` asked for exactly what `approval` already covers: no second card; they are added and
    hear how it went. False when they asked it themselves or are on it already; None when the
    request ended (decided, run or expired) before the lock was taken, so they would hear nothing:
    the caller treats the ask as a new one. The status and the list are read and written under
    the row's lock, so two people joining at once both stay on it."""
    row = frappe.db.get_value(
        ACTION,
        approval.name,
        ["status", "expires_at", "also_asked_by", "waiting_since"],
        as_dict=True,
        for_update=True,
    )
    if not row or row.status not in (PENDING, APPROVED) or is_expired(row):
        return None
    # what the person is told comes from the row as it is now
    approval.status, approval.waiting_since = row.status, row.waiting_since
    people = [u for u in (row.also_asked_by or "").splitlines() if u.strip()]
    if user == approval.requested_by or user in people:
        return False
    people.append(user)
    frappe.db.set_value(
        ACTION, approval.name, "also_asked_by", "\n".join(people), update_modified=False
    )
    approval.also_asked_by = "\n".join(people)
    return True


def tell_also_asked(approval, text: str):
    """The people who joined a request hear how it ended when it is rejected or expires (a deploy's
    outcome reaches them through press_tools._report)."""
    from helpdesk.copilot import assistant

    locked(approval, "also_asked_by")
    for person in also_asked(approval):
        try:
            assistant.send(
                person,
                assistant.text_card(
                    _("{0}: {1}").format(approval.title, text), "warning"
                ),
                action_approval=approval.name,
                ticket=approval.ticket,
            )
        except Exception:
            frappe.log_error(title=f"Copilot could not tell the end of {approval.name}")


def askers(approval) -> list[str]:
    """Everyone told how the action went: the person who asked, then the others who asked too."""
    return list(dict.fromkeys([approval.requested_by, *also_asked(approval)]))


def open_request(kind: str, digest: str, user: str):
    """The person's own live request for the same payload: Pending, or Approved and not yet run."""
    name = frappe.db.get_value(
        ACTION,
        {
            "kind": kind,
            "payload_hash": digest,
            "requested_by": user,
            "status": ["in", (PENDING, APPROVED)],
            "expires_at": [">", now_datetime()],
        },
        "name",
        order_by="creation desc",
    )
    return frappe.get_doc(ACTION, name) if name else None


def _role(risk: str) -> str:
    from helpdesk.copilot import people

    return people.INFRA_SENIOR if risk == "senior" else people.INFRA


def _steps(risk: str) -> tuple:
    """Who is asked, and who may decide: a normal action, the Infrastructure people (Main, then
    the fallbacks), else Infrastructure Senior, else a Leader (the owner, 5 Dec 2026: a missing
    Infrastructure person never skips the senior); a risky one, Infrastructure Senior, else a
    Leader (the owner, 18 Nov 2026); a deploy now in the day, DevOps only: the Infrastructure
    people, else Infrastructure Senior, never a Leader (Phase 40, decision 3)."""
    from helpdesk.copilot import people

    if risk == "senior":
        return ((people.INFRA_SENIOR, "common"), (people.LEADER, "common"))
    if risk == DEVOPS:
        return ((people.INFRA, "common"), (people.INFRA_SENIOR, "common"))
    return (
        (people.INFRA, "common"),
        (people.INFRA_SENIOR, "common"),
        (people.LEADER, "common"),
    )


def deciders(risk: str, exclude: set[str] | None = None) -> list[str]:
    """Who approves an action of this risk (Copilot People, `_steps`): the Infrastructure people
    working today, else Infrastructure Senior, else a Leader (a risky action: Infrastructure
    Senior, else a Leader); with nobody working, whoever is set."""
    from helpdesk.copilot import people

    return people.resolve(_role(risk), exclude=exclude or (), steps=_steps(risk))[
        "users"
    ]


def pick_approver(risk: str, exclude: set[str] | None = None) -> str | None:
    """The least loaded of `deciders`; never the requester."""
    return approver_and_why(risk, exclude)[0]


def approver_and_why(
    risk: str, exclude: set[str] | None = None
) -> tuple[str | None, str]:
    """`pick_approver`, and why it is them when someone was passed over (the owner, 29 Nov 2026):
    "infrastructure (Fallback 1), because Gopal is on leave until Mon 1 Dec"; "" when the first
    people asked are working."""
    from helpdesk.copilot import people

    steps = _steps(risk)
    found = people.resolve(_role(risk), exclude=exclude or (), steps=steps)
    candidates = found["users"]
    if not candidates:
        return None, ""

    def load(user: str):
        pending = frappe.db.count(ACTION, {"assigned_to": user, "status": PENDING})
        last = frappe.db.get_value(
            ACTION, {"assigned_to": user}, "assigned_at", order_by="assigned_at desc"
        )
        return (pending, get_datetime(last) if last else get_datetime("2000-01-01"))

    away = "; ".join(found["away"])
    first_role, first_where = steps[0]
    if not found.get("working"):
        why = _("nobody set is working today ({0})").format(away)
    elif away:
        why = _("{0}, because {1}").format(people.label(found), away)
    elif found.get("role") != first_role:
        everyone = people.everyone(first_role) if first_where == "common" else []
        if everyone and set(everyone) <= set(exclude or ()):
            # set, but only the person who asked: nobody approves their own request
            why = _("{0}, because {1} asked for it").format(
                people.label(found),
                ", ".join(frappe.utils.get_fullname(u) for u in everyone),
            )
        else:
            why = _("{0}, because nobody is set as {1}").format(
                people.label(found), _(first_role).lower()
            )
    elif found.get("level") != people.LEVELS[0]:
        why = _passed_main(found, first_role, first_where, exclude or set())
    else:
        why = ""
    return min(candidates, key=load), why


def _passed_main(found: dict, role: str, where: str, exclude: set[str]) -> str:
    """Why a later level of the first role approves, with nobody away: the Main level has
    nobody set, or only the person who asked (nobody approves their own request)."""
    from helpdesk.copilot import people

    main = [
        user
        for group in people.groups(role, where)
        if group["level"] == people.LEVELS[0]
        for user in group["users"]
    ]
    if main and set(main) <= set(exclude):
        return _("{0}, because {1} asked for it").format(
            people.label(found),
            ", ".join(frappe.utils.get_fullname(u) for u in main),
        )
    if not main:
        return _("{0}, because nobody is set as {1} ({2})").format(
            people.label(found), _(role).lower(), _(people.LEVELS[0])
        )
    return ""


def request(
    kind: str,
    title: str,
    details: str,
    payload: dict,
    risk: str = "normal",
    user: str | None = None,
    via: str = "Web",
    ticket: str | None = None,
):
    """A Pending approval for the exact payload, assigned and announced; asking twice for the
    same thing returns the live request instead of a second card."""
    if kind not in KINDS:
        frappe.throw(_("Unknown action kind {0}").format(kind))
    if risk not in RISKS:
        frappe.throw(_("Unknown risk {0}").format(risk))
    if not str(title or "").strip():
        frappe.throw(_("The action needs a title."))
    if not isinstance(payload, dict) or not payload:
        frappe.throw(_("The action needs a payload: what exactly would run."))
    user = user or frappe.session.user
    digest = payload_hash(payload)
    existing = open_request(kind, digest, user)
    if existing:
        return existing
    if risk == DEVOPS and not deciders(risk, exclude={user}):
        frappe.throw(
            _(
                "Nobody else is set as DevOps (Infrastructure or Infrastructure Senior in Copilot People) to approve a deploy now in the day; it runs tonight instead."
            )
        )
    approver, why = approver_and_why(risk, exclude={user})
    now = now_datetime()
    doc = frappe.get_doc(
        {
            "doctype": ACTION,
            "kind": kind,
            "title": str(title).strip()[:140],
            "details": str(details or "")[:LOG_CHARS],
            "payload": json.dumps(payload, indent=1, default=str, ensure_ascii=False),
            "payload_hash": digest,
            "risk": risk,
            "status": PENDING,
            "requested_by": user,
            "requested_via": via,
            "ticket": ticket,
            "assigned_to": approver,
            "assigned_at": now,
            "assigned_why": why,
            "expires_at": add_to_date(now, minutes=EXPIRES_MINUTES),
        }
    ).insert(ignore_permissions=True)
    announce(
        doc,
        _("{0} asks to run: {1}").format(frappe.utils.get_fullname(user), doc.title),
    )
    if risk == "senior":
        from helpdesk.copilot import people

        people.alert_risk(
            _("A senior {0} action waits for approval: {1}").format(kind, doc.title),
            [_("Asked by {0}.").format(frappe.utils.get_fullname(user))],
            ticket=ticket,
            # a page every agent may open (Phase 23, A20)
            link=None if ticket else frappe.utils.get_url("/helpdesk/copilot"),
            skip=(approver,),
        )
    return doc


# --- deciding ----------------------------------------------------------------------------


def may_act(user: str, risk: str = "normal") -> bool:
    """Whether `user` is one of the people `_steps` names for actions of this risk (normal:
    Infrastructure, Infrastructure Senior and the Leaders; senior: Infrastructure Senior and the
    Leaders), from Copilot People, never a name in code."""
    from helpdesk.copilot import people

    return user in {
        u
        for group in people.chain_groups(_role(risk), steps=_steps(risk))
        for u in group["users"]
    }


def may_decide(approval, user: str) -> str | None:
    """Why `user` may not decide `approval`, or None when they may: everyone `_steps` names
    (a normal action: Infrastructure, Infrastructure Senior and the Leaders; a risky one:
    Infrastructure Senior and the Leaders), never the requester nor anyone who joined the
    request."""
    if user == approval.requested_by:
        return _("You asked for this action, so someone else must approve it.")
    if user in also_asked(approval):
        # joining someone's request is asking for it too (CodeRabbit, PR #410)
        return _("You asked for this action too, so someone else must approve it.")
    if may_act(user, approval.risk):
        return None
    if approval.risk == DEVOPS:
        return _(
            "A deploy now in working hours needs DevOps: only the Infrastructure or Infrastructure Senior people may approve it."
        )
    if approval.risk == "senior":
        return _(
            "This action is a heavy one; only Infrastructure Senior people or a Leader may approve it."
        )
    return _(
        "Only the Infrastructure people, Infrastructure Senior people or a Leader may decide actions."
    )


def _follow_up(approval):
    """A run of Copilot's on an infrastructure alert moves with its action (Phase 25)."""
    try:
        from helpdesk.copilot import infra

        infra.on_action(approval)
    except Exception:
        frappe.log_error(title=f"Copilot could not follow the action {approval.name}")


def decide(name: str, user: str, approve: bool, note: str = "", via: str = "Web"):
    """The first decision wins; an expired request is refused and marked so."""
    approval = locked(
        frappe.get_doc(ACTION, name), "status", "expires_at", "also_asked_by"
    )
    if approval.status != PENDING:
        who = (
            frappe.utils.get_fullname(approval.decided_by)
            if approval.decided_by
            else _("the hub")
        )
        frappe.throw(
            _("This action is already {0} by {1}.").format(approval.status.lower(), who)
        )
    if is_expired(approval):
        expire(approval)
        frappe.throw(
            _("This request expired after {0} minutes; ask again.").format(
                EXPIRES_MINUTES
            )
        )
    reason = may_decide(approval, user)
    if reason:
        frappe.throw(reason, frappe.PermissionError)
    approval.db_set(
        {
            "status": APPROVED if approve else REJECTED,
            "decided_by": user,
            "decided_at": now_datetime(),
            "decided_via": via,
            "note": (note or "")[:LOG_CHARS],
        },
        update_modified=False,
    )
    refresh_cards(name)
    _follow_up(approval)
    if not approve:
        tell_also_asked(
            approval,
            " ".join(
                part
                for part in (
                    _("Rejected by {0}.").format(frappe.utils.get_fullname(user)),
                    (note or "").strip(),
                )
                if part
            ),
        )
    if approve and approval.kind in EXECUTORS:
        frappe.enqueue(
            EXECUTORS[approval.kind],
            name=name,
            queue="long",
            enqueue_after_commit=True,
        )
    return {"outcome": "approved" if approve else "rejected", "approval": name}


def expire(approval):
    approval.db_set(
        {"status": EXPIRED, "note": approval.note or _("Not decided in time")},
        update_modified=False,
    )
    refresh_cards(approval.name)
    _follow_up(approval)
    tell_also_asked(
        approval,
        _("Not decided within {0} minutes, so it expired; ask again.").format(
            EXPIRES_MINUTES
        ),
    )


# --- executing ---------------------------------------------------------------------------


def approved_for(kind: str, payload: dict, user: str):
    """The person's live approval of exactly this payload, if someone else approved it."""
    name = frappe.db.get_value(
        ACTION,
        {
            "kind": kind,
            "payload_hash": payload_hash(payload),
            "requested_by": user,
            "status": APPROVED,
            "expires_at": [">", now_datetime()],
        },
        "name",
        order_by="decided_at desc",
    )
    return frappe.get_doc(ACTION, name) if name else None


def mark_executed(name: str, ok: bool, log: str = "", record: dict | None = None):
    """After the caller ran the approved action: the outcome, kept on the record, and the record
    as it is now (everyone who asked, a join a moment ago included). `record`: more fields of the
    outcome, written with it and committed before any card or message goes out (a deploy Copilot
    follows: a deploy of TBO Support's own bench restarts its workers, CodeRabbit PR #416)."""
    approval = locked(frappe.get_doc(ACTION, name), "status", "also_asked_by")
    if approval.status != APPROVED:
        frappe.throw(
            _("Only an approved action can be marked as run; this one is {0}.").format(
                approval.status.lower()
            )
        )
    approval.db_set(
        {
            "status": EXECUTED if ok else FAILED,
            "executed_at": now_datetime(),
            "execution_log": (log or "")[:LOG_CHARS],
            **(record or {}),
        },
        update_modified=False,
    )
    if record:
        frappe.db.commit()  # kept before anyone is told; runs in a job or the cron - nosemgrep
    refresh_cards(name)
    _follow_up(approval)
    return approval


# --- reminders and expiry -----------------------------------------------------------------


def remind_and_escalate(now=None):
    """Cron: remind the approver after 15 minutes, hand to the managers after 45, and void what
    was not decided or run within the hour."""
    now = now or now_datetime()
    for name in frappe.get_all(
        ACTION, filters={"status": ["in", (PENDING, APPROVED)]}, pluck="name"
    ):
        approval = frappe.get_doc(ACTION, name)
        if approval.status == APPROVED and (
            approval.get("waiting_since") or approval.get("scheduled_for")
        ):
            # an approved deploy waiting for Press or for the night: press_tools.
            # start_waiting_deploys starts it, or ends it with the reason (never "not decided in
            # time")
            continue
        if is_expired(approval, now):
            expire(approval)
        elif approval.status == PENDING:
            waited = waited_minutes(approval, now)
            if waited >= ESCALATE_MINUTES and not approval.escalated_at:
                approval.db_set("escalated_at", now, update_modified=False)
                announce(
                    approval,
                    _("An action has waited {0} minutes for approval: {1}").format(
                        int(waited), approval.title
                    ),
                    # a Leader may not decide a deploy now in the day: every DevOps person instead
                    also=deciders(DEVOPS, exclude={approval.requested_by})
                    if approval.risk == DEVOPS
                    else approvals.leaders(),
                    escalate=True,
                )
            elif waited >= REMIND_MINUTES and not approval.reminded_at:
                approval.db_set("reminded_at", now, update_modified=False)
                announce(
                    approval,
                    _("Reminder: an action waits for your approval: {0}").format(
                        approval.title
                    ),
                )
        frappe.db.commit()  # one record at a time; a failure on the next must not undo this - nosemgrep


# --- cards ---------------------------------------------------------------------------------


def asked_as(approval) -> list[str]:
    """The card's line on why this approver, when someone was passed over: "Hana is asked as
    infrastructure (Fallback 1), because Gopal is on leave until Mon 1 Dec." (none otherwise)."""
    why = approval.get("assigned_why")
    if not why or not approval.get("assigned_to"):
        return []
    return [
        _("{0} is asked as {1}.").format(
            frappe.utils.get_fullname(approval.assigned_to), why
        )
    ]


def card(approval) -> dict:
    """The action waiting for approval, with Approve and Reject (a reason)."""
    from helpdesk.copilot.assistant import button
    from helpdesk.copilot.assistant import card as make_card

    if isinstance(approval, str):
        approval = frappe.get_doc(ACTION, approval)
    if approval.status != PENDING:
        return decided_card(approval)
    return make_card(
        _("{0} action needs your approval: {1}").format(approval.kind, approval.title),
        [
            approval.details,
            _("Asked by {0} via {1}").format(
                frappe.utils.get_fullname(approval.requested_by),
                approval.requested_via or _("the hub"),
            ),
            *asked_as(approval),
            _("Expires at {0}").format(
                frappe.utils.format_datetime(approval.expires_at, "d MMM, HH:mm")
            ),
        ],
        facts=[
            (_("Kind"), approval.kind),
            (
                _("Risk"),
                _("senior approver needed")
                if approval.risk == "senior"
                else _("DevOps only: a build in working hours")
                if approval.risk == DEVOPS
                else _("normal"),
            ),
            (_("Ticket"), approval.ticket),
        ],
        links=[
            (
                _("Open the ticket"),
                get_url(f"/helpdesk/tickets/{approval.ticket}")
                if approval.ticket
                else None,
            )
        ],
        actions=[
            button(_("Approve"), "action_approve", "positive", approval=approval.name),
            button(_("Reject"), "action_reject", "destructive", approval=approval.name),
        ],
        inputs=[
            {"id": "reason", "label": _("Reason (needed to reject)"), "multiline": True}
        ],
    )


def decided_card(approval) -> dict:
    from helpdesk.copilot.assistant import card as make_card

    who = (
        frappe.utils.get_fullname(approval.decided_by)
        if approval.decided_by
        else _("TBO Support")
    )
    when = (
        frappe.utils.format_datetime(approval.decided_at, "d MMM, HH:mm")
        if approval.decided_at
        else ""
    )
    waiting = approval.status == APPROVED and approval.get("waiting_since")
    tonight = approval.status == APPROVED and approval.get("scheduled_for")
    status = {
        APPROVED: _("Approved, waiting for the running deploy")
        if waiting
        else _("Approved, scheduled for the night")
        if tonight
        else _("Approved"),
        REJECTED: _("Rejected"),
        EXPIRED: _("Expired"),
        EXECUTED: _("Approved and run"),
        FAILED: _("Approved, but it failed"),
    }.get(approval.status, approval.status)
    lines = [_("{0} by {1}{2}").format(status, who, f" at {when}" if when else "")]
    if approval.status == EXPIRED:
        lines = [
            _("Not decided within {0} minutes; ask again.").format(EXPIRES_MINUTES)
        ]
    if approval.note:
        lines.append(approval.note)
    if approval.execution_log:
        lines.append(approval.execution_log[:300])
    return make_card(
        _("{0}: {1}").format(approval.title, status.lower()),
        lines,
        links=[
            (
                _("Open the ticket"),
                get_url(f"/helpdesk/tickets/{approval.ticket}")
                if approval.ticket
                else None,
            )
        ],
        tone="good"
        if approval.status in (APPROVED, EXECUTED)
        else "warning"
        if approval.status == FAILED
        else "default",
    )


def send_card(person: str, approval) -> str | None:
    """The action's card to one person (Teams, else the panel); the channel used. Never stops the caller."""
    from helpdesk.copilot import assistant

    try:
        return assistant.send(
            person,
            card(approval),
            action_approval=approval.name,
            ticket=approval.ticket,
        )
    except Exception:
        frappe.log_error(
            title=f"Copilot could not send the action card of {approval.name}"
        )
        return None


def announce(
    approval, subject: str, also: list[str] | None = None, escalate: bool = False
):
    """The approver (or, with none, the Infrastructure people and Infrastructure Seniors working
    today, else a Leader) gets the card with its buttons: in Teams when the bot can reach them, else
    in the TBO Support panel plus the usual chat message or email. `escalate`: a copy in the
    infrastructure channel, never the shared escalation channel (every kind here is
    infrastructure work, Phase 38)."""
    from helpdesk.chat_notifications import INFRA_CHANNEL
    from helpdesk.copilot import people as copilot_people
    from helpdesk.work_reminders import helpdesk_path, new_notification, notify_users

    people = (
        [approval.assigned_to] if approval.assigned_to else copilot_people.infra_today()
    )
    people = list(dict.fromkeys(people + (also or [])))
    doctype, name = (
        ("HD Ticket", approval.ticket) if approval.ticket else (ACTION, approval.name)
    )
    by_bot = []
    for person in people:
        if send_card(person, approval) == "Teams":
            by_bot.append(person)
            new_notification(
                person,
                doctype,
                name,
                subject,
                helpdesk_path(doctype, name),
                deliver=False,
            )
    notify_users(
        [p for p in people if p not in by_bot],
        doctype,
        name,
        subject,
        escalate=escalate,
        once=False,
        channel=INFRA_CHANNEL,
    )


def refresh_cards(name: str, pending: bool = False):
    """After a decision or the run, every copy of the card shows it; `pending`: a card still
    waiting is drawn again too (another alert joined it, testing fixes 5)."""
    from helpdesk.copilot import teams
    from helpdesk.copilot.assistant import MESSAGE

    try:
        approval = frappe.get_doc(ACTION, name)
        if approval.status == PENDING and not pending:
            return
        reply = card(approval) if approval.status == PENDING else decided_card(approval)
        for row in frappe.get_all(
            MESSAGE,
            filters={
                "action_approval": name,
                "direction": "Out",
                "card": ["is", "set"],
            },
            fields=["name", "user", "teams_activity"],
        ):
            frappe.db.set_value(
                MESSAGE,
                row.name,
                "card",
                json.dumps(reply, ensure_ascii=False),
                update_modified=False,
            )
            if row.teams_activity and teams.enabled():
                teams.update_card(row.user, row.teams_activity, reply)
            frappe.publish_realtime(
                "helpdesk:copilot-chat",
                {"message": row.name},
                user=row.user,
                after_commit=True,
            )
    except Exception:
        frappe.log_error(title=f"Copilot could not update the cards of {name}")


def as_dict(approval) -> dict:
    """What a caller (the desktop plugin, the panel) needs to know about a request."""
    return {
        "name": approval.name,
        "kind": approval.kind,
        "title": approval.title,
        "status": approval.status,
        "risk": approval.risk,
        "requested_by": approval.requested_by,
        "assigned_to": approval.assigned_to,
        "decided_by": approval.decided_by,
        "decided_at": str(approval.decided_at or "") or None,
        "note": approval.note,
        "expires_at": str(approval.expires_at or "") or None,
        "executed_at": str(approval.executed_at or "") or None,
        "execution_log": approval.execution_log,
        "waiting_since": str(approval.get("waiting_since") or "") or None,
        "scheduled_for": str(approval.get("scheduled_for") or "") or None,
        "also_asked_by": also_asked(approval),
        "payload_hash": approval.payload_hash,
        "ticket": approval.ticket,
    }
