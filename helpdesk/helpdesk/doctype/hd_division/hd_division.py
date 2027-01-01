# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import re

import frappe
import pytz
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from helpdesk.company_roles import (
    ROLE,
    derived_role,
    erp_sales_role,
    make_presets,
    opens_leads,
    role_erp_roles,
    role_permissions,
    sync_job_roles,
    tell_access_changed,
)
from helpdesk.divisions import (
    DIVISION,
    DIVISION_ADMIN,
    DIVISION_SALES_USER,
    EMPLOYEE,
    ERP_SALES_ROLES,
    MEMBER,
)
from helpdesk.integrations.crm.client import CRMClient, CRMError

CODE = re.compile(r"^[A-Z0-9]{2,10}$")


class HDDivision(Document):
    """One company (a country): its profile, its Company on the ERP site and its members
    (docs/companies.md)."""

    def validate(self):
        self.validate_code()
        self.validate_erp_company()
        self.validate_time_zone()
        self.add_division_admin()
        self.validate_members()
        self.sync_member_roles()

    def after_insert(self):
        self.add_preset_roles()

    def on_trash(self):
        self.delete_roles()

    def after_delete(self):
        self.take_back_job_roles()

    def on_update(self):
        self.recount_leads()
        self.share_time_zone_and_language()
        self.sync_job_roles()
        self.tell_moved_members()

    def validate_code(self):
        self.division_code = (self.division_code or "").strip().upper()
        if not CODE.match(self.division_code):
            frappe.throw(
                _("The company code is 2 to 10 capital letters or digits, e.g. IND.")
            )

    def validate_erp_company(self):
        self.erp_company = (self.erp_company or "").strip()
        if not self.exchange_rate or self.exchange_rate <= 0:
            self.exchange_rate = 1

    def validate_time_zone(self):
        self.time_zone = (self.time_zone or "").strip()
        if self.time_zone and self.time_zone not in pytz.all_timezones_set:
            frappe.throw(
                _("{0} isn't a time zone. Pick one such as Asia/Kolkata.").format(
                    self.time_zone
                )
            )

    def add_division_admin(self):
        if self.division_admin and not any(
            m.user == self.division_admin for m in self.members
        ):
            self.append(
                "members", {"user": self.division_admin, "role": DIVISION_ADMIN}
            )

    def validate_members(self):
        seen = set()
        for member in self.members:
            if member.user in seen:
                frappe.throw(
                    _("{0} is listed twice. Keep one row with their role.").format(
                        frappe.utils.get_fullname(member.user)
                    )
                )
            seen.add(member.user)

    def add_preset_roles(self):
        """A new company gets the ready-made roles; its first members the one of their
        role (written to the rows saved already)."""
        presets = make_presets(self.name)
        for member in self.members:
            member.company_role = presets.get(member.role) or presets[EMPLOYEE]
            member.db_set("company_role", member.company_role, update_modified=False)

    def delete_roles(self):
        """Its roles go with it (before Frappe's link check, which they would fail; the
        delete is undone if anything else still links to the company)."""
        for name in frappe.get_all(ROLE, {"division": self.name}, pluck="name"):
            role = frappe.get_doc(ROLE, name)
            role.flags.with_company = True
            role.delete(ignore_permissions=True, force=True)

    def sync_job_roles(self):
        """Its members, and whoever it just lost, hold the job roles their company roles
        give (`company_roles.sync_job_roles`)."""
        before = self.get_doc_before_save()
        users = {m.user for m in self.members}
        users |= {m.user for m in (before.members if before else [])}
        sync_job_roles(users)

    def tell_moved_members(self):
        """Whoever joined, left or got another role sees it at once."""
        before = self.get_doc_before_save()
        old = {m.user: m.company_role for m in (before.members if before else [])}
        new = {m.user: m.company_role for m in self.members}
        tell_access_changed(
            u for u in old.keys() | new.keys() if old.get(u) != new.get(u)
        )

    def take_back_job_roles(self):
        sync_job_roles({m.user for m in self.members})

    def sync_member_roles(self):
        """Each member's company role decides their place in the company rules
        (`role`); a row given only a rule (an invite, an older caller) gets the ready-made
        role of it. A new company does this after it is made (`add_preset_roles`)."""
        if self.is_new():
            return
        presets = make_presets(self.name)
        for member in self.members:
            if not member.company_role:
                member.company_role = presets.get(member.role) or presets[EMPLOYEE]
            role = frappe.get_cached_doc(ROLE, member.company_role)
            if role.division != self.name:
                frappe.throw(
                    _("{0} is a role of another company.").format(role.role_name)
                )
            member.role = derived_role(
                role_permissions(role.name), role.is_super_admin, role.preset
            )

    @staticmethod
    def erp_role_of(member) -> str | None:
        """The sales role on the ERP site a member's company role calls for."""
        if member.get("company_role"):
            return erp_sales_role(role_permissions(member.company_role))
        return ERP_SALES_ROLES.get(member.role)

    @staticmethod
    def erp_roles_of(member) -> set[str]:
        """The other roles on the ERP site a member's company role gives (an Accountant's
        Accounts Manager and Accounts User)."""
        return set(role_erp_roles(member.get("company_role")))

    @staticmethod
    def keeps_sales_manager(member) -> bool:
        """Whether a Sales Manager role they were given on the ERP site stays: their company
        role says nothing about whose leads they see (a Sales Head, say)."""
        return bool(member.get("company_role")) and not opens_leads(
            role_permissions(member.company_role)
        )

    def recount_leads(self):
        """The lead copy's money is at each company's rate: count it again when this
        company's rate or ERP company changes."""
        from helpdesk.crm_dashboard.sync import recompute_all

        before = self.get_doc_before_save()
        if before and (
            before.exchange_rate != self.exchange_rate
            or before.erp_company != self.erp_company
        ):
            recompute_all()

    def share_time_zone_and_language(self):
        """Members take the company's time zone and language, which the hub shows their
        times and words in, unless they chose their own: only an empty one, the site's
        default (new users get it) or the company's old value follows it. Someone in several
        companies may follow whichever was saved last: their own choice keeps one."""
        users = [m.user for m in self.members]
        if not users:
            return
        before = self.get_doc_before_save()
        user = frappe.qb.DocType("User")
        defaults = {
            "time_zone": frappe.utils.get_system_timezone(),
            # blank there means English
            "language": frappe.db.get_single_value("System Settings", "language")
            or "en",
        }
        changed = False
        for field, default in defaults.items():
            value = self.get(field)
            if not value:
                continue
            unchosen = {v for v in (default, before and before.get(field)) if v}
            follows = user[field].isnull() | (user[field] == "")
            if unchosen - {value}:
                follows |= user[field].isin(list(unchosen - {value}))
            who = (
                frappe.qb.from_(user)
                .select(user.name)
                .where(user.name.isin(users) & follows)
            ).run(pluck=True)
            if who:
                frappe.qb.update(user).set(user[field], value).where(
                    user.name.isin(who)
                ).run()
                changed = True
        if changed:
            for name in users:
                frappe.clear_cache(user=name)

    def update_rate_from_erp(self, client=None) -> str | None:
        """Set the rate to the reporting currency to the ERP site's for today (ERPNext's
        get_exchange_rate: its Currency Exchange records, else its rate service), and
        count the lead copy again when it changed. Returns why it couldn't be done."""
        from helpdesk.crm_dashboard.sync import recompute_all
        from helpdesk.division_overview import reporting_currency

        to = reporting_currency()
        if not (to and self.currency):
            return None
        rate = 1.0
        if self.currency != to:
            try:
                client = client or CRMClient.from_settings()
                rate = flt(
                    client.call(
                        "erpnext.setup.utils.get_exchange_rate",
                        from_currency=self.currency,
                        to_currency=to,
                    )
                )
            except CRMError as e:
                return _("{0}'s rate couldn't be read from the ERP site: {1}").format(
                    self.division_name, e.user_message or str(e)
                )
            if rate <= 0:
                return _(
                    "The ERP site has no rate from {0} to {1}. Add a Currency Exchange there, or type the rate."
                ).format(self.currency, to)
        if abs(rate - flt(self.exchange_rate)) > 1e-9:
            self.db_set("exchange_rate", rate)
            recompute_all()
        return None

    def add_member(self, user: str, role: str) -> bool:
        """Put `user` in the division with `role`, a company rule or one of its company
        roles, in memory; False when they are in it already (their role there stays). The
        caller saves."""
        if any(m.user == user for m in self.members):
            return False
        if frappe.db.get_value(ROLE, role, "division") == self.name:
            self.append(
                "members", {"user": user, "role": EMPLOYEE, "company_role": role}
            )
        else:
            self.append("members", {"user": user, "role": role})
        return True

    def apply_erp_roles(self, users: list[str] | None = None) -> list[str]:
        """Give the members among `users` (every member when None) access to this company
        on the ERP site: a User Permission for its Company, so they see its records only,
        and for a Division Admin or Division Sales User their sales role, whose lead rules
        then decide which of its leads they see. Returns what couldn't be done, one line per
        person (members without a sales role and without a user there are skipped quietly:
        they may not use the ERP); nothing is undone."""
        targets = {
            m.user: (self.erp_role_of(m), self.erp_roles_of(m))
            for m in self.members
            if users is None or m.user in users
        }
        keep_manager = {m.user for m in self.members if self.keeps_sales_manager(m)}
        if not (self.erp_company and targets):
            return []
        try:
            client = CRMClient.from_settings()
        except CRMError as e:
            return [str(e)]
        problems = []
        for user, (role, others) in targets.items():
            try:
                problem = self.apply_erp_access(
                    client, user, role, user in keep_manager, others
                )
            except CRMError as e:
                problem = _("{0}: {1}").format(
                    frappe.utils.get_fullname(user), e.user_message or str(e)
                )
            if problem:
                problems.append(problem)
        return problems

    def apply_erp_access(
        self,
        client,
        user: str,
        erp_role: str | None,
        keep_manager: bool = False,
        others: set[str] | None = None,
    ) -> str | None:
        """Give `user` this company on the ERP site and `erp_role` there (their company
        role's), and the `others` their company role gives there. A Sales User also loses
        Sales Manager there, which would show them every lead, unless `keep_manager`
        (`keeps_sales_manager`)."""
        name = frappe.utils.get_fullname(user)
        erp_user = client.get_user(user)
        if not erp_user or not erp_user.get("enabled"):
            if not (erp_role or others):
                return None
            return _(
                "{0} has no enabled user on the ERP site. Add them there first."
            ).format(name)
        client.add_company_permission(user, self.erp_company)
        have = {row.get("role") for row in erp_user.get("roles") or []}
        # one Has Role row each, so the roles read above stay right for what follows
        for role in sorted((others or set()) - have):
            client.add_role(user, role)
        if not erp_role:
            return None
        manager = ERP_SALES_ROLES[DIVISION_ADMIN]
        sales_user = ERP_SALES_ROLES[DIVISION_SALES_USER]
        # removed first: the removal writes back the roles read above
        if erp_role == sales_user and manager in have and not keep_manager:
            client.remove_role(user, erp_user, manager)
        if erp_role not in have:
            client.add_role(user, erp_role)
        if erp_role == sales_user and "System Manager" in have:
            return _(
                "{0} is a System Manager on the ERP site, so they still see every lead of the company there."
            ).format(name)
        return None

    def revoke_erp_access(
        self,
        lost: dict[str, str | None],
        company: str | None = None,
        lost_others: dict[str, set[str]] | None = None,
    ) -> list[str]:
        """Take back on the ERP site what `apply_erp_roles` gave the people in `lost`
        ({user: the ERP sales role they lost, or None}), as things stand now (after the save, or
        after this company was deleted): the User Permission on `company` (this company's
        ERP company by default; its old one when it changed) of whoever is no longer in a
        company on it, and the sales role of the role they lost unless another company
        role still calls for it. With no company left both sales roles go: without a User
        Permission on Company the site would show them every company's records.
        `lost_others`: {user: the other ERP roles (`erp_roles_of`) of the role they lost},
        each taken back unless a company role they still have gives it. Returns what
        couldn't be done, one line per person; nothing is undone."""
        company = company or self.erp_company
        lost_others = {u: r for u, r in (lost_others or {}).items() if r}
        if not (company and (lost or lost_others)):
            return []
        try:
            client = CRMClient.from_settings()
        except CRMError as e:
            return [str(e)]
        users = list(set(lost) | set(lost_others))
        held = self.erp_memberships(users)
        held_others = self.erp_other_memberships(users)
        problems = []
        for user in users:
            try:
                self.revoke_user_erp_access(
                    client,
                    user,
                    company,
                    lost.get(user),
                    held.get(user, {}),
                    lost_others.get(user, set()) - held_others.get(user, set()),
                )
            except CRMError as e:
                problems.append(
                    _("{0}: {1}").format(
                        frappe.utils.get_fullname(user), e.user_message or str(e)
                    )
                )
        return problems

    @staticmethod
    def revoke_user_erp_access(
        client,
        user: str,
        company: str,
        lost: str | None,
        held: dict[str, str],
        others: set[str] | None = None,
    ):
        """`held`: {ERP company: ERP sales role or None} of the companies `user` is still
        in; `others`: the other ERP roles to take back."""
        if company not in held:
            client.remove_company_permission(user, company)
        if not held:
            drop = set(ERP_SALES_ROLES.values())
        elif lost:
            drop = {lost} - set(held.values())
        else:
            drop = set()
        drop |= others or set()
        for role in sorted(drop):
            # read each time: a removal writes back the roles it read
            erp_user = client.get_user(user)
            if not erp_user:
                return
            if role in {row.get("role") for row in erp_user.get("roles") or []}:
                client.remove_role(user, erp_user, role)

    @staticmethod
    def erp_memberships(users: list[str]) -> dict[str, dict[str, str]]:
        """{user: {ERP company: ERP sales role or None}} of the companies with an ERP
        company `users` are in."""
        held: dict[str, dict[str, str]] = {}
        for row in HDDivision.erp_member_rows(users):
            held.setdefault(row.user, {})[row.erp_company] = HDDivision.erp_role_of(row)
        return held

    @staticmethod
    def erp_other_memberships(users: list[str]) -> dict[str, set[str]]:
        """{user: the other ERP roles (`erp_roles_of`) their company roles still give} in
        the companies with an ERP company `users` are in."""
        held: dict[str, set[str]] = {}
        for row in HDDivision.erp_member_rows(users):
            held.setdefault(row.user, set()).update(HDDivision.erp_roles_of(row))
        return held

    @staticmethod
    def erp_member_rows(users: list[str]) -> list:
        """Each membership of `users` in a company with an ERP company."""
        division = frappe.qb.DocType(DIVISION)
        member = frappe.qb.DocType(MEMBER)
        return (
            frappe.qb.from_(member)
            .join(division)
            .on(division.name == member.parent)
            .select(member.user, division.erp_company, member.role, member.company_role)
            .where(
                member.user.isin(users)
                & (member.parenttype == DIVISION)
                & division.erp_company.isnotnull()
                & (division.erp_company != "")
            )
        ).run(as_dict=True)


def update_exchange_rates():
    """Daily (hooks): every company that takes its rate from the ERP site gets today's."""
    names = frappe.get_all(DIVISION, {"rate_from_erp": 1}, pluck="name")
    if not names:
        return
    try:
        client = CRMClient.from_settings()
    except CRMError:
        return
    for name in names:
        problem = frappe.get_doc(DIVISION, name).update_rate_from_erp(client)
        if problem:
            frappe.log_error(title="Company exchange rate", message=problem)
