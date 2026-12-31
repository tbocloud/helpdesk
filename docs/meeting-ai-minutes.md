# AI minutes of meeting (Teams)

A Teams meeting scheduled in TBO Support records on its own. After it ends, its recording is
turned into text by **Azure LLM Speech** (Teams' own transcript has no Malayalam), the AI
translates it into English and drafts the MOM, and the organizer checks it, edits it, picks
each action item's project and saves it. Only the saved MOM is kept.

Code: `helpdesk/meeting_ai_minutes.py`, `helpdesk/meeting_speech.py` (ffmpeg and Azure),
`helpdesk/teams_meetings.py` (`record_automatically`, `recordings`, `download_recording`,
`transcripts`, `user_path`). Tests: `helpdesk/tests/test_meeting_ai_minutes.py`. Plan and
Microsoft's calls: the "Malayalam meeting minutes with Azure LLM Speech" doc. See also
[meetings.md](meetings.md).

## How it works

1. **Scheduling** (`HD Meeting.schedule_in_teams` → `prepare_recording`): when the meeting
   is created in Outlook with its Teams link (`POST /users/{organizer}/events`,
   `isOnlineMeeting`: a calendar event, so its recordings can be read), TBO Support finds
   the Teams meeting behind the link and sets **Record automatically** (and **Allow
   transcription**) on it, and keeps its ID (`HD Meeting.online_meeting_id`). Teams records
   as soon as the first person joins and shows everyone the recording banner. If this fails
   (a permission missing, say) the meeting is still made; it gets no AI MOM, and its details
   say why. While **Only For These Organizers** lists anyone, only their meetings record
   (`records`).
   The online meeting calls address the organizer by their Entra object ID, looked up by
   email once a day (`user_path`, User.Read.All); the email when the lookup is refused.
2. **After the meeting** (`draft_minutes`, every scheduler run, a few minutes apart): for
   each recorded Teams meeting that ended at least 3 minutes ago, not cancelled, with no
   minutes and no draft (`_due_meetings`, newest first). A meeting stopped here ended when
   it was stopped; any other at its planned end; one started here and never stopped an
   hour after its planned end. Teams saves the recording a minute or two after the meeting,
   so the draft is usually there about five minutes after it. One still waiting an hour
   after it ended (no recording: it wasn't held, say) is looked at every 15 minutes until
   it gives up:
   - **Azure Speech** (the default): once Teams lists a recording (`recordings`), the
     meeting turns **Transcribing** and a job on the long queue (`transcribe_and_draft`, up
     to an hour) takes it:
     1. downloads each recording (MP4, streamed to a temporary folder);
     2. ffmpeg takes out the sound as mono 16 kHz FLAC (`to_flac`; the server's ffmpeg, or
        the one the `imageio-ffmpeg` package brings);
     3. sends it to Azure's fast transcription
        (`{endpoint}/speechtotext/transcriptions:transcribe?api-version=2025-10-15`) with
        `enhancedMode` on (LLM Speech), speakers told apart (`maxSpeakers` from the people
        in the meeting, at least 2), the settings' words plus the people's and client's
        names as phrases, and the language (detected, or `ml-IN`);
     4. turns the phrases into "[mm:ss] Speaker 1: …" lines (`as_text`); a meeting held
        more than once is one text, timed from the first recording;
     5. deletes the files at once, holds the text in the cache (a day at most) until the
        draft is written, so an AI failure doesn't pay for the transcription twice, then
        forgets it. With several recordings each one's text is held as soon as it is
        heard, so one failing doesn't pay for the others again.
   - **Teams transcript**: reads Teams' own transcript(s) instead (WebVTT, as "Speaker:
     what they said" lines).
   - The text goes, with the meeting's subject, date, client, planned agenda and the names
     of the people in it, to the AI job **Meeting minutes**, which translates and answers
     with the MOM: agenda, discussion points (discussion and outcome), action items (action,
     responsible, deadline) and next meeting. The draft is kept on the meeting
     (`ai_minutes_draft`, `ai_minutes_status` = Ready) and the organizer is told ("The AI
     has drafted the MOM …").
   - A meeting held in Teams but never started in TBO Support is marked Completed, with
     the recording's (or transcript's) times, and its people's timesheets are made.
   - No recording yet (not recorded, or Teams still saving it): it waits and looks again;
     a day after the meeting it gives up (Failed, with the reason).
   - Azure busy (429), an outage, Teams unreachable, the AI failing: back to waiting, tried
     again 15 minutes on (`_rest`; not at the next run, which would download the recording
     again), until the day is out. A job lost (a worker restarted) is queued again.
   - The AI's answer cut off or not the JSON asked for (`AIAnswerError`): an AI failure,
     tried again 15 minutes on from the text Azure gave before; never an empty draft. The
     answer has room for a model that thinks first (`MINUTES_TOKEN_BUDGETS`, 16,384 then
     32,768 tokens): with the usual 8,192, DeepSeek used it all on an 8-minute meeting.
   - An answer with no discussion and no action items (`has_content`): Failed, "The AI found
     nothing to note…", so nobody opens an empty MOM; the organizer writes it with Create MOM.
   - Azure refusing the key (401), a recording over 500 MB of sound, ffmpeg failing, Teams
     refusing the recording (403: the access policy), almost no speech: Failed, with the
     reason in the meeting's AI MOM note and the Error Log. The key never appears in either.
3. **Review** (the MOM dialog): **Review AI MOM** on the meeting's row and in its details
   (only for whoever writes the minutes: the organizer and Meetings Admins) opens the MOM
   dialog filled with the draft, under a note "Drafted by AI from the meeting's recording…".
   The attendees are the meeting's own (with their designations). Each action item's
   **project is left for the organizer to pick**; an item the AI couldn't place has no
   responsible person or deadline either, to fill in. Everything can be edited. **Save**
   makes it the MOM: the draft is deleted, and the action items become tasks, as for any MOM.
   With **Show What Was Heard, For A Day** ticked, the dialog also has Azure's text, folded,
   to check the draft against (`heard`; never shown to the people in the meeting).

Nobody but whoever writes the minutes sees the draft; the people in the meeting see the
MOM once it is saved, as before.

## What the AI is told (`SYSTEM_PROMPT`)

- The transcript is speech-to-text: mostly Malayalam (script, Manglish or mixed with
  English), with mistakes. Work out what was said and write everything in plain English;
  never copy Malayalam. Lines may carry the time and a numbered speaker: work out who is
  who from what they say, and name someone only when it is clear.
- JSON only: agenda, discussion points with outcomes, action items (verb first; responsible
  exactly one of the people named, the client, "Client", or empty; deadline as a date worked
  out from the meeting date, or empty), next meeting.
- Use only what was said; never invent names, dates, amounts or decisions; leave a field
  empty when it wasn't discussed; leave out small talk.
- A name, number, amount or date that isn't clear: written as best it can, followed by
  "(to confirm)".
- Each discussion point ends with the time it came up, "(at mm:ss)", to check against the
  recording. Never in action items: they become tasks.

The answer is checked into the minutes' shape (`clean_draft`): unknown fields dropped, empty
rows dropped, a deadline kept only when it is a real date.

## Settings

HD Meeting Settings → **Record and draft the MOM with AI**:

- **Record Teams meetings and draft the MOM with AI** (`ai_minutes`, off by default). Off:
  nothing is recorded and nothing drafted. Turn it on only once IT has done the steps below.
- **Only For These Organizers** (`ai_minutes_only_for`): while trying it out, the emails
  (one a line) of the people whose meetings record. Empty: every Teams meeting made here.
- **Show What Was Heard, For A Day** (`ai_minutes_show_heard`, off by default): while trying
  it out, the text Azure heard is kept 24 hours in the cache (`keep_heard`, never in the
  database) and shown to whoever writes the minutes, folded under the AI note in the MOM
  dialog ("What was heard in the meeting"), before and after saving, also when the AI found
  nothing to note. Untick it to keep only the MOM.
- **Turn The Talk Into Text With** (`speech_service`): **Azure Speech** (default) or **Teams
  transcript**.
- **Spoken Language** (`speech_language`): **Detect (Malayalam and English)** (default; no
  `locales` sent) or **Malayalam (ml-IN)**.
- **Words To Recognise** (`speech_phrases`): names and terms, one a line (e.g. Team Back
  Office, ERPNext). The meeting's people and client are added on their own.
- **Azure Speech Endpoint** and **Azure Speech Key** (`azure_speech_endpoint`, `https://…`;
  `azure_speech_key`, a Password field: encrypted, never sent to the browser). Required
  while the AI MOM is on with Azure Speech.
- **Test connection** (same page) also says which Microsoft permissions are still missing
  while the setting is on (Azure Speech: `OnlineMeetings.ReadWrite.All`,
  `OnlineMeetingRecording.Read.All`; Teams transcript: `OnlineMeetings.ReadWrite.All`,
  `OnlineMeetingTranscript.Read.All`).
- **HDS Hub Settings, `ai_jobs` → TBO Support → Meeting minutes** (`minutes` job): the model
  that writes the MOM. Pick a strong model that handles Malayalam well; without one the job
  uses TBO Support's usual providers. Usage is logged like every AI call.

The server needs a worker on the **long** queue (Frappe Cloud has one) and the
`imageio-ffmpeg` package (in `pyproject.toml`: a deploy installs it).

## Cost

Azure LLM Speech: about ₹33.45 an hour of audio (Central India, before GST). Each recording
is transcribed once; an AI failure reuses the text held in the cache.

## Privacy

- The recording stays in Microsoft 365 (the organizer's OneDrive / Teams, under the
  company's retention). TBO Support downloads it only to turn it into text and deletes its
  copy (MP4 and FLAC) at once; the text is held in the cache only until the draft is
  written. Only the MOM is kept, unless **Show What Was Heard, For A Day** is ticked: then
  the text stays in the cache for 24 hours, for the organizer to check the draft against.
- The audio goes to Azure Speech (the company's own resource, Central India); the text goes
  to the AI provider set for Meeting minutes (through the TBO AI gateway). Teams tells
  everyone in the meeting, customers too, that it is being recorded.

## For IT: what to set up in Microsoft 365

The Microsoft app is the one already chosen in HD Meeting Settings for Teams meetings
(**Microsoft 365 - TBO Support mailbox**; its client ID is in the Connected App).

1. **Graph application permissions**, with admin consent (Entra admin center → App
   registrations → the app → API permissions → Microsoft Graph → Application permissions):
   - `OnlineMeetings.ReadWrite.All`: find the Teams meeting and set it to record automatically.
   - `OnlineMeetingRecording.Read.All`: list and download its recordings.
   - (`OnlineMeetingTranscript.Read.All` only for the Teams transcript option.)
   Calendars.ReadWrite and User.Read.All stay as they are.
2. **Teams application access policy** for the app, granted to the group the Exchange
   ApplicationAccessPolicy uses (TBO Staff), so one group covers both. Everyone who
   schedules meetings in TBO Support must be a **direct** member (the Teams policy ignores
   nested groups). Changes take up to 30 minutes, group ones sometimes longer.

   ```powershell
   New-CsApplicationAccessPolicy -Identity "TBO-Support-Meetings" `
     -AppIds "<Application (client) ID>" `
     -Description "TBO Support: record Teams meetings and read their recordings"
   ```

   then grant it to that group (done for TBO Staff, December 2026). Check a person with
   `Test-ApplicationAccessPolicy` (Exchange) and by scheduling a test meeting (Teams).
3. **Teams meeting policy** for the organizers: **Meeting recording** On.
4. **Licences**: each organizer needs a Teams licence that can record. Meetings are made in
   the calendar of the person scheduling (HD Meeting Settings), so the organizer is that
   person.
5. **Azure Speech resource** (Speech service, Central India, Standard S0): its endpoint (the
   regional one works: `https://centralindia.api.cognitive.microsoft.com`) and a key, given
   to the TBO Support admin privately. Regenerate the key if it was ever shared in a chat.

## Trying it (on live)

1. Fill in the settings above, list the test organizer in **Only For These Organizers**,
   tick **Record Teams meetings and draft the MOM with AI**, save and run **Test connection**.
2. The test organizer schedules a Teams meeting on the Meetings page (**Add a Teams link**)
   a few minutes from now, with colleagues who agree to be recorded.
3. Join from Teams: the recording banner shows on its own. Talk for about 10 minutes the
   usual way (Malayalam and English), with names, amounts, dates and two or three actions
   with a person and a date, end the meeting and press **Stop** on it here (otherwise the
   draft waits for its planned end).
4. Within about five to ten minutes of **Stop** (Teams saving the recording, the next run,
   the transcription) the organizer gets the note, and the meeting shows **AI MOM ready to review**. Its AI MOM
   note (and the Error Log) says what went wrong otherwise.
5. Open **Review AI MOM**: check the English against what was said, especially anything
   "(to confirm)", pick the projects, fill any blank responsible or deadline, and save.
6. Compare with **Spoken Language: Malayalam (ml-IN)** on a second meeting if names or
   English words come out wrong; keep the better one. Then empty **Only For These
   Organizers** to record everyone's meetings.
