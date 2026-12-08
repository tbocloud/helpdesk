import frappe


def execute():
    """Posts a manager decided on before `manager_decision` existed: notes mean they sent it
    back with changes, none mean they approved it (Reject is new, so none were rejected)."""
    post = frappe.qb.DocType("HD Content Post")
    for decision, has_notes in (("Changes Requested", True), ("Approved", False)):
        notes = post.manager_feedback.notnull() & (post.manager_feedback != "")
        (
            frappe.qb.update(post)
            .set(post.manager_decision, decision)
            .where(post.manager_decided_by.notnull())
            .where(post.manager_decided_by != "")
            .where(notes if has_notes else ~notes)
            .where(post.manager_decision.isnull() | (post.manager_decision == ""))
        ).run()
