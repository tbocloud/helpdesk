import frappe
from frappe import _
from frappe.core.doctype.user_invitation.user_invitation import UserInvitation

from helpdesk.divisions import division_company

# what a division admin's or an HR Manager's invite may give: an agent, nothing more
AGENT_INVITE_ROLES = {"Agent"}


class HelpdeskUserInvitation(UserInvitation):
    def _get_email_title(self):
        # Use the company they are invited to, else the org's brand name (set during
        # onboarding), in the invitation subject — "You've been invited to join
        # <company> on Helpdesk" — falling back to the framework app title when it isn't set. The override class
        # is registered site-wide, so invitations from other apps (ERPNext,
        # etc.) must keep their own app title.
        if self.app_name != "helpdesk":
            return super()._get_email_title()
        company = division_company(self.division) or frappe.db.get_single_value(
            "HD Settings", "brand_name"
        )
        if not company:
            return super()._get_email_title()
        return _("{0} on {1}").format(company, super()._get_email_title())

    def _validate_roles(self):
        # a division admin holds no inviting role of their own: their invite was checked
        # by helpdesk.api.divisions.invite_to_division and may only make an agent
        if self.flags.division_invite and self.division:
            if {r.role for r in self.roles} != AGENT_INVITE_ROLES:
                frappe.throw(_("A company's invite makes an agent only."))
            return
        # an HR Manager neither: helpdesk.api.employee_onboarding.invite checked theirs
        if self.flags.onboarding_invite:
            if {r.role for r in self.roles} != AGENT_INVITE_ROLES:
                frappe.throw(_("An HR invite makes an agent only."))
            return
        super()._validate_roles()
