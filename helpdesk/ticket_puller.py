# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Pull Pending Support Tickets from customer sites over MCP and turn them
into HD Tickets.

The customer site holds no credentials. Every call originates here, using
the per-connection API key stored on the Hub's HDS Support Connection —
the only place a credential belongs.
"""

import hashlib
import json
import time
from email.utils import parseaddr

import frappe
import requests
from frappe import _
from frappe.utils import add_to_date, now_datetime, validate_email_address

from helpdesk import client_api
from helpdesk.automation import as_automation_user, automation_user
from helpdesk.helpdesk.doctype.hd_customer.hd_customer import add_customer_contact
from helpdesk.helpdesk.doctype.hds_support_connection.hds_support_connection import (
    UNREACHABLE,
)
from helpdesk.mcp_client import MCPClient
from helpdesk.session_replay import is_diagnostics_file, is_replay_file

PULL_LIMIT = 20
RECORDING_TIMEOUT = 60
MAX_RECORDING_BYTES = 100 * 1024 * 1024


def _unwrap(result: dict):
    """MCP tool results arrive as {"content": [{"type": "text", "text": "<json>"}]}."""
    if not result or result.get("isError"):
        raise ValueError("MCP call failed: %s" % result)

    for block in result.get("content", []):
        if block.get("type") == "text":
            return json.loads(block["text"])

    return None


def _pending_tickets(mcp: MCPClient) -> list[dict]:
    """Fetch tickets the customer has raised but we have not imported."""
    result = mcp.call_tool(
        "get_list",
        {
            "doctype": "Support Ticket",
            "filters": {"status": "Pending"},
            "fields": [
                "name",
                "subject",
                "description",
                "raised_by",
                "owner",
                "screen_recording",
                "creation",
            ],
            "limit": PULL_LIMIT,
        },
    )
    return _unwrap(result) or []


def _ticket_files(mcp: MCPClient, ticket_name: str) -> list[dict]:
    """All files the customer attached to the ticket (recording, screenshots).

    Falls back to an empty list if the customer blocks the File doctype in
    their MCP access control — the ticket still imports, just without media.
    """
    try:
        result = mcp.call_tool(
            "get_list",
            {
                "doctype": "File",
                "filters": {
                    "attached_to_doctype": "Support Ticket",
                    "attached_to_name": ticket_name,
                },
                "fields": ["file_url", "file_name"],
                "limit": 20,
            },
        )
        return _unwrap(result) or []
    except Exception:
        frappe.log_error(
            title=f"File listing failed for {ticket_name}",
            message=frappe.get_traceback(),
        )
        return []


def _already_imported(connection_name: str, client_ticket: str) -> bool:
    """Guard against re-importing when a previous push-back failed.

    If we created the HD Ticket but could not write the status back, the
    client ticket stays Pending and we would otherwise import it again on
    the next cycle.
    """
    return bool(
        frappe.db.exists(
            "HD Ticket",
            {
                "custom_qcs_connection": connection_name,
                "custom_client_ticket": client_ticket,
            },
        )
    )


def _create_hd_ticket(
    connection_name: str, customer: str, ticket: dict, start_copilot: bool = True
) -> str:
    """Create the Helpdesk ticket for a pulled customer request.

    HD Ticket only accepts a customer the contact belongs to unless an agent raises it,
    and the pull right after a site's ping ran as Guest with no contact: every such
    import failed with "customer … not linked to the contact None". So the sender
    becomes a contact of the connection's customer first, and the ticket is inserted
    as the automation user (docs/ticket-intake.md).

    AI triage fires automatically from the HD Ticket after_insert hook
    (see hooks.py doc_events) — do not enqueue it again here. `start_copilot=False`
    keeps Copilot off a ticket with nothing to investigate yet.
    """
    raised_by = _sender(ticket, customer, connection_name)
    if customer and raised_by:
        add_customer_contact(customer, raised_by)
    # the hub imports it, so the import is the automation user's, whoever's session
    # (a scheduler run, a Guest ping) is running
    with as_automation_user():
        hd = frappe.get_doc(
            {
                "doctype": "HD Ticket",
                "subject": ticket.get("subject") or "Support request",
                "description": ticket.get("description") or "",
                "customer": customer,
                "raised_by": raised_by,
                "via_customer_portal": 1,
                # on the document from the start, so the after_insert hooks (triage,
                # Copilot's first stage to the customer) see where it came from
                "custom_qcs_connection": connection_name,
                "custom_client_ticket": ticket.get("name"),
            }
        )
        hd.flags.no_copilot_run = not start_copilot
        hd.insert(ignore_permissions=True)
    if raised_by:
        _credit_opening_message(hd.name, raised_by, ticket.get("raised_by_name"))

    return hd.name


def _credit_opening_message(ticket: str, sender: str, sender_name: str | None = None):
    """HD Ticket records its description as a message from the session user (the
    automation user here); the words are the customer's (as chatwoot_bridge does)."""
    communication = frappe.qb.DocType("Communication")
    name = sender_name or frappe.db.get_value(
        "Contact", {"email_id": sender}, "full_name"
    )
    (
        frappe.qb.update(communication)
        .set(communication.sender, sender)
        .set(communication.sender_full_name, name or sender)
        .where(communication.reference_doctype == "HD Ticket")
        .where(communication.reference_name == str(ticket))
        .where(communication.sent_or_received == "Received")
    ).run()


def _sender(
    ticket: dict, customer: str | None, connection: str | None = None
) -> str | None:
    """The customer's address for a pulled ticket: its Raised By, else the user who
    created it on their site, else the customer's own email. A user ID such as
    Administrator is no address, and the hub would otherwise fill in its own session
    user (Administrator, or Guest after a ping). TBO's own support user (signed in
    with Login to site) is no customer either: replies would come back to us."""
    for value in (ticket.get("raised_by"), ticket.get("owner")):
        email = validate_email_address(parseaddr(value or "")[1].strip().lower())
        if email and not (connection and client_api.is_support_user(connection, email)):
            return email
    if customer:
        return frappe.db.get_value("HD Customer", customer, "email_id") or None
    return None


def _attach_recording(
    mcp: MCPClient,
    hd_ticket_name: str,
    file_url: str | None,
    file_name: str | None = None,
) -> str | None:
    """Download the customer's screen recording and attach it to the HD Ticket.

    The recording is a private File on the customer's site. We already hold
    that site's API key on the connection, so this is a plain authenticated
    GET — no new MCP tool required, and nothing is uploaded by the client.

    `file_name` is the customer File's name; its URL may carry a suffix Frappe
    added to keep the stored path unique (session-replay.json3f2a1c.gz).
    """
    if not file_url:
        return None

    response = requests.get(
        f"{mcp.site_url.rstrip('/')}{file_url}",
        headers={"Authorization": f"token {mcp.api_key}:{mcp.api_secret}"},
        timeout=RECORDING_TIMEOUT,
        stream=True,
    )
    response.raise_for_status()

    content = response.raw.read(MAX_RECORDING_BYTES + 1, decode_content=True)
    if len(content) > MAX_RECORDING_BYTES:
        frappe.log_error(
            title=f"Recording too large for {hd_ticket_name}",
            message=f"{file_url} exceeded {MAX_RECORDING_BYTES} bytes; not attached",
        )
        return None

    file_name = file_name or file_url.rsplit("/", 1)[-1]
    file_doc = frappe.get_doc(
        {
            "doctype": "File",
            "file_name": file_name,
            "attached_to_doctype": "HD Ticket",
            "attached_to_name": hd_ticket_name,
            "is_private": 1,
            "content": content,
        }
    ).insert(ignore_permissions=True)
    _keep_file_name(file_doc, file_name)

    note = _media_note(file_doc)
    if note:
        # Surface the file inside the Helpdesk agent UI. The agent portal renders
        # its own HD Ticket Comment doctype — a core frappe Comment only shows in
        # the desk view, which agents never open.
        comment = frappe.get_doc(
            {
                "doctype": "HD Ticket Comment",
                "reference_ticket": hd_ticket_name,
                "commented_by": automation_user(),
                "content": note,
            }
        )
        comment.flags.skip_notifications = True
        comment.insert(ignore_permissions=True)

    return file_doc.name


def _keep_file_name(file_doc, file_name: str) -> None:
    """Restore the customer's file name when Frappe suffixed it for a unique path.

    The session replay card finds files by name, and the conversation sync
    recognises files it already imported by name; only the stored path needs
    to be unique.
    """
    if file_doc.file_name == file_name:
        return
    frappe.db.set_value(
        "File", file_doc.name, "file_name", file_name, update_modified=False
    )
    file_doc.file_name = file_name


def _media_note(file_doc) -> str | None:
    """The ticket comment announcing an attached file, or None to stay quiet.

    Session replay files are machine data the agent opens from the ticket's
    Session replay card; links to raw .json/.gz files would only be noise.
    """
    if is_diagnostics_file(file_doc.file_name):
        return None
    if is_replay_file(file_doc.file_name):
        return "\N{FILM FRAMES} Session replay attached: see the Session replay card on this ticket."

    is_video = file_doc.file_name.rsplit(".", 1)[-1].lower() in (
        "webm",
        "mp4",
        "mov",
        "mkv",
    )
    label = "Screen recording" if is_video else "Screenshot"
    icon = "\N{VIDEO CAMERA}" if is_video else "\N{FRAME WITH PICTURE}"
    return (
        f"{icon} {label} from the customer: "
        f'<a href="{file_doc.file_url}" target="_blank">{file_doc.file_name}</a>'
    )


def _push_back(mcp: MCPClient, client_ticket: str, values: dict) -> None:
    """Write status/ID/triage back onto the customer's local Support Ticket.

    Raises when the customer site refuses the write (writes disabled there, a
    value its Select does not accept, ...): a refused update used to count as
    a success, so the customer's ticket stayed "Pending" with no hub number.
    """
    result = mcp.call_tool(
        "set_values",
        {
            "doctype": "Support Ticket",
            "name": client_ticket,
            "values": values,
        },
    )
    _raise_if_refused(result, f"update of {client_ticket}")


def _raise_if_refused(result: dict, what: str) -> None:
    """MCP reports a refused tool call as a normal result with isError set."""
    if not result or result.get("isError"):
        content = ""
        if result and result.get("content"):
            content = result["content"][0].get("text", "")
        raise ValueError(f"Customer site refused the {what}: {content[:300]}")


def _log_once(title: str, key: str, seconds: int = 3600) -> None:
    """Log an error at most once an hour per key: a refused write-back repeats every run."""
    cache = frappe.cache()
    if cache.get_value(key):
        return
    cache.set_value(key, 1, expires_in_sec=seconds)
    frappe.log_error(title=title, message=frappe.get_traceback())


# The customer app's Support Ticket status Select; any other hub label would
# make the whole update fail, ticket number included.
CLIENT_STATUSES = ("Pending", "Open", "Replied", "Paused", "Resolved", "Closed")
CATEGORY_TO_CLIENT_STATUS = {"Open": "Open", "Paused": "Paused", "Resolved": "Resolved"}


def client_status_for(status: str) -> str | None:
    """The customer-side status label for a hub status, or None when there is none."""
    if status in CLIENT_STATUSES:
        return status
    category = frappe.get_cached_value("HD Ticket Status", status, "category") or ""
    return CATEGORY_TO_CLIENT_STATUS.get(category)


# "Error" is retried every run so a brief outage on the customer site (e.g. during
# its own update) doesn't stop tickets for the rest of the day; "Unreachable" once its
# backoff is over (HDSSupportConnection.record_failure, docs/client-site-sync.md)
PULLABLE_STATUSES = ("Connected", "Error", UNREACHABLE)


def due_connections(statuses) -> list[str]:
    """The connections in `statuses` whose backoff, if any, is over."""
    conn = frappe.qb.DocType("HDS Support Connection")
    return (
        frappe.qb.from_(conn)
        .select(conn.name)
        .where(
            conn.connection_status.isin(list(statuses))
            & (conn.next_attempt_at.isnull() | (conn.next_attempt_at <= now_datetime()))
        )
        .orderby(conn.name)
        .run(pluck=True)
    )


def _customer_reply(ticket: str, comment: dict):
    """A comment the customer wrote on their site's ticket: a received reply on the hub ticket.
    Their site's HTML is cleaned first."""
    from frappe.utils.html_utils import sanitize_html

    sender = str(comment.get("owner") or "").strip()
    communication = frappe.get_doc(
        {
            "doctype": "Communication",
            "communication_type": "Communication",
            "communication_medium": "Other",
            "sent_or_received": "Received",
            "email_status": "Open",
            "status": "Linked",
            "subject": "Re: "
            + (frappe.db.get_value("HD Ticket", ticket, "subject") or ""),
            "sender": sender if frappe.utils.validate_email_address(sender) else None,
            "content": sanitize_html(comment.get("content") or ""),
            "reference_doctype": "HD Ticket",
            "reference_name": ticket,
        }
    )
    communication.flags.from_customer_site = True
    communication.insert(ignore_permissions=True)
    return communication


def unreachable_connections() -> set[str]:
    """Connections in an outage: the per-minute pull probes them, the other jobs skip them."""
    return set(
        frappe.get_all(
            "HDS Support Connection",
            filters={"connection_status": UNREACHABLE},
            pluck="name",
        )
    )


def pull_client_tickets() -> int:
    """Scheduled: turn Pending client tickets into HD Tickets."""
    return sum(pull_connection(name) for name in due_connections(PULLABLE_STATUSES))


# A pull can take a minute on a slow site; a lock older than this is stale
PULL_LOCK_SECONDS = 300


def pull_connection(connection: str) -> int:
    """Import one customer site's Pending tickets. Also run right after the site pings
    us, which shows it is up, so that pull doesn't wait for a backoff.

    Only one pull per site runs at a time: the site's ping and the scheduled
    pull can start in the same minute, and without the lock both passed the
    "already imported" check and every ticket was imported twice.
    """
    if frappe.session.user == "Guest":
        # queued by the customer site's ping, which is a guest request; the
        # import must run as the hub's own user or every permission check fails
        frappe.set_user(automation_user())  # nosemgrep
    lock_key = f"hds_pull_lock:{connection}"
    # site-prefixed like delete_value() below, so the release matches (as in triage.py)
    if not frappe.cache.set(  # nosemgrep
        frappe.cache.make_key(lock_key), 1, nx=True, ex=PULL_LOCK_SECONDS
    ):
        return 0
    try:
        return _pull_connection(connection)
    finally:
        frappe.cache.delete_value(lock_key)


def _pull_connection(connection: str) -> int:
    conn = frappe.get_doc("HDS Support Connection", connection)
    try:
        mcp = MCPClient(connection)
        tickets = _pending_tickets(mcp)
    except Exception as e:
        # one Error Log per outage, not one per failed minute
        conn.record_failure(str(e))
        return 0
    conn.record_success()
    customer_name = conn.customer_name

    created = 0
    for ticket in tickets:
        try:
            if _already_imported(connection, ticket["name"]):
                # HD Ticket exists; the previous push-back must have failed.
                try:
                    _write_ticket(conn, mcp, ticket["name"], {"status": "Open"})
                except Exception:
                    _log_once(
                        f"Status push-back refused for {ticket.get('name')}",
                        f"hds_pushback_refused:{connection}:{ticket.get('name')}",
                    )
                continue

            hd_name = _create_hd_ticket(connection, customer_name, ticket)

            # Media is nice-to-have; never let a fetch failure (403,
            # timeout, ...) block the ticket import — that would retry
            # the same ticket every cycle forever.
            files = _ticket_files(mcp, ticket["name"])
            if not files and ticket.get("screen_recording"):
                # older clients that don't attach files to the ticket
                files = [{"file_url": ticket["screen_recording"]}]
            for f in files:
                try:
                    _attach_recording(
                        mcp, hd_name, f.get("file_url"), f.get("file_name")
                    )
                except Exception:
                    frappe.log_error(
                        title=f"Media attach failed for {ticket.get('name')}",
                        message=frappe.get_traceback(),
                    )
            frappe.db.commit()  # keep each imported ticket even if a later one fails - nosemgrep

            _write_ticket(
                conn, mcp, ticket["name"], {"ticket_id": hd_name, "status": "Open"}
            )
            created += 1
        except Exception:
            frappe.db.rollback()
            frappe.log_error(
                title=f"Ticket import failed for {ticket.get('name')}",
                message=frappe.get_traceback(),
            )

    return created


def _connect(connection: str) -> MCPClient | None:
    """An MCP session with the site, or None when it can't be reached. No Error Log
    per run and no extra failure count: the per-minute pull probes the site and keeps
    its backoff (counting here too would reach Unreachable early)."""
    try:
        return MCPClient(connection)
    except Exception:
        if not frappe.db.exists("HDS Support Connection", connection):
            frappe.log_error(title=f"Ticket sync failed for {connection}")
        return None


def _status_payload(row, raw: bool = False) -> dict:
    """What the customer's ticket should show for this hub ticket.

    A hub_api client gets the hub's own status label (`raw`) and maps it
    itself, keeping the label; an older client gets a label it accepts.
    """
    values = {
        "priority": row.priority or "",
        # keeps the customer's "TBO #" right if the hub ticket
        # was restored under a new number
        "ticket_id": row.name,
    }
    status = row.status if raw else client_status_for(row.status)
    if status:
        values["status"] = status
    return values


def _write_ticket(conn, mcp, client_ticket: str, values: dict) -> None:
    """The hub's view of a ticket on the customer site: through hub_api when the client has it, else MCP."""
    if client_api.supports(conn, client_api.HUB_API):
        client_api.hub_api(
            conn, "update_ticket", {"name": client_ticket, "values": values}
        )
    else:
        _push_back(mcp, client_ticket, values)


def _payload_hash(values: dict) -> str:
    return hashlib.sha1(json.dumps(values, sort_keys=True).encode()).hexdigest()


def _client_ticket_gone(error: Exception, client_ticket: str) -> bool:
    """Whether the customer site refused because its ticket was deleted there."""
    text = str(error)
    return "DoesNotExistError" in text and f"{client_ticket} not found" in text


def push_ticket_statuses() -> int:
    """Scheduled: mirror HD Ticket status onto the customer's local tickets.

    Only tickets whose payload changed since the last successful push are
    sent (custom_client_push_hash remembers it), so a quiet hub makes no
    writes on customer sites instead of 200 every five minutes. A ticket the
    customer deleted counts as sent: it is tried again only when it changes here.
    """
    rows = frappe.get_all(
        "HD Ticket",
        filters={
            "custom_client_ticket": ["is", "set"],
            "custom_qcs_connection": ["is", "set"],
        },
        fields=[
            "name",
            "status",
            "priority",
            "custom_client_ticket",
            "custom_qcs_connection",
            "custom_client_push_hash",
        ],
        order_by="modified desc",
    )

    by_connection = {}
    for row in rows:
        by_connection.setdefault(row.custom_qcs_connection, []).append(row)

    pushed = 0
    skip = unreachable_connections()
    # the scheduler stops a job after 300 s: stop in time and keep each push as it is made, so
    # the next run goes on from there instead of sending the same tickets again (the first run
    # after an upgrade has every linked ticket to send)
    deadline = time.monotonic() + SYNC_BUDGET_SECONDS
    for connection_name, tickets in by_connection.items():
        if time.monotonic() > deadline:
            break
        if connection_name in skip:
            continue
        conn = frappe.get_doc("HDS Support Connection", connection_name)
        use_hub_api = client_api.supports(conn, client_api.HUB_API)
        mcp = None
        if not use_hub_api:
            mcp = _connect(connection_name)
            if not mcp:
                continue

        for row in tickets:
            if time.monotonic() > deadline:
                break
            values = _status_payload(row, raw=use_hub_api)
            digest = _payload_hash(values)
            if digest == (row.custom_client_push_hash or ""):
                continue
            try:
                gone = False
                try:
                    _write_ticket(conn, mcp, row.custom_client_ticket, values)
                except Exception as e:
                    if not _client_ticket_gone(e, row.custom_client_ticket):
                        raise
                    gone = True
                frappe.db.set_value(
                    "HD Ticket",
                    row.name,
                    "custom_client_push_hash",
                    digest,
                    update_modified=False,
                )
                frappe.db.commit()  # the site has it: keep that, one ticket at a time - nosemgrep
                pushed += not gone
            except Exception:
                _log_once(
                    f"Status push failed for {row.name}",
                    f"hds_status_push_failed:{row.name}",
                )

    return pushed


def _load_conv_state(raw) -> dict:
    """Synced-record bookkeeping; a damaged value starts over instead of stopping the sync."""
    try:
        state = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def sync_conversations() -> int:
    """Scheduled: two-way conversation + client close requests, per linked ticket.

    - Client comments (not authored by the support user) become HD Ticket
      Comments so agents see the customer's replies.
    - Agent replies (Sent Communications on the HD Ticket) are pushed to the
      client as support-user comments; the client notifies the reporter.
    - close_requested on the client closes the HD Ticket; the status push
      mirrors Closed back, confirming to the user.

    Idempotency: synced record names are tracked in custom_sync_state.
    """
    synced = 0
    skip = unreachable_connections()
    # the customers' answers first (It's fixed, Still broken), every hub_api site, open tickets or
    # not: a long run below must never keep them waiting (review of Phase 23)
    for conn_name in _hub_api_connections():
        if conn_name in skip:
            continue
        synced += _pull_client_changes(
            frappe.get_doc("HDS Support Connection", conn_name)
        )
    # read after the answers: a ticket just confirmed is closed and skipped, and every state carries
    # the answer's marker (read before, the sync below saved the old state over it and the next run
    # applied the confirmation again: Phase 24, found by test_client_sync_hub_api)
    rows = frappe.get_all(
        "HD Ticket",
        filters={
            "custom_client_ticket": ["is", "set"],
            "custom_qcs_connection": ["is", "set"],
            "status": ["!=", "Closed"],
        },
        fields=[
            "name",
            "custom_client_ticket",
            "custom_qcs_connection",
            "custom_conv_state",
            "custom_sync_state",
        ],
        # every open linked ticket, the latest first (Phase 23, B6: it was the first 100 only)
        order_by="modified desc",
        limit=0,
    )
    # every open linked ticket, a few hundred a run within the job's time: each run goes on from
    # where the last one stopped
    after = frappe.cache().get_value(SYNC_CURSOR) or 0
    rows.sort(key=_sync_key)
    rows = [r for r in rows if _sync_key(r) > after] + [
        r for r in rows if _sync_key(r) <= after
    ]
    deadline = time.monotonic() + SYNC_BUDGET_SECONDS
    stopped = False
    by_conn = {}
    for r in rows:
        by_conn.setdefault(r.custom_qcs_connection, []).append(r)
    for conn_name, tickets in by_conn.items():
        if conn_name in skip:
            continue
        conn = frappe.get_doc("HDS Support Connection", conn_name)
        use_hub_api = client_api.supports(conn, client_api.HUB_API)
        # comments the hub itself wrote on the customer site aren't pulled back
        support_user = conn.support_user or "support@quarkcs.com"
        mcp = _connect(conn_name)
        if not mcp:
            continue

        for row in tickets:
            if time.monotonic() > deadline:
                frappe.cache().set_value(SYNC_CURSOR, _sync_key(row))
                stopped = True
                break
            try:
                # older tickets kept the state in custom_conv_state
                state = _load_conv_state(row.custom_sync_state or row.custom_conv_state)
                state.setdefault("client", [])
                state.setdefault("hub", [])
                ct = row.custom_client_ticket

                # client -> hub: customer comments
                comments = (
                    _unwrap(
                        mcp.call_tool(
                            "get_list",
                            {
                                "doctype": "Comment",
                                "filters": {
                                    "reference_doctype": "Support Ticket",
                                    "reference_name": ct,
                                    "comment_type": "Comment",
                                },
                                "fields": ["name", "content", "owner"],
                                "limit": 50,
                            },
                        )
                    )
                    or []
                )
                for c in comments:
                    if c["name"] in state["client"] or c.get("owner") == support_user:
                        continue
                    # the customer's own words on their ticket form: their reply, as a
                    # chat message is (Phase 23, B4), so the ticket's status follows and
                    # the agents hear it; never a silent internal note
                    _customer_reply(row.name, c)
                    state["client"].append(c["name"])
                    synced += 1
                    _follow_up_on_comment(row.name)
                # MCPClient commits after every call it audits, so anything
                # written above outlives a rollback; record it now, or a later
                # failure in this ticket would re-import the same comments.
                _save_sync_state(row.name, state)

                # hub -> client: agent replies (sent communications)
                replies = frappe.get_all(
                    "Communication",
                    filters={
                        "reference_doctype": "HD Ticket",
                        "reference_name": row.name,
                        "communication_type": "Communication",
                        "sent_or_received": "Sent",
                    },
                    fields=["name", "content", "sender_full_name"],
                    limit=50,
                )
                for m in replies:
                    if m.name in state["hub"]:
                        continue
                    if use_hub_api:
                        # one comment per reply on the customer site, whatever the retries
                        client_api.hub_api(
                            conn,
                            "post_reply",
                            {
                                "name": ct,
                                "hub_ref": m.name,
                                "content": m.content or "",
                                "author_name": m.sender_full_name or "TBO Support",
                            },
                        )
                    else:
                        result = mcp.call_tool(
                            "create_doc",
                            {
                                "doctype": "Comment",
                                "values": {
                                    "comment_type": "Comment",
                                    "reference_doctype": "Support Ticket",
                                    "reference_name": ct,
                                    "content": m.content or "",
                                },
                            },
                        )
                        # a refused reply is retried next run, never marked as sent
                        _raise_if_refused(result, f"reply {m.name}")
                    state["hub"].append(m.name)
                    _save_sync_state(row.name, state)
                    synced += 1

                # new files attached to the client ticket after import
                # (e.g. a follow-up recording or screenshot on a reply)
                state.setdefault("files", [])
                for f in _ticket_files(mcp, ct):
                    url = f.get("file_url")
                    if not url or url in state["files"]:
                        continue
                    fname = f.get("file_name") or url.rsplit("/", 1)[-1]
                    if frappe.db.exists(
                        "File",
                        {
                            "attached_to_doctype": "HD Ticket",
                            "attached_to_name": row.name,
                            "file_name": fname,
                        },
                    ):
                        state["files"].append(url)  # imported at creation
                        continue
                    attached = _attach_recording(mcp, row.name, url, fname)
                    state["files"].append(url)
                    synced += 1
                    if attached and is_replay_file(fname):
                        from helpdesk.triage import retriage_with_session_replay

                        retriage_with_session_replay(row.name)

                # client close request?
                req = (
                    _unwrap(
                        mcp.call_tool(
                            "get_list",
                            {
                                "doctype": "Support Ticket",
                                "filters": {"name": ct, "close_requested": 1},
                                "fields": ["name"],
                                "limit": 1,
                            },
                        )
                    )
                    or []
                )
                if req:
                    _close_ticket(row.name)

                _save_sync_state(row.name, state)
                frappe.db.commit()
            except Exception:
                frappe.db.rollback()
                _log_once(
                    f"Conversation sync failed for {row.name}",
                    f"hds_conversation_sync_failed:{row.name}",
                )
        if stopped:
            break
    if not stopped:
        frappe.cache().delete_value(SYNC_CURSOR)
    return synced


SYNC_CURSOR = "hds_conversation_sync_after"
SYNC_BUDGET_SECONDS = 180  # the scheduler stops a job after 300


def _sync_key(row) -> int:
    """HD Ticket names are numbers: the order a run goes through them."""
    name = str(row.name if hasattr(row, "name") else row)
    return int(name) if name.isdigit() else 0


def _hub_api_connections() -> list[str]:
    return frappe.get_all(
        "HDS Support Connection",
        filters={
            "connection_status": ["in", PULLABLE_STATUSES],
            "client_capabilities": ["like", f"%{client_api.HUB_API}%"],
        },
        pluck="name",
    )


def _follow_up_on_comment(ticket: str) -> None:
    """A customer's comment after Copilot's question starts a follow-up run; never breaks the sync."""
    from helpdesk.copilot.customer import on_customer_comment

    try:
        on_customer_comment(ticket)
    except Exception:
        frappe.log_error(
            title=f"Copilot follow-up not started for {ticket}",
            message=frappe.get_traceback(),
        )


def _pull_client_changes(conn) -> int:
    """The customer's confirmations and reopens from their site since the connection's cursor."""
    from helpdesk.copilot.customer import decide_resolution

    since = conn.client_changes_cursor or add_to_date(now_datetime(), days=-1)
    try:
        changes = client_api.hub_api(
            conn, "get_ticket_changes", {"since": str(since), "limit": 200}
        )
    except Exception:
        _log_once(
            f"Could not read ticket changes from {conn.name}",
            f"hds_client_changes:{conn.name}",
        )
        return 0

    handled, failed = 0, False
    for change in changes.get("tickets") or []:
        confirmation = change.get("customer_confirmation")
        if confirmation not in ("Confirmed", "Reopened"):
            continue
        ticket = frappe.db.get_value(
            "HD Ticket",
            {
                "custom_qcs_connection": conn.name,
                "custom_client_ticket": change.get("name"),
            },
            "name",
        )
        if not ticket:
            continue
        marker = f"{confirmation}@{change.get('confirmed_at')}"
        state = _load_conv_state(
            frappe.db.get_value("HD Ticket", ticket, "custom_sync_state")
        )
        if state.get("confirmation") == marker:
            continue  # already applied
        try:
            decide_resolution(
                ticket,
                confirmation == "Confirmed",
                change.get("confirmation_note") or _("(no details given)"),
            )
            state["confirmation"] = marker
            _save_sync_state(ticket, state)
            frappe.db.commit()  # keep each applied answer even if the next fails - nosemgrep
            handled += 1
        except Exception:
            frappe.db.rollback()
            _log_once(
                f"Customer confirmation not applied for {ticket}",
                f"hds_client_confirmation:{ticket}",
            )
            # the cursor stays, so the customer's answer is tried again next time (Phase 23,
            # B5); after a few tries it stops holding the others back
            key = frappe.cache().make_key(
                f"hds_client_confirmation_tries:{marker}:{ticket}"
            )
            tries = frappe.cache().incr(key)
            frappe.cache().expire(key, 3 * 24 * 3600)
            failed = failed or tries < CONFIRMATION_TRIES
    if changes.get("server_time") and not failed:
        frappe.db.set_value(
            "HDS Support Connection",
            conn.name,
            "client_changes_cursor",
            changes["server_time"],
            update_modified=False,
        )
    return handled


CONFIRMATION_TRIES = (
    6  # a customer's answer that keeps failing stops holding the cursor
)


def _save_sync_state(ticket: str, state: dict) -> None:
    frappe.db.set_value(
        "HD Ticket",
        ticket,
        "custom_sync_state",
        json.dumps(state),
        update_modified=False,
    )


def _close_ticket(ticket: str) -> None:
    """Close through the controller, so the status category, SLA and hooks follow."""
    doc = frappe.get_doc("HD Ticket", ticket)
    if doc.status == "Closed":
        return
    doc.status = "Closed"
    # only the customer's own confirmation or close request comes here
    doc.flags.closed_by_customer = True
    doc.save(ignore_permissions=True)
