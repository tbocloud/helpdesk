<template>
  <!-- a lead's files, looked at on the page: PDFs, pictures, text and CSV shown here;
       Office files and ZIPs are downloaded (a private file can't go to an online viewer) -->
  <Dialog
    :open="open"
    size="5xl"
    :title="title"
    @update:open="(value: boolean) => emit('update:open', value)"
  >
    <div class="flex flex-col gap-3">
      <!-- several files of one document: pick which one to look at -->
      <div
        v-if="files.length > 1"
        class="flex flex-wrap gap-2"
        role="tablist"
        :aria-label="__('Files')"
      >
        <button
          v-for="file in files"
          :key="file.name"
          type="button"
          role="tab"
          :aria-selected="file.name === current?.name"
          class="inline-flex min-h-[36px] max-w-[16rem] items-center gap-1.5 rounded-full border px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
          :class="
            file.name === current?.name
              ? 'border-brand bg-brand-soft font-medium text-ink-gray-9'
              : 'border-outline-gray-2 text-ink-gray-7 hover:bg-surface-gray-1'
          "
          @click="selected = file.name"
        >
          <LucidePaperclip class="size-3.5 shrink-0" aria-hidden="true" />
          <span class="truncate">{{ shownName(file.file_name) }}</span>
        </button>
      </div>

      <template v-if="current">
        <div
          class="flex min-h-[60vh] items-center justify-center overflow-hidden rounded-lg border border-outline-gray-2 bg-surface-gray-1"
        >
          <iframe
            v-if="kind === 'pdf'"
            :key="url"
            :src="url"
            :title="current.file_name"
            class="h-[70vh] w-full bg-white"
          />
          <img
            v-else-if="kind === 'image'"
            :key="url"
            :src="url"
            :alt="current.file_name"
            class="max-h-[70vh] max-w-full object-contain"
          />
          <div
            v-else-if="kind === 'text'"
            class="h-[70vh] w-full overflow-auto bg-white"
          >
            <p
              v-if="text.loading"
              class="p-4 text-sm text-ink-gray-6"
              aria-busy="true"
            >
              {{ __("Loading…") }}
            </p>
            <p v-else-if="text.error" class="p-4 text-sm text-ink-red-4">
              {{ text.error }}
            </p>
            <pre
              v-else
              class="whitespace-pre-wrap break-words p-4 font-mono text-xs text-ink-gray-8"
              >{{ text.body }}</pre
            >
          </div>
          <div
            v-else
            class="flex max-w-md flex-col items-center gap-3 p-6 text-center"
          >
            <LucideFileText
              class="size-10 text-ink-gray-5"
              aria-hidden="true"
            />
            <p class="text-sm text-ink-gray-7">
              {{
                __(
                  "{0} can't be shown in the browser. Download it to open it in Word, Excel or PowerPoint.",
                  current.file_name
                )
              }}
            </p>
          </div>
        </div>

        <div class="flex flex-wrap items-center justify-end gap-2">
          <span
            class="mr-auto min-w-0 truncate text-sm text-ink-gray-6"
            :title="current.file_name"
            >{{ current.file_name }}</span
          >
          <!-- removing asks once more: the file goes from the lead for everyone -->
          <template v-if="current.can_delete">
            <template v-if="confirming">
              <span class="text-sm text-ink-gray-7">{{
                current.brings_back
                  ? __(
                      "Remove it? {0} goes back to how it was before it was sent.",
                      current.brings_back
                    )
                  : __("Remove this file?")
              }}</span>
              <Button
                theme="red"
                variant="solid"
                :label="__('Remove')"
                :loading="removing"
                @click="remove"
              />
              <Button
                variant="ghost"
                :label="__('Keep')"
                @click="confirming = false"
              />
            </template>
            <Button
              v-else
              theme="red"
              variant="subtle"
              :label="__('Remove')"
              @click="confirming = true"
            >
              <template #prefix>
                <LucideTrash2 class="size-4" aria-hidden="true" />
              </template>
            </Button>
          </template>
          <a
            :href="url"
            target="_blank"
            rel="noopener"
            class="inline-flex h-8 items-center gap-1.5 rounded-md px-3 text-sm text-ink-gray-8 hover:bg-surface-gray-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
          >
            <LucideExternalLink class="size-4" aria-hidden="true" />
            {{ __("Open in new tab") }}
          </a>
          <a
            :href="url"
            :download="current.file_name"
            class="inline-flex h-8 items-center gap-1.5 rounded-md bg-surface-gray-7 px-3 text-sm font-medium text-ink-white hover:bg-surface-gray-6 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
          >
            <LucideDownload class="size-4" aria-hidden="true" />
            {{ __("Download") }}
          </a>
        </div>
      </template>
      <p v-else class="py-10 text-center text-sm text-ink-gray-6">
        {{ __("No files attached yet.") }}
      </p>
    </div>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, call, Dialog, toast } from "frappe-ui";
import { computed, reactive, ref, watch } from "vue";
import LucideDownload from "~icons/lucide/download";
import LucideExternalLink from "~icons/lucide/external-link";
import LucideFileText from "~icons/lucide/file-text";
import LucidePaperclip from "~icons/lucide/paperclip";
import LucideTrash2 from "~icons/lucide/trash-2";
import { leadFileUrl } from "./leadFiles";

/** A file kept on the lead (get_lead_files): its File name and its file name. */
export interface ViewedFile {
  name: string;
  file_name: string;
  /** the person may remove it (get_lead_files, or the step may be brought back) */
  can_delete?: boolean;
  /** the file a document was sent outside with: removing it first sets the document back
   *  (bring_back_step) to what it was; the document type */
  brings_back?: string;
}

const props = defineProps<{
  open: boolean;
  leadId: string;
  title: string;
  files: ViewedFile[];
  /** the file shown first; else the newest */
  start?: string | null;
  /** taken off the front of each name in the picker ("Proposal - ") */
  prefix?: string;
}>();
const emit = defineEmits<{
  "update:open": [value: boolean];
  /** a file removed from the lead: the list is read again; `undone`: its document was set
   *  back, so the chain is read again too */
  removed: [file: string, undone: boolean];
}>();

const selected = ref<string | null>(null);
watch(
  () => [props.open, props.start] as const,
  ([open]) => {
    if (open) selected.value = props.start || props.files[0]?.name || null;
  },
  { immediate: true }
);
const confirming = ref(false);
const removing = ref(false);
watch(selected, () => (confirming.value = false));
async function remove() {
  const file = current.value;
  if (!file) return;
  removing.value = true;
  try {
    if (file.brings_back) {
      // the status first: the sent record keeps its file, so the file goes after it
      await call("helpdesk.api.proposals.bring_back_step", {
        lead: props.leadId,
        document_type: file.brings_back,
      });
      try {
        await call("helpdesk.api.leads.delete_lead_file", {
          lead: props.leadId,
          file: file.name,
        });
      } catch {
        // set back all the same; the file stays in the lead's Attachments
      }
    } else {
      await call("helpdesk.api.leads.delete_lead_file", {
        lead: props.leadId,
        file: file.name,
      });
    }
    toast.success(
      file.brings_back
        ? __("Removed {0}; {1} is set back", file.file_name, file.brings_back)
        : __("Removed {0}", file.file_name)
    );
    confirming.value = false;
    const rest = props.files.filter((f) => f.name !== file.name);
    selected.value = rest[0]?.name ?? null;
    emit("removed", file.name, !!file.brings_back);
    if (!rest.length) emit("update:open", false);
  } catch (e) {
    toast.error(errorText(e, __("Couldn't remove {0}.", file.file_name)));
  } finally {
    removing.value = false;
  }
}

const current = computed(
  () =>
    props.files.find((f) => f.name === selected.value) ?? props.files[0] ?? null
);
const url = computed(() =>
  current.value
    ? leadFileUrl(props.leadId, current.value.name, current.value.file_name)
    : ""
);

const IMAGES = ["png", "jpg", "jpeg", "webp", "gif"];
const TEXTS = ["txt", "csv"];
const kind = computed(() => {
  const ext = (current.value?.file_name.split(".").pop() || "").toLowerCase();
  if (ext === "pdf") return "pdf";
  if (IMAGES.includes(ext)) return "image";
  if (TEXTS.includes(ext)) return "text";
  return "other";
});

function shownName(name: string) {
  return props.prefix && name.startsWith(props.prefix)
    ? name.slice(props.prefix.length)
    : name;
}

// text and CSV come as plain bytes to save: read here and shown as text
const MAX_TEXT = 500_000;
const text = reactive({ loading: false, error: "", body: "" });
watch(
  () => (props.open && kind.value === "text" ? url.value : ""),
  async (address) => {
    if (!address) return;
    Object.assign(text, { loading: true, error: "", body: "" });
    try {
      const response = await fetch(address, { credentials: "same-origin" });
      if (!response.ok) throw new Error(String(response.status));
      const body = await response.text();
      text.body =
        body.length > MAX_TEXT
          ? body.slice(0, MAX_TEXT) +
            "\n\n" +
            __("… the rest is in the downloaded file.")
          : body;
    } catch {
      text.error = __("Couldn't load this file. Try Download instead.");
    } finally {
      text.loading = false;
    }
  },
  { immediate: true }
);
</script>
