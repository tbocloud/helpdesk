"""Task attachments: screenshots, screen recordings and documents (PDF, Office, text).

Each attachment is a private Frappe File attached to the Task, so opening
/private/files/... (or the S3 download route) is decided by Frappe's File
permission, which defers to read access on the Task (helpdesk.tasky.permissions).
Only the listed types are taken, checked by extension and by their first bytes,
so a renamed file is refused. See docs/task-attachments.md.
"""

import frappe
from frappe import _
from frappe.core.api.file import get_max_file_size
from frappe.utils import escape_html

from helpdesk.api.content_board import user_full_names
from helpdesk.tasky.permissions import can_manage_project

MB = 1024 * 1024
# a screenshot is a few MB at most; anything bigger is usually a photo of a screen
MAX_IMAGE_BYTES = 10 * MB
# about a minute of a 1080p screen recording
MAX_VIDEO_BYTES = 50 * MB
IMAGE_EXTENSIONS = ("png", "jpg", "jpeg", "webp", "gif")
VIDEO_EXTENSIONS = ("mp4", "webm", "mov")
# a report, a sheet or a signed PDF that goes with the work
MAX_DOCUMENT_BYTES = 25 * MB
DOCUMENT_EXTENSIONS = ("pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "csv", "txt")
# the formats each extension may hold; mp4 and mov are the same container (ISO BMFF)
FORMATS = {
    "png": "png",
    "jpg": "jpeg",
    "jpeg": "jpeg",
    "webp": "webp",
    "gif": "gif",
    "mp4": "isobmff",
    "mov": "isobmff",
    "webm": "webm",
    "pdf": "pdf",
    # Office files since 2007 are zip packages; the older ones are OLE compound files
    "docx": "zip",
    "xlsx": "zip",
    "pptx": "zip",
    "doc": "ole",
    "xls": "ole",
    "ppt": "ole",
    "csv": "text",
    "txt": "text",
}
# top-level atoms an old QuickTime file may start with instead of "ftyp"
QUICKTIME_ATOMS = (b"moov", b"mdat", b"wide", b"free", b"skip", b"pnot")
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


@frappe.whitelist()
def list_task_attachments(task: str) -> dict:
    """The task's attachments, newest first, with what the user may do and
    the size limits the upload button checks before sending a file."""
    doc = _get_task(task)
    user = frappe.session.user
    is_manager = can_manage_project(doc.project, user)
    files = frappe.qb.get_query(
        "File",
        fields=["name", "file_name", "file_url", "file_size", "owner", "creation"],
        filters={
            "attached_to_doctype": "Task",
            "attached_to_name": doc.name,
            "is_folder": 0,
        },
        order_by="creation desc",
    ).run(as_dict=True)
    files = [f for f in files if media_kind(f.file_name)]
    names = user_full_names({f.owner for f in files})
    return {
        "attachments": [
            {
                "name": f.name,
                "file_name": f.file_name,
                "file_url": f.file_url,
                "file_size": f.file_size,
                "kind": media_kind(f.file_name),
                "uploaded_by": f.owner,
                "uploaded_by_name": names.get(f.owner, f.owner),
                "creation": f.creation,
                "can_delete": is_manager or f.owner == user,
            }
            for f in files
        ],
        "can_upload": can_upload(doc),
        **attachment_rules(),
    }


@frappe.whitelist()
def attachment_rules() -> dict:
    """The types and size limits, for picking files before the task exists (New task)."""
    return {
        "limits": upload_limits(),
        "extensions": attachment_extensions(),
    }


@frappe.whitelist(methods=["POST"])
def upload_task_attachment(task: str) -> dict:
    """Attach the uploaded file (multipart field "file") to the task."""
    request = getattr(frappe.local, "request", None)
    upload = request.files.get("file") if request else None
    if not upload:
        frappe.throw(_("Choose a file to upload."))
    return add_task_attachment(task, upload.filename, upload.stream.read())


def add_task_attachment(task: str, file_name: str, content: bytes) -> dict:
    """Save `content` as a private File on the task, after checking its type and size.

    Goes through the File doctype like any attachment, so the site's size limit and
    HD File Storage Settings (S3, when "Task" is one of its document types) apply.
    """
    doc = _get_task(task)
    if not can_upload(doc):
        frappe.throw(
            _(
                "Only the task's assignees and the people who run its project can add files."
            ),
            frappe.PermissionError,
        )
    kind = check_media(file_name, content)
    file_doc = frappe.get_doc(
        {
            "doctype": "File",
            "file_name": file_name,
            "attached_to_doctype": "Task",
            "attached_to_name": doc.name,
            "is_private": 1,
            "content": content,
        }
    ).insert(ignore_permissions=True)
    _log(doc, _("Attached {0}"), file_doc.file_name)
    return {"name": file_doc.name, "file_url": file_doc.file_url, "kind": kind}


@frappe.whitelist(methods=["POST"])
def delete_task_attachment(task: str, file: str) -> None:
    """The person who added it, the project's lead and managers, and admins may remove it."""
    doc = _get_task(task)
    file_doc = _get_attachment(doc, file)
    if file_doc.owner != frappe.session.user and not can_manage_project(doc.project):
        frappe.throw(
            _(
                "Only the person who added this file or the project's lead or manager can remove it."
            ),
            frappe.PermissionError,
        )
    frappe.delete_doc("File", file_doc.name, ignore_permissions=True)
    _log(doc, _("Removed {0}"), file_doc.file_name)


def can_upload(doc) -> bool:
    """Whoever may change the task: its assignees, the project's lead, managers and
    coordinators, and admins (Task write permission, see task_has_permission); and the
    person who created it, so files picked in New task land on a task given to someone
    else. Callers have already checked read access (_get_task)."""
    return bool(
        frappe.has_permission("Task", "write", doc=doc)
        or doc.owner == frappe.session.user
    )


def upload_limits() -> dict:
    """Bytes per kind. The site's own limit (System Settings → Max File Size) caps the
    request before it reaches this module, so it caps both kinds here too."""
    site = get_max_file_size()
    return {
        "image": min(MAX_IMAGE_BYTES, site),
        "video": min(MAX_VIDEO_BYTES, site),
        "document": min(MAX_DOCUMENT_BYTES, site),
    }


def attachment_extensions() -> dict:
    return {
        "image": IMAGE_EXTENSIONS,
        "video": VIDEO_EXTENSIONS,
        "document": DOCUMENT_EXTENSIONS,
    }


def media_kind(file_name: str | None) -> str | None:
    """ "image", "video" or "document" by the file's extension; None otherwise."""
    ext = _extension(file_name)
    return next(
        (kind for kind, exts in attachment_extensions().items() if ext in exts), None
    )


def check_media(file_name: str, content: bytes) -> str:
    """Refuse anything but an allowed type whose bytes match its extension, or one
    over the size limit; returns its kind."""
    kind = media_kind(file_name)
    if not kind:
        frappe.throw(
            _(
                "Only images ({0}), videos ({1}) and documents ({2}) can be attached."
            ).format(
                _type_list(IMAGE_EXTENSIONS),
                _type_list(VIDEO_EXTENSIONS),
                _type_list(DOCUMENT_EXTENSIONS),
            )
        )
    if sniff_format(content) != FORMATS[_extension(file_name)]:
        frappe.throw(
            _("{0} isn't a real {1} file. Export it again and attach that.").format(
                file_name, _extension(file_name).upper()
            )
        )
    limit = upload_limits()[kind]
    if len(content) > limit:
        frappe.throw(
            _("{0} is larger than {1} MB, the limit for {2}.").format(
                file_name,
                round(limit / MB),
                {"image": _("an image"), "video": _("a video")}.get(
                    kind, _("a document")
                ),
            )
        )
    return kind


def sniff_format(content: bytes) -> str | None:
    """The format the file's first bytes (its magic number) say it is."""
    head = content[:16]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm"
    if head[4:8] == b"ftyp" or head[4:8] in QUICKTIME_ATOMS:
        return "isobmff"
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"PK\x03\x04"):
        return "zip"
    if head.startswith(OLE_MAGIC):
        return "ole"
    # CSV and plain text have no magic number: no NUL byte near the start is the tell
    if content and b"\x00" not in content[:8192]:
        return "text"
    return None


def attachment_counts(tasks: list[str]) -> dict:
    """{task: number of images, videos and documents}, for showing on the task."""
    if not tasks:
        return {}
    rows = frappe.qb.get_query(
        "File",
        fields=["attached_to_name", "file_name"],
        filters={
            "attached_to_doctype": "Task",
            "attached_to_name": ("in", tasks),
            "is_folder": 0,
        },
    ).run(as_dict=True)
    counts: dict[str, int] = {}
    for row in rows:
        if media_kind(row.file_name):
            counts[row.attached_to_name] = counts.get(row.attached_to_name, 0) + 1
    return counts


def _get_task(task: str):
    doc = frappe.get_doc("Task", str(task or ""))
    doc.check_permission("read")
    return doc


def _get_attachment(doc, file: str):
    """The File, refused unless it is attached to this task."""
    attached = frappe.db.get_value(
        "File",
        str(file or ""),
        ["name", "attached_to_doctype", "attached_to_name"],
        as_dict=True,
    )
    if (
        not attached
        or attached.attached_to_doctype != "Task"
        or attached.attached_to_name != doc.name
    ):
        frappe.throw(_("This file isn't attached to the task."), frappe.PermissionError)
    return frappe.get_doc("File", attached.name)


def _log(doc, message: str, file_name: str):
    """An Info note in the task's activity ("Attached screenshot.png")."""
    doc.add_comment("Info", escape_html(message.format(file_name)))


def _type_list(extensions: tuple[str, ...]) -> str:
    return ", ".join(e.upper() for e in extensions)


def _extension(file_name: str | None) -> str:
    name = file_name or ""
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""
