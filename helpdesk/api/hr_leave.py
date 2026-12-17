"""HR → Leave (docs/hr-dashboard.md): every employee's leave balances, the leave they took
this year, whether they are away today and their next leave. Balances and the year's leave
are the ERP site's (TBO Smart's get_hr_data, as the HR pages read it); today and the leave
ahead are the HR dashboard's. Reasons for leave are never passed on."""

from collections import Counter, defaultdict
from datetime import date

import frappe
from frappe.utils import flt, getdate, nowdate

from helpdesk.api.hr_dashboard import leave_today, upcoming_leave
from helpdesk.api.hr_report import (
    employee_records,
    erp_data,
    erp_status,
    require_access,
    staff_rows,
    tidy,
    usable,
)
from helpdesk.api.performance import visible_employees


@frappe.whitelist()
def get_employee_leave() -> dict:
    """Everyone's leave: those away today first, then by name."""
    require_access()
    today = getdate(nowdate())
    # 1 January to today, so the balances are today's
    erp = erp_data(date(today.year, 1, 1), today, [])
    staff = staff_rows(visible_employees(), employee_records(erp))
    people = people_rows(staff, erp, today)
    return {
        "today": str(today),
        "year": today.year,
        "erp": erp_status(erp),
        "leave_types": leave_types(people),
        "people": people,
    }


def people_rows(staff: dict, erp: dict | None, today) -> list[dict]:
    data = usable(erp)
    balances = data.get("leave_balances") or {}
    taken = taken_by_employee(data)
    away = {leave["user"]: leave for leave in leave_today(staff, today, erp)}
    ahead = defaultdict(list)
    for leave in upcoming_leave(staff, today):
        ahead[leave["user"]].append(leave)
    rows = []
    for user, person in staff.items():
        leaves = taken[person["employee"]]
        rows.append(
            {
                "user": user,
                "name": person["name"],
                "department": person["team"],
                "designation": person["designation"],
                "away": away.get(user),
                "upcoming": ahead[user],
                "leaves": leaves,
                # unknown, not 0, without the ERP: the hub mirrors only recent leave
                "taken": tidy(sum(leave["days"] for leave in leaves))
                if "leaves" in data
                else None,
                "balance": balances.get(person["employee"]) or {},
            }
        )
    return sorted(rows, key=lambda r: (r["away"] is None, r["name"].lower()))


def taken_by_employee(data: dict) -> dict[str, list[dict]]:
    """{employee: their approved leave this year up to today, latest first}."""
    out = defaultdict(list)
    for leave in data.get("leaves") or []:
        out[leave["employee"]].append(
            {
                "leave_type": leave.get("leave_type"),
                "from_date": str(leave["from_date"]),
                "to_date": str(leave["to_date"]),
                "days": tidy(flt(leave.get("days"))),
            }
        )
    for leaves in out.values():
        leaves.sort(key=lambda leave: leave["from_date"], reverse=True)
    return out


def leave_types(people: list[dict]) -> list[str]:
    """The leave types anyone has a balance of, the most common first."""
    counts = Counter(kind for p in people for kind in p["balance"])
    return sorted(counts, key=lambda kind: (-counts[kind], kind))
