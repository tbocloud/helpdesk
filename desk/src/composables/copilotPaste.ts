import { __ } from "@/translation";
import { FileUploadHandler, toast } from "frappe-ui";
import { computed, ref, type Ref } from "vue";

export interface CopilotFile {
  name: string;
  file_name: string;
}

/** The files on the clipboard, or none when it is text to type. Word and Excel put a picture of
 * the copied text beside the text itself: that is text. */
export function pastedFiles(data: DataTransfer | null): File[] {
  if (!data) return [];
  if (data.getData("text/plain").trim() && data.getData("text/html")) return [];
  return Array.from(data.files);
}

/** A screenshot comes as "image.png" each time: the time tells them apart. */
export function pastedName(file: File, now = new Date(), index = 0): string {
  if (!/^image\.\w+$/i.test(file.name)) return file.name;
  const two = (n: number) => String(n).padStart(2, "0");
  const time = [now.getHours(), now.getMinutes(), now.getSeconds()]
    .map(two)
    .join("-");
  const extension = file.name.split(".").pop();
  return `screenshot-${time}${index ? `-${index + 1}` : ""}.${extension}`;
}

/** the upload's own refusal (too big, not allowed) instead of a spinner that ends in nothing */
export function uploadFailed(error: unknown) {
  const text =
    (error as { messages?: string[]; message?: string })?.messages?.[0] ||
    (error as { message?: string })?.message;
  toast.error(text || __("The file could not be attached."));
}

/** Cmd+V / Ctrl+V of a screenshot or file in a Copilot message box: uploaded as the paperclip does.
 * `chat` is the chat it goes to; a file that arrives after another chat was opened is left out. */
export function useCopilotPaste(chat: () => string, files: Ref<CopilotFile[]>) {
  const waiting = ref(0);

  async function onPaste(event: ClipboardEvent) {
    const pasted = pastedFiles(event.clipboardData);
    if (!pasted.length) return;
    event.preventDefault();
    const to = chat();
    if (!to) {
      toast.error(__("The chat is still opening. Paste again in a moment."));
      return;
    }
    const now = new Date();
    waiting.value += pasted.length;
    for (const [index, file] of pasted.entries()) {
      try {
        const named = new File([file], pastedName(file, now, index), {
          type: file.type,
        });
        const saved = await new FileUploadHandler().upload(named, {
          docname: to,
          method: "helpdesk.api.copilot_chat.attach",
          private: true,
        });
        if (chat() === to) files.value.push(saved);
      } catch (error) {
        uploadFailed(error);
      } finally {
        waiting.value -= 1;
      }
    }
  }

  return { onPaste, pasting: computed(() => waiting.value > 0) };
}
