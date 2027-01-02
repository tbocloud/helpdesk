"""What each network takes, checked before anything is sent to Postiz
(docs/postiz-publishing.md, Early refusals). `problem()` says in plain words why a post
can't go to a channel, or None."""

import frappe
from frappe import _

from helpdesk.integrations.publishing import caption_for, extension, post_media

IMAGE_TYPES = ("jpg", "jpeg", "png", "gif", "webp", "avif", "bmp", "tiff")
VIDEO_TYPES = ("mp4",)
# videos Postiz won't take: refused by name rather than dropped from the post
OTHER_VIDEO_TYPES = ("mov", "m4v", "webm", "avi", "mkv")
# Postiz's upload limits
IMAGE_MAX_BYTES = 10 * 1024 * 1024
VIDEO_MAX_BYTES = 1024 * 1024 * 1024
# text limits when Postiz didn't give the channel's own
TEXT_MAX = {
    "LinkedIn": 3000,
    "LinkedIn Page": 3000,
    "YouTube": 5000,
    "Threads": 500,
    "TikTok": 2200,
    "Bluesky": 300,
}
MEDIA_MAX = {"LinkedIn": 20, "LinkedIn Page": 20, "Threads": 20, "Bluesky": 4}
YOUTUBE_TITLE = (2, 100)
TIKTOK_TITLE_MAX = 90
# the values Postiz's YouTube and TikTok settings take
YOUTUBE_VISIBILITY = ("public", "unlisted", "private")
TIKTOK_PRIVACY = (
    "PUBLIC_TO_EVERYONE",
    "MUTUAL_FOLLOW_FRIENDS",
    "FOLLOWER_OF_CREATOR",
    "SELF_ONLY",
)
# what a channel can keep as its defaults, and the values each takes
DEFAULT_CHOICES = {
    "visibility": YOUTUBE_VISIBILITY,
    "made_for_kids": ("yes", "no"),
    "privacy_level": TIKTOK_PRIVACY,
}
INDIA = "India"


def media_for(post: str) -> list[dict]:
    return post_media(post, IMAGE_TYPES, VIDEO_TYPES)


def post_problem(post, media: list[dict]) -> str | None:
    """A problem with the post itself, whatever the channel."""
    other = [
        f.file_name
        for f in frappe.get_all(
            "File",
            filters={
                "attached_to_doctype": post.doctype,
                "attached_to_name": post.name,
            },
            fields=["file_name"],
        )
        if extension(f.file_name) in OTHER_VIDEO_TYPES
    ]
    if other:
        return _("Convert {0} to .mp4: the networks take MP4 video only.").format(
            ", ".join(other)
        )
    if not media and not caption_for(post):
        return _("There is nothing to post: add copy or an image first.")
    kinds = {m["kind"] for m in media}
    if len(kinds) > 1:
        return _("Attach images or one video, not both.")
    for m in media:
        limit = IMAGE_MAX_BYTES if m["kind"] == "image" else VIDEO_MAX_BYTES
        if m["size"] > limit:
            return _("{0} is too big: images up to 10 MB, videos up to 1 GB.").format(
                m["name"]
            )
    return None


def problem(
    post, channel, media: list[dict], settings: dict | None = None
) -> str | None:
    """Why this post can't go to this channel, or None. `settings` are the per-post
    answers from the dialog (YouTube title and made-for-kids, TikTok privacy)."""
    if reason := post_problem(post, media):
        return reason
    settings = settings or {}
    platform = channel.platform
    images = [m for m in media if m["kind"] == "image"]
    videos = [m for m in media if m["kind"] == "video"]
    text_max = channel.max_length or TEXT_MAX.get(platform)
    if text_max and len(caption_for(post)) > text_max:
        return _("{0} takes up to {1} characters; this copy has {2}.").format(
            _(platform), text_max, len(caption_for(post))
        )
    media_max = MEDIA_MAX.get(platform)
    if media_max and len(images) > media_max:
        return _("{0} takes up to {1} images; this post has {2}.").format(
            _(platform), media_max, len(images)
        )
    if len(videos) > 1:
        return _("{0} takes one video at a time.").format(_(platform))
    if platform == "YouTube":
        return youtube_problem(post, images, videos, settings)
    if platform == "TikTok":
        return tiktok_problem(post, videos, settings)
    return None


def youtube_problem(post, images, videos, settings) -> str | None:
    if images or len(videos) != 1:
        return _("YouTube takes one video. Attach just that one.")
    title = youtube_title(post, settings)
    low, high = YOUTUBE_TITLE
    if not low <= len(title) <= high:
        return _("The YouTube title must be {0} to {1} characters.").format(low, high)
    if settings.get("made_for_kids") not in DEFAULT_CHOICES["made_for_kids"]:
        return _("Say whether the YouTube video is made for kids.")
    if (settings.get("visibility") or "public") not in YOUTUBE_VISIBILITY:
        return _("Pick who can see the YouTube video.")
    return None


def tiktok_problem(post, videos, settings) -> str | None:
    if frappe.db.get_value("HD Customer", post.customer, "country") == INDIA:
        return _("TikTok is blocked in India, so it can't post for this client.")
    if not videos:
        return _("TikTok takes a video. Attach one to post there.")
    if settings.get("privacy_level") not in TIKTOK_PRIVACY:
        return _("Pick who can see the TikTok video.")
    if len(settings.get("title") or "") > TIKTOK_TITLE_MAX:
        return _("The TikTok title is up to {0} characters.").format(TIKTOK_TITLE_MAX)
    return None


def youtube_title(post, settings: dict) -> str:
    """The title asked for, else the post's copy line."""
    return (settings.get("title") or post.title or "").strip()
