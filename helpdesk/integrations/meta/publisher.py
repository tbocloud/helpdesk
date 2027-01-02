"""Publishing a client-approved content post to the client's Facebook Page and Instagram
(docs/meta-publishing.md).

The post carries one `HD Content Publish` row per target, `provider` Meta for these.
Queueing writes the rows; the shared runner in `helpdesk.integrations.publishing` claims
each due row once and calls `publish_row` here, which posts it through the Graph API and
records the live link or the error (retries and the failure notice are shared too)."""

import frappe
from frappe import _
from frappe.utils import add_to_date, cstr, get_datetime, now_datetime, strip_html

from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
    content_project_for,
)
from helpdesk.helpdesk.doctype.hd_content_publish.hd_content_publish import (
    META,
    PUBLISHED,
    PUBLISHING,
    QUEUED,
)
from helpdesk.helpdesk.doctype.hd_meta_connection.hd_meta_connection import (
    CONNECTED,
    EXPIRED,
)
from helpdesk.integrations.meta import signing
from helpdesk.integrations.meta.connect import app
from helpdesk.integrations.meta.flows import (
    CAROUSEL,
    IMAGE,
    STORY,
    TEXT,
    VIDEO,
    FacebookFlow,
    InstagramFlow,
)
from helpdesk.integrations.meta.graph import GraphClient, MetaError
from helpdesk.integrations.publishing import POST, PUBLISHABLE, caption_for, extension
from helpdesk.integrations.publishing import post_media as attached_media
from helpdesk.integrations.publishing import (
    record_failure,
    record_published,
    refresh_post,
)
from helpdesk.tasky.permissions import can_handle_credentials

PUBLISH = "HD Content Publish"
CONNECTION = "HD Meta Connection"
FACEBOOK, INSTAGRAM = "Facebook", "Instagram"
TARGETS = (FACEBOOK, INSTAGRAM)
IMAGE_TYPES = ("jpg", "jpeg", "png", "webp")
VIDEO_TYPES = ("mp4", "mov")
# Instagram accepts JPEG images only
INSTAGRAM_IMAGE_TYPES = ("jpg", "jpeg")
CAROUSEL_MAX = 10


# --------------------------------------------------------------- what to post --


def post_media(post: str) -> list[dict]:
    """The post's images and videos that Meta takes, oldest first."""
    return attached_media(post, IMAGE_TYPES, VIDEO_TYPES)


def resolve_kind(media: list[dict], requested: str | None) -> str:
    """Text, Image, Carousel or Video from what is attached; Story only when asked for."""
    if requested == STORY:
        if len(media) != 1:
            frappe.throw(_("A Story is one image or one video. Attach just that one."))
        return STORY
    if not media:
        return TEXT
    if len(media) == 1:
        return IMAGE if media[0]["kind"] == "image" else VIDEO
    if any(m["kind"] == "video" for m in media):
        frappe.throw(_("Attach one video, or 2 to 10 images, not a mix."))
    if len(media) > CAROUSEL_MAX:
        frappe.throw(
            _("A carousel holds at most 10 images; this post has {0}.").format(
                len(media)
            )
        )
    return CAROUSEL


def check_target(target: str, kind: str, media: list[dict], connection):
    """Refuse, in plain words, a target this post can't go to."""
    if target == INSTAGRAM:
        if not connection.instagram_user_id:
            frappe.throw(
                _(
                    "This Page has no Instagram business account linked, so it can't go to Instagram."
                )
            )
        if kind == TEXT:
            frappe.throw(
                _("Instagram needs an image or a video. Attach one to post there.")
            )
        bad = [
            m["name"]
            for m in media
            if m["kind"] == "image"
            and extension(m["name"]) not in INSTAGRAM_IMAGE_TYPES
        ]
        if bad:
            frappe.throw(
                _("Instagram takes JPEG images only. Convert {0} to .jpg.").format(
                    ", ".join(bad)
                )
            )
    elif kind == STORY:
        frappe.throw(_("Stories can only go to Instagram here."))


def default_targets(post) -> list[str]:
    """The targets named in the post's platforms."""
    platforms = (post.platforms or post.channel or "").lower()
    return [t for t in TARGETS if t.lower() in platforms]


# ------------------------------------------------------------- who and which --


def connection_for(post):
    """The connection of the post's project (its branch's, when the branch has one), else
    a connected one for the same customer. A branch's page only ever gets that branch's
    posts, so another branch's connection is never the fallback."""
    from helpdesk.helpdesk.doctype.hd_customer_branch.hd_customer_branch import (
        branch_projects,
    )

    project = content_project_for(post.customer, post.get("branch"))
    name = project if project and frappe.db.exists(CONNECTION, project) else None
    if not name and post.customer:
        filters = {"customer": post.customer, "status": CONNECTED}
        if taken := branch_projects(post.customer):
            filters["project"] = ("not in", taken)
        name = frappe.db.get_value(CONNECTION, filters)
    return frappe.get_doc(CONNECTION, name) if name else None


def require_publisher(post, connection=None):
    """Who may publish: whoever may handle the project's client accounts (its managers
    and lead, the Digital Marketing Head, System Managers), never a Sales Employee."""
    project = (
        connection.project
        if connection
        else content_project_for(post.customer, post.get("branch"))
    )
    post.check_permission("read")
    if not can_handle_credentials(project):
        frappe.throw(
            _(
                "Only the project's managers and the Digital Marketing Head can publish to Meta."
            ),
            frappe.PermissionError,
        )


def blocked_reason(post, connection) -> str | None:
    """Why this post can't be published to Meta right now, or None."""
    if not frappe.db.get_single_value("HD Meta Settings", "enabled"):
        return _(
            "Meta publishing is switched off. A System Manager turns it on in Settings → Meta."
        )
    if not connection or connection.status == "Pending":
        return _("Connect Meta on the project first.")
    if connection.status != CONNECTED:
        return _(
            "The Meta connection needs attention: connect Meta again on the project."
        )
    if post.status not in PUBLISHABLE:
        return _("Only an approved post can be published. This one is {0}.").format(
            _(post.status)
        )
    return None


# ------------------------------------------------------------------ queueing --


def queue(
    post_name: str, targets: list[str], requested_kind=None, publish_at=None, link=None
):
    """Queue the post for these targets: now, or at `publish_at`. Returns the post."""
    # locked with its rows, so a row a worker has just claimed is seen as Publishing
    post = frappe.get_doc(POST, post_name, for_update=True)
    connection = connection_for(post)
    require_publisher(post, connection)
    if reason := blocked_reason(post, connection):
        frappe.throw(reason)
    targets = [t for t in TARGETS if t in (targets or [])]
    if not targets:
        frappe.throw(_("Pick Facebook, Instagram or both."))
    media = post_media(post.name)
    kind = resolve_kind(media, requested_kind)
    for target in targets:
        check_target(target, kind, media, connection)
    if kind == TEXT and not caption_for(post):
        frappe.throw(_("There is nothing to post: add copy or an image first."))
    when = get_datetime(publish_at) if publish_at else now_datetime()
    now = now_datetime()
    busy = [
        r.target
        for r in post.meta_publishes
        if r.target in targets and r.status in (PUBLISHING, PUBLISHED)
    ]
    if busy:
        frappe.throw(
            _("{0}: already {1}. It can't be posted twice.").format(
                ", ".join(busy), _("posting or posted")
            )
        )
    post.set(
        "meta_publishes",
        [r for r in post.meta_publishes if r.target not in targets],
    )
    for target in targets:
        post.append(
            "meta_publishes",
            {
                "target": target,
                "provider": META,
                "status": QUEUED,
                "publish_kind": kind,
                "publish_at": when,
                "queued_by": frappe.session.user,
                "link": link,
                "attempts": 0,
            },
        )
    later = when > add_to_date(now, minutes=1)
    if later:
        post.status = "Scheduled"
    post.meta_publish_on = when if later else None
    post.save(ignore_permissions=True)
    if not later:
        frappe.enqueue(
            "helpdesk.integrations.publishing.process_post",
            post_name=post.name,
            queue="long",
            timeout=1800,
            enqueue_after_commit=True,
        )
    return post


def cancel_queued(post_name: str, target: str | None = None):
    """Take queued targets off the schedule (a post already being sent can't be stopped)."""
    post = frappe.get_doc(POST, post_name, for_update=True)
    require_publisher(post, connection_for(post))
    keep = [
        r
        for r in post.meta_publishes
        if r.status != QUEUED
        or (r.provider or META) != META
        or (target and r.target != target)
    ]
    post.set("meta_publishes", keep)
    post.save(ignore_permissions=True)
    refresh_post(post.name)
    return frappe.get_doc(POST, post_name)


# ---------------------------------------------------------------- publishing --


def publish_row(row_name: str):
    """Post one row the shared runner has claimed."""
    row = frappe.get_doc(PUBLISH, row_name)
    post = frappe.get_doc(POST, row.parent)
    connection = connection_for(post)
    try:
        if post.status not in PUBLISHABLE or not connection:
            raise MetaError(
                _("The post is no longer approved, or has no Meta connection.")
            )
        _app_id, secret = app()
        graph = GraphClient(connection.page_token(), secret)
        flow = (
            InstagramFlow(graph, connection.instagram_user_id)
            if row.target == INSTAGRAM
            else FacebookFlow(graph, connection.facebook_page_id)
        )
        media = [
            {"url": signing.media_url(m["file"]), "kind": m["kind"]}
            for m in post_media(post.name)
        ]
        meta_id, permalink = flow.publish(
            row.publish_kind, media, caption_for(post), row.link
        )
    except MetaError as e:
        record_failure(row_name, e, on_failure=mark_expired)
    else:
        record_published(row_name, {"meta_post_id": meta_id, "permalink": permalink})


def mark_expired(row, error: MetaError):
    """A revoked or expired token: the connection must be made again."""
    if error.token_expired:
        connection = connection_for(frappe.get_doc(POST, row.parent))
        if connection:
            connection.mark(EXPIRED, error.user_message)


def stale_error(row_name: str) -> MetaError:
    return MetaError(_("The post was interrupted. Check the page before trying again."))


def fallback_url(post, rows) -> str | None:
    """With no permalink, the Facebook post by its id, else the Instagram profile."""
    facebook = next((r for r in rows if r.target == FACEBOOK and r.meta_post_id), None)
    if facebook:
        return f"https://www.facebook.com/{facebook.meta_post_id}"
    connection = connection_for(post)
    if connection and connection.instagram_username:
        return f"https://www.instagram.com/{connection.instagram_username}/"
    return None


# --------------------------------------------------------------------- state --


def publish_state(post_name: str) -> dict:
    """Everything the Publish to Meta section shows, with no tokens."""
    post = frappe.get_doc(POST, post_name)
    post.check_permission("read")
    connection = connection_for(post)
    project = (
        connection.project
        if connection
        else content_project_for(post.customer, post.get("branch"))
    )
    media = post_media(post.name)
    try:
        kind = resolve_kind(media, None)
        media_problem = None
    except frappe.ValidationError as e:
        kind, media_problem = None, strip_html(str(e))
    reason = blocked_reason(post, connection)
    return {
        "project": project,
        "can_publish": can_handle_credentials(project),
        "blocked_reason": reason,
        "connection": connection
        and {
            "status": connection.status,
            "page_name": connection.facebook_page_name,
            "instagram_username": connection.instagram_username,
            "last_error": connection.last_error,
        },
        "targets": [
            {
                "name": t,
                "available": t == FACEBOOK
                or bool(connection and connection.instagram_user_id),
            }
            for t in TARGETS
        ],
        "default_targets": default_targets(post),
        "kind": kind,
        "media_problem": media_problem,
        "media": [{"name": m["name"], "kind": m["kind"]} for m in media],
        "caption": caption_for(post),
        "default_publish_at": cstr(post.publish_on) if post.publish_on else None,
        "publishes": [
            {
                "target": r.target,
                "status": r.status,
                "kind": r.publish_kind,
                "publish_at": cstr(r.publish_at) if r.publish_at else None,
                "published_on": cstr(r.published_on) if r.published_on else None,
                "permalink": r.permalink,
                "error": r.error,
                "attempts": r.attempts,
            }
            for r in post.meta_publishes
            if (r.provider or META) == META
        ],
    }
