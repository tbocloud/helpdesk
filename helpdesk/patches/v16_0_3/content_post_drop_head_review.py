import frappe


def execute():
    """Head Review is gone: a client's approval now makes a post Approved, so posts left
    waiting on the Digital Marketing Head are Approved."""
    post = frappe.qb.DocType("HD Content Post")
    (
        frappe.qb.update(post)
        .set(post.status, "Approved")
        .where(post.status == "Head Review")
    ).run()
