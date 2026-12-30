/**
 * A file for an Attach field of an HR record: picked here, sent to the ERP site as a private
 * file, and its address there handed back to go in the field, saved with the record.
 */
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { createResource } from "frappe-ui";
import { ref } from "vue";

const MAX_BYTES = 10 * 1024 * 1024;
/** the pictures the hub opens in the browser (leads.py PHOTO_TYPES) */
export const PICTURES = "image/jpeg,image/png,image/webp";

export type FileTarget = {
  /** the record the file goes on: its doctype, and its name once saved */
  doctype: string;
  name?: string | null;
  fieldname: string;
};

export function useHrFile(
  target: () => FileTarget,
  done: (url: string) => void
) {
  const error = ref("");

  const upload = createResource({
    url: "helpdesk.api.hr_actions.attach_hr_file",
    onSuccess(data: { file_url: string }) {
      done(data.file_url);
    },
    onError(e: unknown) {
      error.value = errorText(e, __("The ERP site didn't take the file."));
    },
  });

  /** Send the file picked in a file input (its change event). */
  function send(event: Event) {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = "";
    error.value = "";
    if (!file) return;
    if (file.size > MAX_BYTES) {
      error.value = __("A file can be at most 10 MB.");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const { doctype, name, fieldname } = target();
      upload.submit({
        doctype,
        name: name || undefined,
        fieldname,
        filename: file.name,
        content_base64: String(reader.result).split(",")[1] ?? "",
      });
    };
    reader.onerror = () => {
      error.value = __("Couldn't read that file.");
    };
    reader.readAsDataURL(file);
  }

  return { error, upload, send };
}
