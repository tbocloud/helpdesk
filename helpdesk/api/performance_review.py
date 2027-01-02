"""The weekly performance review for the hub's page (docs/performance-review.md). Who sees whom
follows the Performance page: administrators, Agent Managers and HR everyone, Project Managers
the people of their projects, everyone else themselves."""

import frappe

from helpdesk import performance_review as review
from helpdesk.utils import agent_only


@frappe.whitelist()
@agent_only
def get_reviews(week: str | None = None) -> dict:
    """The people of the week, last week's by default."""
    return review.page(frappe.session.user, week)


@frappe.whitelist()
@agent_only
def get_person(person: str | None = None, week: str | None = None) -> dict:
    """One person's week, their own by default."""
    user = frappe.session.user
    return review.person_page(user, person or user, week)


@frappe.whitelist(methods=["POST"])
@agent_only
def answer_review(name: str, text: str, kind: str = review.ANSWER) -> None:
    review.answer(frappe.session.user, name, kind, text)


@frappe.whitelist(methods=["POST"])
@agent_only
def decide_review(name: str, decision: str, note: str = "") -> None:
    review.decide(frappe.session.user, name, decision, note)
