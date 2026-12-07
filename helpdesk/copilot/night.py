# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""One Copilot build on Press at a time, and none while anything builds on TBO's Press team
(Phase 40, Arun, 7 Dec 2026: a build in the day slowed live customer sites).

Before any Copilot deploy asks Press to build (a customer's fix, a release, the Press deploy
action), `blocked` looks at every bench group Copilot can see on TBO's Press team: a build
pending or running, a release pipeline running, or a site update still running. Any of them,
and the deploy waits its turn. A Redis slot covers the moments between asking Press and Press
showing the new build, so two of Copilot's own deploys never pass the look together.

Copilot sees only TBO's own Press team: a build another team starts on the same server is not
seen (Phase 40, decision 2).
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, now_datetime

from helpdesk.copilot import press
from helpdesk.copilot.press import PressError

# Press's own statuses (frappe/press): what is still at work
BUSY_BUILD = ("Pending", "Preparing", "Running")  # Deploy Candidate Build
BUSY_UPDATE = ("Pending", "Running", "Recovering")  # Site Update
BUSY_PIPELINE = ("Pending", "Running", "Retrying")  # Release Pipeline
# a record Press left at work longer than this is not counted: Press left it behind, and it must
# not stop every deploy for good
BUSY_HOURS = 12
# what Press answers when it does not let Copilot read a doctype at all (as press_tools)
NOT_READABLE = (401, 403, 404, 417)

SLOT_KEY = "copilot:press-build-slot"
# held while one deploy looks at Press and asks it to build; kept a little after Press took it,
# until Press shows the new build as pending
SLOT_SECONDS = 600
SLOT_SETTLE_SECONDS = 180

# the holder check and the change in one Redis step: a slot that lapsed and was taken by another
# deploy is never renewed nor freed by the one that lost it
_RENEW_IF_HELD = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "return redis.call('expire', KEYS[1], ARGV[2]) end return 0"
)
_FREE_IF_HELD = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "return redis.call('del', KEYS[1]) end return 0"
)


def _busy(doctype: str, statuses: tuple, fields: list[str]) -> dict | None:
    since = str(add_to_date(now_datetime(), hours=-BUSY_HOURS))
    rows = press.get_list(
        doctype,
        filters={"status": ["in", list(statuses)], "creation": [">=", since]},
        fields=fields,
        limit=1,
        order_by="creation asc",
    )
    # only a record Press says is at work, even if Press left the status filter out
    return next(
        (row for row in rows or [] if row and row.get("status") in statuses), None
    )


def press_busy() -> str | None:
    """What builds or deploys on TBO's Press team now, in words, or None when nothing does.
    Press not answering counts as busy: the deploy waits and looks again."""
    try:
        build = _busy("Deploy Candidate Build", BUSY_BUILD, ["name", "group", "status"])
        if build:
            return _("Press is building {0} ({1})").format(
                build.get("group") or build.get("name"), build.get("status")
            )
        try:
            pipeline = _busy("Release Pipeline", BUSY_PIPELINE, ["name", "status"])
        except PressError as e:
            if e.status not in NOT_READABLE:
                raise
            pipeline = (
                None  # this Press does not let Copilot read pipelines: builds tell
            )
        if pipeline:
            return _("Press's deploy {0} is running").format(pipeline.get("name"))
        update = _busy("Site Update", BUSY_UPDATE, ["name", "site", "status"])
        if update:
            return _("Press is updating {0}").format(
                update.get("site") or update.get("name")
            )
    except PressError as e:
        return _("Press could not say whether anything is building ({0})").format(
            e.message[:200]
        )
    return None


# --- the slot: one Copilot deploy asks Press at a time ------------------------------------------


def _key() -> str:
    return frappe.cache().make_key(SLOT_KEY)


def holder() -> str | None:
    held = frappe.cache().get(_key())  # the site's own key (make_key) - nosemgrep
    return held.decode() if isinstance(held, bytes) else held


def take_slot(owner: str) -> bool:
    """Redis SET NX with an expiry, so a crash cannot hold it for ever. Never taken twice, not
    even by the same deploy."""
    return bool(
        frappe.cache().set(  # SET NX needs the raw call; the key is the site's own - nosemgrep
            _key(), owner, ex=SLOT_SECONDS, nx=True
        )
    )


def hold_slot(owner: str, seconds: int = SLOT_SETTLE_SECONDS) -> bool:
    """Whether `owner` still holds the slot, kept `seconds` more when it does."""
    return bool(
        frappe.cache().eval(  # one atomic step; the key is the site's own - nosemgrep
            _RENEW_IF_HELD, 1, _key(), owner, seconds
        )
    )


def free_slot(owner: str):
    frappe.cache().eval(  # one atomic step; the key is the site's own - nosemgrep
        _FREE_IF_HELD, 1, _key(), owner
    )


def blocked(owner: str) -> str | None:
    """Why `owner` (a deploy request's or an approval's name) may not ask Press to build now, or
    None: then it holds the slot, and must `hold_slot` once Press took its deploy or `free_slot`
    when it asked Press for nothing."""
    if not take_slot(owner):
        return _("another Copilot deploy is starting on Press")
    reason = press_busy()
    if reason:
        free_slot(owner)
        return reason
    return None


def ahead(asked_at, owner: str) -> int:
    """How many of Copilot's deploys due now were asked before this one and have not started: the
    place in the queue people read ("waiting for 2 deploys")."""
    from helpdesk.copilot import actions
    from helpdesk.copilot.deploy import DEPLOY, WAITING

    if not asked_at:
        return 0
    now = now_datetime()
    count = frappe.db.count(
        DEPLOY,
        {
            "name": ["!=", owner],
            "status": ["in", WAITING],
            "scheduled_for": ["<=", now],
            "requested_at": ["<", asked_at],
        },
    )
    for row in frappe.get_all(
        actions.ACTION,
        filters={
            "name": ["!=", owner],
            "kind": "Press",
            "status": actions.APPROVED,
            "decided_at": ["<", asked_at],
            "expires_at": [">", now],
        },
        fields=["payload", "waiting_since", "scheduled_for"],
    ):
        due = row.waiting_since or (row.scheduled_for and row.scheduled_for <= now)
        payload = frappe.parse_json(row.payload or "{}") or {}
        if due and payload.get("action") == "deploy":
            count += 1
    return count
