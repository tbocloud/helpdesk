# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.query_builder import Case, Criterion, Order
from frappe.utils import (
    add_days,
    add_to_date,
    escape_html,
    flt,
    format_datetime,
    formatdate,
    get_datetime,
    get_url,
    getdate,
    now_datetime,
    strip_html,
)

from helpdesk.content_team import (
    can_edit_content,
    head_approvers,
    in_content_team,
    is_dm_head,
    is_erp_only,
    is_sales_employee,
)
from helpdesk.helpdesk.doctype.hd_content_publish.hd_content_publish import (
    QUEUED,
    next_auto_publish,
)
from helpdesk.tasky.new_assignments import told_by_caller
from helpdesk.utils import add_assignment, join_malayalam_signs, remove_assignment
from helpdesk.work_calendar import overdue_cutoff
from helpdesk.work_reminders import notify_users

# Posts in these statuses are ready to go; anything else close to its date needs attention
READY_STATUSES = ("Approved", "Scheduled", "Published")
CLIENT_REVIEW = "Client Review"
# the client said yes; the Digital Marketing Head approves it before it can go out
HEAD_REVIEW = "Head Review"
# a manager approved it in the content portal; it waits to be sent to the client
INTERNAL_REVIEW = "Internal Review"
MANAGER_APPROVED = "Manager Approved"
# what the manager decided in the portal (`manager_decision`)
MANAGER_APPROVED_DECISION = "Approved"
MANAGER_CHANGES_DECISION = "Changes Requested"
MANAGER_REJECTED_DECISION = "Rejected"
# Posts in these statuses are done with, so they never need a reminder or a missed alert
CLOSED_STATUSES = ("Published", "Cancelled")
REMINDER_WINDOW_HOURS = 48

PER_PERSON = "One task per person"
ONE_TASK = "One task for the post"
NO_TASKS = "No tasks"
# who does which part, in order; the marketer's part is due on the publish date
TASK_ROLES = {
    "writer": "Writer",
    "designer": "Designer",
    "video_editor": "Video Editor",
    "marketer": "Marketer",
}
SHARED_ROLE = "All"
# the design stage's parts: the post leaves Design once all of them are done
DESIGN_ROLES = ("Designer", "Video Editor")
# what people type or paste: Malayalam copied from a PDF comes in broken
PASTED_TEXT_FIELDS = ("title", "caption", "hashtags", "brief")
CONTENT_PROJECT_TYPE = "Content Calendar"
DONE_TASK_STATUSES = ("Completed", "Cancelled")
# publishing ends the post's open work; cancelling the post cancels it
CLOSE_TASKS_AS = {"Published": "Completed", "Cancelled": "Cancelled"}
# a finished task moves an early post forward (never back)
STAGES = ("Idea", "Drafting", "Design", INTERNAL_REVIEW)
# a post can go to a manager while it's being made, or after someone asked for changes
MANAGER_SENDABLE = (*STAGES, MANAGER_APPROVED, "Changes Requested")
NEXT_STATUS_AFTER = {
    "Writer": "Design",
    "Designer": "Internal Review",
    "Video Editor": "Internal Review",
    SHARED_ROLE: "Internal Review",
}
# who hears about a post moving into each status
NEXT_PERSON = {
    "Drafting": ("writer",),
    "Design": ("designer", "video_editor"),
    "Changes Requested": ("writer", "designer", "video_editor"),
    "Approved": ("marketer",),
    "Scheduled": ("marketer",),
}


class HDContentPost(Document):
    def validate(self):
        self.guard_editing()
        self.guard_head_review()
        self.validate_branch()
        self.mend_pasted_malayalam()
        self.clean_team()
        self.sync_platforms()
        self.validate_publish_on()
        self.move_scheduled_publishing()
        self.validate_published()
        self.set_published_on()
        self.reset_missed_alert()
        self.warn_if_no_client_connection()
        self.set_task_mode()
        self.require_content_project()
        self.end_design_when_its_last_part_is_dropped()
        self.start_client_review()

    def on_update(self):
        self.sync_tasks()
        self.notify_next_person()

    # --- the team: one main person per role, plus anyone in extra_team ---

    def people(self, role: str) -> list[str]:
        """Everyone on a role, the main person first."""
        return team_of(self)[role]

    def everyone(self) -> list[str]:
        """Everyone on the post, in role order, each once."""
        return list(dict.fromkeys(u for users in team_of(self).values() for u in users))

    def set_people(self, role: str, users: list[str]):
        """Put exactly these people on a role; the first becomes its main person."""
        users = list(dict.fromkeys(u for u in users if u))
        self.set(role, users[0] if users else None)
        others = [
            {"role": r.role, "user": r.user}
            for r in self.get("extra_team") or []
            if r.role != role
        ]
        self.set("extra_team", others + [{"role": role, "user": u} for u in users[1:]])

    def part_fields(self, content_role: str) -> list[str]:
        """The roles behind one task: its role, or every role for the shared task."""
        return [
            field
            for field, label in TASK_ROLES.items()
            if content_role in (label, SHARED_ROLE)
        ]

    def people_on_part(self, content_role: str) -> set[str]:
        return {u for f in self.part_fields(content_role) for u in self.people(f)}

    def task_people(self, users: list[str]) -> list[str]:
        """Who gets a task among `users`: ERP and Sales Employees never see the content
        calendar, so one left on a post's team gets no task rather than failing the save."""
        return [u for u in users if not (is_erp_only(u) or is_sales_employee(u))]

    def replace_on_part(self, content_role: str, leaving: list[str], newcomer: str):
        """Put `newcomer` in place of `leaving` on the roles behind one task (a hand-over
        of that task). The caller checks some of `leaving` are on it."""
        for field in self.part_fields(content_role):
            people = self.people(field)
            if set(leaving) & set(people):
                self.set_people(
                    field, [newcomer if u in leaving else u for u in people]
                )

    def clean_team(self):
        """No one twice on a role, and a role with anyone on it has a main person."""
        for role in TASK_ROLES:
            people = self.people(role)
            extras = [r.user for r in self.get("extra_team") or [] if r.role == role]
            # rows are only rewritten when something is off, not on every save
            # the post dialog sends "" for an empty role
            main = self.get(role) or None
            if main != (people[0] if people else None) or extras != people[1:]:
                self.set_people(role, people)

    # --- tasks: each person's part of the post (or one shared task) ---

    def set_task_mode(self):
        if not self.task_mode:
            self.task_mode = (
                frappe.db.get_single_value("HD Content Settings", "default_task_mode")
                or PER_PERSON
            )

    def sync_tasks(self):
        """Keep the post's tasks in step with who does it, the date and the status."""
        if self.flags.skip_task_sync:
            return
        tasks = self.content_tasks()
        open_tasks = {
            t.content_role: t.name for t in tasks if t.status not in DONE_TASK_STATUSES
        }
        # a part that was finished or cancelled isn't recreated; a cancelled one reopens
        # its task when someone new is put on it (parts_to_reopen)
        handled = {t.content_role for t in tasks if t.status in DONE_TASK_STATUSES}
        closing = CLOSE_TASKS_AS.get(self.status)
        wanted = {} if closing else self.wanted_tasks()
        reopening = self.parts_to_reopen(tasks, wanted)
        project = self.content_project() if wanted else None

        for role, name in open_tasks.items():
            task = frappe.get_doc("Task", name)
            if role in wanted:
                if self.plan_task(task, wanted[role], project):
                    task.save(ignore_permissions=True)
                self.reassign_task(task, wanted[role]["users"])
            else:
                self.close_task(task, closing or "Cancelled")
                # the task closes its own ToDos (Task.close_assignments)
                task.save(ignore_permissions=True)
        for role, plan in wanted.items():
            if role in reopening:
                self.reopen_task(reopening[role], plan, project)
            elif role not in open_tasks and role not in handled:
                self.create_task(role, plan, project)

    def content_tasks(self) -> list:
        return frappe.get_all(
            "Task",
            filters={"content_post": self.name},
            fields=["name", "content_role", "status", "exp_end_date", "_assign"],
        )

    def wanted_tasks(self) -> dict:
        """{role: {"users": [...], "due": date, "hours": float}} for the tasks this post should have."""
        due = self.role_due
        if self.task_mode == PER_PERSON:
            # one task per role; several people on a role share it
            return {
                label: {
                    "users": self.task_people(self.people(field)),
                    "due": due(field),
                    "hours": self.role_hours(field),
                    "cleared": self.hours_cleared([field]),
                }
                for field, label in TASK_ROLES.items()
                if self.task_people(self.people(field))
            }
        if self.task_mode == ONE_TASK:
            users = self.task_people(self.everyone())
            if users:
                return {
                    SHARED_ROLE: {
                        "users": users,
                        "due": due("designer"),
                        # the shared task covers every role's part
                        "hours": sum(self.role_hours(f) for f in TASK_ROLES),
                        "cleared": self.hours_cleared(list(TASK_ROLES)),
                    }
                }
        return {}

    def role_due(self, role: str):
        """When a role's task is due: the role's days before publishing (Content
        Settings). A lead time that has already passed is due today, not on a past date,
        and never after the publish date (a missed post keeps it)."""
        if not self.publish_on:
            return None
        settings = frappe.get_cached_doc("HD Content Settings")
        days_before = {
            "writer": settings.writer_days_before,
            "designer": settings.designer_days_before,
            "video_editor": settings.video_editor_days_before,
        }.get(role)
        publish = getdate(self.publish_on)
        return min(max(add_days(publish, -(days_before or 0)), getdate()), publish)

    def hours_cleared(self, roles: list[str]) -> bool:
        """These roles had hours before this save and have none now."""
        before = self.get_doc_before_save()
        if not before or any(self.role_hours(r) for r in roles):
            return False
        return any(flt(before.get(f"{r}_hours")) for r in roles)

    def role_hours(self, role: str) -> float:
        """The hours estimated for a role's part of the post (0 when not given)."""
        return flt(self.get(f"{role}_hours"))

    def task_subject(self, role: str) -> str:
        what = _("Content") if role == SHARED_ROLE else _(role)
        text = f"{what}: {self.label} ({self.platforms_label})"
        if self.client_label:
            text += f" · {self.client_label}"
        return text[:140]

    @property
    def client_label(self) -> str | None:
        """Who the post is for: its branch ("Roxy - Kochi", which names the customer
        too), else its customer."""
        return self.branch or self.customer

    def validate_branch(self):
        """A branch must be one of the post's customer's; a disabled one can't be newly picked."""
        if not self.branch:
            return
        customer, enabled = frappe.db.get_value(
            "HD Customer Branch", self.branch, ["customer", "enabled"]
        ) or (None, 0)
        if customer != self.customer:
            frappe.throw(
                _("{0} isn't a branch of {1}.").format(self.branch, self.customer)
            )
        if not enabled and (self.is_new() or self.has_value_changed("branch")):
            frappe.throw(_("The branch {0} is disabled.").format(self.branch))

    def content_project(self) -> str | None:
        return content_project_for(self.customer, self.branch)

    def require_content_project(self):
        """Tasks go to one of the customer's projects, so adding people to a post, or moving a
        post with open tasks to another customer, needs one (and so does reopening a cancelled part for someone new). Saves that add nobody (finishing a
        task, approvals) still go through, and so do background jobs that set
        flags.tasks_join_project_later: their tasks join the project once the customer has one
        (attach_content_tasks)."""
        if self.flags.skip_task_sync or self.flags.tasks_join_project_later:
            return
        if not (self.adds_tasks() or self.moves_tasks() or self.reopens_tasks()):
            return
        if not self.content_project():
            frappe.throw(
                missing_content_project_message(self.customer),
                title=_("No content project"),
            )

    def adds_tasks(self) -> bool:
        """Whether this save gives a role its first task: a role wanted now that wasn't wanted
        before the save (a person added, or tasks turned on) and has no task yet."""
        if CLOSE_TASKS_AS.get(self.status):
            return False
        before = self.get_doc_before_save()
        wanted_before = (
            set(before.wanted_tasks())
            if before and not CLOSE_TASKS_AS.get(before.status)
            else set()
        )
        added = set(self.wanted_tasks()) - wanted_before
        if not added or self.is_new():
            return bool(added)
        return bool(added - {t.content_role for t in self.content_tasks()})

    def moves_tasks(self) -> bool:
        """Whether this save moves a post with open tasks to another customer or branch (a
        post being published or cancelled closes its tasks instead of moving them)."""
        return (
            not CLOSE_TASKS_AS.get(self.status)
            and not self.is_new()
            and self.client_changed()
            and any(t.status not in DONE_TASK_STATUSES for t in self.content_tasks())
        )

    def client_changed(self) -> bool:
        return self.has_value_changed("customer") or self.has_value_changed("branch")

    def create_task(self, role: str, plan: dict, project: str | None):
        task = frappe.get_doc(
            {
                "doctype": "Task",
                "subject": self.task_subject(role),
                "project": project,
                "status": "Open",
                "priority": "Medium",
                "exp_end_date": plan["due"],
                "description": self.task_description(self),
                "content_post": self.name,
                "content_role": role,
                # left empty, the task's hours are estimated by AI instead
                "custom_estimated_hours": plan["hours"] or None,
            }
        ).insert(ignore_permissions=True)
        for user in plan["users"]:
            self.give_task(task, user)

    def parts_to_reopen(self, tasks: list, wanted: dict) -> dict:
        """{role: its cancelled task} for the parts this save puts someone new on. A part
        with an open or finished task has nothing to reopen."""
        kept = {t.content_role for t in tasks if t.status != "Cancelled"}
        return {
            t.content_role: t.name
            for t in tasks
            if t.status == "Cancelled"
            and t.content_role in wanted
            and t.content_role not in kept
            and self.has_new_people(t.content_role, wanted[t.content_role]["users"])
        }

    def reopens_tasks(self) -> bool:
        if CLOSE_TASKS_AS.get(self.status) or self.is_new():
            return False
        return bool(self.parts_to_reopen(self.content_tasks(), self.wanted_tasks()))

    def has_new_people(self, role: str, users: list) -> bool:
        """Whether this save puts someone on the part who wasn't on it before: a reassign,
        not a save that leaves a part cancelled on purpose as it was."""
        before = self.get_doc_before_save()
        if not before:
            return False
        if role == SHARED_ROLE:
            had = before.everyone()
        else:
            field = next(f for f, label in TASK_ROLES.items() if label == role)
            had = before.people(field)
        return bool(set(users) - set(had))

    def reopen_task(self, name: str, plan: dict, project: str | None):
        """The part's cancelled task opens again for the people now on it, due when the
        post says (its old date belongs to the people taken off it)."""
        task = frappe.get_doc("Task", name)
        task.status = "Open"
        if plan["due"]:
            task.exp_end_date = plan["due"]
        # the customer may have changed while it was cancelled
        if project and not self.is_customers_project(task.project):
            task.project = project
        self.plan_task(task, plan, project)
        task.save(ignore_permissions=True)
        # its assignments were closed with it, so the people on it now are given it afresh
        for user in set(task.assignees()) - set(plan["users"]):
            remove_assignment("Task", task.name, user, ignore_permissions=True)
        for user in plan["users"]:
            self.give_task(task, user)

    def is_customers_project(self, project: str | None) -> bool:
        if not project:
            return False
        values = frappe.db.get_value(
            "Project", project, project_customer_fields(), as_dict=True
        )
        return bool(values) and self.customer in values.values()

    def plan_task(self, task, plan: dict, project: str | None) -> bool:
        """Set the task's due date, subject, hours and project from the post; True if anything changed."""
        changed = False
        # a task made before the customer had a content project gets it now, and a
        # new customer moves the post's tasks to theirs (a project picked by hand stays)
        if (
            project
            and task.project != project
            and (not task.project or self.client_changed())
        ):
            task.project = project
            changed = True
        if (
            plan["due"]
            and self.redates(task)
            and getdate(task.exp_end_date or "1900-01-01") != getdate(plan["due"])
        ):
            task.exp_end_date = plan["due"]
            changed = True
        subject = self.task_subject(task.content_role)
        if task.subject != subject:
            task.subject = subject
            changed = True
        if self.refreshes_description(task):
            task.description = self.task_description(self)
            changed = True
        # no hours on the post keeps whatever the task has (e.g. an AI estimate),
        # unless the post's hours were just cleared
        if plan["hours"] and flt(task.get("custom_estimated_hours")) != plan["hours"]:
            task.custom_estimated_hours = plan["hours"]
            changed = True
        elif plan.get("cleared") and flt(task.get("custom_estimated_hours")):
            task.custom_estimated_hours = 0
            changed = True
        return changed

    @staticmethod
    def task_description(post) -> str:
        """The post's copy, sub copy and description, for the people doing it."""
        parts = []
        if post.title:
            # each point of the copy is its own line
            copy = escape_html(post.title.strip()).replace("\n", "<br>")
            parts.append(f"<p><strong>{_('Copy')}</strong></p><p>{copy}</p>")
        if strip_html(post.caption or "").strip():
            parts.append(f"<p><strong>{_('Sub copy')}</strong></p>{post.caption}")
        if (post.brief or "").strip():
            brief = escape_html(post.brief.strip()).replace("\n", "<br>")
            parts.append(f"<p><strong>{_('Description')}</strong></p><p>{brief}</p>")
        return "".join(parts)

    def refreshes_description(self, task) -> bool:
        """A new copy reaches the task, unless someone has written its description by hand.
        The markup is compared, not just the text, so an added link or bold is a hand edit."""
        current = self.same_markup(task.description)
        if current == self.same_markup(self.task_description(self)):
            return False
        before = self.get_doc_before_save()
        if not before:
            return not current
        return current in (
            "",
            self.same_markup(self.task_description(before)),
            # tasks made before the post's text was copied in carried only the brief
            self.same_markup(escape_html(before.brief or "")),
        )

    @staticmethod
    def same_markup(html: str | None) -> str:
        """HTML with the whitespace between tags dropped, for comparing descriptions."""
        return re.sub(r">\s+<", "><", (html or "").strip())

    def redates(self, task) -> bool:
        """Whether this save gives an existing task a new due date. The date is set when the
        task is made and moves only when the post moves to another day; recalculating on every
        save would push a late task's date to today and hide that it's late. So a late task
        only moves when the post moved to a later day (not for a new time on the same day, or
        a post brought earlier)."""
        if not task.exp_end_date:
            return True
        before = self.get_doc_before_save()
        if not (before and before.publish_on and self.publish_on):
            return False
        old_day, new_day = getdate(before.publish_on), getdate(self.publish_on)
        if old_day == new_day:
            return False
        late = getdate(task.exp_end_date) < overdue_cutoff()
        return not late or new_day > old_day

    def reassign_task(self, task, users: list):
        current = set(task.assignees())
        for user in current - set(users):
            remove_assignment("Task", task.name, user, ignore_permissions=True)
        for user in set(users) - current:
            self.give_task(task, user)

    def give_task(self, task, user: str):
        # the post tells its people in its own words, below or in the plan's summary
        with told_by_caller():
            self.assign_task(task, user)
        if not self.flags.quiet_tasks:
            self.tell_new_task(task, user)

    def assign_task(self, task, user: str):
        if self.flags.quiet_tasks:
            # a monthly plan hands out many tasks at once and its package sends one
            # summary, so the ToDo is created without Frappe's notice per task
            frappe.get_doc(
                {
                    "doctype": "ToDo",
                    "allocated_to": user,
                    "reference_type": "Task",
                    "reference_name": task.name,
                    "description": task.subject,
                    "date": task.exp_end_date,
                    "assigned_by": frappe.session.user,
                }
            ).insert(ignore_permissions=True)
            return
        # the post's rules decided who does it, so the caller's Task permission is skipped
        add_assignment(
            {"doctype": "Task", "name": task.name, "assign_to": [user]},
            ignore_permissions=True,
        )

    def tell_new_task(self, task, user: str):
        notify_users(
            [user],
            "Task",
            task.name,
            _("New content task: {0}{1}").format(
                task.subject,
                _(", due {0}").format(formatdate(task.exp_end_date))
                if task.exp_end_date
                else "",
            ),
            link=self.board_path(),
        )

    @staticmethod
    def close_task(task, status: str):
        task.status = status
        # the post closed it, so it skips the project's review round
        task.flags.from_content_post = True

    def advance_after_task(self, role: str):
        """A finished part moves an early post to the next stage (writer done: design)."""
        next_status = NEXT_STATUS_AFTER.get(role)
        if not next_status or self.status not in STAGES:
            return
        if role in DESIGN_ROLES and not self.design_done(self.content_tasks()):
            # design and video are one stage: it ends when all its parts are done
            return
        if STAGES.index(self.status) >= STAGES.index(next_status):
            return
        self.status = next_status
        self.save(ignore_permissions=True)

    def end_design_when_its_last_part_is_dropped(self):
        """Taking the person off the last open design part ends Design, as finishing it would.

        sync_tasks cancels that part's task quietly, so the task can't move the post itself.
        """
        if self.is_new() or self.status != "Design" or self.task_mode != PER_PERSON:
            return
        if self.flags.skip_task_sync:
            return
        tasks = self.content_tasks()
        wanted = self.wanted_tasks()
        dropping = {
            t.content_role
            for t in tasks
            if t.content_role in DESIGN_ROLES
            and t.content_role not in wanted
            and t.status not in DONE_TASK_STATUSES
        }
        if dropping and self.design_done(tasks, dropping):
            self.status = "Internal Review"

    @staticmethod
    def design_done(tasks: list, dropping: set | None = None) -> bool:
        """No design part left open, and at least one was finished.

        When every design part was cancelled nobody did the design, so the post
        stays in Design for a lead to reassign or move on by hand.
        """
        design = [t for t in tasks if t.content_role in DESIGN_ROLES]
        still_open = any(
            t.status not in DONE_TASK_STATUSES
            and t.content_role not in (dropping or ())
            for t in design
        )
        return not still_open and any(t.status == "Completed" for t in design)

    def notify_next_person(self):
        """Whoever's turn it is now hears about it, in the bell and in Teams or email."""
        # a new post's people hear through their new task instead
        if self.flags.in_insert or not self.has_value_changed("status"):
            return
        users = [
            u for field in NEXT_PERSON.get(self.status, ()) for u in self.people(field)
        ]
        if self.status == INTERNAL_REVIEW:
            users.append(self.owner)
        if self.status == "Changes Requested" and self.manager_feedback:
            users.append(self.manager_requested_by or self.owner)
        message = _("{0} ({1}) is now {2}: your turn.")
        if self.status == MANAGER_APPROVED:
            users.append(self.manager_requested_by or self.owner)
            message = _("{0} ({1}) was approved by the manager: send it to the client.")
        if self.status == HEAD_REVIEW:
            users.extend(head_approvers())
            message = _("{0} ({1}) was approved by the client and needs your approval.")
        # ERP Employees can't read the post, so they don't hear its title or customer
        users = self.task_people(
            [u for u in dict.fromkeys(users) if u and u != frappe.session.user]
        )
        if not users:
            return
        notify_users(
            users,
            "HD Content Post",
            self.name,
            message.format(
                self.label, self.client_label or self.platforms_label, _(self.status)
            ),
            link=self.board_path(),
        )

    def start_client_review(self):
        """Entering Client Review starts the clock for the client reminder and team alert,
        and a new round for the head (their last decision was on an older version)."""
        if self.status != CLIENT_REVIEW or not self.has_value_changed("status"):
            return
        self.client_review_since = now_datetime()
        self.client_reminded_on = None
        self.client_escalated_on = None
        self.head_decided_by = None
        self.head_decided_on = None
        self.head_feedback = None
        self.manager_feedback = None

    # --- the copy ---

    def mend_pasted_malayalam(self):
        """Joins the vowel signs that a copy from a PDF splits off their letters."""
        for field in PASTED_TEXT_FIELDS:
            if self.get(field):
                self.set(field, join_malayalam_signs(self.get(field)))

    # --- the Digital Marketing Head's approval, after the client's ---

    def guard_editing(self):
        """Only DM Coordinators, managers and System Managers add or change entries.

        Everyone else can attach files (that never saves the post). Changes the app
        makes on someone's behalf pass `ignore_permissions`: the client's portal and ERP
        decisions, the head's approval, and a finished task moving the post on.
        """
        if (
            self.flags.ignore_permissions
            or frappe.flags.in_install
            or frappe.flags.in_migrate
        ):
            return
        if not can_edit_content():
            frappe.throw(
                _(
                    "Only a DM Coordinator can add or change content entries. You can attach files to them."
                ),
                frappe.PermissionError,
            )

    def guard_head_review(self):
        """Once a post has been to the client, it goes out only after the client and then
        the Digital Marketing Head approve it.

        Setting Approved while the post is in Client Review records the client's yes and
        lands in Head Review (the portal and the client's ERP land there too). Any other
        way into Approved, Scheduled or Published for such a post is refused, so it can't
        skip either approval. Only a head moves a post on from Head Review; cancelling
        stays open to everyone. Posts that never went to the client are unchanged.
        """
        before = self.get_doc_before_save()
        previous = before.status if before else None
        if self.status == previous:
            return
        if previous == HEAD_REVIEW:
            self.record_head_decision()
            return
        if self.status == HEAD_REVIEW:
            if previous != CLIENT_REVIEW:
                frappe.throw(
                    _(
                        "A post goes to the Digital Marketing Head only once the client approves it."
                    )
                )
            return
        if self.status not in READY_STATUSES or previous in READY_STATUSES:
            return
        if previous != CLIENT_REVIEW and not self.client_review_since:
            return
        if previous == CLIENT_REVIEW and self.status == "Approved":
            self.status = HEAD_REVIEW
            return
        frappe.throw(
            _(
                "{0} went to the client, so the client and then the Digital Marketing Head approve it before it can be {1}. Send it to Client Review."
            ).format(self.label, _(self.status))
        )

    def record_head_decision(self):
        """Leaving Head Review: only a head decides (or anyone cancels), and it's stamped."""
        if self.status == "Cancelled":
            return
        if not is_dm_head():
            frappe.throw(
                _(
                    "Only the Digital Marketing Head can approve this post or send it back."
                )
            )
        if self.status == "Changes Requested" and not (
            self.head_feedback and self.has_value_changed("head_feedback")
        ):
            frappe.throw(_("Say what needs to change when sending the post back."))
        self.head_decided_by = frappe.session.user
        self.head_decided_on = now_datetime()

    def approve_as_head(self):
        """The head's yes: the post is Approved and the marketer hears it's their turn."""
        self.ensure_in_head_review()
        self.status = "Approved"
        self.save(ignore_permissions=True)
        self.add_comment("Info", _("Approved by the Digital Marketing Head."))

    def send_back_as_head(self, reason: str):
        """The head's no: back to Changes Requested with why, for the team to fix."""
        reason = (reason or "").strip()
        if not reason:
            frappe.throw(_("Say what needs to change when sending the post back."))
        self.ensure_in_head_review()
        self.status = "Changes Requested"
        self.head_feedback = reason
        self.save(ignore_permissions=True)
        self.add_comment(
            "Info",
            _("Sent back by the Digital Marketing Head: {0}").format(
                escape_html(reason)
            ),
        )

    def ensure_in_head_review(self):
        if self.status != HEAD_REVIEW:
            frappe.throw(
                _("{0} isn't waiting for the Digital Marketing Head").format(self.label)
            )
        if not is_dm_head():
            frappe.throw(
                _(
                    "Only the Digital Marketing Head can approve this post or send it back."
                )
            )

    def board_path(self) -> str:
        return f"/content?post={self.name}"

    def sync_platforms(self):
        """Keep `platforms` (all of them) and `channel` (the main one) in step."""
        platforms = self.platform_list()
        if self.has_value_changed("channel") and not self.has_value_changed(
            "platforms"
        ):
            # an edit that only touched channel (old screens, the Desk form) moves the main platform
            platforms = [self.channel] + [p for p in platforms if p != self.channel]
        valid = set(
            frappe.qb.get_query("HD Content Platform", fields=["name"]).run(pluck=True)
        )
        platforms = [p for p in platforms if p in valid] or [self.channel]
        self.channel = platforms[0]
        self.platforms = ", ".join(platforms)

    def platform_list(self) -> list[str]:
        raw = [p.strip() for p in (self.platforms or "").split(",")]
        return list(dict.fromkeys(p for p in raw if p)) or (
            [self.channel] if self.channel else []
        )

    @property
    def label(self) -> str:
        return self.label_of(self)

    @staticmethod
    def label_of(post) -> str:
        """The copy on one line, its points joined by " · " (subjects and notifications
        can't hold line breaks); the post type, then the ID, while there's no copy."""
        points = [p.strip() for p in (post.title or "").splitlines() if p.strip()]
        return " · ".join(points) or post.format or post.name

    @property
    def platforms_label(self) -> str:
        return ", ".join(self.platform_list())

    def validate_publish_on(self):
        # a post without a date has no slot on the calendar, so nobody would see it
        if self.status != "Cancelled" and not self.publish_on:
            frappe.throw(_("Set the posting date and time"))

    def move_scheduled_publishing(self):
        """A post moved to another time (postponed, dragged, edited) takes its scheduled Meta
        posts with it, by the same amount, so a post held back isn't sent at its old time."""
        before = self.get_doc_before_save()
        if not (before and before.publish_on and self.publish_on):
            return
        shift = get_datetime(self.publish_on) - get_datetime(before.publish_on)
        queued = [
            r
            for r in self.get("meta_publishes") or []
            if r.status == QUEUED and r.publish_at
        ]
        if not shift or not queued:
            return
        for row in queued:
            row.publish_at = get_datetime(row.publish_at) + shift
        self.meta_publish_on = next_auto_publish(queued)

    def validate_published(self):
        if self.status == "Published" and not self.published_url:
            frappe.throw(_("Add the Published URL to mark this post as Published"))

    def set_published_on(self):
        if self.status == "Published":
            self.published_on = self.published_on or now_datetime()
        else:
            self.published_on = None

    def reset_missed_alert(self):
        # a new publish time is a new deadline, so it gets its own alert
        if self.has_value_changed("publish_on"):
            self.missed_alert_sent = 0

    def warn_if_no_client_connection(self):
        if self.status != "Client Review" or not self.has_value_changed("status"):
            return
        from helpdesk.content_sync import get_client_connection

        if get_client_connection(self.customer):
            return
        if frappe.db.get_single_value("HD Content Settings", "enable_client_portal"):
            message = _(
                "{0} has no connected ERP. They can review this post in the client portal."
            )
        else:
            message = _(
                "{0} has no connected ERP, so share this post with them for approval yourself."
            )
        frappe.msgprint(message.format(self.customer), indicator="orange", alert=True)

    # --- board actions (the caller has checked write permission) ---

    def postpone(self, publish_on, reason: str):
        """Move the post to a new time; the reason is kept on the post's timeline."""
        if not (reason or "").strip():
            frappe.throw(_("Give a reason for postponing"))
        if self.status in CLOSED_STATUSES:
            frappe.throw(_("A {0} post can't be postponed").format(_(self.status)))
        previous = self.publish_on
        if not publish_on or (
            previous and get_datetime(publish_on) == get_datetime(previous)
        ):
            frappe.throw(_("Pick a different date or time"))
        self.publish_on = get_datetime(publish_on)
        self.times_postponed = (self.times_postponed or 0) + 1
        self.save()
        self.add_comment(
            "Info",
            _("Postponed from {0} to {1}: {2}").format(
                format_datetime(previous) if previous else _("no date"),
                format_datetime(self.publish_on),
                escape_html(reason.strip()),
            ),
        )

    def cancel(self, reason: str):
        if self.status == "Published":
            frappe.throw(_("A published post can't be cancelled"))
        self.status = "Cancelled"
        self.save()
        note = f": {escape_html(reason.strip())}" if (reason or "").strip() else ""
        self.add_comment("Info", _("Cancelled{0}").format(note))

    # --- client decisions from the content portal (the caller has checked the client owns this post) ---

    def approve_from_portal(self, email: str):
        self.ensure_awaiting_client()
        self.status = HEAD_REVIEW
        self.client_decided_on = now_datetime()
        self.save(ignore_permissions=True)
        self.add_comment(
            "Info", _("Client approved in the content portal ({0})").format(email)
        )

    def request_changes_from_portal(self, email: str, notes: str):
        self.ensure_awaiting_client()
        self.status = "Changes Requested"
        self.client_feedback = notes
        self.client_decided_on = now_datetime()
        self.save(ignore_permissions=True)
        self.add_comment(
            "Info",
            _("Client requested changes in the content portal ({0}): {1}").format(
                email, escape_html(notes)
            ),
        )

    def comment_from_portal(self, email: str, text: str, as_manager: bool = False):
        self.add_comment(
            "Comment",
            escape_html(text),
            comment_email=email,
            comment_by=(_("{0} (manager)") if as_manager else _("{0} (client)")).format(
                email
            ),
        )

    def ensure_awaiting_client(self):
        if self.status != "Client Review":
            frappe.throw(
                _("{0} is no longer waiting for your review").format(self.label)
            )

    # --- the manager's approval in the content portal, before the client's ---

    def send_to_manager(self, emails: list[str]):
        """Ask these managers to approve the post in the portal; it waits in Internal Review.

        A new request replaces the last one, so an earlier approval no longer counts.
        """
        if self.status not in MANAGER_SENDABLE:
            frappe.throw(
                _("{0} is {1}, so it can't go to a manager for approval.").format(
                    self.label, _(self.status)
                )
            )
        self.set("manager_approvers", [{"email": email} for email in emails])
        self.manager_requested_by = frappe.session.user
        self.manager_decided_by = None
        self.manager_decided_on = None
        self.manager_decision = None
        self.manager_feedback = None
        self.status = INTERNAL_REVIEW
        self.save()

    def manager_round_open(self) -> bool:
        """The managers it was sent to may still see and decide on it: approved and not
        yet sent to the client, or waiting in Internal Review with no decision yet. Once
        they send it back, it stays out of their sight until a new request, even when the
        reworked post lands in Internal Review again."""
        return self.status == MANAGER_APPROVED or (
            self.status == INTERNAL_REVIEW and not self.manager_decision
        )

    def is_manager(self, email: str) -> bool:
        return email in {
            (row.email or "").strip().lower() for row in self.manager_approvers
        }

    def approve_as_manager(self, email: str):
        self.ensure_awaiting_manager()
        self.status = MANAGER_APPROVED
        self.record_manager_decision(email, MANAGER_APPROVED_DECISION)
        self.save(ignore_permissions=True)
        self.add_comment(
            "Info", _("Manager approved in the content portal ({0})").format(email)
        )

    def request_changes_as_manager(self, email: str, notes: str):
        """The manager's no: back to Changes Requested with what to change, for the team."""
        self.send_back_as_manager(
            email,
            notes,
            MANAGER_CHANGES_DECISION,
            _("Manager requested changes in the content portal ({0}): {1}"),
        )

    def reject_as_manager(self, email: str, reason: str):
        """The manager's outright no: the post goes back to the team marked Rejected, with
        why. It stays on the board, to be reworked and sent to a manager again."""
        self.send_back_as_manager(
            email,
            reason,
            MANAGER_REJECTED_DECISION,
            _("Manager rejected in the content portal ({0}): {1}"),
        )

    def send_back_as_manager(self, email: str, notes: str, decision: str, note: str):
        """Changes Requested (which reopens the creative parts) with the manager's notes."""
        self.ensure_awaiting_manager()
        self.status = "Changes Requested"
        self.record_manager_decision(email, decision)
        self.manager_feedback = notes
        self.save(ignore_permissions=True)
        self.add_comment("Info", note.format(email, escape_html(notes)))

    def ensure_awaiting_manager(self):
        if self.status != INTERNAL_REVIEW or self.manager_decision:
            frappe.throw(
                _("{0} is no longer waiting for your approval").format(self.label)
            )

    def record_manager_decision(self, email: str, decision: str):
        self.manager_decision = decision
        self.manager_decided_by = email
        self.manager_decided_on = now_datetime()
        self.manager_feedback = None


def project_customer_fields() -> list[str]:
    """Project fields that can hold a post's HD Customer. On ERPNext sites `customer` links to
    ERPNext's Customer, and the HD Customer goes in the `hd_customer` Custom Field."""
    fields = ["customer"]
    if frappe.get_meta("Project").has_field("hd_customer"):
        fields.append("hd_customer")
    return fields


def content_project_for(customer: str | None, branch: str | None = None) -> str | None:
    """The open project for a post's tasks: its branch's own project when it has one,
    else the customer's: a Content Calendar one first, then the latest changed, of any
    type. Another branch's project is never the customer's."""
    if not customer:
        return None
    from helpdesk.helpdesk.doctype.hd_customer_branch.hd_customer_branch import (
        branch_projects,
    )

    if branch:
        own = frappe.db.get_value("HD Customer Branch", branch, "project")
        if own and frappe.db.get_value("Project", own, "status") == "Open":
            return own
    project = frappe.qb.DocType("Project")
    query = (
        frappe.qb.from_(project)
        .select(project.name)
        .where(project.status == "Open")
        .where(
            Criterion.any(
                [project[field] == customer for field in project_customer_fields()]
            )
        )
    )
    if taken := branch_projects(customer):
        query = query.where(project.name.notin(taken))
    rows = (
        query.orderby(
            Case().when(project.project_type == CONTENT_PROJECT_TYPE, 0).else_(1)
        )
        .orderby(project.modified, order=Order.desc)
        .limit(1)
        .run(pluck=True)
    )
    return rows[0] if rows else None


def missing_content_project_message(customer: str) -> str:
    return _(
        "The customer {0} has no open project, so new tasks for this entry can't be "
        "created. Set {0} as the customer on a project first."
    ).format(frappe.bold(customer))


def attach_content_tasks(doc, method=None):
    """Project on_update: when this is the project a customer's (or one of its branches')
    post tasks go to, it takes their open content tasks that have no project yet (made
    before it had the customer)."""
    customers = {doc.get(field) for field in project_customer_fields()} - {None, ""}
    if not customers:
        return
    task, post = frappe.qb.DocType("Task"), frappe.qb.DocType("HD Content Post")
    rows = (
        frappe.qb.from_(task)
        .join(post)
        .on(task.content_post == post.name)
        .select(task.name, post.customer, post.branch)
        .where(post.customer.isin(list(customers)))
        .where(task.status.notin(DONE_TASK_STATUSES))
        .where(task.project.isnull() | (task.project == ""))
        .run(as_dict=True)
    )
    projects = {}
    names = []
    for row in rows:
        key = (row.customer, row.branch or None)
        if key not in projects:
            projects[key] = content_project_for(*key)
        if projects[key] == doc.name:
            names.append(row.name)
    for name in names:
        # through the Task controller, so its project's rollups follow; a task that can't be
        # saved is logged and left for the next save instead of failing the project's save
        frappe.db.savepoint("attach_content_task")
        try:
            task = frappe.get_doc("Task", name)
            task.project = doc.name
            task.save(ignore_permissions=True)
        except Exception:
            frappe.db.rollback(save_point="attach_content_task")
            frappe.log_error(title=f"Content task {name} couldn't join {doc.name}")


def send_due_reminders():
    """Daily: nudge the team about posts publishing soon that aren't approved yet."""
    now = now_datetime()
    posts = frappe.get_all(
        "HD Content Post",
        filters={
            "publish_on": (
                "between",
                [now, add_to_date(now, hours=REMINDER_WINDOW_HOURS)],
            ),
            "status": ("not in", READY_STATUSES + CLOSED_STATUSES),
        },
        fields=[
            "name",
            "title",
            "format",
            "status",
            "publish_on",
            "owner",
        ],
    )
    teams = teams_of([p.name for p in posts])
    heads = head_approvers()
    for post in posts:
        users = [*teams[post.name], post.owner]
        # waiting on the head's approval, so they hear it too
        if post.status == HEAD_REVIEW:
            users.extend(heads)
        # same path as other reminders: the bell plus Teams or email, once per day and stage;
        # notify_users drops empty slots, Administrator and Guest, and duplicates
        notify_users(
            users,
            "HD Content Post",
            post.name,
            _("{0} publishes {1} and is still in {2}").format(
                HDContentPost.label_of(post),
                format_datetime(post.publish_on, "d MMM, h:mm a"),
                _(post.status),
            ),
            link=f"/content?post={post.name}",
        )


def send_missed_post_alerts():
    """Hourly: email once about each post whose publish time passed without it being published or cancelled."""
    settings = frappe.get_single("HD Content Settings")
    if not settings.enable_missed_post_alerts:
        return

    Post = frappe.qb.DocType("HD Content Post")
    cutoff = add_to_date(now_datetime(), minutes=-(settings.grace_period_minutes or 0))
    posts = (
        frappe.qb.from_(Post)
        .select(
            Post.name,
            Post.title,
            Post.format,
            Post.customer,
            Post.channel,
            Post.platforms,
            Post.publish_on,
        )
        .where(Post.publish_on <= cutoff)
        .where(Post.status.notin(CLOSED_STATUSES))
        .where(Post.missed_alert_sent == 0)
        .run(as_dict=True)
    )

    always = settings.get_alert_recipients()
    teams = teams_of([p.name for p in posts])
    sent = 0
    for post in posts:
        recipients = always | (
            _user_emails(teams[post.name]) if settings.notify_post_team else set()
        )
        if not recipients:
            # left unflagged so it is picked up once someone is assigned or configured
            continue
        try:
            _send_missed_post_alert(settings, post, recipients)
        except Exception:  # noqa: BLE001 - one bad post must not stop the others
            frappe.log_error(
                title=f"Missed post alert failed for {post.name}",
                message=frappe.get_traceback(),
            )
            continue
        frappe.db.set_value(
            "HD Content Post", post.name, "missed_alert_sent", 1, update_modified=False
        )
        notify_users(
            teams[post.name],
            "HD Content Post",
            post.name,
            _(
                "Missed: {0} was due {1} and isn't published. Publish or postpone it."
            ).format(
                HDContentPost.label_of(post),
                format_datetime(post.publish_on, "d MMM, h:mm a"),
            ),
            link=f"/content?post={post.name}",
        )
        sent += 1

    frappe.db.set_single_value(
        "HD Content Settings",
        {"last_alert_run_on": now_datetime(), "last_alerts_sent": sent},
    )


def _send_missed_post_alert(settings, post, recipients: set[str]):
    hours_late = (now_datetime() - post.publish_on).total_seconds() / 3600
    subject, message = settings.render(
        "missed_post",
        {
            "title": HDContentPost.label_of(post),
            "customer": post.customer,
            "channel": post.platforms or post.channel,
            "due_datetime": format_datetime(post.publish_on),
            "hours_late": round(hours_late, 1),
            "post_link": get_url(f"/helpdesk/content?post={post.name}"),
        },
    )
    frappe.sendmail(
        recipients=sorted(recipients),
        subject=subject,
        message=message,
        reference_doctype="HD Content Post",
        reference_name=post.name,
    )


def team_of(doc) -> dict[str, list[str]]:
    """Each role's people, the main person first, without repeats."""
    team = {}
    for role in TASK_ROLES:
        users = [doc.get(role)] + [
            r.user for r in doc.get("extra_team") or [] if r.role == role
        ]
        team[role] = list(dict.fromkeys(u for u in users if u))
    return team


def teams_of(posts: list[str]) -> dict[str, list[str]]:
    """Everyone on each of these posts, in role order, for reminders and alerts."""
    return {
        name: list(dict.fromkeys(u for users in team.values() for u in users))
        for name, team in role_teams_of(posts).items()
    }


def role_teams_of(posts: list[str]) -> dict[str, dict[str, list[str]]]:
    """Each post's people by role, the main person first, in two queries for any number of posts."""
    if not posts:
        return {}
    main = frappe.get_all(
        "HD Content Post",
        filters={"name": ("in", posts)},
        fields=["name", *TASK_ROLES],
    )
    extra = frappe.get_all(
        "HD Content Post Member",
        filters={"parenttype": "HD Content Post", "parent": ("in", posts)},
        fields=["parent", "role", "user"],
        order_by="idx asc",
    )
    out = {p.name: {role: [p.get(role)] for role in TASK_ROLES} for p in main}
    for row in extra:
        if row.parent in out and row.role in TASK_ROLES:
            out[row.parent][row.role].append(row.user)
    return {
        name: {
            role: list(dict.fromkeys(u for u in users if u))
            for role, users in team.items()
        }
        for name, team in out.items()
    }


def _user_emails(users) -> set[str]:
    users = [u for u in users if u and u != "Administrator"]
    if not users:
        return set()
    return set(
        frappe.get_all(
            "User", filters={"name": ("in", users), "enabled": 1}, pluck="email"
        )
    )


# --- permissions: leads see everything; the rest of the team sees their own work
# and every post for the clients whose projects they are on ---


def _is_content_lead(user: str) -> bool:
    """Sees every post: project managers, the DM Coordinators and System Managers, who
    edit them all, and the Digital Marketing Head, who approves them all."""
    from helpdesk.tasky.permissions import is_project_manager

    return is_project_manager(user) or can_edit_content(user) or is_dm_head(user)


def _member_customers_sql(user: str) -> str:
    u = frappe.db.escape(user)
    return (
        "select `customer` from `tabProject` where ifnull(`customer`, '') != '' and "
        f"(`owner` = {u} or `name` in (select `parent` from `tabProject User` "
        f"where `parenttype` = 'Project' and `user` = {u}))"
    )


def member_customers(user: str) -> set[str]:
    return set(frappe.db.sql_list(_member_customers_sql(user)))


def permission_query(user: str | None = None) -> str | None:
    user = user or frappe.session.user
    # only the content team sees the content calendar, leads included: a head who is
    # also an ERP Employee stays out
    if not in_content_team(user):
        return "1 = 0"
    if _is_content_lead(user):
        return None
    u = frappe.db.escape(user)
    table = "`tabHD Content Post`"
    return (
        f"({table}.`writer` = {u} or {table}.`designer` = {u} or {table}.`marketer` = {u} "
        f"or {table}.`video_editor` = {u} or {table}.`owner` = {u} "
        f"or {table}.`name` in (select `parent` from `tabHD Content Post Member` "
        f"where `parenttype` = 'HD Content Post' and `user` = {u}) "
        f"or {table}.`customer` in ({_member_customers_sql(user)}))"
    )


def has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
    user = user or frappe.session.user
    if ptype == "create":
        return True
    if not in_content_team(user):
        return False
    if _is_content_lead(user):
        return True
    on_team = any(user in people for people in team_of(doc).values())
    if on_team or user == doc.owner or doc.customer in member_customers(user):
        return True
    return False
