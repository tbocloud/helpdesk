"""A small REST client for the TBO CRM site, using the key and secret in HD CRM Settings."""

import json
import re
from http.cookiejar import DefaultCookiePolicy
from urllib.parse import quote, urlparse

import frappe
import requests
from frappe import _

TIMEOUT = 20

# one connection pool for the worker: each call reuses the ERP site's open connection
# instead of a new TLS handshake (about 0.3 s a call). It keeps no cookies, so nothing
# one person's call gets back is sent with another's; the key goes with each request.
POOL = requests.Session()
POOL.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))


# an ERP site on this machine (the local fake ERP) may answer over plain http
LOCAL_HOSTS = ("localhost", "127.0.0.1")


def read_secret(doc, fieldname: str = "api_secret") -> str | None:
    """`doc`'s saved secret, or None. One this site can't decrypt (its encryption key
    changed) reads as missing: Frappe queues "Failed to decrypt key …" for a toast even
    when told not to raise, and the page showed it with its HTML."""
    queued = len(frappe.local.message_log)
    secret = doc.get_password(fieldname, raise_exception=False)
    del frappe.local.message_log[queued:]
    return secret


def check_secret_destination(doc, secret_field: str = "api_secret"):
    """Where a saved API secret is sent (`doc.site_url`): over https only (http for a site
    on this machine), and a new address needs the secret typed in again. Agent Managers
    may edit the CRM settings; without this, one could point a saved secret, likely an
    ERP admin's, at a server of their own and press Test connection."""
    url = doc.site_url or ""
    if url:
        parts = urlparse(url)
        host = parts.hostname or ""
        local = host in LOCAL_HOSTS or host.endswith(".localhost")
        if parts.scheme != "https" and not (parts.scheme == "http" and local):
            frappe.throw(_("The ERP site's address must start with https://."))
    if doc.is_new():
        return
    before = doc.get_doc_before_save()
    moved = before and before.site_url and url and before.site_url != url
    typed = doc.get(secret_field) and set(doc.get(secret_field)) != {"*"}
    if moved and not typed and doc.get_password(secret_field, raise_exception=False):
        frappe.throw(
            _(
                "Type the API secret again for {0}: a saved secret is only sent to the address it was given for."
            ).format(url)
        )


class CRMError(Exception):
    """The CRM site is unreachable, refused the key, or rejected a request.

    `status` is the HTTP status (None when the site couldn't be reached), `detail`
    the site's error (its message, else the exception), so callers can tell the cases
    apart, and `user_message` only the message the site meant for people, never a
    traceback."""

    def __init__(
        self,
        message: str,
        status: int | None = None,
        detail: str = "",
        user_message: str = "",
    ):
        super().__init__(message)
        self.status = status
        self.detail = detail
        self.user_message = user_message


class CRMPermissionError(CRMError):
    """The CRM site's API user may not read or change this (HTTP 403)."""


# the ERPNext roles that give a user sales (CRM) access on the CRM site
SALES_ROLES = ("Sales User", "Sales Manager")


class CRMClient:
    def __init__(self, site_url: str, api_key: str, api_secret: str):
        self.base = site_url.rstrip("/")
        self.headers = {
            "Authorization": f"token {api_key}:{api_secret}",
            "Accept": "application/json",
        }

    @classmethod
    def from_settings(cls, settings=None) -> "CRMClient":
        """From the saved settings, or from `settings` while it is being saved: a newly
        typed secret is still plain text there, and get_password reads it or the stored one."""
        settings = settings or frappe.get_single("HD CRM Settings")
        secret = read_secret(settings)
        if not (settings.site_url and settings.api_key and secret):
            raise CRMError(_("Add the CRM site URL, API key and API secret first."))
        return cls(settings.site_url, settings.api_key, secret)

    def send(self, method: str, path: str, **kwargs):
        try:
            return POOL.request(
                method,
                f"{self.base}{path}",
                headers=self.headers,
                timeout=TIMEOUT,
                **kwargs,
            )
        except requests.RequestException as e:
            raise CRMError(_("Couldn't reach the CRM site: {0}").format(str(e))) from e

    def request(self, method: str, path: str, **kwargs):
        """The JSON answer, or None when the record doesn't exist (404)."""
        response = self.send(method, path, **kwargs)
        if response.status_code == 404:
            return None
        if response.status_code in (401, 403):
            error = CRMPermissionError if response.status_code == 403 else CRMError
            raise error(
                _("The CRM site refused the API key ({0}).").format(
                    response.status_code
                ),
                response.status_code,
                error_text(response),
            )
        if not response.ok:
            detail = error_text(response)
            raise CRMError(
                _("The CRM site answered {0}: {1}").format(
                    response.status_code, detail
                ),
                response.status_code,
                detail,
            )
        return response.json() if response.content else {}

    def call(self, method: str, post: bool = False, **params):
        """A whitelisted method on the CRM site; returns its `message`. Unlike
        `request`, a 404 raises too: for a method it means the record wasn't found
        or the method isn't there."""
        path = f"/api/method/{method}"
        response = (
            self.send("POST", path, json=params)
            if post
            else self.send("GET", path, params=params)
        )
        if not response.ok:
            detail = error_text(response)
            raise CRMError(
                _("The CRM site answered {0}: {1}").format(
                    response.status_code, detail
                ),
                response.status_code,
                detail,
                error_text(response, messages_only=True),
            )
        try:
            body = response.json() if response.content else {}
        except ValueError:
            body = None
        if not isinstance(body, dict):
            # e.g. a proxy's HTML page in front of the site
            raise CRMError(
                _("The CRM site didn't answer as expected ({0}).").format(
                    response.status_code
                ),
                response.status_code,
            )
        return body.get("message")

    def download(self, method: str, **params) -> tuple[bytes, str]:
        """A whitelisted method on the CRM site that answers with a file (e.g. a call's
        recording): (its bytes, its content type). Fails like `call`."""
        response = self.send("GET", f"/api/method/{method}", params=params)
        if not response.ok:
            detail = error_text(response)
            raise CRMError(
                _("The CRM site answered {0}: {1}").format(
                    response.status_code, detail
                ),
                response.status_code,
                detail,
                error_text(response, messages_only=True),
            )
        content_type = response.headers.get("Content-Type") or ""
        return response.content, content_type.split(";")[0].strip()

    def logged_user(self) -> str:
        """Who the key belongs to on the CRM site; proves the connection works."""
        data = self.request("GET", "/api/method/frappe.auth.get_logged_user") or {}
        return data.get("message") or ""

    def get_user(self, email: str) -> dict | None:
        data = self.request("GET", f"/api/resource/User/{quote(email)}")
        return (data or {}).get("data")

    def create_user(self, email: str, full_name: str, send_welcome_email: bool) -> dict:
        first, _sep, last = (full_name or email.split("@")[0]).partition(" ")
        data = self.request(
            "POST",
            "/api/resource/User",
            json={
                "email": email,
                "first_name": first,
                "last_name": last or None,
                "enabled": 1,
                "user_type": "System User",
                "send_welcome_email": 1 if send_welcome_email else 0,
            },
        )
        return (data or {}).get("data") or {}

    def enable_user(self, email: str):
        self.request("PUT", f"/api/resource/User/{quote(email)}", json={"enabled": 1})

    def disable_user(self, email: str):
        self.request("PUT", f"/api/resource/User/{quote(email)}", json={"enabled": 0})

    def crm_users(self) -> list[dict]:
        """Enabled desk users with an ERPNext sales role (Sales User or Sales Manager)
        on the CRM site. Read from User itself, so it works with or without Frappe CRM
        installed there."""
        rows = self.get_list(
            "User",
            ["name", "full_name", "first_name", "last_name"],
            [
                ["Has Role", "role", "in", list(SALES_ROLES)],
                ["enabled", "=", 1],
                ["user_type", "=", "System User"],
            ],
        )
        # a user with both roles comes back twice
        users = {}
        for u in rows:
            if u.get("name") and u["name"] != "Administrator":
                users[u["name"]] = {
                    "email": u["name"],
                    "full_name": u.get("full_name")
                    or " ".join(
                        n for n in (u.get("first_name"), u.get("last_name")) if n
                    ),
                }
        return list(users.values())

    def has_doctype(self, doctype: str) -> bool:
        """Whether the CRM site has `doctype`, e.g. CRM Organization only while Frappe
        CRM is installed there."""
        return self.get_doc("DocType", doctype) is not None

    def organizations(self) -> list[dict]:
        data = self.request(
            "GET",
            f"/api/resource/{quote('CRM Organization')}",
            params={
                "fields": json.dumps(["name", "organization_name", "website"]),
                "limit_page_length": 0,
            },
        )
        return (data or {}).get("data") or []

    def erp_customers(self, strict: bool = False) -> list[dict]:
        """ERPNext Customers on the CRM site, shaped like organizations; none without
        ERPNext. With `strict`, a failed read raises instead: when they are the only
        customers there, an empty list would wrongly say every customer is missing."""
        try:
            customers = self.customers()
        except CRMError:
            if strict:
                raise
            # no ERPNext on the CRM site (or no access to it): nothing to add
            return []
        return [
            {
                "name": c.get("name"),
                "organization_name": c.get("customer_name") or c.get("name"),
                "website": c.get("website"),
            }
            for c in customers
        ]

    def customers(self) -> list[dict]:
        """Enabled ERPNext Customers; raises CRMError when the site can't list them."""
        return self.get_list(
            "Customer",
            ["name", "customer_name", "website"],
            [["disabled", "=", 0]],
        )

    def customer_account_managers(self) -> list[dict]:
        """Enabled ERPNext Customers that have an Account Manager (a user on the CRM
        site); raises CRMError when the site can't list them (no ERPNext there)."""
        return self.get_list(
            "Customer",
            ["name", "customer_name", "account_manager"],
            [["disabled", "=", 0], ["account_manager", "is", "set"]],
        )

    def create_organization(self, name: str, website: str | None = None) -> dict:
        data = self.request(
            "POST",
            f"/api/resource/{quote('CRM Organization')}",
            json={"organization_name": name, "website": website or None},
        )
        return (data or {}).get("data") or {}

    def add_role(self, email: str, role: str):
        """Give an existing user an ERPNext sales role on the CRM site. Added as one
        Has Role row through frappe.client.insert, which appends it to the User and
        saves it, so the user's other roles stay. A Role Profile on the User puts its
        own roles back on save, so the saved User is checked for the role."""
        data = self.request(
            "POST",
            "/api/method/frappe.client.insert",
            json={
                "doc": {
                    "doctype": "Has Role",
                    "parenttype": "User",
                    "parent": email,
                    "parentfield": "roles",
                    "role": role,
                }
            },
        )
        user = (data or {}).get("message") or {}
        if role not in {row.get("role") for row in user.get("roles") or []}:
            raise CRMError(
                _(
                    "The CRM site didn't keep the {0} role; the user's Role Profile may leave it out."
                ).format(role)
            )

    def remove_role(self, email: str, user: dict, role: str):
        """Take `role` off `user` (as `get_user` read it), keeping their other roles. A Role
        Profile on the User puts its own roles back on save, so the saved User is checked."""
        roles = [
            {"role": row.get("role")}
            for row in user.get("roles") or []
            if row.get("role") != role
        ]
        data = self.request(
            "PUT", f"/api/resource/User/{quote(email)}", json={"roles": roles}
        )
        saved = (data or {}).get("data") or {}
        if role in {row.get("role") for row in saved.get("roles") or []}:
            raise CRMError(
                _(
                    "The CRM site kept the {0} role; the user's Role Profile may give it."
                ).format(role)
            )

    def add_company_permission(self, email: str, company: str):
        """Let `email` see `company`'s records on the site: a User Permission on Company
        (docs/companies.md). With such permissions Frappe shows a user only the records of
        their companies; one already there isn't added again."""
        have = self.get_list(
            "User Permission",
            ["name"],
            [
                ["user", "=", email],
                ["allow", "=", "Company"],
                ["for_value", "=", company],
            ],
        )
        if have:
            return
        self.request(
            "POST",
            f"/api/resource/{quote('User Permission')}",
            json={
                "user": email,
                "allow": "Company",
                "for_value": company,
                "apply_to_all_doctypes": 1,
            },
        )

    def remove_company_permission(self, email: str, company: str):
        """Take back `add_company_permission`: every User Permission of `email` on
        `company`."""
        for row in self.get_list(
            "User Permission",
            ["name"],
            [
                ["user", "=", email],
                ["allow", "=", "Company"],
                ["for_value", "=", company],
            ],
        ):
            self.request(
                "DELETE",
                f"/api/resource/{quote('User Permission')}/{quote(row['name'])}",
            )

    # --- ERPNext on the CRM site, for invoicing (docs/timesheet-invoicing.md) ---

    def get_list(self, doctype: str, fields: list[str], filters=None) -> list[dict]:
        data = self.request(
            "GET",
            f"/api/resource/{quote(doctype)}",
            params={
                "fields": json.dumps(fields),
                "filters": json.dumps(filters or []),
                "limit_page_length": 0,
            },
        )
        return (data or {}).get("data") or []

    def get_page(
        self,
        doctype: str,
        fields: list[str],
        filters=None,
        order_by: str = "modified asc, name asc",
        start: int = 0,
        page_length: int = 500,
    ) -> list[dict]:
        """One page of a list, in a fixed order, for reading a long list in parts. Unlike
        `get_list`, a 404 raises: an empty page would read as "no records", and a sync
        would then drop every copy it holds."""
        data = self.request(
            "GET",
            f"/api/resource/{quote(doctype)}",
            params={
                "fields": json.dumps(fields),
                "filters": json.dumps(filters or []),
                "order_by": order_by,
                "limit_start": start,
                "limit_page_length": page_length,
            },
        )
        if data is None:
            raise CRMError(
                _("The CRM site has no {0}, or its API user may not read it.").format(
                    doctype
                ),
                404,
            )
        return data.get("data") or []

    def doctype_fields(self, doctype: str) -> list[dict]:
        """The fields of `doctype` on the CRM site, its custom fields included:
        [{fieldname, label, fieldtype, options}]. Empty when the site has no such doctype."""
        data = self.request(
            "GET",
            "/api/method/frappe.desk.form.load.getdoctype",
            params={"doctype": doctype},
        )
        docs = (data or {}).get("docs") or []
        meta = next((d for d in docs if d.get("name") == doctype), None)
        return [
            {k: f.get(k) for k in ("fieldname", "label", "fieldtype", "options")}
            for f in (meta or {}).get("fields") or []
            if f.get("fieldname")
        ]

    def get_doc(self, doctype: str, name: str) -> dict | None:
        """The document, or None when it doesn't exist (404)."""
        data = self.request("GET", f"/api/resource/{quote(doctype)}/{quote(name)}")
        return None if data is None else data.get("data")

    def companies(self) -> list[dict]:
        return self.get_list("Company", ["name", "abbr", "country", "default_currency"])

    def service_items(self) -> list[dict]:
        """Enabled sales items that aren't stocked: what support hours are billed as."""
        return self.get_list(
            "Item",
            ["name", "item_name"],
            [
                ["disabled", "=", 0],
                ["is_sales_item", "=", 1],
                ["is_stock_item", "=", 0],
            ],
        )

    def taxes_templates(self, company: str) -> list[dict]:
        return self.get_list(
            "Sales Taxes and Charges Template",
            ["name", "title"],
            [["company", "=", company], ["disabled", "=", 0]],
        )

    def income_accounts(self, company: str) -> list[dict]:
        return self.get_list(
            "Account",
            ["name", "account_name"],
            [
                ["company", "=", company],
                ["root_type", "=", "Income"],
                ["is_group", "=", 0],
                ["disabled", "=", 0],
            ],
        )

    def cost_centers(self, company: str) -> list[dict]:
        return self.get_list(
            "Cost Center",
            ["name", "cost_center_name"],
            [["company", "=", company], ["is_group", "=", 0], ["disabled", "=", 0]],
        )

    def template_taxes(self, template: str) -> list[dict]:
        """The tax rows of a Sales Taxes and Charges Template, ready for an invoice."""
        data = self.request(
            "GET",
            "/api/method/erpnext.controllers.accounts_controller.get_taxes_and_charges",
            params={
                "master_doctype": "Sales Taxes and Charges Template",
                "master_name": template,
            },
        )
        return (data or {}).get("message") or []

    def create_sales_invoice(self, invoice: dict) -> dict:
        """Insert a draft Sales Invoice; it is never submitted from the hub."""
        data = self.request(
            "POST",
            f"/api/resource/{quote('Sales Invoice')}",
            json={**invoice, "docstatus": 0},
        )
        created = (data or {}).get("data") or {}
        if not created.get("name"):
            raise CRMError(_("The CRM site didn't return the new invoice."))
        return created

    def delete_sales_invoice(self, name: str):
        self.request("DELETE", f"/api/resource/{quote('Sales Invoice')}/{quote(name)}")

    def sales_invoices(self, names: list[str]) -> list[dict]:
        return self.get_list(
            "Sales Invoice",
            ["name", "docstatus", "status", "grand_total", "outstanding_amount"],
            [["name", "in", names]],
        )

    # --- ERPNext on the CRM site, for holidays and leave (read only) ---

    def holiday_lists(self) -> list[dict]:
        return self.get_list("Holiday List", ["name", "from_date", "to_date"])

    def company_holiday_lists(self) -> list[dict]:
        """Each company with its default holiday list."""
        return self.get_list("Company", ["name", "default_holiday_list"])

    def holidays(self, holiday_list: str) -> list[dict]:
        """The rows of a Holiday List: holiday_date, description, weekly_off."""
        doc = self.get_doc("Holiday List", holiday_list)
        if doc is None:
            raise CRMError(
                _("There's no holiday list {0} on the CRM site.").format(holiday_list)
            )
        return doc.get("holidays") or []

    def approved_leave(self, start, end) -> list[dict]:
        """Approved, submitted Leave Applications overlapping `start` to `end`."""
        return self.get_list(
            "Leave Application",
            [
                "name",
                "employee",
                "employee_name",
                "from_date",
                "to_date",
                "half_day",
                "half_day_date",
                "leave_type",
            ],
            [
                ["status", "=", "Approved"],
                ["docstatus", "=", 1],
                ["to_date", ">=", str(start)],
                ["from_date", "<=", str(end)],
            ],
        )

    def employees(self, names: list[str]) -> list[dict]:
        return self.get_list(
            "Employee",
            ["name", "user_id", "company_email", "prefered_email"],
            [["name", "in", names]],
        )

    def employee_statuses(self) -> list[dict]:
        """Every Employee with its status and the emails it is matched by."""
        return self.get_list(
            "Employee",
            ["name", "status", "user_id", "company_email", "prefered_email"],
        )


def plain_message(message: str) -> str:
    """An ERP message as plain text: its line breaks (ERPNext lists rows with <br>) become "; "
    rather than vanishing, so "row 2<br>2026-11-18 in row 3" doesn't read "row 22026-11-18"."""
    text = re.sub(r":\s*<br\s*/?>", ": ", message or "", flags=re.I)
    text = re.sub(r"(\s*<br\s*/?>\s*)+", "; ", text, flags=re.I)
    return frappe.utils.strip_html(text).strip("; ")[:200]


def error_text(response, messages_only: bool = False) -> str:
    """The CRM site's error: its message, else (unless `messages_only`) the exception
    or the start of the body."""
    try:
        body = response.json()
    except ValueError:
        return "" if messages_only else response.text[:200]
    if not isinstance(body, dict):
        return "" if messages_only else str(body)[:200]
    messages = body.get("_server_messages")
    if messages:
        try:
            first = json.loads(json.loads(messages)[0])
            return plain_message(first.get("message", ""))
        except (ValueError, TypeError, IndexError, AttributeError):
            pass
    if messages_only:
        message = body.get("message")
        return message[:200] if isinstance(message, str) else ""
    # a bare {"exc_type": "SessionStopped"} is the site in maintenance mode (an update)
    return str(
        body.get("exception") or body.get("message") or body.get("exc_type") or ""
    )[:200]
