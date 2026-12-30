# Task order: person by person

A project's tasks are listed **person by person**, so each assignee finds their work
together and in sequence rather than scattered through the list.

## The rule (`helpdesk.tasky.api.by_person`)

- All of one person's tasks together; people **A–Z by name**.
- A task with several assignees goes under the **first** one, the person its row shows
  (`assigned_to`).
- Tasks assigned to **no one** come last.
- Each person's tasks by **due date, soonest first**; tasks with no due date go last
  (ties keep the subject A–Z order they came in).

## Where it applies

| Page | List | Within each person |
| --- | --- | --- |
| Project → **Checklist** | each phase (`get_phase_tasks`), the "No phase" list and the tile-filtered list (`get_project_dashboard` → `tasks`) | due date |
| Project → **Board** | every column (`get_kanban_tasks(project)`) | due date for Open, Working, In review and On Hold; latest finished first for Completed and Cancelled |

Not changed: **My Board** (the sidebar's board without a project, one person's tasks,
newest first), **My Tasks**, and the **Team** and **In Progress** pages, which already list
work under each person. Overdue and Timeline re-sort the dashboard's tasks by due date
themselves.

A card dragged to a spot in a Board column stays there until the board reloads; the
position is not saved, so the column goes back to person-by-person order.

## Searching a board

The search box above the columns, on a project's Board and on My Board (there on the same line
as today's hours), narrows the cards as
you type (`shownTasks` in `Kanban.vue`). It looks in the task's title and ID, project,
assignees, category, phase and priority. Every word has to match, so "priya urgent" shows
Priya's urgent tasks. Each column's number counts the matching cards. The board already holds
all its cards, so nothing is asked of the server. Cards can be dragged while searching, and
the search is kept when the board reloads, but not when the page is left.

## Tests

`helpdesk/tasky/test_person_order.py`: a project with three people and mixed due dates,
on the Checklist, the project Board, and My Board.
