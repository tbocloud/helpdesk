"""A client's Postiz channels on their project's Social tab (docs/postiz-publishing.md,
Connecting a client). Postiz holds the sign-ins; the hub keeps which project a channel is
for. Facebook and Instagram are never added here: the Meta module owns them."""

import frappe
from frappe import _
from frappe.utils import cint, get_url, now_datetime

from helpdesk.helpdesk.doctype.hd_content_publish.hd_content_publish import QUEUED, SENT
from helpdesk.helpdesk.doctype.hd_postiz_channel.hd_postiz_channel import (
    CONNECTED,
    ERROR,
    PLATFORMS,
)
from helpdesk.integrations.postiz import rules
from helpdesk.integrations.postiz.client import PostizClient, PostizError
from helpdesk.integrations.postiz.publisher import CHANNEL, IDENTIFIERS, PUBLISH

# connected by signing in through a link; Bluesky connects with a form in Postiz only
LINK_PLATFORMS = ("LinkedIn", "LinkedIn Page", "YouTube", "Threads", "TikTok")
SOCIAL_PAGE = "/helpdesk/projects/{0}/social"


def connect_link(project: str, platform: str) -> str:
    """A link, valid for an hour, that the client opens to connect this platform."""
    if platform not in LINK_PLATFORMS:
        frappe.throw(
            _(
                "{0} can't be connected with a link: connect it in Postiz, then Refresh."
            ).format(_(platform))
        )
    return PostizClient.from_settings().connect_link(
        IDENTIFIERS[platform], get_url(SOCIAL_PAGE.format(project))
    )


def project_channels(project: str) -> list[dict]:
    return [
        channel_summary(frappe.get_doc(CHANNEL, n))
        for n in frappe.get_all(
            CHANNEL, filters={"project": project}, pluck="name", order_by="creation asc"
        )
    ]


def channel_summary(doc) -> dict:
    return {
        "name": doc.name,
        "platform": doc.platform,
        "display_name": doc.display_name,
        "profile": doc.profile,
        "profile_url": doc.profile_url,
        "picture": doc.picture,
        "status": doc.status,
        "last_error": doc.last_error,
        "connected_by": doc.connected_by,
        "connected_on": str(doc.connected_on) if doc.connected_on else None,
        "defaults": doc.setting_defaults(),
    }


def refresh(project: str) -> list[dict]:
    """Bring every channel in step with Postiz, and answer the channels Postiz has that no
    project has claimed yet, for the person to tick."""
    found = PostizClient.from_settings().integrations()
    sync_statuses(found)
    claimed = set(frappe.get_all(CHANNEL, pluck="postiz_integration_id"))
    return [
        {
            "id": i["id"],
            "platform": PLATFORMS[i.get("identifier")],
            "name": i.get("name"),
            "profile": i.get("profile"),
            "picture": i.get("picture"),
        }
        for i in found
        if i.get("identifier") in PLATFORMS
        and i["id"] not in claimed
        and not i.get("disabled")
    ]


def sync_statuses(found: list[dict]):
    """Postiz says when a channel was switched off or removed; it never says when a
    sign-in expired (a post's `Refresh channel needed` does). Refreshing after a
    reconnect brings an Expired channel back."""
    by_id = {i["id"]: i for i in found}
    for name in frappe.get_all(CHANNEL, pluck="name"):
        doc = frappe.get_doc(CHANNEL, name)
        live = by_id.get(doc.postiz_integration_id)
        if not live:
            doc.mark(ERROR, _("Removed in Postiz."))
        elif live.get("disabled"):
            doc.mark(ERROR, _("Disabled in Postiz."))
        else:
            doc.update(
                {
                    "display_name": live.get("name") or doc.display_name,
                    "profile": live.get("profile"),
                    "picture": live.get("picture"),
                    "status": CONNECTED,
                    "last_error": None,
                }
            )
            doc.save(ignore_permissions=True)


def add(project: str, integration_ids: list[str]) -> list[dict]:
    """Claim these Postiz channels for the project, from what Postiz says now."""
    client = PostizClient.from_settings()
    found = {i["id"]: i for i in client.integrations()}
    claimed = set(frappe.get_all(CHANNEL, pluck="postiz_integration_id"))
    for integration_id in integration_ids or []:
        live = found.get(integration_id)
        if (
            not live
            or live.get("identifier") not in PLATFORMS
            or integration_id in claimed
        ):
            frappe.throw(
                _("That channel isn't free to add. Press Refresh and pick again.")
            )
        frappe.get_doc(
            {
                "doctype": CHANNEL,
                "project": project,
                "platform": PLATFORMS[live["identifier"]],
                "postiz_integration_id": integration_id,
                "display_name": live.get("name"),
                "profile": live.get("profile"),
                "picture": live.get("picture"),
                "max_length": text_limit(client, integration_id),
                "status": CONNECTED,
                "connected_by": frappe.session.user,
                "connected_on": now_datetime(),
            }
        ).insert(ignore_permissions=True)
    return project_channels(project)


def text_limit(client: PostizClient, integration_id: str) -> int | None:
    """The channel's maximum length from Postiz's rules; the hub's own table otherwise."""
    try:
        return (
            cint(client.integration_settings(integration_id).get("maxLength")) or None
        )
    except PostizError:
        return None


def remove(channel: str):
    """Forget the channel in the hub; it stays in Postiz for its admin to remove there."""
    busy = frappe.db.exists(
        PUBLISH, {"postiz_channel": channel, "status": ("in", (QUEUED, SENT))}
    )
    if busy:
        frappe.throw(_("Posts are waiting for this channel. Cancel them first."))
    frappe.delete_doc(CHANNEL, channel, ignore_permissions=True)


def set_defaults(channel: str, defaults: dict) -> dict:
    doc = frappe.get_doc(CHANNEL, channel)
    doc.defaults = frappe.as_json(
        {
            k: v
            for k, v in (defaults or {}).items()
            if v in rules.DEFAULT_CHOICES.get(k, ())
        }
    )
    doc.save(ignore_permissions=True)
    return channel_summary(doc)
