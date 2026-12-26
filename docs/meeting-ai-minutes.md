# AI minutes of meeting (Teams)

A Teams meeting scheduled in TBO Support records and transcribes on its own. After it
ends, the AI reads the transcript, translates it into English (the meetings are mostly in
Malayalam) and drafts the MOM. The organizer checks it, picks each action item's project and
saves it. Only the saved MOM is kept: the transcript is never stored in TBO Support.

Code: `helpdesk/meeting_ai_minutes.py`, `helpdesk/teams_meetings.py` (`record_automatically`,
`transcripts`). Tests: `helpdesk/tests/test_meeting_ai_minutes.py`. See also
[meetings.md](meetings.md).

## How it works

1. **Scheduling** (`HD Meeting.schedule_in_teams` → `prepare_recording`): when the meeting
   is created in Outlook with its Teams link, TBO Support finds the Teams meeting behind the
   link and sets **Record automatically** and **Allow transcription** on it
   (`recordAutomatically`, `allowTranscription`), and keeps its ID
   (`HD Meeting.online_meeting_id`). Teams records as soon as the first person joins and
   shows everyone the recording banner. If this fails (a permission missing, say) the meeting
   is still made; it gets no AI MOM, and its details say why.
2. **After the meeting** (`draft_minutes`, every 15 minutes): for each Teams meeting that
   ended at least 10 minutes ago, not cancelled, with no minutes and no draft yet:
   - reads its transcript(s) from Teams (WebVTT, one per time the meeting was held), turned
     into "Speaker: what they said" lines;
   - sends them, with the meeting's subject, date, client, planned agenda and the names of
     the people in it, to the AI job **Meeting minutes**, which translates and answers with
     the MOM: agenda, discussion points (discussion and outcome), action items (action,
     responsible, deadline) and next meeting;
   - keeps that draft on the meeting (`ai_minutes_draft`, `ai_minutes_status` = Ready) and
     tells the organizer ("The AI has drafted the MOM …").
   - A meeting held in Teams but never started in TBO Support is marked Completed, with the
     transcript's times.
   - No transcript yet: it waits and looks again; a day after the meeting it gives up
     (status Failed, "Teams has no transcript of this meeting").
   - The AI failing (a key, a limit): tried again next run, until the day is out.
   - Teams refusing (a permission): Failed, with Teams' reason.
3. **Review** (the MOM dialog): **Review AI MOM** on the meeting's row and in its details
   (only for whoever writes the minutes: the organizer and Meetings Admins) opens the MOM
   dialog filled with the draft, under a note "Drafted by AI from the Teams transcript…".
   The attendees are the meeting's own (with their designations). Each action item's
   **project is left for the organizer to pick**; an item the AI couldn't place has no
   responsible person or deadline either, to fill in. Everything can be edited. **Save**
   makes it the MOM: the draft is deleted, and the action items become tasks, as for any MOM.

Nobody but whoever writes the minutes sees the draft; the people in the meeting see the
MOM once it is saved, as before.

## What the AI is told (`SYSTEM_PROMPT`)

- The transcript is Teams' speech-to-text: mostly Malayalam (script, Manglish or mixed with
  English), with mistakes. Work out what was said and write everything in plain English;
  never copy Malayalam.
- JSON only: agenda, discussion points with outcomes, action items (verb first; responsible
  exactly one of the people named, the client, "Client", or empty; deadline as a date worked
  out from the meeting date, or empty), next meeting.
- Use only what was said; never invent names, dates, amounts or decisions; leave out small
  talk.

The answer is checked into the minutes' shape (`clean_draft`): unknown fields dropped, empty
rows dropped, a deadline kept only when it is a real date.

## Settings

- **HD Meeting Settings → "Record Teams meetings and draft the MOM with AI"**
  (`ai_minutes`, off by default). Off: nothing is recorded and nothing drafted. Turn it on
  only once IT has done the steps below.
- **Test connection** (same page) also says which of the two Microsoft permissions are still
  missing while the setting is on.
- **HDS Hub Settings, `ai_jobs` → TBO Support → Meeting minutes** (`minutes` job): the model that writes the
  MOM. Pick a strong model that handles Malayalam well; without one the job uses TBO
  Support's usual providers. Usage is logged like every AI call.

## Privacy

- The recording and the transcript stay in Microsoft 365 (the organizer's OneDrive / Teams,
  under the company's retention). TBO Support reads the transcript once and keeps only the
  MOM.
- The transcript text is sent to the AI provider set for Meeting minutes (through the TBO AI
  gateway). Teams tells everyone in the meeting, customers too, that it is being recorded.

## For IT: what to set up in Microsoft 365

Needs a Global Administrator (or Privileged Role Administrator for the consent, and a Teams
Administrator for the Teams steps). The Microsoft app is the one already chosen in HD Meeting
Settings for Teams meetings (its **Application (client) ID** is in the Connected App).

1. **Two more Graph application permissions**, in Entra admin center → App registrations →
   the TBO Support app → API permissions → Add a permission → Microsoft Graph →
   **Application permissions**:
   - `OnlineMeetings.ReadWrite.All`: find the Teams meeting and set it to record and
     transcribe automatically.
   - `OnlineMeetingTranscript.Read.All`: read the transcript after the meeting.

   Then **Grant admin consent**. (Calendars.ReadWrite and User.Read.All stay as they are.
   The recordings themselves are not read, so no recording permission is needed.)
2. **Teams application access policy**: application permissions on online meetings only
   work for the users a policy is granted to. In Teams PowerShell (`Connect-MicrosoftTeams`):

   ```powershell
   New-CsApplicationAccessPolicy -Identity "TBO-Support-Meetings" `
     -AppIds "<Application (client) ID>" `
     -Description "TBO Support: record Teams meetings and read their transcripts"
   # for each person who organizes meetings (their email), or -Global for everyone:
   Grant-CsApplicationAccessPolicy -PolicyName "TBO-Support-Meetings" -Identity "<organizer email>"
   ```

   It can take up to 30 minutes to apply.
3. **Teams meeting policy** for the organizers (Teams admin center → Meetings → Meeting
   policies → Recording & transcription): **Meeting recording** On and **Transcription** On.
4. **Licences**: each organizer needs a Teams licence that can record (Microsoft 365
   Business Basic / Standard / E3 or similar). If HD Meeting Settings uses **a shared
   mailbox** as the organizer, that mailbox can't record unless it is licensed: use "The
   calendar of the person scheduling" instead, or license it.
5. **Check, with a test meeting**: confirm that the **Record automatically** meeting option
   is available in the tenant's Teams (some tenants need Teams Premium for it), and that
   Teams offers **Malayalam** as the transcript's spoken language. If Malayalam isn't offered,
   the transcript of Malayalam speech will be poor and so will the MOM: tell the TBO Support
   team, as the audio would then need another speech-to-text service.
6. Tell the TBO Support admin when done. They turn on the setting above and run **Test
   connection**.

## Trying it

1. With IT's steps done and the setting on, schedule a Teams meeting on the Meetings page
   (**Add a Teams link**) a few minutes from now, with a colleague.
2. Join from Teams: the recording banner shows on its own. Talk through an agenda in
   Malayalam, agree two or three actions with a person and a date, and end the meeting.
3. Within about 25 minutes (Teams' transcript, then the next run) the organizer gets the
   note, and the meeting shows **AI MOM ready to review**.
4. Open **Review AI MOM**: check the English against what was said, pick the projects, fill
   any blank responsible or deadline, and save.
