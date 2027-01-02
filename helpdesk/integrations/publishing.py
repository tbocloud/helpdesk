"""Publishing a client-approved content post through the hub's publishers: Meta for Facebook
and Instagram (docs/meta-publishing.md), Postiz for the other networks
(docs/postiz-publishing.md).

The post carries one `HD Content Publish` row per target, and the row's `provider` says
which publisher sends it. Queueing (in each publisher) writes the rows; `process_post` (run
in the background for "Publish now", and by the five-minute scheduler for scheduled rows)
claims each due row once and hands it to its publisher. A transient error is tried again
with a growing wait, three tries in all; the final failure tells the post's people. The
post follows its rows: Scheduled while something waits, Published once every target is."""

import html
import re

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, cstr, get_datetime, now_datetime, strip_html

from helpdesk.content_team import head_approvers
from helpdesk.helpdesk.doctype.hd_content_publish.hd_content_publish import (
    FAILED,
    META,
    POSTIZ,
    PUBLISHED,
    PUBLISHING,
    QUEUED,
    SENT,
    next_auto_publish,
)
from helpdesk.work_reminders import notify_users

POST = "HD Content Post"
PUBLISH = "HD Content Publish"
# the client has approved; nothing earlier may go out
PUBLISHABLE = ("Approved", "Scheduled")
MAX_TRIES = 3
# minutes to wait after the first and second failed try
RETRY_MINUTES = (5, 15)
# a row left Publishing this long means its worker died
STALE_MINUTES = 30
# each provider's module: publish_row(row), stale_error(row) and fallback_url(post, rows)
PROVIDERS = {
    META: "helpdesk.integrations.meta.publisher",
    POSTIZ: "helpdesk.integrations.postiz.publisher",
}


def provider_attr(provider: str | None, name: str):
    return frappe.get_attr(f"{PROVIDERS[provider or META]}.{name}")


# --------------------------------------------------------------- what to post --


def extension(file_name: str | None) -> str:
    return (file_name or "").rsplit(".", 1)[-1].lower()


def post_media(post: str, image_types, video_types) -> list[dict]:
    """The post's images and videos of these types, oldest first. Other attachments
    (designs, documents) are for the team and are never posted."""
    files = frappe.qb.get_query(
        "File",
        fields=["name", "file_name", "file_size"],
        filters={
            "attached_to_doctype": POST,
            "attached_to_name": post,
            "is_folder": 0,
        },
        order_by="creation asc",
    ).run(as_dict=True)
    media = []
    for f in files:
        ext = extension(f.file_name)
        kind = (
            "image" if ext in image_types else "video" if ext in video_types else None
        )
        if kind:
            media.append(
                {
                    "file": f.name,
                    "name": f.file_name,
                    "kind": kind,
                    "size": cint(f.file_size),
                }
            )
    return media


def html_to_text(text: str | None) -> str:
    text = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", text or "")
    lines = [line.strip() for line in html.unescape(strip_html(text)).splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def caption_for(post) -> str:
    """The post's sub copy (its title when that is empty), then its hashtags."""
    text = html_to_text(post.caption) or cstr(post.title).strip()
    tags = " ".join(
        t if t.startswith("#") else f"#{t}"
        for t in re.split(r"[,\s]+", post.hashtags or "")
        if t
    )
    return "\n\n".join(part for part in (text, tags) if part)


# ---------------------------------------------------------------- publishing --


def process_post(post_name: str):
    """Send every queued target of the post that is due."""
    for row in due_rows(post_name):
        publish_row(row)


def due_rows(post_name: str | None = None) -> list[str]:
    """Names of queued rows whose time (and retry wait) has come."""
    now = now_datetime()
    Row = frappe.qb.DocType(PUBLISH)
    query = (
        frappe.qb.from_(Row)
        .select(Row.name)
        .where(Row.parenttype == POST)
        .where(Row.status == QUEUED)
        .where((Row.publish_at.isnull()) | (Row.publish_at <= now))
        .where((Row.next_try_on.isnull()) | (Row.next_try_on <= now))
        .orderby(Row.publish_at)
    )
    if post_name:
        query = query.where(Row.parent == post_name)
    return query.run(pluck=True)


def publish_due():
    """Scheduler, every five minutes: send what is due, and free rows a dead worker left."""
    free_stale_rows()
    for row in due_rows():
        try:
            publish_row(row)
        except Exception:  # noqa: BLE001 - one bad post must not stop the others
            frappe.log_error(title=f"Publishing failed for {row}")


def publish_row(row_name: str):
    """Hand one due row to its provider, if this worker is the one that claims it."""
    if claim(row_name):
        provider = frappe.db.get_value(PUBLISH, row_name, "provider")
        provider_attr(provider, "publish_row")(row_name)


def free_stale_rows():
    cutoff = add_to_date(now_datetime(), minutes=-STALE_MINUTES)
    Row = frappe.qb.DocType(PUBLISH)
    stale = (
        frappe.qb.from_(Row)
        .select(Row.name, Row.provider)
        .where(Row.status == PUBLISHING)
        .where(Row.modified < cutoff)
        .run(as_dict=True)
    )
    for row in stale:
        record_failure(row.name, provider_attr(row.provider, "stale_error")(row.name))


def claim(row_name: str) -> bool:
    """Take a queued row for publishing, once: whoever flips it to Publishing owns it.
    The post is locked first, as the publishers' queue() and cancel_queued() do, so a row
    can't be claimed while they replace or remove it."""
    parent = frappe.db.get_value(PUBLISH, row_name, "parent")
    if not parent or not frappe.db.get_value(POST, parent, "name", for_update=True):
        return False
    status = frappe.db.get_value(PUBLISH, row_name, "status", for_update=True)
    if status != QUEUED:
        return False
    frappe.db.set_value(PUBLISH, row_name, "status", PUBLISHING)
    frappe.db.commit()  # the claim must be visible to the next scheduler run at once - nosemgrep
    return True


def record_failure(row_name: str, error, on_failure=None):
    """A failed try: wait and try again if it may pass and tries are left, else Failed
    and tell the people on the post. `error` has `user_message` and `transient`;
    `on_failure(row, error)` lets the provider mark its connection."""
    row = frappe.get_doc(PUBLISH, row_name)
    attempts = cint(row.attempts) + 1
    retry = error.transient and attempts < MAX_TRIES
    frappe.db.set_value(
        PUBLISH,
        row_name,
        {
            "status": QUEUED if retry else FAILED,
            "attempts": attempts,
            "error": error.user_message,
            "next_try_on": (
                add_to_date(now_datetime(), minutes=RETRY_MINUTES[attempts - 1])
                if retry
                else None
            ),
        },
    )
    if on_failure:
        on_failure(row, error)
    frappe.db.commit()  # the failure and its wait must survive the notification step - nosemgrep
    refresh_post(row.parent)
    if not retry:
        tell_failure(row.parent, row.target, error.user_message)


def record_published(row_name: str, values: dict):
    """A row is live: keep its ids and link, then bring the post in step."""
    frappe.db.set_value(
        PUBLISH,
        row_name,
        {
            "status": PUBLISHED,
            "published_on": now_datetime(),
            "error": None,
            "next_try_on": None,
            **values,
        },
    )
    frappe.db.commit()  # a post that is live must be recorded even if a later step fails - nosemgrep
    refresh_post(frappe.db.get_value(PUBLISH, row_name, "parent"))


def tell_failure(post_name: str, target: str, message: str):
    post = frappe.get_doc(POST, post_name)
    people = {post.owner, post.marketer, *head_approvers()}
    notify_users(
        sorted(u for u in people if u),
        POST,
        post_name,
        _("Couldn't post {0} to {1}: {2}").format(post.label, _(target), message),
        link=post.board_path(),
    )


def refresh_post(post_name: str):
    """Keep the post in step with its rows: the next auto-publish time, Scheduled while
    something waits, and Published (with the live link) once every target is."""
    post = frappe.get_doc(POST, post_name)
    rows = post.meta_publishes
    queued = [r for r in rows if r.status == QUEUED]
    # Sent: Postiz has it and is posting it
    pending = queued + [r for r in rows if r.status in (PUBLISHING, SENT)]
    upcoming = next_auto_publish(queued)
    if rows and not pending and all(r.status == PUBLISHED for r in rows):
        links = {r.target: r.permalink for r in rows if r.permalink}
        # a post already live names only what was added since
        live_since = post.published_on and get_datetime(post.published_on)
        added = [
            r
            for r in rows
            if not live_since or get_datetime(r.published_on) > live_since
        ]
        post.meta_publish_on = None
        post.status = "Published"
        # each platform's own live link, beside any added by hand for the others
        post.published_links = {
            **(frappe.parse_json(post.published_links or "{}") or {}),
            **links,
        }
        post.published_url = published_url(post, rows, links)
        post.save(ignore_permissions=True)
        if added:
            post.add_comment(
                "Info",
                _("Published to {0} by the hub.").format(
                    ", ".join(_(r.target) for r in added)
                ),
            )
        return
    frappe.db.set_value(
        POST, post_name, "meta_publish_on", upcoming, update_modified=False
    )
    if post.status == "Scheduled" and not pending:
        frappe.db.set_value(
            POST, post_name, "status", "Approved", update_modified=False
        )


def published_url(post, rows, links: dict) -> str | None:
    """The post's one link: Facebook's, else Instagram's, else the first other network's.
    A post can't be Published without a link, so when no row has one each provider offers
    its own fallback (the Facebook post id, the Instagram or channel profile)."""
    first = (
        links.get("Facebook")
        or links.get("Instagram")
        or next(iter(links.values()), None)
    )
    if first:
        return first
    for provider in (META, POSTIZ):
        mine = [r for r in rows if (r.provider or META) == provider]
        if mine and (url := provider_attr(provider, "fallback_url")(post, mine)):
            return url
    return None
