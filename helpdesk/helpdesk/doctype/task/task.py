# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.query_builder.functions import Coalesce
from frappe.utils import add_days, flt, formatdate, getdate, now, now_datetime, nowdate

from helpdesk.automation import acting_user
from helpdesk.divisions import project_company, record_company
from helpdesk.tasky.time_sessions import record_session
from helpdesk.utils import join_malayalam_signs
from helpdesk.work_calendar import due_on_working_day
from helpdesk.work_hours import in_work_window

WAITING_ON_TASK = "Waiting on Task"
ON_HOLD = "On Hold"
PENDING_REVIEW = "Pending Review"
TASK_COMPLETED = "Task Completed"
DONE = ("Completed", "Cancelled")
# a task can't enter these while the task it depends on is still open
NEEDS_DEPENDENCY_DONE = ("Working", PENDING_REVIEW, "Completed")
# what people type or paste: Malayalam copied from a PDF comes in broken
PASTED_TEXT_FIELDS = ("subject", "description")


class Task(Document):
    def validate(self):
        self.check_project_move()
        self.validate_dependency()
        self.track_hold()
        self.route_completion_to_review()
        self.move_due_off_day_off()
        self.track_slip()
        self.track_reopen()
        self.guard_quality_rating()
        self.set_completed_on()
        self.clear_escalation()
        self.unmark_ai_description_when_edited()
        self.mend_pasted_malayalam()
        self.set_company()

    def after_insert(self):
        self.queue_ai_description()

    def on_update(self):
        self.hand_back_ticket_when_completed()
        self.record_hold_change()
        self.record_day_off_move()
        self.record_slip()
        self.request_review()
        self.unblock_dependents()
        self.advance_content_post()
        self.clarify_signoff_item()
        self.tell_assigner_it_is_done()
        self.refresh_follow_ups()
        self.sync_assignments_with_status()

    def set_company(self):
        """Its project's company; a new task outside one takes its maker's, and then the
        company of whoever it is given to (divisions.follow_assignee)."""
        company = project_company(self.project)
        if company:
            self.division = company
        elif self.is_new() and not self.division:
            self.division = record_company(people=[frappe.session.user])

    def sync_assignments_with_status(self):
        """Finished work leaves the assignees' open ToDos; reopened work comes back to them."""
        if not self.status_changed():
            return
        before = self.get_doc_before_save()
        was_done = bool(before) and before.status in DONE
        if self.status in DONE and not was_done:
            self.close_assignments()
        elif was_done and self.status not in DONE:
            self.reopen_assignments()

    def close_assignments(self) -> int:
        """Close the task's open ToDos; returns how many.

        Closed, not Cancelled: a closed ToDo still names who did the work and who gave
        it (tasky.permissions.get_assigners, task visibility). Written straight to the
        table, so Frappe doesn't rebuild `_assign` from the open ToDos: `_assign` keeps
        listing who did the task, which the Scoreboard and the Team page credit.
        """
        todo = frappe.qb.DocType("ToDo")
        open_todos = (
            (todo.reference_type == "Task")
            & (todo.reference_name == self.name)
            & (todo.status == "Open")
        )
        names = (
            frappe.qb.from_(todo).select(todo.name).where(open_todos).run(pluck=True)
        )
        if names:
            self.set_todo_status(names, "Closed")
        return len(names)

    def reopen_assignments(self) -> int:
        """Open again the latest closed ToDo of each current assignee who has no open one;
        returns how many."""
        assignees = self.assignees()
        if not assignees:
            return 0
        todo = frappe.qb.DocType("ToDo")
        rows = (
            frappe.qb.from_(todo)
            .select(todo.name, todo.allocated_to, todo.status)
            .where(
                (todo.reference_type == "Task")
                & (todo.reference_name == self.name)
                & todo.allocated_to.isin(assignees)
                & todo.status.isin(["Open", "Closed"])
            )
            .orderby(todo.creation, order=frappe.qb.desc)
            .run(as_dict=True)
        )
        has_open = {r.allocated_to for r in rows if r.status == "Open"}
        latest = {}
        for row in rows:
            if row.status == "Closed" and row.allocated_to not in has_open:
                latest.setdefault(row.allocated_to, row.name)
        if latest:
            self.set_todo_status(list(latest.values()), "Open")
        return len(latest)

    def set_todo_status(self, names: list[str], status: str):
        todo = frappe.qb.DocType("ToDo")
        (
            frappe.qb.update(todo)
            .set(todo.status, status)
            .set(todo.modified, now())
            .set(todo.modified_by, frappe.session.user)
            .where(todo.name.isin(names))
            .run()
        )

    def clear_escalation(self):
        """Done, cancelled or on hold: off the follow-up ladder (docs/follow-ups.md)."""
        if self.status in (*DONE, ON_HOLD) and self.get("escalation_level"):
            self.escalation_level = 0
            self.escalated_on = None

    def refresh_follow_ups(self):
        """A task that moved leaves the follow-up banner now, not in a few minutes."""
        from helpdesk.follow_ups import clear_cache

        if self.status_changed() or self.has_value_changed("exp_end_date"):
            clear_cache()

    def tell_assigner_it_is_done(self):
        """Whoever gave out the task hears when it's completed, in the helpdesk with a chime.

        Not when they completed (or approved) it themselves or took it themselves, and not
        when a published or cancelled content post closes its tasks all at once.
        """
        from helpdesk.tasky.permissions import get_assigners
        from helpdesk.work_reminders import notify_users

        if (
            self.status != "Completed"
            or not self.status_changed()
            or self.flags.from_content_post
        ):
            return
        assignees = self.assignees()
        done_by = frappe.session.user
        # the completing assignee's assigner; on a lead's approval, the first assignee's
        worker = (
            done_by if done_by in assignees else (assignees[0] if assignees else None)
        )
        assigner = get_assigners({self.name: worker}).get(self.name)
        if not assigner or assigner in (done_by, worker):
            return
        # on review projects a lead's approval completes it; the assignees did the work
        workers = assignees if assignees and done_by not in assignees else [done_by]
        notify_users(
            [assigner],
            "Task",
            self.name,
            _("{0} completed {1}").format(
                ", ".join(frappe.utils.get_fullname(u) for u in workers), self.subject
            ),
            notification_type=TASK_COMPLETED,
            user_from=workers[0],
            # a task reopened and completed again is news again
            once=False,
        )

    def clarify_signoff_item(self):
        """Completing a sign-off's clarification task returns its item to the customer."""
        from helpdesk.helpdesk.doctype.hd_project_signoff.hd_project_signoff import (
            NEEDS_FOLLOW_UP,
        )

        if self.flags.from_signoff or self.status != "Completed":
            return
        if not self.status_changed():
            return
        item = frappe.db.get_value(
            "HD Project Signoff Item",
            {"clarification_task": self.name, "response": ("in", NEEDS_FOLLOW_UP)},
            ["name", "parent"],
            as_dict=True,
        )
        if not item:
            return
        frappe.get_doc("HD Project Signoff", item.parent).clarify(
            item.name, from_task=True
        )

    def advance_content_post(self):
        """Finishing a content task moves its post to the next stage."""
        from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
            DESIGN_ROLES,
        )

        if not self.get("content_post") or self.flags.from_content_post:
            return
        if self.status not in DONE or not self.status_changed():
            return
        # cancelling a design part can leave the rest of the stage done
        if self.status == "Cancelled" and self.content_role not in DESIGN_ROLES:
            return
        if not frappe.db.exists("HD Content Post", self.content_post):
            return
        post = frappe.get_doc("HD Content Post", self.content_post)
        # a cancelled part only ends a design stage already under way, never skips one
        if self.status == "Cancelled" and post.status != "Design":
            return
        post.advance_after_task(self.content_role)

    def queue_ai_description(self):
        """A task created without a description gets one from the AI in the background."""
        from helpdesk.task_descriptions import queue_description, should_describe

        if should_describe(self):
            queue_description(self.name)

    def mend_pasted_malayalam(self):
        """Joins the vowel signs that a copy from a PDF splits off their letters."""
        for field in PASTED_TEXT_FIELDS:
            if self.get(field):
                self.set(field, join_malayalam_signs(self.get(field)))

    def unmark_ai_description_when_edited(self):
        """Once a person rewrites it, the description is theirs, not the AI's."""
        if self.is_new() or self.flags.ai_description:
            return
        if self.get("custom_ai_description") and self.has_value_changed("description"):
            self.custom_ai_description = 0

    def set_completed_on(self):
        """When it was done; AI estimates learn from how long finished tasks took."""
        if self.status == "Completed":
            self.completed_on = self.completed_on or nowdate()
        else:
            self.completed_on = None

    def status_changed(self) -> bool:
        before = self.get_doc_before_save()
        return not before or before.status != self.status

    def check_project_move(self):
        """Moving a task to another project follows `can_move_task`, however it's saved.

        Writing to a task (a coordinator may write every task of their project) doesn't
        let anyone change its project from a plain form save; move_task_to_project checks
        the same rule and saves with ignore_permissions, as do system jobs."""
        from helpdesk.tasky.permissions import (
            can_add_tasks,
            can_move_task,
            get_assigners,
        )

        if self.is_new() or self.flags.ignore_permissions:
            return
        before = self.get_doc_before_save()
        if not before or before.project == self.project:
            return
        # the stored assignment, not what the form sent
        assignees = before.assignees()
        assigner = (
            get_assigners({self.name: assignees[0]}).get(self.name)
            if assignees
            else None
        )
        allowed = can_move_task(before.project, assigner, assignees) and (
            not self.project or can_add_tasks(self.project)
        )
        if not allowed:
            frappe.throw(
                _(
                    "Only the person who assigned this task, or the project's manager or lead, can move it, and only to a project they can add tasks to."
                ),
                frappe.PermissionError,
            )

    def validate_dependency(self):
        """Same project, no loops, and the task it waits on must be done before this one moves on."""
        if not self.depends_on_task:
            return
        if self.depends_on_task == self.name:
            frappe.throw(_("A task can't depend on itself."))
        dependency = frappe.db.get_value(
            "Task",
            self.depends_on_task,
            ["project", "status", "subject"],
            as_dict=True,
        )
        if not dependency:
            frappe.throw(_("Task {0} not found.").format(self.depends_on_task))
        if dependency.project != self.project:
            frappe.throw(_("A task can only depend on a task in the same project."))
        self.check_dependency_loop()
        if (
            self.status in NEEDS_DEPENDENCY_DONE
            and self.status_changed()
            and dependency.status not in DONE
        ):
            frappe.throw(
                _("Finish {0} ({1}) first: this task depends on it.").format(
                    self.depends_on_task, dependency.subject
                )
            )

    def check_dependency_loop(self):
        seen = {self.name}
        current = self.depends_on_task
        while current:
            if current in seen:
                frappe.throw(_("These tasks would depend on each other in a loop."))
            seen.add(current)
            current = frappe.db.get_value("Task", current, "depends_on_task")

    def route_completion_to_review(self):
        """On projects that want it, a team member's "done" goes to the lead first."""
        from helpdesk.tasky.permissions import can_coordinate_project

        # a published or cancelled content post closes its tasks without a review round
        if (
            not self.status_changed()
            or self.flags.hold_ended
            or self.flags.from_content_post
        ):
            return
        if self.status not in ("Completed", PENDING_REVIEW):
            return
        if not self.project or not frappe.db.get_value(
            "Project", self.project, "review_before_done"
        ):
            return
        if self.status == "Completed" and can_coordinate_project(self.project):
            return
        self.status = PENDING_REVIEW
        self.flags.review_requested = True

    def move_due_off_day_off(self):
        """A task is never due on a day off (owner, 2026-11-15): a due date on a holiday, a
        weekly off or a Saturday off moves to the next working day, or for a content task to
        the working day before (it is due before its post goes live). Whoever set it is told.
        Runs before track_slip, so a moved date is no slip of its own."""
        if not self.exp_end_date or self.status in (*DONE, "Template"):
            return
        if not self.is_new() and not self.has_value_changed("exp_end_date"):
            return
        moved = due_on_working_day(
            self.exp_end_date, content=bool(self.get("content_post"))
        )
        if not moved:
            return
        self.exp_end_date = moved["due"]
        self.flags.due_moved = moved
        frappe.msgprint(
            _("{0} is {1}, so the task is due {2}.").format(
                formatdate(moved["was"], "EEE d MMM"),
                moved["reason"],
                formatdate(moved["due"], "EEE d MMM"),
            ),
            alert=True,
        )

    def track_slip(self):
        """Count due dates moved later; days added by a hold resume aren't a slip."""
        before = self.get_doc_before_save()
        if not before or not before.exp_end_date or not self.exp_end_date:
            return
        if self.flags.hold_ended:
            return
        if getdate(self.exp_end_date) <= getdate(before.exp_end_date):
            return
        self.slip_count = (self.slip_count or 0) + 1
        self.flags.slipped = {"old_due": before.exp_end_date}

    def track_reopen(self):
        """Done work that comes back lowers the task's quality on the Scoreboard
        (team_dashboard.task_quality). A send-back from review isn't a reopen:
        the task wasn't done yet, and send-backs count on their own."""
        before = self.get_doc_before_save()
        if before and before.status == "Completed" and self.status not in DONE:
            self.reopen_count = (self.reopen_count or 0) + 1

    def guard_quality_rating(self):
        """The rating changes only through rate_task, approve_task or
        complete_task, which check who may rate (tasky.permissions.can_rate_task):
        never the person who did the work."""
        if self.flags.quality_rated:
            return
        before = self.get_doc_before_save()
        was = before.get("quality_rating") if before else None
        # an empty Select may come back as "" or None: both mean unrated
        if (self.get("quality_rating") or None) != (was or None):
            frappe.throw(
                _("Rate the task from its Quality control in the helpdesk."),
                frappe.PermissionError,
            )

    def set_quality_rating(self, rating: str | None):
        """Record the close rating and who gave it; the caller checked who may."""
        from helpdesk.team_dashboard import RATINGS

        if rating and rating not in RATINGS:
            frappe.throw(_("Rate the task {0}.").format(" / ".join(RATINGS)))
        self.quality_rating = rating or None
        self.rated_by = frappe.session.user if rating else None
        self.rated_on = nowdate() if rating else None
        self.flags.quality_rated = True

    def record_day_off_move(self):
        """Why the due date isn't the one picked, in the task's activity, for everyone who
        opens it later (move_due_off_day_off moved it; also when a job set the date)."""
        moved = self.flags.due_moved
        if not moved:
            return
        self.add_comment(
            "Info",
            frappe.utils.escape_html(
                _("Due date moved off {0} ({1}) to {2}.").format(
                    formatdate(moved["was"], "EEE d MMM"),
                    moved["reason"],
                    formatdate(moved["due"], "EEE d MMM"),
                )
            ),
        )

    def record_slip(self):
        from helpdesk.work_reminders import notify_users

        slipped = self.flags.slipped
        if not slipped:
            return
        text = _("Due date moved from {0} to {1}.").format(
            formatdate(slipped["old_due"]), formatdate(self.exp_end_date)
        )
        if self.flags.slip_reason:
            text += " " + _("Reason: {0}").format(self.flags.slip_reason)
        self.add_comment("Info", frappe.utils.escape_html(text))

        notify_users(
            [u for u in self.assignees() if u != frappe.session.user],
            "Task",
            self.name,
            _("Due date moved to {0}: {1}").format(
                formatdate(self.exp_end_date), self.subject
            ),
        )
        if self.is_key or self.is_milestone:
            label = _("Milestone") if self.is_milestone else _("Key task")
            notify_users(
                [
                    u
                    for u in self.leads_or_managers(both=True)
                    if u != frappe.session.user
                ],
                "Task",
                self.name,
                _("{0} rescheduled to {1} (moved {2} times): {3}").format(
                    label, formatdate(self.exp_end_date), self.slip_count, self.subject
                ),
                escalate=True,
            )

    def request_review(self):
        from helpdesk.work_reminders import notify_users

        if not self.flags.review_requested:
            return
        self.add_comment("Info", _("Sent for review."))
        notify_users(
            [u for u in self.leads_or_managers() if u != frappe.session.user],
            "Task",
            self.name,
            self.review_subject(),
        )

    def review_subject(self) -> str:
        """The reviewers' notice: hours over the estimate waiting for them say so."""
        if flt(self.get("extra_hours")):
            return _(
                "Ready for review, {0} h over the estimate to approve ({1}): {2}"
            ).format(f"{flt(self.extra_hours):g}", formatdate(nowdate()), self.subject)
        return _("Ready for review ({0}): {1}").format(
            formatdate(nowdate()), self.subject
        )

    def unblock_dependents(self):
        """Tell whoever is waiting on this task that they can go ahead."""
        from helpdesk.work_reminders import notify_users

        if self.status != "Completed" or not self.status_changed():
            return
        waiting = frappe.get_all(
            "Task",
            filters={
                "depends_on_task": self.name,
                "status": ("not in", list(DONE)),
            },
            fields=["name", "subject", "_assign"],
        )
        for task in waiting:
            notify_users(
                frappe.parse_json(task._assign or "[]"),
                "Task",
                task.name,
                _("Unblocked, {0} is done: {1}").format(self.subject, task.subject),
            )

    def assignees(self) -> list[str]:
        return frappe.parse_json(self.get("_assign") or "[]")

    def leads_or_managers(self, both: bool = False) -> list[str]:
        """The project lead, or its managers when there's no lead (or both, for escalations)."""
        from helpdesk.work_reminders import get_project_managers

        if not self.project:
            return []
        lead = frappe.db.get_value("Project", self.project, "project_lead")
        managers = get_project_managers(self.project) if both or not lead else []
        return [u for u in [lead, *managers] if u]

    def track_hold(self):
        if self.is_going_on_hold():
            self.start_hold()
        elif self.is_resuming():
            self.end_hold()

    def record_hold_change(self):
        if self.flags.hold_started:
            self.announce_hold()
        if self.flags.hold_ended:
            self.log_resume()

    def hand_back_ticket_when_completed(self):
        if self.status == "Completed" and self.has_value_changed("status"):
            self.notify_ticket_task_completed()

    def is_going_on_hold(self) -> bool:
        before = self.get_doc_before_save()
        return self.status == ON_HOLD and (not before or before.status != ON_HOLD)

    def is_resuming(self) -> bool:
        before = self.get_doc_before_save()
        return bool(before) and before.status == ON_HOLD and self.status != ON_HOLD

    def start_hold(self):
        """Record why, by whom and since when; a running timer stops so the hold isn't counted as work."""
        if not self.hold_reason:
            frappe.throw(_("Choose why the task is on hold."))
        # "Other" alone tells the lead nothing, so the note has to say what is blocking it
        if self.hold_reason == "Other" and not (self.hold_note or "").strip():
            frappe.throw(_("Say why the task is on hold when the reason is Other."))
        before = self.get_doc_before_save()
        self.hold_since = nowdate()
        self.hold_by = frappe.session.user
        self.hold_previous_status = before.status if before else "Open"
        if self.get("custom_timer_start"):
            hours = record_session(self.name, self.custom_timer_start)
            self.custom_actual_hours = (self.custom_actual_hours or 0) + hours
            self.custom_timer_elapsed = (self.custom_timer_elapsed or 0) + hours
            self.custom_timer_start = None
            self.custom_timer_user = None
        self.flags.hold_started = True

    def end_hold(self):
        """Add the days on hold to the due date (unless told not to) and clear the hold."""
        days = max((getdate(nowdate()) - getdate(self.hold_since or nowdate())).days, 0)
        old_due = self.exp_end_date
        if days and self.exp_end_date and self.flags.extend_due_date is not False:
            self.exp_end_date = add_days(self.exp_end_date, days)
        self.hold_days_total = (self.hold_days_total or 0) + days
        if self.status == "Working" and not self.get("custom_timer_start"):
            self.restart_timer()
        self.flags.hold_ended = {
            "days": days,
            "reason": self.hold_reason,
            "old_due": old_due,
        }
        self.hold_reason = None
        self.hold_note = None
        self.hold_since = None
        self.hold_by = None
        self.hold_previous_status = None

    def restart_timer(self):
        """The timer picks up where the hold stopped it, if it is work time (the person's other
        timers keep running). Outside work hours it stays paused."""
        if not in_work_window(now_datetime()):
            return
        self.custom_timer_start = now()
        self.custom_timer_user = frappe.session.user

    def announce_hold(self):
        """Tell the project lead (or its managers) right away, and keep it in the task's history."""
        from helpdesk.work_reminders import notify_users

        text = _("On hold: {0}").format(self.hold_reason)
        if self.hold_note:
            text += f" - {self.hold_note}"
        self.add_comment("Info", frappe.utils.escape_html(text))

        if not self.project:
            return
        notify_users(
            [u for u in self.leads_or_managers() if u != frappe.session.user],
            "Task",
            self.name,
            _("On hold since {0} ({1}): {2}").format(
                formatdate(self.hold_since), self.hold_reason, self.subject
            ),
        )

    def log_resume(self):
        ended = self.flags.hold_ended
        text = _("Resumed after {0} day(s) on hold ({1}).").format(
            ended["days"], ended["reason"] or ""
        )
        if ended["old_due"] and getdate(ended["old_due"]) != getdate(self.exp_end_date):
            text += " " + _("Due date moved from {0} to {1}.").format(
                formatdate(ended["old_due"]), formatdate(self.exp_end_date)
            )
        self.add_comment("Info", frappe.utils.escape_html(text))

    def notify_ticket_task_completed(self):
        """Hand the linked support ticket back to the agent once the work is done."""
        if not self.hd_ticket or not frappe.db.exists("HD Ticket", self.hd_ticket):
            return
        ticket = frappe.get_doc("HD Ticket", self.hd_ticket)
        if ticket.status == WAITING_ON_TASK:
            ticket.status = "Open"
            ticket.save(ignore_permissions=True)
        # a merged pull request completes a task without a person
        by = acting_user()
        done_by = frappe.db.get_value("User", by, "full_name") or by
        # a Copilot fix tells the customer itself once it is deployed
        from helpdesk.copilot.fixes import is_fix_task

        if is_fix_task(self.name):
            text = _(
                "Task {0} ({1}) was completed by {2}. Fix merged: deploy it, then press Mark deployed in the Copilot dialog."
            )
        else:
            text = _("Task {0} ({1}) was completed by {2}. Reply to the customer.")
        comment = frappe.get_doc(
            {
                "doctype": "HD Ticket Comment",
                "reference_ticket": ticket.name,
                "content": text.format(
                    frappe.bold(self.name),
                    frappe.utils.escape_html(self.subject or ""),
                    done_by,
                ),
                "commented_by": by,
            }
        )
        comment.insert(ignore_permissions=True)


def count_ticket_comeback(ticket, method=None):
    """HD Ticket on_update: a ticket reopened after it was resolved (the customer
    came back) counts against the quality of the completed tasks made from it
    (Task.hd_ticket), as a reopened task would (Task.track_reopen)."""
    from helpdesk.team_dashboard import clear_cache

    before = ticket.get_doc_before_save()
    if not before or before.status_category != "Resolved":
        return
    if ticket.status_category != "Open":
        return
    task = frappe.qb.DocType("Task")
    done = (task.hd_ticket == str(ticket.name)) & (task.status == "Completed")
    if not frappe.qb.from_(task).select(task.name).where(done).limit(1).run():
        return
    (
        frappe.qb.update(task)
        .set(task.reopen_count, Coalesce(task.reopen_count, 0) + 1)
        .where(done)
        .run()
    )
    clear_cache()
