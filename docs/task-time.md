# Task time: expected, taken and why

Owner's request, 2026-12-31: someone who takes much longer than a task needs should be asked why
while it happens, knowing that the team works with tools like Claude, and the answers should feed
the look at performance. This replaces the 10 October direction of having no timer policing
(docs/follow-ups.md).

Server: `helpdesk/task_time.py`, `helpdesk/api/task_time.py`. Screen: `TaskTimeQuestion.vue` (on
every page, desktop and phone), `TaskTimeCard.vue` (the task's details), Timesheets > **Task time**
(`TimePerformance.vue`).

## The expected time

- A task's **estimate** (`custom_estimated_hours`) is its expected time.
- A task without one gets `expected_hours` and `expected_note` from the AI: hourly at :40
  (`queue_fill`, 20 tasks a run, those being worked on first), from the task's text, up to 15
  finished tasks of the same category and project type with the hours they really took, and their
  median. The prompt counts the time the work takes with AI tools. An answer that can't be used
  falls back on the median of three or more finished tasks. The run stops at the first failure and
  the next hour tries again. It follows HD Work Settings' **AI sets the time for new tasks**.
- `expected_hours` is **not** an estimate and never becomes one by itself: hours over an estimate
  wait for the project manager when the task is completed (docs/extra-hours.md), and a guess must
  not send people's hours there.

## While the timer runs

`watch` runs every five minutes over the running timers. Passing a step writes one
**HD Task Time Warning** (task, person, step, expected and taken hours):

| Step | What happens |
| --- | --- |
| 80% | A notice in the hub and on the phone |
| 100% | The same, and the question **This has taken longer than expected** in the hub |
| 150% | The project's lead (its managers without one) is told: with the reason as soon as there is one, without it after 30 minutes |
| 200%, 300% | The question again, and the lead is told again |

Less than 15 minutes over is let go. A changed estimate starts over, and a question about the old
one goes away. Only the person whose timer runs is asked, about the furthest over first. Closing
the question puts it away for 15 minutes; an answer ends it until the next step.

Reasons: I'm stuck on something; The client changed what they want; More work than it looked; I
left the timer running; I haven't used Claude for it yet; The expected time is too short; Other
(needs a note). Then **Save and carry on**, **Ask for help** (docs/workspace-pages.md, a teammate
gets a task) or **Stop the timer**. The answer also goes on the task's timeline.

**The expected time is too short** asks how long it should take. The lead or manager is told, and
agrees it in the task's details (whoever may decide extra hours, never the person themselves): the
proposed hours become the estimate.

The hub asks one thing at a time (`oneQuestion.ts`): this question and the escalation question
wait for each other.

Turn it off with HD Work Settings' **Ask why when a task takes longer than expected**.

## Task time in Timesheets

`get_time_report(from_date, to_date)`: per person, for tasks completed in the period, expected
and taken hours, how many went over, overtime asked and approved (docs/overtime.md) and the reason
given most. Who is shown follows the Performance page (`visible_employees`): administrators,
Agent Managers and HR see everyone, Project Managers their projects' people, others themselves. A
shared task counts in equal parts. Left out: tasks without an expected time or hours, and those
whose time was agreed to be too short.

The figures start a talk; they are not a score. The Scoreboard doesn't use them.

## Tests

`helpdesk/tests/test_task_time.py`.
