"""Connecting a client's Facebook Page and Instagram account to their project
(docs/meta-publishing.md): Facebook Login, the long-lived token, the Page choice.

Tokens stay on the server: they go into Password fields (encrypted) and no function here
returns one."""

from urllib.parse import urlencode

import frappe
from frappe import _
from frappe.utils import now_datetime
from frappe.utils.password import remove_encrypted_password

from helpdesk.helpdesk.doctype.hd_meta_connection.hd_meta_connection import (
    CONNECTED,
    PENDING,
)
from helpdesk.helpdesk.doctype.hd_meta_settings.hd_meta_settings import HDMetaSettings
from helpdesk.integrations.meta import signing
from helpdesk.integrations.meta.graph import (
    DIALOG_HOST,
    GraphClient,
    MetaError,
    graph_version,
)

SETTINGS = "HD Meta Settings"
CONNECTION = "HD Meta Connection"
# what organic posting needs; clients without ads are asked for nothing more
SCOPES = (
    "pages_show_list",
    "pages_read_engagement",
    "pages_manage_posts",
    "instagram_basic",
    "instagram_content_publish",
    "business_management",
)
# added behind HD Meta Settings > Enable Ads, to boost posts (docs/meta-publishing.md)
ADS_SCOPES = ("ads_management", "ads_read")
# added behind HD Meta Settings > Enable Reach Reports, for the Reach report
# (docs/meta-insights.md); a client may decline them and still publish
INSIGHTS_SCOPES = ("read_insights", "instagram_manage_insights")
# asked for with them: Meta lists a Page's posts only with it ("(#10) This endpoint
# requires the 'pages_read_user_content' permission"); without it the rest still syncs
POST_LIST_SCOPES = ("pages_read_user_content",)
# added behind HD Meta Settings > Enable Message Counts, to count the messages a client's
# Page and Instagram receive (Meta's Conversations API); a client may decline them
MESSAGING_SCOPES = (
    "pages_messaging",
    "pages_manage_metadata",
    "instagram_manage_messages",
)
# added behind HD Meta Settings > Enable Lead Ads (docs/meta-lead-ads.md): reading a lead
# form's answers, and subscribing the Page so Meta sends each new lead; a client may decline
LEAD_SCOPES = ("leads_retrieval", "pages_manage_metadata", "pages_manage_ads")
# the ad account's account_status, in words
ACCOUNT_STATUS = {
    1: "Active",
    2: "Disabled",
    3: "Payment overdue",
    7: "Under review",
    8: "Payment being settled",
    9: "In grace period",
    100: "Closing",
    101: "Closed",
}
# a Page role that may post (Admin and Editor have one of these)
POSTING_TASKS = {"CREATE_CONTENT", "MANAGE"}


def ads_enabled() -> bool:
    return bool(frappe.db.get_single_value(SETTINGS, "ads_enabled"))


def insights_enabled() -> bool:
    return bool(frappe.db.get_single_value(SETTINGS, "insights_enabled"))


def messages_enabled() -> bool:
    """Message counts are part of the reach reports, so they need both switches."""
    return insights_enabled() and bool(
        frappe.db.get_single_value(SETTINGS, "messages_enabled")
    )


def leads_enabled() -> bool:
    return bool(frappe.db.get_single_value(SETTINGS, "leads_enabled"))


def scopes() -> tuple[str, ...]:
    """What the sign-in asks for: the posting permissions, plus the ads, insights,
    messaging and lead ads ones when they are switched on in the settings. A permission
    two of them need is asked for once."""
    return tuple(
        dict.fromkeys(
            SCOPES
            + (ADS_SCOPES if ads_enabled() else ())
            + (INSIGHTS_SCOPES + POST_LIST_SCOPES if insights_enabled() else ())
            + (MESSAGING_SCOPES if messages_enabled() else ())
            + (LEAD_SCOPES if leads_enabled() else ())
        )
    )


def app() -> tuple[str, str]:
    """(app id, app secret) once Meta is turned on in the settings."""
    settings = frappe.get_cached_doc(SETTINGS)
    secret = settings.get_password("app_secret", raise_exception=False)
    if not (settings.enabled and settings.app_id and secret):
        frappe.throw(
            _(
                "Meta isn't set up yet. A System Manager adds the app in Settings → Meta."
            )
        )
    return settings.app_id, secret


def login_url(project: str, user: str) -> str:
    """Facebook's login dialog for this project, with a state only `user` can complete."""
    app_id, _secret = app()
    return f"{DIALOG_HOST}/{graph_version()}/dialog/oauth?" + urlencode(
        {
            "client_id": app_id,
            "redirect_uri": HDMetaSettings.oauth_redirect_url(),
            "state": signing.make_state(user, project),
            "scope": ",".join(scopes()),
            "response_type": "code",
        }
    )


def finish_login(code: str, state: str, session_user: str) -> str:
    """Trade Facebook's code for a long-lived token and keep it until the Page is picked.
    Returns the project. The state must be fresh, signed, and made for this very person.
    """
    user, project = signing.read_state(state)
    if user != session_user:
        frappe.throw(
            _("This sign-in was started by someone else."), frappe.PermissionError
        )
    app_id, secret = app()
    graph = GraphClient()
    short = graph.get(
        "oauth/access_token",
        client_id=app_id,
        client_secret=secret,
        redirect_uri=HDMetaSettings.oauth_redirect_url(),
        code=code,
    )
    long = graph.get(
        "oauth/access_token",
        grant_type="fb_exchange_token",
        client_id=app_id,
        client_secret=secret,
        fb_exchange_token=short["access_token"],
    )
    token = long["access_token"]
    permissions = GraphClient(token, secret).get("me/permissions").get("data", [])
    granted = [p["permission"] for p in permissions if p.get("status") == "granted"]
    missing = [s for s in SCOPES if s not in granted]
    # a client who declines only the ads permissions still gets Phase 1 publishing
    ads_allowed = ads_enabled() and all(s in granted for s in ADS_SCOPES)
    insights_allowed = insights_enabled() and all(s in granted for s in INSIGHTS_SCOPES)
    messages_allowed = messages_enabled() and all(
        s in granted for s in MESSAGING_SCOPES
    )
    leads_allowed = leads_enabled() and all(s in granted for s in LEAD_SCOPES)
    if missing:
        frappe.throw(
            _(
                "Meta didn't get these permissions: {0}. Connect again and allow all of them."
            ).format(", ".join(missing))
        )
    connection = get_or_new(project)
    connection.update(
        {
            "status": PENDING,
            "last_error": None,
            "user_access_token": token,
            "ads_allowed": int(ads_allowed),
            "insights_allowed": int(insights_allowed),
            "messages_allowed": int(messages_allowed),
            "leads_allowed": int(leads_allowed),
            "leads_error": None,
            "granted_scopes": ", ".join(granted),
            "connected_by": user,
        }
    )
    connection.save(ignore_permissions=True)
    return project


def get_or_new(project: str):
    if frappe.db.exists(CONNECTION, project):
        return frappe.get_doc(CONNECTION, project)
    return frappe.get_doc({"doctype": CONNECTION, "project": project})


def user_pages(connection) -> list[dict]:
    """The Pages the signed-in person can post to, with their linked Instagram account.
    Page tokens are in the answer, so it never leaves the server."""
    token = connection.user_token()
    if not token:
        frappe.throw(_("Sign in with Facebook first."))
    _app_id, secret = app()
    data = GraphClient(token, secret).get(
        "me/accounts",
        fields="id,name,access_token,tasks,instagram_business_account{id,username}",
        limit=100,
    )
    return [
        page
        for page in data.get("data", [])
        if not page.get("tasks") or POSTING_TASKS & set(page["tasks"])
    ]


def list_pages(project: str) -> list[dict]:
    """The choices shown to the person: id, name and Instagram username, nothing secret."""
    pages = user_pages(frappe.get_doc(CONNECTION, project))
    return [
        {
            "id": page["id"],
            "name": page["name"],
            "instagram_username": (page.get("instagram_business_account") or {}).get(
                "username"
            ),
        }
        for page in pages
    ]


def select_page(project: str, page_id: str):
    """Keep this Page's token (and its Instagram account) on the connection. The sign-in
    token is deleted, since the Page token does not expire and nothing else needs it,
    unless ads are allowed: ads run under it (it lasts about 60 days)."""
    connection = frappe.get_doc(CONNECTION, project)
    page = next((p for p in user_pages(connection) if p["id"] == page_id), None)
    if not page:
        frappe.throw(_("That Page isn't one you can post to. Pick another."))
    require_page_not_connected_elsewhere(project, page_id)
    instagram = page.get("instagram_business_account") or {}
    connection.update(
        {
            "status": CONNECTED,
            "last_error": None,
            "facebook_page_id": page["id"],
            "facebook_page_name": page["name"],
            "page_access_token": page["access_token"],
            "instagram_user_id": instagram.get("id"),
            "instagram_username": instagram.get("username"),
            "connected_by": frappe.session.user,
            "connected_on": now_datetime(),
        }
    )
    if connection.leads_allowed:
        subscribe_to_leads(connection)
    connection.save(ignore_permissions=True)
    if not connection.ads_allowed:
        remove_encrypted_password(CONNECTION, project, "user_access_token")
    return connection


def subscribe_to_leads(connection):
    """Ask Meta to send this Page's new leads to the hub (the app's `leadgen` webhook).
    A refusal is kept on the connection, not raised: posting works without it."""
    _app_id, secret = app()
    try:
        GraphClient(connection.page_token(), secret).post(
            f"{connection.facebook_page_id}/subscribed_apps",
            subscribed_fields="leadgen",
        )
    except MetaError as e:
        connection.leads_error = _(
            "Meta didn't let the hub receive this Page's leads: {0}"
        ).format(e.user_message)
        return
    connection.leads_error = None


def require_page_not_connected_elsewhere(project: str, page_id: str):
    """One Page, one project: the report adds up a client's connections, so a Page on two
    projects is counted twice, and its posts could go out from either."""
    other = frappe.db.get_value(
        CONNECTION,
        {"facebook_page_id": page_id, "name": ["!=", project]},
        "project",
    )
    if other:
        title = frappe.db.get_value("Project", other, "project_name") or other
        frappe.throw(
            _(
                "This Page is already connected on the project {0}. Use that project, or disconnect it there first."
            ).format(title)
        )


def list_ad_accounts(project: str) -> list[dict]:
    """The ad accounts the connecting person can use, with currency and status in words."""
    connection = frappe.get_doc(CONNECTION, project)
    token = connection.user_token()
    if not (connection.ads_allowed and token):
        frappe.throw(_("Reconnect Meta to allow ads."))
    _app_id, secret = app()
    data = GraphClient(token, secret).get(
        "me/adaccounts",
        fields="id,name,currency,account_status,business{name}",
        limit=100,
    )
    return [
        {
            "id": a["id"],
            "name": a.get("name") or a["id"],
            "currency": a.get("currency"),
            "status": _(ACCOUNT_STATUS.get(a.get("account_status"), "Not available")),
            "usable": a.get("account_status") == 1,
            "business": (a.get("business") or {}).get("name"),
        }
        for a in data.get("data", [])
    ]


def select_ad_account(project: str, account_id: str):
    """Keep the client's ad account (and its currency) on the connection."""
    account = next(
        (a for a in list_ad_accounts(project) if a["id"] == account_id), None
    )
    if not account:
        frappe.throw(_("That isn't an ad account you can use. Pick another."))
    connection = frappe.get_doc(CONNECTION, project)
    connection.update(
        {
            "ad_account_id": account["id"],
            "ad_account_name": account["name"],
            "ad_account_currency": account["currency"],
            "ad_account_status": account["status"],
        }
    )
    connection.save(ignore_permissions=True)
    return connection


def check_app() -> dict:
    """Ask Meta whether the saved App ID and secret work (the Settings page's test)."""
    app_id, secret = app()
    try:
        GraphClient().get(
            "oauth/access_token",
            client_id=app_id,
            client_secret=secret,
            grant_type="client_credentials",
        )
    except MetaError as e:
        return {"ok": False, "message": e.user_message}
    return {"ok": True, "message": _("Meta accepted the App ID and secret.")}
