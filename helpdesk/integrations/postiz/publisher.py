"""Publishing a client-approved content post to LinkedIn, YouTube and Threads (and later
TikTok) through our self-hosted Postiz (docs/postiz-publishing.md).

One `HD Content Publish` row per channel, `provider` Postiz. The shared runner in
`helpdesk.integrations.publishing` claims each due row and calls `publish_row` here: the
post's media goes up to Postiz, then one `POST /posts` with `type: "now"`, and the row
becomes Sent. Postiz posts it; `poll.poll_sent` learns when it is live."""

import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import (
    add_to_date,
    cstr,
    get_datetime,
    get_system_timezone,
    now_datetime,
)

from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
    content_project_for,
)
from helpdesk.helpdesk.doctype.hd_content_publish.hd_content_publish import (
    POSTIZ,
    PUBLISHED,
    PUBLISHING,
    QUEUED,
    SENT,
)
from helpdesk.helpdesk.doctype.hd_postiz_channel.hd_postiz_channel import (
    CONNECTED,
    PLATFORMS,
)
from helpdesk.integrations.postiz import rules
from helpdesk.integrations.postiz.client import PostizClient, PostizError
from helpdesk.integrations.publishing import (
    POST,
    PUBLISHABLE,
    caption_for,
    html_to_text,
    record_failure,
    refresh_post,
)
from helpdesk.tasky.permissions import can_handle_credentials

PUBLISH = "HD Content Publish"
CHANNEL = "HD Postiz Channel"
SETTINGS = "HD Postiz Settings"
IDENTIFIERS = {platform: identifier for identifier, platform in PLATFORMS.items()}
# media Postiz is still processing is looked at this often, this many times
MEDIA_WAIT_SECONDS, MEDIA_CHECKS = 3, 20
# per-post answers the dialog always asks for, so they don't count against a channel early
# (the titles are checked in the dialog as they are typed)
ANSWERED = {"made_for_kids": "no", "privacy_level": "SELF_ONLY", "title": "Title"}


# ------------------------------------------------------------- who and which --


def channels_for(post) -> list:
    """The post's project's channels (its branch's, when the branch has one), else the
    customer's channels, never a branch's: a branch's page only gets that branch's posts."""
    from helpdesk.helpdesk.doctype.hd_customer_branch.hd_customer_branch import (
        branch_projects,
    )

    project = content_project_for(post.customer, post.get("branch"))
    names = (
        frappe.get_all(CHANNEL, filters={"project": project}, pluck="name")
        if project
        else []
    )
    if not names and post.customer:
        filters = {"customer": post.customer}
        if taken := branch_projects(post.customer):
            filters["project"] = ("not in", taken)
        names = frappe.get_all(CHANNEL, filters=filters, pluck="name")
    return [frappe.get_doc(CHANNEL, n) for n in names]


def require_publisher(post):
    """Who may publish: whoever may handle the project's client accounts (its managers
    and lead, the Digital Marketing Head, System Managers), never a Sales Employee."""
    post.check_permission("read")
    if not can_handle_credentials(
        content_project_for(post.customer, post.get("branch"))
    ):
        frappe.throw(
            _(
                "Only the project's managers and the Digital Marketing Head can publish."
            ),
            frappe.PermissionError,
        )


def can_go_out(post) -> bool:
    """Approved, or already live through the hub: publishing to Meta first must not shut
    out the other networks. A post marked published by hand may be on them already."""
    return post.status in PUBLISHABLE or (
        post.status == "Published"
        and any(r.status == PUBLISHED for r in post.meta_publishes)
    )


def blocked_reason(post, channels) -> str | None:
    """Why this post can't go through Postiz right now, or None."""
    if not frappe.db.get_single_value(SETTINGS, "enabled"):
        return _(
            "Postiz publishing is switched off. A System Manager turns it on in Settings → Postiz."
        )
    if not channels:
        return _("Add the client's channels on the project's Social tab first.")
    if not can_go_out(post):
        return _("Only an approved post can be published. This one is {0}.").format(
            _(post.status)
        )
    return None


def channel_problem(post, channel, media, settings=None) -> str | None:
    if channel.status != CONNECTED:
        return _(
            "{0} needs attention: reconnect it on the project's Social tab."
        ).format(channel.display_name or _(channel.platform))
    return rules.problem(post, channel, media, settings)


# ------------------------------------------------------------------ queueing --


def queue(
    post_name: str, channels: list[str], publish_at=None, settings: dict | None = None
):
    """Queue the post for these channels: now, or at `publish_at`. `settings` maps a
    channel to its per-post answers (YouTube title and made-for-kids, TikTok privacy)."""
    # locked with its rows, so a row a worker has just claimed is seen as Publishing
    post = frappe.get_doc(POST, post_name, for_update=True)
    require_publisher(post)
    mine = {c.name: c for c in channels_for(post)}
    if reason := blocked_reason(post, list(mine.values())):
        frappe.throw(reason)
    picked = [mine[c] for c in channels or [] if c in mine]
    if not picked:
        frappe.throw(_("Pick at least one channel."))
    settings = settings or {}
    media = rules.media_for(post.name)
    for channel in picked:
        answers = {**channel.setting_defaults(), **(settings.get(channel.name) or {})}
        if reason := channel_problem(post, channel, media, answers):
            frappe.throw(reason)
        settings[channel.name] = answers
    busy = [
        r.target
        for r in post.meta_publishes
        if r.postiz_channel in {c.name for c in picked}
        and r.status in (PUBLISHING, SENT, PUBLISHED)
    ]
    if busy:
        frappe.throw(
            _("{0}: already posting or posted. It can't be posted twice.").format(
                ", ".join(busy)
            )
        )
    when = get_datetime(publish_at) if publish_at else now_datetime()
    names = {c.name for c in picked}
    post.set(
        "meta_publishes",
        [r for r in post.meta_publishes if r.postiz_channel not in names],
    )
    for channel in picked:
        post.append(
            "meta_publishes",
            {
                "target": channel.platform,
                "provider": POSTIZ,
                "postiz_channel": channel.name,
                "postiz_settings": frappe.as_json(settings[channel.name]),
                "status": QUEUED,
                "publish_at": when,
                "queued_by": frappe.session.user,
                "attempts": 0,
            },
        )
    later = when > add_to_date(now_datetime(), minutes=1)
    if later and post.status != "Published":
        post.status = "Scheduled"
    post.save(ignore_permissions=True)
    refresh_post(post.name)
    if not later:
        frappe.enqueue(
            "helpdesk.integrations.publishing.process_post",
            post_name=post.name,
            queue="long",
            timeout=1800,
            enqueue_after_commit=True,
        )
    return frappe.get_doc(POST, post.name)


def cancel_queued(post_name: str, channel: str | None = None):
    """Take this post's Postiz targets off: a queued one is dropped, a Sent one is deleted
    in Postiz first. A target being sent or already live can't be stopped."""
    post = frappe.get_doc(POST, post_name, for_update=True)
    require_publisher(post)
    keep = []
    for r in post.meta_publishes:
        ours = r.provider == POSTIZ and (not channel or r.postiz_channel == channel)
        if ours and r.status == SENT and r.external_id:
            PostizClient.from_settings().delete_post(r.external_id)
        elif not (ours and r.status == QUEUED):
            keep.append(r)
    post.set("meta_publishes", keep)
    post.save(ignore_permissions=True)
    refresh_post(post.name)
    return frappe.get_doc(POST, post_name)


# ---------------------------------------------------------------- publishing --


def publish_row(row_name: str):
    """Send one row the shared runner has claimed: upload its media, create the post."""
    row = frappe.get_doc(PUBLISH, row_name)
    post = frappe.get_doc(POST, row.parent)
    channel = (
        frappe.get_doc(CHANNEL, row.postiz_channel) if row.postiz_channel else None
    )
    settings = frappe.parse_json(row.postiz_settings or "{}") or {}
    started = now_datetime()
    try:
        if not can_go_out(post) or not channel:
            raise PostizError(
                _("The post is no longer approved, or its channel is gone.")
            )
        media = rules.media_for(post.name)
        if reason := channel_problem(post, channel, media, settings):
            raise PostizError(reason)
        client = PostizClient.from_settings()
        uploaded = [upload(client, m) for m in media]
        payload = post_payload(post, channel, uploaded, settings)
        try:
            answer = client.create_post(payload)
            post_id = answer[0]["postId"]
        except PostizError as e:
            if not e.answer_lost:
                raise
            # Postiz may have made it before the answer was lost: never send it twice
            try:
                post_id = find_sent(client, channel, post, started)
            except PostizError:
                post_id = None  # couldn't look either, so it may still be there
            if not post_id:
                raise PostizError(
                    _(
                        "Postiz didn't confirm the post. Check Postiz before trying again."
                    )
                ) from e
    except PostizError as e:
        if e.status == 429:
            wait_for_limit(row_name)
        else:
            record_failure(row_name, e)
        return
    frappe.db.set_value(
        PUBLISH,
        row_name,
        {
            "status": SENT,
            "external_id": post_id,
            "sent_on": started,
            "error": None,
            "next_try_on": None,
        },
    )
    frappe.db.commit()  # Postiz has the post: it must be recorded even if a later step fails - nosemgrep
    refresh_post(post.name)


def upload(client: PostizClient, medium: dict) -> dict:
    """One file up to Postiz, once it says the file is ready to post."""
    file = frappe.get_doc("File", medium["file"])
    answer = client.upload(file.file_name, file.get_content())
    for _check in range(MEDIA_CHECKS):
        status = client.media_status(answer["id"])
        if status == "ready":
            break
        if status == "failed":
            raise PostizError(_("Postiz couldn't process {0}.").format(file.file_name))
        time.sleep(MEDIA_WAIT_SECONDS)
    else:
        raise PostizError(
            _("Postiz is still processing {0}.").format(file.file_name), transient=True
        )
    return {"id": answer["id"], "path": answer["path"]}


def post_payload(post, channel, uploaded: list[dict], settings: dict) -> dict:
    """The `POST /posts` body for one channel: its own group, sent now."""
    return {
        "type": "now",
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "shortLink": False,
        "tags": [],
        "posts": [
            {
                "integration": {"id": channel.postiz_integration_id},
                "value": [{"content": caption_for(post), "image": uploaded}],
                "settings": network_settings(post, channel, settings),
            }
        ],
    }


def network_settings(post, channel, settings: dict) -> dict:
    """`settings` with `__type`: what this network needs beyond the copy and media."""
    identifier = IDENTIFIERS[channel.platform]
    values = {"__type": identifier}
    if channel.platform == "YouTube":
        values.update(
            title=rules.youtube_title(post, settings),
            type=settings.get("visibility") or "public",
            selfDeclaredMadeForKids=settings["made_for_kids"],
        )
    elif channel.platform == "TikTok":
        values.update(
            privacy_level=settings["privacy_level"],
            title=settings.get("title") or "",
            duet="no",
            stitch="no",
            comment="yes",
            autoAddMusic="no",
            brand_content_toggle=False,
            brand_organic_toggle=False,
            # with UPLOAD Postiz reports "published" while TikTok only saved a draft
            content_posting_method="DIRECT_POST",
        )
    elif channel.platform in ("LinkedIn", "LinkedIn Page"):
        values["post_as_images_carousel"] = False
    return values


def find_sent(client: PostizClient, channel, post, since) -> str | None:
    """The id of a post Postiz made for this channel since `since` with this copy, if
    the answer to `POST /posts` was lost."""
    start = add_to_date(since, minutes=-5)
    end = add_to_date(now_datetime(), minutes=1)
    wanted = same_words(caption_for(post))
    for found in client.posts(utc(start), utc(end)):
        same_channel = (found.get("integration") or {}).get(
            "id"
        ) == channel.postiz_integration_id
        if same_channel and same_words(found.get("content")) == wanted:
            return found["id"]
    return None


def same_words(text: str | None) -> str:
    """Copy compared by its words: Postiz keeps it as HTML, with its own line breaks."""
    return " ".join(html_to_text(text).split())


def wait_for_limit(row_name: str):
    """Postiz's hourly limit is spent: try again next hour, without using up a try."""
    frappe.db.set_value(
        PUBLISH,
        row_name,
        {
            "status": QUEUED,
            "next_try_on": add_to_date(now_datetime(), hours=1),
            "error": _("Postiz's hourly limit is used up; it goes out next hour."),
        },
    )
    frappe.db.commit()  # the wait must be kept for the next scheduler run - nosemgrep
    refresh_post(frappe.db.get_value(PUBLISH, row_name, "parent"))


def utc(when) -> str:
    """A hub time as the UTC ISO time Postiz's filters take."""
    local = get_datetime(when)
    if local.tzinfo is None:
        local = local.replace(tzinfo=ZoneInfo(get_system_timezone()))
    return local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def stale_error(row_name: str) -> PostizError:
    return PostizError(_("The post was interrupted. Check Postiz before trying again."))


def fallback_url(post, rows) -> str | None:
    """With no live link (TikTok), the first channel's profile page."""
    for row in rows:
        if row.postiz_channel and (
            url := frappe.db.get_value(CHANNEL, row.postiz_channel, "profile_url")
        ):
            return url
    return None


# --------------------------------------------------------------------- state --


def publish_state(post_name: str) -> dict:
    """Everything the Social section of the Publish dialog shows, with no keys."""
    post = frappe.get_doc(POST, post_name)
    post.check_permission("read")
    project = content_project_for(post.customer, post.get("branch"))
    channels = channels_for(post)
    media = rules.media_for(post.name)
    platforms = (post.platforms or post.channel or "").lower()
    return {
        "enabled": bool(frappe.db.get_single_value(SETTINGS, "enabled")),
        "project": project,
        "can_publish": can_handle_credentials(project),
        "blocked_reason": blocked_reason(post, channels),
        "media_problem": rules.post_problem(post, media),
        "caption": caption_for(post),
        "media": [{"name": m["name"], "kind": m["kind"]} for m in media],
        "default_publish_at": cstr(post.publish_on) if post.publish_on else None,
        "youtube_title": post.title,
        "title_limits": {
            "youtube": list(rules.YOUTUBE_TITLE),
            "tiktok": rules.TIKTOK_TITLE_MAX,
        },
        "channels": [
            {
                "name": c.name,
                "platform": c.platform,
                "display_name": c.display_name,
                "picture": c.picture,
                "status": c.status,
                "defaults": c.setting_defaults(),
                # only what is wrong whatever is answered in the dialog; the rest on queueing
                "problem": channel_problem(
                    post, c, media, {**ANSWERED, **c.setting_defaults()}
                ),
                "suggested": c.platform.split(" ")[0].lower() in platforms,
            }
            for c in channels
        ],
        "publishes": [
            {
                "channel": r.postiz_channel,
                "target": r.target,
                "status": r.status,
                "publish_at": cstr(r.publish_at) if r.publish_at else None,
                "published_on": cstr(r.published_on) if r.published_on else None,
                "permalink": r.permalink,
                "error": r.error,
                "attempts": r.attempts,
            }
            for r in post.meta_publishes
            if r.provider == POSTIZ
        ],
    }
