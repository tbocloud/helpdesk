import frappe

SETTINGS = "HD Chatwoot Settings"
# the Chatwoot connection's tokens and webhook secrets (Password fields, kept in __Auth)
SECRETS = (
    "api_access_token",
    "bot_access_token",
    "webhook_secret",
    "bot_webhook_secret",
    "platform_api_token",
)
# the other fields that left the settings with Chatwoot
VALUES = (
    "base_url",
    "account_id",
    "handoff_team_id",
    "sso_enabled",
    "sso_create_users",
    "sso_default_role",
    "sso_managers_as_admins",
    "history_status",
    "history_started_at",
    "history_finished_at",
    "history_report",
)


def execute():
    """Phase 36.6b: Chatwoot is switched off and its fields left HD Chatwoot Settings. Their
    stored values go too: the tokens and secrets are of no use any more and must not stay on the
    server, and the rest would stay in tabSingles for good."""
    frappe.db.delete("__Auth", {"doctype": SETTINGS, "fieldname": ("in", SECRETS)})
    frappe.db.delete(
        "Singles", {"doctype": SETTINGS, "field": ("in", SECRETS + VALUES)}
    )
    frappe.clear_document_cache(SETTINGS, SETTINGS)
