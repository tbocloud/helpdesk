# Work report by email

Tasks, performance and timesheets of the whole team in one email, so a manager sees them without
opening the hub (`helpdesk/work_report.py`).

| Report | When | About |
| --- | --- | --- |
| Day | 18:45 on working days | today, beside the working day before |
| Week | Monday 08:45 | last week, Monday to Sunday, with the AI's reading |
| Month | the 1st, 08:45 | last month, with the AI's reading |

**Who gets it**: the people in Settings → Tasks → **Work report by email**
(`HD Work Settings.work_report_recipients`). Left empty, nobody. It always goes by email, also to
someone who switched the hub's other emails off, because an admin put them on this list for it.
The follow-up digest, the Friday project status report and the Monday adoption findings are
apart from it: those go to Teams first (`follow_ups.deliver_digest`).

**What is in it**
- the team: tasks done, done on time, hours logged (each beside the period before), late now;
- the AI's summary, risks and who needs help (week and month; left out when the AI can't answer);
- each person: done, on time, late now, dates moved, hours, approved overtime, score;
- who has open work but logged no time (for a day, without people on leave);
- overtime sheets waiting for a decision;
- the ten oldest late tasks, each with a link.

The numbers are the Scoreboard's own (`team_dashboard.collect`, `tally`, `rank`, `totals`;
[team-dashboard.md](team-dashboard.md)). One difference: the mail's week is always Monday to
Sunday, while the Scoreboard cuts a week at the end of its month. Sales money is not in the mail.

Tests: `helpdesk/tests/test_work_report.py`.
