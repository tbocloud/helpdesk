# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Copilot's deploys build one at a time, day or night (Phase 46, plan v3: the owner, 18 Dec 2026).

The owner: "if a person ask deploy, and after arun approval check any deploy currently running -
if yes then copilot wait until that finish - also inform arun and user other deploy is running
now after that i will deploy that only - not need again send request - after starting their
deploy just inform them started and notify them when finishes also".

Every Copilot deploy that builds asks `turn` once it is approved and due: the Press deploy action
(press_tools), a customer's fix and a release or pull request taken live (deploy). It starts only
while nothing deploys:
- no Copilot deploy is building: one build slot in Redis, held from the start until Copilot sees
  Press's build end, renewed by the follow of the build and with an expiry, so a crash never
  holds it for ever;
- nothing is at work on the Press team Copilot sees (`press_busy`: a build, a release pipeline or
  a site update, on any bench group);
- no deploy approved before it still waits (the line: oldest approval first, whichever path it
  came by).
Otherwise it waits with its approval kept, and its cron looks again; the people hear it once
(`waiting_text`). Press's own one-deployment guard (Arun's tbo_press_guard) refusing a deploy
because of a build Copilot cannot see (another team's) means the same: wait, try again (`refused`).

A deploy waiting for a reason of its own (its commit not on Press yet) leaves the line, so it holds
up nobody behind it; so does one its cron stopped looking at (its place in the line lapses).
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, now_datetime

from helpdesk.copilot import press
from helpdesk.copilot.press import PressError

SLOT = "copilot:build-slot"
LINE = "copilot:build-line"
SEEN = "copilot:build-line-seen:"
# the holder of the slot: renewed by the follow of its build (every minute for the Press deploy
# action, every five for a fix deploy), so it lapses this long after that stops
SLOT_SECONDS = 20 * 60
# a waiter keeps its place while its cron keeps looking at it (every minute, or every five)
SEEN_SECONDS = 12 * 60
# Press's refusal of a second deployment while one runs (Arun's tbo_press_guard, 17 Dec 2026).
# The words are matched, not the error type: the one place to change when Arun gives its exact form
REFUSALS = (
    "another deployment is in progress",
    "only one deployment can run at a time",
)
# Press's own refusal of a second deploy of a bench group that is deploying (its Bench Update)
GROUP_BUSY = "already in progress"
# Press's own statuses (frappe/press) of what is still at work, as Phase 40 looked at them
BUSY_BUILD = ("Pending", "Preparing", "Running")  # Deploy Candidate Build
BUSY_PIPELINE = ("Pending", "Running", "Retrying")  # Release Pipeline
BUSY_UPDATE = ("Pending", "Running", "Recovering")  # Site Update
# a record Press left at work longer than this is not counted: Press left it behind, and it must
# not stop every deploy for good
BUSY_HOURS = 12
# what Press answers when it does not let Copilot read a doctype at all (as press_tools)
NOT_READABLE = (401, 403, 404, 417)

_RENEW_IF_HELD = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "return redis.call('expire', KEYS[1], ARGV[2]) end return 0"
)
_FREE_IF_HELD = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "return redis.call('del', KEYS[1]) end return 0"
)


def waiting_text() -> str:
    """What the approver and the person who asked hear, once, when their deploy waits."""
    return _(
        "Another deploy is running now. Yours starts as soon as it finishes; no need to ask again."
    )


def press_deploy(name: str) -> str:
    """The line's name for an approved Press deploy action (HDS Action Approval)."""
    return f"press:{name}"


def fix_deploy(name: str) -> str:
    """The line's name for a fix or release deploy (HDS Deploy Request)."""
    return f"deploy:{name}"


def refused(error) -> bool:
    """Whether Press refused because another deployment is running (the guard)."""
    text = str(getattr(error, "message", "") or error or "").lower()
    return any(words in text for words in REFUSALS)


def press_deploying(error) -> bool:
    """Whether Press refused a deploy because a deployment is running: the guard, or Press's own
    refusal of a second deploy of the same bench group."""
    text = str(getattr(error, "message", "") or error or "").lower()
    return refused(error) or GROUP_BUSY in text


# --- what is at work on Press --------------------------------------------------------------------


def _at_work(doctype: str, statuses: tuple, fields: list[str]) -> dict | None:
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
    """What builds or deploys on the Press team Copilot sees, on any bench group, in words; None
    when nothing does. When Press cannot say, None too: Press's guard and its own check of the
    bench group still refuse a second deployment, and that refusal means wait."""
    try:
        build = _at_work(
            "Deploy Candidate Build", BUSY_BUILD, ["name", "group", "status"]
        )
        if build:
            return _("Press is building {0}").format(
                build.get("group") or build.get("name")
            )
        try:
            pipeline = _at_work("Release Pipeline", BUSY_PIPELINE, ["name", "status"])
        except PressError as e:
            if e.status not in NOT_READABLE:
                raise
            pipeline = (
                None  # this Press does not let Copilot read pipelines: builds tell
            )
        if pipeline:
            return _("Press's deploy {0} is running").format(pipeline.get("name"))
        update = _at_work("Site Update", BUSY_UPDATE, ["name", "site", "status"])
        if update:
            return _("Press is updating {0}").format(
                update.get("site") or update.get("name")
            )
    except PressError:
        return None
    return None


# --- the slot and the line -----------------------------------------------------------------------


def _key(name: str) -> str:
    return frappe.cache().make_key(name)


def _text(value) -> str | None:
    return value.decode() if isinstance(value, bytes) else value


def holder() -> str | None:
    """Which Copilot deploy holds the build slot now, if any."""
    return _text(frappe.cache().get(_key(SLOT)))  # the site's own key - nosemgrep


def wait(owner: str, since):
    """`owner`, approved (or due) at `since`, waits in the line, or keeps its place there."""
    cache = frappe.cache()
    score = get_datetime(since).timestamp()
    cache.zadd(_key(LINE), {owner: score})  # the site's own key - nosemgrep
    cache.set(_key(SEEN + owner), 1, ex=SEEN_SECONDS)  # the site's own key - nosemgrep


def _first() -> str | None:
    """The oldest waiter still in the line; one its cron stopped looking at is dropped."""
    cache = frappe.cache()
    for member in cache.zrange(_key(LINE), 0, -1):  # the site's own key - nosemgrep
        owner = _text(member)
        # Frappe's exists makes the key itself
        if cache.exists(SEEN + owner):
            return owner
        cache.zrem(_key(LINE), member)  # the site's own key - nosemgrep
    return None


def turn(owner: str, since) -> str | None:
    """Whether `owner`, approved (or due) at `since`, may ask Press to build now: None, and then it
    holds the build slot (`hold` it while its build runs, `free` it when nothing started); else why
    it waits, in words, and it keeps its place in the line. SET NX makes two crons asking at once
    start one; the slot is never taken twice, not even by its own holder."""
    wait(owner, since)
    if holder():
        return _("another Copilot deploy is building")
    if _first() != owner:
        return _("a deploy approved earlier goes first")
    if not frappe.cache().set(  # SET NX needs the raw call; the site's own key - nosemgrep
        _key(SLOT), owner, ex=SLOT_SECONDS, nx=True
    ):
        return _("another Copilot deploy is building")
    busy = press_busy()
    if busy:
        free(owner)
        return busy
    return None


def leave(owner: str):
    """Out of the line: it started, ended, or waits for a reason of its own."""
    cache = frappe.cache()
    cache.zrem(_key(LINE), owner)  # the site's own key - nosemgrep
    cache.delete(_key(SEEN + owner))  # the site's own key - nosemgrep


def hold(owner: str) -> bool:
    """Whether `owner` still holds the slot, renewed when it does (the follow of its build)."""
    return bool(
        frappe.cache().eval(  # one atomic step; the key is the site's own - nosemgrep
            _RENEW_IF_HELD, 1, _key(SLOT), owner, SLOT_SECONDS
        )
    )


def free(owner: str):
    """The slot let go, only by its holder: one that lapsed and was taken by another stays theirs."""
    frappe.cache().eval(  # one atomic step; the key is the site's own - nosemgrep
        _FREE_IF_HELD, 1, _key(SLOT), owner
    )


def forget_all():
    """No slot, no line: for tests, whose deploys roll back but leave Redis as it was."""
    cache = frappe.cache()
    cache.delete(_key(SLOT))  # the site's own key - nosemgrep
    cache.delete(_key(LINE))  # the site's own key - nosemgrep
    cache.delete_keys(SEEN)
