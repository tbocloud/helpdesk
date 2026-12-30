"""Settings → Letter signature (docs/hr-dashboard.md, "HR's signature and the company seal")."""

import base64
import io

import frappe
from frappe import _

from helpdesk.helpdesk.doctype.hd_hr_letter_settings.hd_hr_letter_settings import (
    IMAGES,
    SETTINGS,
    sign_images,
)
from helpdesk.tasky.permissions import can_onboard

MAX_MB = 5
# plenty for print at the size the letter shows them
MAX_SIDE = 800


def check_access():
    """Admins, Agent Managers and HR Managers."""
    if not can_onboard():
        frappe.throw(
            _("Only admins, Agent Managers and HR Managers change the signature."),
            frappe.PermissionError,
        )


@frappe.whitelist()
def get_settings() -> dict:
    """{signature, seal}: each a data URI, or empty."""
    check_access()
    return sign_images()


@frappe.whitelist(methods=["POST"])
def save_image(image: str, content: str | None = None) -> dict:
    """Set the `signature` or `seal` from a PNG or JPG (base64), or remove it without one."""
    check_access()
    if image not in IMAGES:
        frappe.throw(_("Choose the signature or the seal."))
    doc = frappe.get_doc(SETTINGS)
    doc.set(image, print_image(content) if content else "")
    doc.save(ignore_permissions=True)
    return sign_images()


def print_image(content: str) -> str:
    """The picture upright, no larger than print needs and without its metadata, as a PNG
    data URI."""
    from PIL import Image, ImageOps

    # as base64 a third more
    if len(content) > MAX_MB * 1024 * 1024 * 4 / 3 + 4:
        frappe.throw(_("The image is larger than {0} MB.").format(MAX_MB))
    try:
        raw = io.BytesIO(base64.b64decode(content, validate=True))
        with Image.open(raw, formats=("PNG", "JPEG")) as picture:
            picture = ImageOps.exif_transpose(picture).convert("RGBA")
    # not base64, not a picture, or one too large to open
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
        frappe.throw(_("That image couldn't be read. Upload a PNG or JPG."))
    picture.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    picture.save(out, format="PNG", optimize=True)
    return f"data:image/png;base64,{base64.b64encode(out.getvalue()).decode()}"
