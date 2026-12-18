"""Client content portal at /content-portal.

Clients have no helpdesk login here. They sign in with the email on one of
their HD Customer contacts and a one-time code, review the posts sent to them,
approve or ask for changes, and leave comments. One email can belong to several
customers, so a session holds every customer that email reaches.

Managers approve posts before the client sees them. A post sent to a manager waits
in Internal Review; the manager signs in the same way, sees the posts sent to their
email under "Manager approval", and approving one makes it Manager Approved. The
client's portal email then sends those posts on to Client Review. When Content
Settings lists who sees every manager approval, those people see and decide on all of
them, and everyone else sees only the posts they sent for approval.

A customer's branches (HD Customer Branch) have their own approvers. An approver's
session also holds their branches, and they see only those branches' posts; the
customer's own contacts see every post of the customer, branches included.

The session lives in Redis behind a browser-session cookie, so closing the
browser ends it and the client has to request a new code next time.
"""

import hmac
import json
import secrets
from urllib.parse import quote

import frappe
from frappe import _
from frappe.query_builder.functions import Coalesce
from frappe.rate_limiter import rate_limit
from frappe.utils import cstr, get_datetime, get_fullname, get_url, now_datetime
from frappe.utils.html_utils import sanitize_html

from helpdesk.content_sync import post_images
from helpdesk.content_team import can_edit_content
from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
    CLIENT_REVIEW,
    INTERNAL_REVIEW,
    MANAGER_APPROVED,
    MANAGER_CHANGES_DECISION,
    MANAGER_REJECTED,
    MANAGER_REJECTED_DECISION,
)
from helpdesk.helpdesk.doctype.hd_content_settings.hd_content_settings import (
    HDContentSettings,
)
from helpdesk.helpdesk.doctype.hd_customer.hd_customer import add_customer_contact
from helpdesk.helpdesk.doctype.hd_customer_branch.hd_customer_branch import (
    branch_approvers,
    branches_for_email,
)

SESSION_COOKIE = "hd_content_portal"
# people open the email hours later, so a code works for a day
OTP_TTL_SECONDS = 24 * 60 * 60
OTP_RESEND_COOLDOWN_SECONDS = 60
OTP_MAX_ATTEMPTS = 5
SESSION_TTL_SECONDS = 6 * 60 * 60
MAX_POSTS = 500

# Earlier stages are internal work in progress and never reach the client
CLIENT_STATUSES = (
    "Client Review",
    "Changes Requested",
    "Approved",
    "Scheduled",
    "Published",
)
# Only these fields ever leave the building: no writer/designer, tasks or approval plumbing
CLIENT_FIELDS = (
    "name",
    "title",
    "status",
    "channel",
    "platforms",
    "format",
    "publish_on",
    "caption",
    "hashtags",
    "client_feedback",
    "published_url",
    "published_on",
)
# a manager reviews several clients' posts at once, so each says whose it is
MANAGER_FIELDS = (
    *CLIENT_FIELDS,
    "customer",
    "branch",
    "manager_decision",
    "manager_feedback",
)
# what a manager sees: the posts sent to them, until they go to the client
MANAGER_STATUSES = (INTERNAL_REVIEW, MANAGER_APPROVED)
# the manager's decisions that hand the post back to the team
MANAGER_SENT_BACK = (MANAGER_CHANGES_DECISION, MANAGER_REJECTED_DECISION)
# the account picker's entry for those posts
MANAGER_ACCOUNT = "__manager__"
# how many past managers the Send for manager approval dialog suggests
RECENT_MANAGERS = 8


# --------------------------------------------------------------- identity --


def customers_for_email(email: str) -> list[str]:
    """Every HD Customer that lists a contact with this email, or has it as its own email."""
    email = normalize_email(email)
    if not email:
        return []
    Contact = frappe.qb.DocType("Contact")
    ContactEmail = frappe.qb.DocType("Contact Email")
    contacts = set(
        frappe.qb.from_(Contact)
        .select(Contact.name)
        .where(Contact.email_id == email)
        .run(pluck=True)
    ) | set(
        frappe.qb.from_(ContactEmail)
        .select(ContactEmail.parent)
        .where(ContactEmail.email_id == email)
        .where(ContactEmail.parenttype == "Contact")
        .run(pluck=True)
    )

    Customer = frappe.qb.DocType("HD Customer")
    customers = set(
        frappe.qb.from_(Customer)
        .select(Customer.name)
        .where(Customer.email_id == email)
        .run(pluck=True)
    )
    if contacts:
        Member = frappe.qb.DocType("HD Customer Member")
        customers |= set(
            frappe.qb.from_(Member)
            .select(Member.parent)
            .where(Member.parenttype == "HD Customer")
            .where(Member.contact_name.isin(list(contacts)))
            .run(pluck=True)
        )
    return sorted(customers)


def portal_emails(customer: str, branch: str | None = None) -> list[str]:
    """The addresses that review a customer's posts: a branch's approvers when it has
    any, else the customer's people."""
    if branch and (approvers := branch_approvers(branch)):
        return sorted({normalize_email(e) for e in approvers})
    Member = frappe.qb.DocType("HD Customer Member")
    Contact = frappe.qb.DocType("Contact")
    emails = set(
        frappe.qb.from_(Member)
        .join(Contact)
        .on(Contact.name == Member.contact_name)
        .select(Contact.email_id)
        .where(Member.parenttype == "HD Customer")
        .where(Member.parent == customer)
        .where(Contact.email_id.isnotnull())
        .run(pluck=True)
    )
    own = frappe.db.get_value("HD Customer", customer, "email_id")
    if own:
        emails.add(own)
    return sorted(normalize_email(e) for e in emails if e)


def manager_posts(email: str) -> list[str]:
    """The posts sent for manager approval that haven't gone to the client, while that
    round is open (see HDContentPost.manager_round_open), that this email sees (see
    manager_sees)."""
    email = normalize_email(email)
    Post = frappe.qb.DocType("HD Content Post")
    Manager = frappe.qb.DocType("HD Customer Branch Approver")
    query = (
        frappe.qb.from_(Manager)
        .join(Post)
        .on(Post.name == Manager.parent)
        .select(Post.name)
        .distinct()
        .where(Manager.parenttype == "HD Content Post")
        .where(Manager.parentfield == "manager_approvers")
        .where(
            (Post.status == MANAGER_APPROVED)
            | (
                (Post.status == INTERNAL_REVIEW)
                & (Coalesce(Post.manager_decision, "") == "")
            )
        )
    )
    every = all_approvals_emails()
    if not every:
        query = query.where(Manager.email == email)
    elif email not in every:
        query = query.where(Post.manager_requested_by.isin(users_for_email(email)))
    return query.run(pluck=True)


def manager_sees(email: str, doc) -> bool:
    """Those in Settings → See Every Manager Approval see every post sent for approval;
    with that list set, everyone else sees the posts they sent; with it empty, each
    manager sees the posts sent to them."""
    every = all_approvals_emails()
    if not every:
        return doc.is_manager(email)
    senders = {u.lower() for u in users_for_email(email)}
    return email in every or (doc.manager_requested_by or "").lower() in senders


def may_decide(email: str, doc) -> bool:
    """Approving or sending back is for the managers it was sent to and those who see
    every approval; whoever only sent it follows it."""
    return email in all_approvals_emails() or doc.is_manager(email)


def ensure_may_decide(session: dict, doc):
    if doc.status == INTERNAL_REVIEW and not may_decide(session["email"], doc):
        frappe.throw(
            _("{0} waits for the managers it was sent to.").format(doc.label),
            frappe.PermissionError,
        )


def all_approvals_emails() -> list[str]:
    raw = frappe.db.get_single_value("HD Content Settings", "all_approvals_emails")
    return [e.lower() for e in HDContentSettings.email_list(raw)]


def users_for_email(email: str) -> list[str]:
    """The users behind an email: `manager_requested_by` holds a user, not an email."""
    User = frappe.qb.DocType("User")
    users = (
        frappe.qb.from_(User)
        .select(User.name)
        .where((User.name == email) | (User.email == email))
        .run(pluck=True)
    )
    return list(dict.fromkeys([*users, email]))


def normalize_email(email) -> str:
    return cstr(email).strip().lower()


def portal_enabled() -> bool:
    return bool(
        frappe.db.get_single_value("HD Content Settings", "enable_client_portal")
    )


def ensure_portal_enabled():
    if not portal_enabled():
        frappe.throw(_("The content portal is turned off."), frappe.PermissionError)


# ---------------------------------------------------------------- session --


def get_session() -> dict | None:
    request = getattr(frappe.local, "request", None)
    sid = request.cookies.get(SESSION_COOKIE) if request else None
    if not sid:
        return None
    return frappe.cache.get_value(session_key(sid), expires=True)


def start_session(email: str, customers: list[str], branches: list[str]):
    sid = frappe.generate_hash(length=32)
    frappe.cache.set_value(
        session_key(sid),
        {"email": email, "customers": customers, "branches": branches},
        expires_in_sec=SESSION_TTL_SECONDS,
    )
    # no max_age, so the cookie is gone once the browser closes
    frappe.local.cookie_manager.set_cookie(
        SESSION_COOKIE,
        sid,
        httponly=True,
        samesite="Lax",
        secure=get_url().startswith("https://"),
    )


def require_session() -> dict:
    ensure_portal_enabled()
    session = get_session()
    if not session:
        frappe.throw(
            _("Your session has ended. Sign in again with your email."),
            frappe.AuthenticationError,
        )
    return session


def require_post(post: str):
    """The post, if the signed-in client may see it; the same error otherwise, found or not."""
    session = require_session()
    exists = frappe.db.exists("HD Content Post", cstr(post))
    doc = frappe.get_doc("HD Content Post", exists) if exists else None
    if not doc or not session_sees(session, doc):
        frappe.throw(_("Post not found"), frappe.DoesNotExistError)
    return session, doc


def session_sees(session: dict, doc) -> bool:
    """A client sees their posts once they reach the client; a manager sees the posts
    sent to them until then."""
    if doc.status in CLIENT_STATUSES and not sent_back_by_manager(doc):
        return session_reaches(session, doc)
    return doc.manager_round_open() and manager_sees(session["email"], doc)


def sent_back_by_manager(post) -> bool:
    """Changes Requested by the manager (or rejected): still the team's, and the client
    never saw it, so it stays off the client's page. Only while their notes stand: going
    to the client clears them, so a later client send-back is the client's again."""
    return (
        post.status == "Changes Requested"
        and post.manager_decision in MANAGER_SENT_BACK
        and bool(post.manager_feedback)
    )


def session_reaches(session: dict, doc) -> bool:
    return doc.customer in session["customers"] or bool(
        doc.branch and doc.branch in session.get("branches", [])
    )


def session_accounts(session: dict) -> list[str]:
    """What the portal's account picker lists: the posts sent to them as a manager,
    whole customers, then branches."""
    managing = [MANAGER_ACCOUNT] if manager_posts(session["email"]) else []
    return [*managing, *session["customers"], *session.get("branches", [])]


def session_key(sid: str) -> str:
    return f"hd_content_portal_session:{sid}"


def otp_key(email: str) -> str:
    return f"hd_content_portal_otp:{email}"


# -------------------------------------------------------------------- otp --


def code_sent_message(email: str) -> str:
    return _(
        "If {0} belongs to one of our clients, a 6-digit code is on its way."
    ).format(email)


def issue_code(
    email: str, values: dict, kind: str = "portal_code", account: str | None = None
) -> dict:
    """Cache a fresh code for this email and send it in the `kind` email.

    Shared by the client's own "email me a code", an agent's "Share portal" and
    "Send for manager approval", so a code from any of them works for signing in and
    the resend wait applies to all.
    """
    key = otp_key(email)
    existing = frappe.cache.get_value(key, expires=True)
    if existing:
        elapsed = (now_datetime() - get_datetime(existing["sent_at"])).total_seconds()
        if elapsed < OTP_RESEND_COOLDOWN_SECONDS:
            return {
                "success": False,
                "message": _("Wait {0}s before asking for another code.").format(
                    int(OTP_RESEND_COOLDOWN_SECONDS - elapsed)
                ),
            }

    code = f"{secrets.randbelow(1_000_000):06d}"
    frappe.cache.set_value(
        key,
        {"otp": code, "sent_at": str(now_datetime()), "attempts": 0},
        expires_in_sec=OTP_TTL_SECONDS,
    )
    settings = frappe.get_single("HD Content Settings")
    subject, message = settings.render(
        kind,
        {
            **values,
            "otp": code,
            "otp_expiry_minutes": OTP_TTL_SECONDS // 60,
            "otp_expiry_hours": OTP_TTL_SECONDS // 3600,
            # email + code_sent lets the sign-in page skip straight to entering the code
            # `account` opens the portal on what the email is about, for an email that
            # reaches several (a manager who is also a client contact)
            "portal_link": get_url(
                f"/content-portal?email={quote(email)}&code_sent=1"
                + (f"&customer={quote(account)}" if account else "")
            ),
        },
    )
    frappe.sendmail(recipients=[email], subject=subject, message=message, now=True)
    return {"success": True, "message": code_sent_message(email)}


@frappe.whitelist(  # portal sign-in by rate-limited one-time email code - nosemgrep
    allow_guest=True, methods=["POST"]
)
@rate_limit(key="email", limit=5, seconds=60 * 60)
def request_code(email: str):
    ensure_portal_enabled()
    email = normalize_email(email)
    if not email:
        frappe.throw(_("Enter your email address."))
    accounts = customers_for_email(email) + branches_for_email(email)
    if not accounts and not manager_posts(email):
        # same answer as a real client, so the page can't be used to test addresses
        return {"success": True, "message": code_sent_message(email)}
    label = accounts[0] if len(accounts) == 1 else email
    return issue_code(email, {"customer": label})


@frappe.whitelist(  # portal sign-in by rate-limited one-time email code - nosemgrep
    allow_guest=True, methods=["POST"]
)
@rate_limit(key="email", limit=15, seconds=10 * 60)
def verify_code(email: str, code: str):
    ensure_portal_enabled()
    email = normalize_email(email)
    code = cstr(code).strip()
    key = otp_key(email)
    entry = frappe.cache.get_value(key, expires=True)
    if not entry:
        return {
            "success": False,
            "message": _("That code has expired. Ask for a new one."),
        }

    if entry["attempts"] >= OTP_MAX_ATTEMPTS:
        frappe.cache.delete_value(key)
        return {
            "success": False,
            "message": _("Too many wrong tries. Ask for a new code."),
        }

    if not hmac.compare_digest(code, entry["otp"]):
        entry["attempts"] += 1
        remaining = (
            OTP_TTL_SECONDS
            - (now_datetime() - get_datetime(entry["sent_at"])).total_seconds()
        )
        frappe.cache.set_value(key, entry, expires_in_sec=max(int(remaining), 1))
        return {"success": False, "message": _("That code is not right. Try again.")}

    frappe.cache.delete_value(key)
    customers = customers_for_email(email)
    branches = branches_for_email(email)
    if not (customers or branches or manager_posts(email)):
        return {
            "success": False,
            "message": _("This email no longer has portal access."),
        }
    start_session(email, customers, branches)
    return {"success": True}


@frappe.whitelist(  # portal clients have no user; the one-time-code session is checked inside - nosemgrep
    allow_guest=True, methods=["POST"]
)
def logout():
    request = getattr(frappe.local, "request", None)
    sid = request.cookies.get(SESSION_COOKIE) if request else None
    if sid:
        frappe.cache.delete_value(session_key(sid))
    frappe.local.cookie_manager.delete_cookie(SESSION_COOKIE)
    return {"success": True}


# ------------------------------------------------------------------- data --


def get_portal_posts(account: str, session: dict) -> list[dict]:
    """What the client sees for one of their accounts (a customer, or a branch they
    approve for): client-stage posts with their images. The manager account holds the
    posts sent to the signed-in email for manager approval."""
    or_filters = None
    if account == MANAGER_ACCOUNT:
        filters = {"name": ("in", manager_posts(session["email"]) or [""])}
        fields = (*MANAGER_FIELDS, "manager_requested_by")
    else:
        key = "customer" if account in session["customers"] else "branch"
        filters = {key: account, "status": ("in", CLIENT_STATUSES)}
        # the same rule as sent_back_by_manager; "not in" counts an empty decision as none
        or_filters = [
            ["status", "!=", "Changes Requested"],
            ["manager_decision", "not in", list(MANAGER_SENT_BACK)],
            ["manager_feedback", "is", "not set"],
        ]
        fields = CLIENT_FIELDS
    posts = frappe.get_all(
        "HD Content Post",
        filters=filters,
        or_filters=or_filters,
        fields=list(fields),
        order_by="publish_on asc",
        limit=MAX_POSTS,
    )
    for post in posts:
        post.caption = sanitize_html(post.caption or "", always_sanitize=True)
        post.images = [image.name for image in post_images(post.name)]
    if account == MANAGER_ACCOUNT:
        add_approval_details(posts, session["email"])
    return posts


def add_approval_details(posts: list[dict], email: str):
    """Who sent each post for approval (the page filters by it), and whether this email
    may decide on it."""
    every = email in all_approvals_emails()
    Manager = frappe.qb.DocType("HD Customer Branch Approver")
    sent_to_me = set(
        frappe.qb.from_(Manager)
        .select(Manager.parent)
        .where(Manager.parenttype == "HD Content Post")
        .where(Manager.parentfield == "manager_approvers")
        .where(Manager.email == email)
        .where(Manager.parent.isin([p.name for p in posts] or [""]))
        .run(pluck=True)
    )
    names = {}
    for post in posts:
        # the user ID stays in the building: the page gets the name
        sender = post.pop("manager_requested_by", None) or ""
        if sender not in names:
            names[sender] = get_fullname(sender) if sender else ""
        post.sent_by = names[sender]
        post.can_decide = every or post.name in sent_to_me


# ---------------------------------------------------------------- actions --


@frappe.whitelist(  # portal clients have no user; the one-time-code session is checked inside - nosemgrep
    allow_guest=True, methods=["POST"]
)
def approve(post: str):
    session, doc = require_post(post)
    approve_post(session, doc)
    return {"success": True, "status": doc.status}


def approve_post(session: dict, doc):
    """A manager's yes on a post in Internal Review, else the client's."""
    if doc.status == INTERNAL_REVIEW:
        ensure_may_decide(session, doc)
        doc.approve_as_manager(session["email"])
    else:
        doc.approve_from_portal(session["email"])


@frappe.whitelist(  # portal clients have no user; the one-time-code session is checked inside - nosemgrep
    allow_guest=True, methods=["POST"]
)
def approve_many(posts: str | list):
    """Approve several posts in one go; ones already decided are skipped, not failed."""
    if isinstance(posts, str):
        posts = json.loads(posts)
    if len(posts) > MAX_POSTS:
        frappe.throw(_("Approve at most {0} posts at a time.").format(MAX_POSTS))
    session = require_session()
    approved = []
    statuses = {}
    for post in posts:
        # one another manager already sent back is out of sight now: skip it, not fail all
        exists = frappe.db.exists("HD Content Post", cstr(post))
        doc = frappe.get_doc("HD Content Post", exists) if exists else None
        if not doc or not session_sees(session, doc):
            continue
        if doc.status not in (CLIENT_REVIEW, INTERNAL_REVIEW):
            continue
        if doc.status == INTERNAL_REVIEW and not may_decide(session["email"], doc):
            continue
        approve_post(session, doc)
        approved.append(doc.name)
        statuses[doc.name] = doc.status
    return {"success": True, "approved": approved, "statuses": statuses}


@frappe.whitelist(  # portal clients have no user; the one-time-code session is checked inside - nosemgrep
    allow_guest=True, methods=["POST"]
)
def request_changes(post: str, notes: str):
    notes = cstr(notes).strip()
    if not notes:
        frappe.throw(_("Tell us what should change."))
    session, doc = require_post(post)
    if doc.status == INTERNAL_REVIEW:
        ensure_may_decide(session, doc)
        doc.request_changes_as_manager(session["email"], notes)
    else:
        doc.request_changes_from_portal(session["email"], notes)
    return {"success": True, "status": doc.status}


@frappe.whitelist(  # portal clients have no user; the one-time-code session is checked inside - nosemgrep
    allow_guest=True, methods=["POST"]
)
def reject(post: str, reason: str):
    """A manager's outright no on a post in Internal Review; clients request changes instead."""
    reason = cstr(reason).strip()
    if not reason:
        frappe.throw(_("Say why you are rejecting it."))
    session, doc = require_post(post)
    ensure_may_decide(session, doc)
    doc.reject_as_manager(session["email"], reason)
    return {"success": True, "status": doc.status}


@frappe.whitelist(  # portal clients have no user; the one-time-code session is checked inside - nosemgrep
    allow_guest=True, methods=["POST"]
)
def add_comment(post: str, text: str):
    text = cstr(text).strip()
    if not text:
        frappe.throw(_("Write a comment first."))
    session, doc = require_post(post)
    doc.comment_from_portal(
        session["email"], text, as_manager=doc.status in MANAGER_STATUSES
    )
    return {"success": True}


@frappe.whitelist(  # portal clients have no user; the one-time-code session is checked inside - nosemgrep
    allow_guest=True, methods=["GET"]
)
def get_image(post: str, file: str):
    """Stream one of the post's images; they are private files, so the client can't fetch them directly."""
    _session, doc = require_post(post)
    if file not in {image.name for image in post_images(doc.name)}:
        frappe.throw(_("Image not found"), frappe.DoesNotExistError)
    file_doc = frappe.get_doc("File", file)
    frappe.local.response.filename = file_doc.file_name
    frappe.local.response.filecontent = file_doc.get_content()
    frappe.local.response.type = "download"
    frappe.local.response.display_content_as = "inline"


# ------------------------------------------------------------------ agents --


@frappe.whitelist()
def get_portal_access(
    customer: str,
    branch: str | None = None,
    start: str | None = None,
    end: str | None = None,
) -> dict:
    """What the Share portal dialog needs for a customer, or one of its branches,
    including the manager-approved posts publishing from `start` to `end` (inclusive)
    that the email can send on to the client, and the period's posts the manager hasn't
    approved (still waiting, or sent back with changes), which it can't."""
    frappe.has_permission("HD Customer", "read", customer, throw=True)
    return {
        "enabled": portal_enabled(),
        "emails": portal_emails(customer, branch),
        "posts_in_review": frappe.db.count(
            "HD Content Post", account_filters(customer, branch, CLIENT_REVIEW)
        ),
        "in_review": in_client_review(customer, branch),
        "ready": manager_approved(customer, branch, start=start, end=end),
        "not_approved": manager_not_approved(customer, branch, start, end),
        "portal_url": get_url("/content-portal"),
    }


def account_filters(customer: str, branch: str | None, status: str | tuple) -> dict:
    filters = {"customer": customer, "status": status}
    if branch:
        filters["branch"] = branch
    return filters


def in_client_review(customer: str, branch: str | None) -> list[dict]:
    """The account's posts already in Client Review, which the client hasn't decided on
    yet, soonest publishing first; none for someone who can't change posts."""
    if not can_edit_content():
        return []
    return frappe.get_all(
        "HD Content Post",
        filters=account_filters(customer, branch, CLIENT_REVIEW),
        fields=["name", "title", "format", "branch", "publish_on"],
        order_by="publish_on asc",
        limit=MAX_POSTS,
    )


def manager_approved(
    customer: str,
    branch: str | None,
    posts: str | list | None = None,
    start: str | None = None,
    end: str | None = None,
) -> list[dict]:
    """The posts a manager approved that the portal email sends on to the client: all of
    the account's, or the picked ones, or those publishing in a period; none for
    someone who can't change posts."""
    if not can_edit_content():
        return []
    filters = account_filters(customer, branch, MANAGER_APPROVED)
    if posts is not None:
        posts = json.loads(posts) if isinstance(posts, str) else posts
        filters["name"] = ("in", list(posts) or [""])
    if start and end:
        filters["publish_on"] = ("between", [start, end])
    return frappe.get_all(
        "HD Content Post",
        filters=filters,
        fields=["name", "title", "format", "platforms", "branch", "publish_on"],
        order_by="publish_on asc",
        limit=MAX_POSTS,
    )


def manager_not_approved(
    customer: str, branch: str | None, start: str | None, end: str | None
) -> list[dict]:
    """The posts sent to a manager in the period that the manager hasn't approved: still
    in Internal Review, sent back with their notes, or Manager Rejected; none for someone
    who can't change posts."""
    if not can_edit_content():
        return []
    filters = account_filters(
        customer,
        branch,
        ("in", (INTERNAL_REVIEW, "Changes Requested", MANAGER_REJECTED)),
    )
    if start and end:
        filters["publish_on"] = ("between", [start, end])
    posts = frappe.get_all(
        "HD Content Post",
        filters=filters,
        fields=[
            "name",
            "title",
            "format",
            "branch",
            "publish_on",
            "status",
            "manager_decision",
            "manager_feedback",
            "manager_requested_by",
        ],
        order_by="publish_on asc",
        limit=MAX_POSTS,
    )
    # Internal Review counts only while a manager's round is open; Changes Requested is
    # the manager's only while it carries their notes
    return [
        p
        for p in posts
        if (
            p.status == INTERNAL_REVIEW
            and p.manager_requested_by
            and not p.manager_decision
        )
        or (p.status == "Changes Requested" and p.manager_feedback)
        or p.status == MANAGER_REJECTED
    ]


def send_to_client(posts: list[str]):
    for name in posts:
        doc = frappe.get_doc("HD Content Post", name)
        doc.status = CLIENT_REVIEW
        doc.save()


@frappe.whitelist(methods=["POST"])
def send_portal_access(
    customer: str,
    email: str,
    branch: str | None = None,
    posts: str | list | None = None,
) -> dict:
    """Email the portal link with a sign-in code. A new address becomes an approver of the
    branch, or a contact of the customer, first."""
    frappe.has_permission("HD Customer", "read", customer, throw=True)
    ensure_portal_enabled()
    email = normalize_email(email)
    frappe.utils.validate_email_address(email, throw=True)
    if branch:
        result = send_branch_access(customer, branch, email)
    else:
        if email not in portal_emails(customer):
            frappe.has_permission("HD Customer", "write", customer, throw=True)
            add_customer_contact(customer, email)
        result = issue_code(email, {"customer": customer}, account=customer)
    if result["success"]:
        ready = [p.name for p in manager_approved(customer, branch, posts)]
        send_to_client(ready)
        result["sent_to_client"] = len(ready)
    return result


def send_branch_access(customer: str, branch: str, email: str) -> dict:
    doc = frappe.get_doc("HD Customer Branch", branch)
    if doc.customer != customer:
        frappe.throw(_("{0} isn't a branch of {1}.").format(branch, customer))
    if email not in branch_approvers(branch):
        doc.check_permission("write")
        doc.append("approvers", {"email": email})
        doc.save()
    return issue_code(email, {"customer": branch}, account=branch)


@frappe.whitelist()
def get_manager_access() -> dict:
    """What the Send for manager approval dialog needs: the managers asked lately."""
    frappe.has_permission("HD Content Post", "write", throw=True)
    Manager = frappe.qb.DocType("HD Customer Branch Approver")
    recent = (
        frappe.qb.from_(Manager)
        .select(Manager.email)
        .where(Manager.parenttype == "HD Content Post")
        .where(Manager.parentfield == "manager_approvers")
        .orderby(Manager.creation, order=frappe.qb.desc)
        .limit(200)
        .run(pluck=True)
    )
    return {
        "enabled": portal_enabled(),
        "recent_emails": list(dict.fromkeys(recent))[:RECENT_MANAGERS],
        "portal_url": get_url("/content-portal"),
    }


@frappe.whitelist(methods=["POST"])
def send_for_manager_approval(posts: str | list, emails: str | list) -> dict:
    """Put these posts in Internal Review for these managers, all or none, and email
    each manager the portal link with a sign-in code."""
    ensure_portal_enabled()
    posts = json.loads(posts) if isinstance(posts, str) else posts
    emails = json.loads(emails) if isinstance(emails, str) else emails
    posts = list(dict.fromkeys(cstr(p) for p in posts or [] if p))
    emails = list(dict.fromkeys(normalize_email(e) for e in emails or [] if e))
    if not posts:
        frappe.throw(_("Select the posts to send."))
    if not emails:
        frappe.throw(_("Add at least one manager's email."))
    if len(posts) > MAX_POSTS:
        frappe.throw(_("Send at most {0} posts at a time.").format(MAX_POSTS))
    for email in emails:
        frappe.utils.validate_email_address(email, throw=True)

    for name in posts:
        doc = frappe.get_doc("HD Content Post", name)
        doc.check_permission("write")
        doc.send_to_manager(emails)

    values = {"posts": len(posts), "sent_by": get_fullname(frappe.session.user)}
    emailed, waiting = [], []
    for email in emails:
        # a manager sent a code under a minute ago still sees these posts with it
        sent = issue_code(email, values, kind="manager_review", account=MANAGER_ACCOUNT)
        (emailed if sent["success"] else waiting).append(email)
    return {"sent": len(posts), "emailed": emailed, "waiting": waiting}
