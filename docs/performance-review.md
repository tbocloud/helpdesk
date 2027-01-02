# Performance review

Owner's request, 2 January 2027: measure everyone's work exactly and every week, find what holds
it up, tell the person first, and give management what it needs to decide, so that projects get
finished. Not screens, keyboards or microphones: only the work in the hub.

- Server: `helpdesk/performance_review.py`, `helpdesk/api/performance_review.py`, doctype
  **HD Performance Review** (one per person and week).
- Screen: Home > **Performance review** (`PerformanceReview.vue`, `/helpdesk/performance-review`).
- Switch: Settings > Tasks > **Review everyone's work each week** (`performance_reviews` in HD Work
  Settings), off until an administrator turns it on. The page works without it, for this week and
  the last; nobody is told anything.

## What is measured

| Measure        | Counts | From                                                                                               |
| -------------- | ------ | -------------------------------------------------------------------------------------------------- |
| Finished       | 30     | Tasks, tickets, posts and sales work done, beside what is late now                                 |
| On time        | 25     | Tasks and posts by their date, tickets within their agreed time                                    |
| Time taken     | 20     | Hours taken beside the hours the work should take **with AI tools** ([task-time.md](task-time.md)) |
| Hours recorded | 15     | Timesheets and meetings beside the working hours, less leave; 85% counts as all                    |
| Quality        | 10     | The lead's ratings, work sent back or reopened                                                     |

A measure without figures is left out and the others count more. 70 and over is **Good**, 50 to 69
**Watch**, under 50 **Weak**.

- **The pace** is set half against the plan and half against the middle of the team. When everyone
  goes over, the planned times may be wrong, and one person shouldn't carry that; someone slower
  than everyone else still shows.
- **Too few records**: under a quarter of the working hours recorded. There is no score, but it
  counts as a weak week, so an empty timesheet is no way out.
- **Under half of the working hours recorded**, a week is never Good: the score stops at 69.
- **Hours not recorded** are not called wasted. They are time nobody wrote down, and the person is
  asked what it went to.
- **Standing still**: a task being worked on or late, with no time on it for three working days.
- **Projects held up**: the projects with late or standing tasks, and with whom they are.

Left out, as they lie outside the person: tasks on hold, leave and holidays, a task whose client
changed what they want, and a planned time the lead agreed was too short. A salesperson without
tasks is not measured by timesheets. Management (Agent Managers, TBO Management) isn't reviewed.

## Each week

| When          | What                                                                                   |
| ------------- | -------------------------------------------------------------------------------------- |
| Monday 08:35  | Last week's review of everyone is kept, and each person is told of their own           |
| Any time      | The person answers. **A figure is wrong** and **I need help** reach their lead at once |
| Tuesday 10:00 | Two weak weeks in a row: the lead is told, with the answer. Three: management too      |

A week away or without work is passed over when weeks in a row are counted. A week counted as fair
ends the row. The lead is the manager of the projects the late, slow and standing tasks are in.

Whoever may see the person's review may decide (never the person): plan a talk, remove the blocker,
give training, or count as fair. The person is told. Nothing else follows by itself: no warning
letter, no change of pay or leave.

## The AI

It writes the reading of each review (summary, cause, what to do) through the AI gateway, from the
figures and task titles alone, without the person's name. A sentence with a number that isn't in
the figures is thrown away. Without a usable answer the hub's own plain words stand there. The AI
never changes a figure, a score or a state.

## Who sees what

As on the Performance page (`visible_employees`): administrators, Agent Managers and HR see
everyone, Project Managers the people of their projects, everyone else only themselves. The person
sees the same page about themselves as their lead does.

A kept week never changes. Late and standing tasks are those of the moment it was kept, so a week
before the reviews were turned on can't be worked out afterwards.

## Tests

`helpdesk/tests/test_performance_review.py`.
