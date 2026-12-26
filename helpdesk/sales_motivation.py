"""The motivation mail every salesperson with a revenue target gets on the 1st, 11th and
21st of the month at 10:30 (hooks.py): their month's target, what they achieved so far, what
is still pending and the days left (docs/sales-targets.md, Motivation mail).

What they achieved is counted as on the Sales targets page (`progress_for`): from their own
leads on the ERP site, read as them. Someone whose figures can't be read gets no mail that
day, rather than a wrong one; one person's failure doesn't stop the others' mails."""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, flt, fmt_money, get_url, getdate, nowdate

from helpdesk.api.sales_targets import TARGET, currency, progress_for
from helpdesk.integrations.crm.leads import leads_on
from helpdesk.sales_targets import criteria_of

# the revenue a target counts: invoiced first (the dashboards' revenue), the won value of
# older targets after it
AMOUNT_MEASURES = ("invoiced", "won_value")
TEMPLATE = "helpdesk/templates/emails/sales_motivation.html"
DASHBOARD_PATH = "/helpdesk/sales/dashboard"


def send_motivation_mails() -> int:
    """scheduler (cron 30 10 1,11,21 * *): one mail per salesperson with a revenue target
    this month. Returns how many went."""
    if not leads_on():
        return 0
    today = getdate(nowdate())
    start = today.replace(day=1)
    days_left = (add_days(add_months(start, 1), -1) - today).days + 1
    sent = 0
    for name in frappe.get_all(TARGET, filters={"month": start}, pluck="name"):
        try:
            if send_one(frappe.get_doc(TARGET, name), start, days_left):
                sent += 1
        except Exception:
            frappe.log_error(
                title=_("Sales motivation mail failed for {0}").format(name)
            )
    return sent


def revenue_criterion(target) -> dict | None:
    """The target's revenue row (an Amount counted from invoiced or won value), if any."""
    rows = [
        c
        for c in criteria_of(target)
        if c["value_type"] == "Amount"
        and c["measure"] in AMOUNT_MEASURES
        and flt(c["target"]) > 0
    ]
    rows.sort(key=lambda c: AMOUNT_MEASURES.index(c["measure"]))
    return rows[0] if rows else None


def send_one(target, start, days_left: int) -> bool:
    user = target.employee
    criterion = revenue_criterion(target)
    if not criterion or not frappe.db.get_value("User", user, "enabled"):
        return False
    progress = progress_for(user, start, [criterion], fresh=1)
    achieved = ((progress.get("criteria") or {}).get(criterion["criterion"]) or {}).get(
        "achieved"
    )
    if progress.get("state") != "counted" or achieved is None:
        # not readable today (the ERP site refused, an older site): no mail rather than a
        # wrong one
        return False
    goal = flt(criterion["target"])
    pending = max(goal - flt(achieved), 0)
    money = currency()
    first_name = (
        frappe.db.get_value("User", user, "first_name") or user.split("@")[0]
    ).strip()
    reached = pending <= 0
    subject = (
        _("Target Achieved, {0}! 🎉").format(first_name)
        if reached
        else _("Keep Going, {0}! Only {1} Days Left!").format(first_name, days_left)
    )
    frappe.sendmail(
        recipients=[user],
        subject=subject,
        message=frappe.render_template(  # a fixed template of this app, not user input - nosemgrep
            TEMPLATE,
            {
                "first_name": first_name,
                "target": fmt_money(goal, 0, money),
                "achieved": fmt_money(flt(achieved), 0, money),
                "pending": fmt_money(pending, 0, money),
                "days_left": days_left,
                "reached": reached,
                "dashboard_url": get_url(DASHBOARD_PATH),
            },
        ),
        reference_doctype=TARGET,
        reference_name=target.name,
    )
    return True
