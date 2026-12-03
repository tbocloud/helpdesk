# Task attachments: images, videos and documents

People attach screenshots, screen recordings and documents (a PDF, a Word, Excel or
PowerPoint file, a CSV or a text file) to a task, so they can show an issue or the finished
work instead of only describing it. Documents were added on 2026-12-03 at the owner's request
("unable to add files when creating and completing a task"). Everyone who can see the task
sees them. Files for the whole project (briefs, prompts, PDFs) belong in
[project files](project-files.md) instead.

## Where it is in the app

- **Task details** (`TaskDetailDialog.vue`, see [workspace-pages.md](workspace-pages.md)): an
  **Attachments** section under the description (`components/TaskAttachments.vue`).
  - **Heading**: the count, and an **Add** button for people who may upload. Add opens the
    file picker (several files at once), limited to the allowed types. Files can also be
    dropped on the section, which shows a brand ring while files are dragged over it.
  - **Grid**: three columns (four from `sm`), square tiles. Images show with `object-cover`
    and their file name as alt text. Videos show their first frame (`<video
    preload="metadata">` at `#t=0.1`) under a play icon. Each tile is a button: "Open
    <name>" or "Play <name>".
  - **Documents**: a list under the grid, one row each: the file-type icon (`fileIcon`), the
    name (opens in a new tab), the size, a Download link (`downloadHref`) and, for people
    who may delete, Remove, which turns into a red "Remove file" to confirm. Documents
    don't go to the lightbox.
  - **Uploads**: one at a time, each with its name and a progress bar
    (`FileUploadHandler`'s progress events). A refused file stays in the list with the reason
    and a dismiss button; the others still upload. A toast says how many were added.
  - **Hint** under the grid (for uploaders): the allowed types and both limits in MB, and
    that files can be dropped. The types and limits come from the server
    (`list_task_attachments`), so the browser and server checks can't drift apart.
  - **States**: a skeleton grid while loading; "Couldn't load the attachments." with Retry;
    "No attachments yet." (plus "Add a screenshot, a screen recording or a document to show
    the issue or the work." for uploaders).
  - Adding or removing a file reloads the task's **Activity** (a "Attached <name>" or
    "Removed <name>" note) and tells the opener the task changed, so a board reloads its
    count.
- **New task** (`NewTaskDialog.vue`): an **Attachments** picker under the checkboxes
  (`components/PendingAttachments.vue`). The task doesn't exist yet, so the files wait in the
  dialog: Add (or drop) checks each one against `attachment_rules` (types and limits) and
  lists it with its size and a remove button; a refused file shows its reason with a dismiss
  button. After `add_task` succeeds the files upload one at a time to the new task, the
  button reading "Attaching 2 of 3…". A file the server refuses doesn't undo the task: the
  dialog still closes, and a warning toast names what wasn't attached, to add from the
  task's details. If the rules can't load, Add stays disabled and the hint says files can
  be added from the task once it's created.
- **Complete task / Send for review** (`CompleteTaskDialog.vue`): the same
  `TaskAttachments` section as the task details, under Notes, so a screenshot of the finished
  work goes with the completion. Files upload straight to the task (they stay if the
  dialog is cancelled). The dialog emits `attachments-changed`, so the board reloads its
  count and the task details behind it reload their grid (`TaskAttachments` exposes
  `reload`) and activity.
- **Shared checks** (`desk/src/pages/tasky/taskAttachments.ts`): `attachmentProblem`,
  `attachmentHint`, `acceptList` and `uploadTaskFile`, used by both components so the
  messages and upload endpoint are the same everywhere.
- **Lightbox** (`desk/src/components/MediaLightbox.vue`): a frappe-ui `Dialog` (size `4xl`)
  over the task details, titled with the file name. It traps focus and Esc closes it (only
  the lightbox; the task details stay open). Left and right arrows, and the Previous / Next
  buttons, step through the task's files and wrap around; the arrows are left alone while a
  video, input or text field has focus, so they still seek. "2 of 5", who added it and the
  size sit above the media. Videos play with native controls. **Download** (right) uses
  `downloadHref` from `projectFiles.ts`, so S3 files save instead of opening. **Remove**
  (left, away from Download) for people who may delete asks "Remove it for everyone?" with
  Keep / Remove file; after removing, the lightbox shows the next file or closes when none
  is left. The component takes generic `MediaItem`s, so other screens can reuse it.
- **Board cards** (`Kanban.vue`): a paperclip and the count (images, videos and documents),
  when the task has any.

## What can be attached

| Kind | Extensions | Limit (`helpdesk/api/task_attachments.py`) |
| --- | --- | --- |
| Image | png, jpg, jpeg, webp, gif | `MAX_IMAGE_BYTES` = 10 MB |
| Video | mp4, webm, mov | `MAX_VIDEO_BYTES` = 50 MB |
| Document | pdf, doc, docx, xls, xlsx, ppt, pptx, csv, txt | `MAX_DOCUMENT_BYTES` = 25 MB |

- **Type check (server)**: `check_media` takes the extension (any case) and then reads the
  file's first bytes (`sniff_format`): PNG `89 50 4E 47 0D 0A 1A 0A`, JPEG `FF D8 FF`, GIF
  `GIF87a`/`GIF89a`, WebP `RIFF....WEBP`, WebM `1A 45 DF A3` (EBML), and MP4/MOV an ISO
  BMFF box (`ftyp` at byte 4, or an old QuickTime file's `moov`, `mdat`, `wide`, `free`,
  `skip` or `pnot`). The bytes must match the extension: a program renamed to `.png`, a JPEG
  saved as `.png` or an MP4 renamed to `.webm` is refused with "<name> isn't a real PNG
  file. Export it again and attach that." MP4 and MOV share a container, so either name
  passes for either. Documents: PDF `%PDF-`; docx, xlsx and pptx a zip package (`PK 03 04`);
  doc, xls and ppt an OLE compound file (`D0 CF 11 E0 A1 B1 1A E1`); csv and txt have no
  magic number, so they pass when the first 8 KB hold no NUL byte (a program renamed to
  `.txt` doesn't). Frappe itself opens an uploaded PDF, so a broken one is refused too. SVG,
  HTML and zip are not taken: the first two can carry scripts, and a zip can hold anything.
- **Size**: the limit for the file's kind, capped by the site's own limit
  (`upload_limits()` = `min(MAX_*_BYTES, get_max_file_size())`). The browser checks the same
  numbers (returned by `list_task_attachments`) before sending a file and says what to do
  ("Trim the recording and try again").
- **The site limit comes first.** Frappe sets the request's `max_content_length` to the site's
  Max File Size (System Settings, else `max_file_size` in site config, else 25 MB), so a
  bigger request is refused before this module runs. That is why the limits shown are
  capped by it: on a site left at 25 MB, videos are limited to 25 MB. **Owner setting:** to
  take 50 MB videos, set System Settings → Max File Size to 50 (MB), and check that the
  server's nginx `client_max_body_size` allows at least 50m.

## Who can do what

| Action | Who | Where |
| --- | --- | --- |
| See the files, open, download | Anyone who can read the task | `list_task_attachments`; Frappe's File permission |
| Add | Whoever may change the task: its assignees, the project's lead, managers and coordinators, admins (Task write permission, `task_has_permission`); and the person who created it | `can_upload` |
| Remove | The person who added it, the project's lead and managers, admins | `delete_task_attachment` |

People who only see the task (a Project Manager on the team who isn't on it, a teammate who
sees all tasks) can look but not add: a screenshot is part of the work on the task, so it
comes from the people doing or running it. They can still comment. The task's creator may
add files even when it is given to someone else, so the files picked in New task can be
uploaded to it.

### How opening a private file is authorised

Each file is a private Frappe File attached to the Task. `/private/files/...` and the S3
route `helpdesk.storage.s3.download` both call `File.is_downloadable()`, which for an
attached private file checks read permission on the Task, i.e. `task_has_permission`
(`helpdesk/tasky/permissions.py`). So an assignee and the project's managers can open it,
and someone outside the project (or behind a department wall) can't. The uploader can
always open their own file (Frappe's owner rule). There is no File `has_permission` hook.

## Storage

- `add_task_attachment` inserts a File (`attached_to_doctype = "Task"`, `is_private = 1`)
  with `ignore_permissions`, after its own checks, so the site's File rules (size,
  duplicate content reuse) apply as for any attachment.
- **S3 (HD File Storage Settings)**: the File `after_insert` hook moves new attachments to the
  bucket when their document type is listed. **Owner setting:** add **Task** to the settings'
  document types to keep task attachments in the bucket. Their `file_url` becomes the
  download route, which the grid and lightbox use as is (`<video>` follows the redirect to
  the signed URL).
- Deleting a task deletes its files (Frappe removes a document's attachments).
- Thumbnails are the full image scaled by the browser (`loading="lazy"`); there is no
  separate thumbnail file.

## API (`helpdesk/api/task_attachments.py`)

| Method | Notes |
| --- | --- |
| `list_task_attachments(task)` | `{attachments: [{name, file_name, file_url, file_size, kind, uploaded_by, uploaded_by_name, creation, can_delete}], can_upload, limits: {image, video, document}, extensions: {image, video, document}}`, newest first. Only the allowed types; any other file attached to the task elsewhere is left out. |
| `attachment_rules()` | `{limits, extensions}`, the same as in `list_task_attachments`, for New task, where there is no task yet. |
| `upload_task_attachment(task)` | POST, multipart field `file` (frappe-ui `FileUploadHandler` with `upload_endpoint`; its own `folder`, `is_private` fields are ignored). Returns `{name, file_url, kind}`. |
| `delete_task_attachment(task, file)` | POST. Refuses a file attached to another task. |
| `attachment_counts(tasks)` | Not whitelisted. `{task: count}` of images, videos and documents, used by `get_kanban_tasks` for `attachment_count` on each card. |

Adding and removing write an Info comment on the task ("Attached <name>", "Removed
<name>"), which the activity shows as a note.

## Tests

`helpdesk/tests/test_task_attachments.py` (helper `make_task_attachment` in
`helpdesk/test_utils.py`): an assignee attaches an image and a video privately and the list
shape, every allowed format, every document type (`blank_pdf` for the PDF), refused types and renamed files, the per-kind limit and the site
cap, an outsider can't list, upload or open (`is_downloadable`) while assignees and the
manager can, someone who only sees the task can't upload, the creator of a task given to
someone else can (and `attachment_rules` matches the list's), removal rules, a file from another
task, the multipart endpoint through `frappe.call`, and the board count.
