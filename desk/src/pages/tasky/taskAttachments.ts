// Checks and upload for a task's images and videos (docs/task-attachments.md). The rules
// come from the server, so the browser and server checks can't drift apart.
import { __ } from "@/translation";
import { FileUploadHandler } from "frappe-ui";

/** MediaItem["kind"] in MediaLightbox.vue */
type Kind = "image" | "video";

export interface AttachmentRules {
  limits: Record<Kind, number>;
  extensions: Record<Kind, string[]>;
}

export function acceptList(rules?: AttachmentRules) {
  return [
    ...(rules?.extensions.image ?? []),
    ...(rules?.extensions.video ?? []),
  ]
    .map((e) => `.${e}`)
    .join(",");
}

function typeList(rules: AttachmentRules | undefined, kind: Kind) {
  return (rules?.extensions[kind] ?? []).map((e) => e.toUpperCase()).join(", ");
}

function megabytes(bytes: number) {
  return String(Math.floor(bytes / 1024 / 1024));
}

export function attachmentHint(rules?: AttachmentRules) {
  if (!rules) return "";
  return __(
    "Images ({0}) up to {1} MB, videos ({2}) up to {3} MB. You can also drop files here.",
    typeList(rules, "image"),
    megabytes(rules.limits.image),
    typeList(rules, "video"),
    megabytes(rules.limits.video)
  );
}

function extension(name: string) {
  return name.includes(".") ? name.split(".").pop()!.toLowerCase() : "";
}

/** Why the server would refuse the file, said before it is sent; null when it looks fine. */
export function attachmentProblem(
  file: File,
  rules?: AttachmentRules
): string | null {
  const ext = extension(file.name);
  const kind = (["image", "video"] as const).find((k) =>
    rules?.extensions[k].includes(ext)
  );
  if (!rules || !kind)
    return __(
      "{0} isn't an image or a video. Attach {1} or {2} files.",
      file.name,
      typeList(rules, "image"),
      typeList(rules, "video")
    );
  const limit = rules.limits[kind];
  if (file.size > limit)
    return kind === "image"
      ? __(
          "{0} is over {1} MB. Crop it or save it as JPG and try again.",
          file.name,
          megabytes(limit)
        )
      : __(
          "{0} is over {1} MB. Trim the recording and try again.",
          file.name,
          megabytes(limit)
        );
  return null;
}

/** Uploads one file to the task; rejects with the server's reason. */
export function uploadTaskFile(
  task: string,
  file: File,
  onProgress?: (percent: number) => void
) {
  const endpoint = `/api/method/helpdesk.api.task_attachments.upload_task_attachment?${new URLSearchParams(
    { task }
  )}`;
  const handler = new FileUploadHandler();
  if (onProgress)
    handler.on("progress", (p: { uploaded: number; total: number }) =>
      onProgress(Math.round((p.uploaded / p.total) * 100))
    );
  return handler.upload(file, { upload_endpoint: endpoint, private: true });
}
