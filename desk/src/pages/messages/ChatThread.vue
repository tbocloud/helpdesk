<template>
  <div class="flex h-full min-h-0">
    <div class="flex min-w-0 flex-1 flex-col">
      <!-- header -->
      <div
        class="flex flex-wrap items-center gap-2 border-b border-outline-gray-2 px-4 py-2.5"
      >
        <Button
          class="md:hidden"
          variant="ghost"
          :label="__('Back')"
          icon-left="lucide-arrow-left"
          @click="emit('back')"
        />
        <div v-if="chat" class="min-w-0 flex-1">
          <div class="truncate text-lg font-semibold text-ink-gray-9">
            {{ chat.contact_name }}
          </div>
          <div class="flex flex-wrap items-center gap-1">
            <Badge :label="chat.channel" theme="gray" size="sm" />
            <Badge
              :label="stateLabel(chat.state)"
              :theme="chat.state === 'AI talking' ? 'blue' : 'gray'"
              size="sm"
            />
            <Badge
              v-if="chat.window"
              :label="windowText"
              :theme="
                chat.window.open
                  ? 'green'
                  : chat.window.people
                  ? 'orange'
                  : 'red'
              "
              size="sm"
            />
          </div>
        </div>
        <div v-if="chat" class="flex flex-wrap gap-2">
          <Button
            v-if="chat.state === 'AI talking'"
            :label="__('I\'ll answer')"
            :loading="busy === 'take'"
            @click="takeOver"
          />
          <Button
            v-if="data?.can_move_to_support"
            :label="__('Move to Support')"
            :loading="busy === 'move'"
            @click="confirmMove = true"
          />
          <Button
            v-if="!data?.spam"
            :label="__('Mark as spam')"
            :loading="busy === 'spam'"
            @click="confirmSpam = true"
          />
          <Button
            v-else
            :label="__('Not spam')"
            :loading="busy === 'spam'"
            @click="clearSpam"
          />
          <Button
            :label="__('Summarise')"
            :loading="busy === 'summary'"
            @click="summarise"
          />
          <Button
            v-if="chat.ticket"
            variant="ghost"
            :label="__('Ticket #{0}', chat.ticket)"
            @click="openTicket"
          />
        </div>
      </div>

      <!-- phase 34: the chat's purpose, as the AI read it or a person chose; a person may change it -->
      <div
        v-if="purpose"
        class="flex flex-wrap items-center gap-2 border-b border-outline-gray-1 px-4 py-2 text-p-sm"
      >
        <span class="text-ink-gray-5">{{ __("Purpose") }}</span>
        <Badge
          v-if="purpose.unsure"
          :label="__('AI unsure')"
          theme="orange"
          size="sm"
        />
        <select
          v-model="chosenPurpose"
          class="rounded border border-outline-gray-2 px-2 py-1 text-p-sm"
          :aria-label="__('Change the purpose')"
          :disabled="busy === 'purpose'"
          @change="changePurpose"
        >
          <option value="">{{ __("Not set") }}</option>
          <option v-for="c in purpose.choices" :key="c.name" :value="c.name">
            {{ c.label }}
          </option>
        </select>
        <span v-if="purpose.purpose && !purpose.set_by" class="text-ink-gray-5">
          {{ __("AI, {0}% sure", String(purpose.sure)) }}
        </span>
        <span v-else-if="purpose.set_by" class="text-ink-gray-5">
          {{ __("set by {0}", purpose.set_by) }}
        </span>
        <span v-if="purpose.mode" class="text-ink-gray-5">
          · {{ __("AI: {0}", modeLabel(purpose.mode)) }}
        </span>
        <Button
          size="sm"
          variant="ghost"
          :label="__('Read again')"
          :loading="busy === 'read'"
          @click="readAgain"
        />
      </div>
      <div
        v-if="purpose?.suggestion"
        class="mx-4 mt-2 flex flex-wrap items-center gap-2 rounded-lg bg-surface-blue-1 px-3 py-2 text-p-sm text-ink-gray-8"
      >
        <span>{{ __("The AI suggests: {0}", purpose.suggestion) }}</span>
        <Button
          size="sm"
          variant="solid"
          :label="__('Do it')"
          :loading="busy === 'suggest'"
          @click="acceptSuggestion"
        />
        <Button size="sm" :label="__('Dismiss')" @click="dismissSuggestion" />
      </div>
      <div
        v-if="purpose?.handover_reason"
        class="mx-4 mt-2 text-center text-xs text-ink-gray-5"
      >
        {{ __("Handed over: {0}", purpose.handover_reason) }}
      </div>

      <div
        v-if="data?.spam"
        class="mx-4 mt-2 rounded-lg bg-surface-amber-1 px-3 py-2 text-p-sm text-ink-gray-8"
      >
        {{
          __(
            "Marked as spam by {0} {1}. New messages from this contact are still kept here, but open no ticket and get no AI reply. Not spam takes the mark off.",
            data.spam.by || __("someone"),
            data.spam.at ? dayjs(data.spam.at).fromNow() : ""
          )
        }}
      </div>

      <div
        v-if="notice"
        class="mx-4 mt-2 rounded-lg px-3 py-2 text-p-sm"
        :class="
          notice.ok
            ? 'bg-surface-green-1 text-ink-green-4'
            : 'bg-surface-red-1 text-ink-red-4'
        "
      >
        {{ notice.text }}
      </div>

      <!-- messages -->
      <div ref="scroller" class="min-h-0 flex-1 overflow-y-auto px-4 py-3">
        <div v-if="!data && loading" class="text-p-sm text-ink-gray-5">
          {{ __("Loading…") }}
        </div>
        <template v-for="(m, i) in messages" :key="m.name">
          <!-- Chatwoot's history copied in (phase 36.6): one line above the copied messages -->
          <div
            v-if="startsCopied(i)"
            class="mb-2 text-center text-xs text-ink-gray-5"
          >
            {{ __("Earlier messages copied from Chatwoot") }}
          </div>
          <div class="mb-2 flex" :class="placeOf(m)">
            <!-- Chatwoot's own lines and the system's -->
            <div
              v-if="m.kind === 'Activity' || m.from === 'System'"
              class="max-w-[80%] text-center text-xs text-ink-gray-5"
            >
              {{ m.text }} · {{ timeOf(m.sent_at) }}
            </div>
            <div
              v-else
              class="max-w-[80%] rounded-xl px-3 py-2"
              :class="bubbleOf(m)"
            >
              <div class="mb-0.5 text-xs text-ink-gray-5">
                {{ whoOf(m) }} · {{ timeOf(m.sent_at) }}
              </div>
              <div
                v-if="m.text"
                class="whitespace-pre-wrap break-words text-p-base text-ink-gray-9"
              >
                {{ m.text }}
              </div>
              <div v-for="(f, i) in m.files" :key="i" class="mt-1">
                <a
                  v-if="f.type === 'Image' && f.url"
                  :href="f.url"
                  target="_blank"
                  rel="noopener"
                >
                  <img
                    :src="f.url"
                    :alt="f.name || __('Picture')"
                    class="max-h-60 rounded-lg"
                  />
                </a>
                <audio
                  v-else-if="f.type === 'Audio' && f.url"
                  :src="f.url"
                  controls
                  class="max-w-full"
                />
                <video
                  v-else-if="f.type === 'Video' && f.url"
                  :src="f.url"
                  controls
                  class="max-h-60 max-w-full rounded-lg"
                />
                <a
                  v-else-if="f.url"
                  :href="f.url"
                  target="_blank"
                  rel="noopener"
                  class="text-p-sm text-ink-blue-3 underline"
                  >{{ f.name || __("File") }}</a
                >
                <a
                  v-else-if="f.link"
                  :href="f.link"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="text-p-sm text-ink-blue-3 underline"
                  >{{ f.note || __("Location") }}</a
                >
                <div v-else class="text-p-sm italic text-ink-gray-6">
                  {{ f.note || __("{0} (not kept)", f.type) }}
                </div>
                <!-- what the AI read of it (phase 35) -->
                <div v-if="f.ai" class="mt-1 text-p-sm">
                  <div
                    v-if="f.ai.status === 'Waiting'"
                    class="italic text-ink-gray-5"
                  >
                    {{
                      f.type === "Audio"
                        ? __("Turning into text…")
                        : __("Reading…")
                    }}
                  </div>
                  <template v-else-if="f.ai.status === 'Read'">
                    <div
                      v-if="f.type === 'Audio'"
                      class="whitespace-pre-wrap break-words text-ink-gray-8"
                    >
                      <span
                        v-if="f.ai.language"
                        class="mr-1 rounded bg-surface-gray-3 px-1 text-xs uppercase text-ink-gray-6"
                        >{{ f.ai.language }}</span
                      >{{ f.ai.transcript || __("No words heard.") }}
                    </div>
                    <div
                      v-if="f.ai.english"
                      class="mt-1 whitespace-pre-wrap break-words text-ink-gray-6"
                    >
                      <span class="font-medium">{{ __("In English") }}:</span>
                      {{ f.ai.english }}
                    </div>
                    <details v-if="f.ai.reading" class="mt-1">
                      <summary class="cursor-pointer text-xs text-ink-gray-6">
                        {{
                          f.ai.kind
                            ? __("What the AI read: {0}", __(f.ai.kind))
                            : __("What the AI read")
                        }}
                      </summary>
                      <div
                        class="mt-1 max-h-60 overflow-y-auto whitespace-pre-wrap break-words text-ink-gray-7"
                      >
                        {{ f.ai.reading }}
                      </div>
                    </details>
                    <div
                      v-if="Object.keys(f.ai.cv || {}).length"
                      class="mt-1 rounded-lg bg-surface-gray-2 px-2 py-1"
                    >
                      <div class="text-xs font-medium text-ink-gray-7">
                        {{ __("CV, for HR") }}
                      </div>
                      <div
                        v-for="(value, key) in f.ai.cv"
                        :key="key"
                        class="text-xs text-ink-gray-7"
                      >
                        <span class="text-ink-gray-5">{{ cvLabel(key) }}:</span>
                        {{ value }}
                      </div>
                    </div>
                    <div
                      v-else-if="f.ai.cv_hidden"
                      class="mt-1 text-xs italic text-ink-gray-5"
                    >
                      {{ __("A CV: its key facts are shown to the HR team.") }}
                    </div>
                  </template>
                  <div
                    v-else-if="f.ai.note"
                    class="text-xs italic text-ink-gray-5"
                  >
                    {{ f.ai.note }}
                  </div>
                </div>
              </div>
              <div
                v-if="m.shared && m.shared.length"
                class="mt-1 text-xs text-ink-gray-6"
              >
                {{
                  __(
                    "Shared our post: {0}",
                    m.shared.map((item) => item.title).join(", ")
                  )
                }}
              </div>
              <div
                v-if="m.direction === 'Out' && m.kind !== 'Note' && m.status"
                class="mt-0.5 text-right text-xs"
                :class="
                  m.status === 'Failed'
                    ? 'text-ink-red-4'
                    : m.status === 'Read'
                    ? 'font-medium text-ink-gray-7'
                    : 'text-ink-gray-6'
                "
                :title="m.error"
              >
                {{ statusText(m) }}
              </div>
            </div>
          </div>
        </template>
      </div>

      <!-- reply box -->
      <div class="border-t border-outline-gray-2 px-4 py-3">
        <div
          v-if="windowClosed && !asNote"
          class="mb-2 rounded-lg bg-surface-amber-1 px-3 py-2 text-p-sm text-ink-gray-8"
        >
          {{
            isWhatsApp
              ? __(
                  "The 24-hour window closed {0}. WhatsApp takes only an approved template now. You can still add an internal note.",
                  closedWhen
                )
              : chat?.window?.direct
              ? __(
                  "The 24-hour window closed {0}. Instagram and Facebook take no more replies from here: reply by email. You can still add an internal note.",
                  closedWhen
                )
              : __(
                  "The 24-hour window closed {0}. Instagram and Facebook take no more replies from here; a person may still answer in TBO Chat within 7 days. You can still add an internal note.",
                  closedWhen
                )
          }}
          <Button
            v-if="isWhatsApp"
            class="mt-2"
            size="sm"
            variant="solid"
            :label="__('Send a template')"
            @click="openTemplates"
          />
        </div>
        <div
          v-if="chat?.window?.people && !asNote"
          class="mb-2 rounded-lg bg-surface-amber-1 px-3 py-2 text-p-sm text-ink-gray-8"
        >
          {{
            __(
              "The 24-hour window closed {0}. Only a person may reply now, until {1} (Meta's Human Agent tag); the AI doesn't.",
              closedWhen,
              peopleUntil
            )
          }}
        </div>
        <div
          v-if="fromAI && draft.trim() && !asNote"
          class="mb-1 text-xs text-ink-blue-3"
        >
          {{ __("The AI's draft: edit it or send it as it is.") }}
        </div>
        <textarea
          v-model="draft"
          rows="3"
          class="w-full resize-y rounded-lg border border-outline-gray-2 bg-surface-white px-3 py-2 text-p-base text-ink-gray-9 focus:border-outline-gray-4 focus:outline-none"
          :class="{ 'bg-surface-amber-1': asNote }"
          :placeholder="
            asNote
              ? __('An internal note, for staff only')
              : __('Reply to the customer (Ctrl+Enter sends)')
          "
          :disabled="sending || (windowClosed && !asNote)"
          @keydown.enter.ctrl.prevent="send"
          @keydown.enter.meta.prevent="send"
        />
        <div v-if="attachments.length" class="mt-2 flex flex-wrap gap-2">
          <span
            v-for="(f, i) in attachments"
            :key="f.file_url"
            class="flex items-center gap-1 rounded bg-surface-gray-2 px-2 py-1 text-p-sm text-ink-gray-8"
          >
            {{ f.file_name }}
            <button
              type="button"
              class="text-ink-gray-5 hover:text-ink-gray-8"
              :aria-label="__('Remove {0}', f.file_name)"
              @click="attachments.splice(i, 1)"
            >
              ×
            </button>
          </span>
        </div>
        <div class="mt-2 flex items-center gap-3">
          <FileUploader
            :upload-args="{ private: true }"
            @success="(f) => attachments.push(f)"
          >
            <template #default="{ openFileSelector, uploading }">
              <Button
                size="sm"
                variant="subtle"
                icon-left="lucide-paperclip"
                :label="uploading ? __('Uploading…') : __('Attach')"
                :disabled="uploading || sending || (windowClosed && !asNote)"
                @click="openFileSelector()"
              />
            </template>
          </FileUploader>
          <Button
            size="sm"
            variant="subtle"
            icon-left="lucide-sparkles"
            :label="__('AI draft')"
            :loading="busy === 'draft'"
            :disabled="sending || asNote || (windowClosed && !asNote)"
            @click="aiDraft"
          />
          <label class="flex items-center gap-2 text-p-sm text-ink-gray-7">
            <input v-model="asNote" type="checkbox" />
            {{ __("Internal note") }}
          </label>
          <span
            v-if="!asNote && chat?.state === 'AI talking'"
            class="text-p-sm text-ink-gray-5"
          >
            {{ __("Sending takes the chat over from the AI.") }}
          </span>
          <Button
            class="ml-auto"
            variant="solid"
            :label="asNote ? __('Add note') : __('Send')"
            :loading="sending"
            :disabled="
              (!draft.trim() && !attachments.length) ||
              (windowClosed && !asNote)
            "
            @click="send"
          />
        </div>
      </div>
    </div>

    <!-- context -->
    <aside
      v-if="data"
      class="hidden w-72 shrink-0 overflow-y-auto border-l border-outline-gray-2 px-4 py-3 lg:block"
      :aria-label="__('About this chat')"
    >
      <div class="mb-4">
        <div class="mb-1 text-xs uppercase text-ink-gray-5">
          {{ __("Contact") }}
        </div>
        <div class="text-base text-ink-gray-9">
          {{ data.contact.name || "—" }}
        </div>
        <div v-if="data.contact.phone" class="text-p-sm text-ink-gray-7">
          {{ data.contact.phone }}
        </div>
        <div v-if="data.contact.email" class="text-p-sm text-ink-gray-7">
          {{ data.contact.email }}
        </div>
        <div v-if="data.contact.customer" class="text-p-sm text-ink-gray-7">
          {{ __("Customer") }}: {{ data.contact.customer }}
        </div>
        <div
          v-if="!data.contact.verified"
          class="mt-1 text-xs italic text-ink-gray-6"
        >
          {{ __("The email or phone was typed in the chat; not verified.") }}
        </div>
      </div>
      <div v-if="data.ticket" class="mb-4">
        <div class="mb-1 text-xs uppercase text-ink-gray-5">
          {{ __("Ticket") }}
        </div>
        <button
          type="button"
          class="text-left text-base text-ink-blue-3 underline"
          @click="openTicket"
        >
          #{{ data.ticket.name }} {{ data.ticket.subject }}
        </button>
        <div class="text-p-sm text-ink-gray-7">
          {{ data.ticket.status }} · {{ data.ticket.priority }}
        </div>
        <div v-if="data.ticket.team" class="text-p-sm text-ink-gray-7">
          {{ __("Team") }}: {{ data.ticket.team }}
        </div>
        <div class="text-p-sm text-ink-gray-7">
          {{ __("With") }}:
          {{
            data.ticket.assignees.map((a) => a.name).join(", ") ||
            __("nobody yet")
          }}
        </div>
      </div>
      <div v-if="fromTheChat" class="mb-4">
        <div class="mb-1 text-xs uppercase text-ink-gray-5">
          {{ __("From the chat") }}
        </div>
        <div v-if="purpose.name" class="text-p-sm text-ink-gray-7">
          {{ __("Name") }}: {{ purpose.name }}
        </div>
        <div v-if="purpose.company" class="text-p-sm text-ink-gray-7">
          {{ __("Company") }}: {{ purpose.company }}
        </div>
        <div v-if="purpose.language" class="text-p-sm text-ink-gray-7">
          {{ __("Language") }}: {{ purpose.language }}
        </div>
        <div
          v-for="(value, key) in purpose.details"
          :key="key"
          class="text-p-sm text-ink-gray-7"
        >
          {{ key }}: {{ value }}
        </div>
      </div>
      <div
        v-if="purpose && (purpose.lead || purpose.can_create_lead)"
        class="mb-4"
      >
        <div class="mb-1 text-xs uppercase text-ink-gray-5">
          {{ __("ERP lead") }}
        </div>
        <div v-if="purpose.lead" class="text-p-sm text-ink-gray-8">
          {{ purpose.lead }}
          <span v-if="purpose.lead_owner" class="text-ink-gray-5">
            · {{ purpose.lead_owner }}
          </span>
        </div>
        <Button
          v-else
          size="sm"
          :label="__('Create lead')"
          :loading="busy === 'lead'"
          @click="createLead"
        />
      </div>
      <div v-if="data.earlier.length">
        <div class="mb-1 text-xs uppercase text-ink-gray-5">
          {{ __("Earlier tickets") }}
        </div>
        <button
          v-for="t in data.earlier"
          :key="t.name"
          type="button"
          class="block text-left text-p-sm text-ink-blue-3 underline"
          @click="openTicket(t.name)"
        >
          #{{ t.name }} {{ t.subject }} ({{ t.status }})
        </button>
      </div>
    </aside>

    <Dialog v-model="templatesOpen" :options="{ title: __('Send a template') }">
      <template #body-content>
        <div class="flex flex-col gap-3">
          <div v-if="!templates.length" class="text-p-sm text-ink-gray-6">
            {{
              __(
                "No approved templates are in use. Add them in Settings → TBO Chat → WhatsApp outreach."
              )
            }}
          </div>
          <select
            v-else
            v-model="chosen"
            class="rounded border border-outline-gray-2 px-2 py-1.5 text-p-base"
          >
            <option v-for="t in templates" :key="t.name" :value="t.name">
              {{ t.name }} ({{ t.language }})
            </option>
          </select>
          <template v-if="chosenTemplate">
            <input
              v-for="(_v, i) in blanks"
              :key="i"
              v-model="blanks[i]"
              class="rounded border border-outline-gray-2 px-2 py-1.5 text-p-base"
              :placeholder="__('Blank {0}', String(i + 1))"
            />
            <div
              class="whitespace-pre-wrap rounded-lg bg-surface-gray-2 px-3 py-2 text-p-sm text-ink-gray-8"
            >
              {{ templatePreview }}
            </div>
          </template>
          <Button
            variant="solid"
            :label="__('Send template')"
            :loading="busy === 'template'"
            :disabled="!chosenTemplate || blanks.some((b) => !b.trim())"
            @click="sendTemplate"
          />
        </div>
      </template>
    </Dialog>

    <Dialog
      v-model="confirmSpam"
      :options="{
        title: __('Mark as spam?'),
        message: __(
          'The ticket closes and the chat closes in TBO Chat. New messages from this contact are still kept, but open no ticket and get no AI reply until someone presses Not spam.'
        ),
        actions: [
          {
            label: __('Mark as spam'),
            variant: 'solid',
            theme: 'red',
            onClick: markSpam,
          },
        ],
      }"
    />

    <Dialog
      v-model="confirmMove"
      :options="{
        title: __('Move to Support?'),
        message: __(
          'For a customer\'s ERP problem: the ticket goes to the customer\'s own people, and Copilot and triage may start. Replies still go back on this channel.'
        ),
        actions: [
          {
            label: __('Move to Support'),
            variant: 'solid',
            onClick: moveToSupport,
          },
        ],
      }"
    />
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { dateFormat, errorText } from "@/utils";
import { globalStore } from "@/stores/globalStore";
import { Badge, Button, Dialog, FileUploader, call, dayjs } from "frappe-ui";
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";
import { useRouter } from "vue-router";
import { peopleLeft, type ReplyWindow } from "./replyWindow";

const API = "helpdesk.api.messages";
const CV_LABELS: Record<string, string> = {
  name: "Name",
  role: "Role",
  experience: "Experience",
  current_job: "Current job",
  skills: "Skills",
  education: "Education",
  location: "Location",
  email: "Email",
  phone: "Phone",
  languages: "Languages",
  summary: "Summary",
};
function cvLabel(key: string | number) {
  return __(CV_LABELS[String(key)] || String(key));
}
// live updates do the work; this only covers a lost socket
const REFRESH_MS = 60000;

type Reading = {
  status: "Waiting" | "Read" | "Skipped" | "Failed";
  note: string;
  language: string;
  transcript: string;
  english: string;
  kind: string;
  reading: string;
  cv: Record<string, string>;
  cv_hidden: boolean;
};
type FileItem = {
  type: string;
  url: string;
  name: string;
  size: number;
  note: string;
  link: string;
  ai: Reading | null;
};
type Message = {
  name: string;
  direction: "In" | "Out";
  from: "Customer" | "AI" | "Staff" | "System";
  author: string;
  kind: "Text" | "Template" | "Note" | "Activity";
  text: string;
  sent_at: string;
  status: string;
  error: string;
  files: FileItem[];
  shared: { name: string; title: string }[];
  // copied from Chatwoot's history, not received live (phase 36.6)
  copied?: boolean;
};
type Conversation = {
  name: string;
  contact_name: string;
  channel: string;
  state: string;
  ticket: string;
  window: ReplyWindow | null;
};
type Data = {
  conversation: Conversation;
  contact: {
    name: string;
    email: string;
    phone: string;
    customer: string;
    verified: boolean;
  };
  ticket: {
    name: string;
    subject: string;
    status: string;
    priority: string;
    team: string;
    assignees: { user: string; name: string }[];
  } | null;
  earlier: { name: string; subject: string; status: string }[];
  messages: Message[];
  can_move_to_support: boolean;
  spam: { by: string; at: string | null } | null;
  purpose: Purpose | null;
  draft: string;
};
type Purpose = {
  purpose: string;
  label: string;
  mode: string;
  sure: number;
  unsure: boolean;
  set_by: string;
  language: string;
  name: string;
  company: string;
  details: Record<string, string>;
  suggestion: string;
  draft: string;
  handover_reason: string;
  lead: string;
  lead_owner: string;
  can_create_lead: boolean;
  choices: { name: string; label: string }[];
};

const props = defineProps<{ name: string }>();
const emit = defineEmits<{ (e: "back"): void; (e: "changed"): void }>();
const router = useRouter();

const data = ref<Data | null>(null);
const loading = ref(false);
const sending = ref(false);
const busy = ref<
  | ""
  | "take"
  | "move"
  | "template"
  | "spam"
  | "purpose"
  | "read"
  | "suggest"
  | "draft"
  | "lead"
  | "summary"
>("");
// phase 34: the purpose shown in the picker, and whether the box holds the AI's draft
const chosenPurpose = ref("");
const fromAI = ref(false);
let draftShown = "";
const attachments = ref<{ file_url: string; file_name: string }[]>([]);
const templatesOpen = ref(false);
const templates = ref<
  { name: string; language: string; body: string; blanks: number }[]
>([]);
const chosen = ref("");
const blanks = ref<string[]>([]);
const notice = ref<{ ok: boolean; text: string } | null>(null);
const draft = ref("");
const asNote = ref(false);
const confirmMove = ref(false);
const confirmSpam = ref(false);
const scroller = ref<HTMLElement | null>(null);

const chat = computed(() => data.value?.conversation || null);
const purpose = computed(() => data.value?.purpose || null);
// what the customer gave in the chat: name, company, language and the purpose's details
const fromTheChat = computed(() => {
  const p = purpose.value;
  return (
    !!p &&
    !!(p.name || p.company || p.language || Object.keys(p.details || {}).length)
  );
});
const messages = computed(() => data.value?.messages || []);
const windowClosed = computed(
  () =>
    !!chat.value?.window && !chat.value.window.open && !chat.value.window.people
);
const isWhatsApp = computed(() => chat.value?.channel === "WhatsApp");
const chosenTemplate = computed(() =>
  templates.value.find((t) => t.name === chosen.value)
);
const templatePreview = computed(() =>
  (chosenTemplate.value?.body || "").replace(/\{\{\s*(\d+)\s*\}\}/g, (all, n) =>
    blanks.value[Number(n) - 1]?.trim() ? blanks.value[Number(n) - 1] : all
  )
);
const closedWhen = computed(() =>
  chat.value?.window?.closes_at
    ? dayjs(chat.value.window.closes_at).fromNow()
    : ""
);
const peopleUntil = computed(() =>
  chat.value?.window?.people_until
    ? dayjs(chat.value.window.people_until).format("D MMM, HH:mm")
    : ""
);
const windowText = computed(() => {
  const w = chat.value?.window;
  if (!w) return "";
  if (w.people) return peopleLeft(w.people_until || null);
  if (!w.open) return __("Window closed");
  const hours = Math.max(dayjs(w.closes_at).diff(dayjs(), "hour"), 0);
  return hours < 1 ? __("Closes soon") : __("Closes in {0} h", String(hours));
});

async function load(scroll = false) {
  loading.value = true;
  const atBottom = isAtBottom();
  try {
    data.value = (await call(`${API}.get_conversation`, {
      name: props.name,
    })) as Data;
    chosenPurpose.value = data.value.purpose?.purpose || "";
    offerDraft(data.value.draft);
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not loaded")) };
  } finally {
    loading.value = false;
  }
  // a new message scrolls into view only when the person was already at the bottom
  if (scroll || atBottom) await scrollToEnd();
}

function isAtBottom() {
  const el = scroller.value;
  return !el || el.scrollHeight - el.scrollTop - el.clientHeight < 40;
}

async function scrollToEnd() {
  await nextTick();
  const el = scroller.value;
  if (el) el.scrollTop = el.scrollHeight;
}

async function send() {
  const text = draft.value.trim();
  const files = attachments.value.map((f) => f.file_url);
  if ((!text && !files.length) || sending.value) return;
  if (windowClosed.value && !asNote.value) return;
  sending.value = true;
  notice.value = null;
  try {
    await call(`${API}.send_message`, {
      name: props.name,
      text,
      private: asNote.value ? 1 : 0,
      files,
    });
    // only what was sent is cleared: text typed or files added meanwhile stay
    if (draft.value.trim() === text) {
      draft.value = "";
      fromAI.value = false;
    }
    attachments.value = attachments.value.filter(
      (f) => !files.includes(f.file_url)
    );
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not sent")) };
  } finally {
    sending.value = false;
  }
  await load(true);
}

// Suggest mode: the AI's draft fills an empty reply box once; the person edits or sends it
function offerDraft(text: string) {
  if (!text || text === draftShown) return;
  draftShown = text;
  if (!draft.value.trim() && !asNote.value) {
    draft.value = text;
    fromAI.value = true;
  }
}

async function aiDraft() {
  busy.value = "draft";
  notice.value = null;
  try {
    const answer = (await call(`${API}.ai_draft`, { name: props.name })) as {
      draft: string;
    };
    draftShown = answer.draft;
    draft.value = answer.draft;
    fromAI.value = true;
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("No draft")) };
  } finally {
    busy.value = "";
  }
}

async function changePurpose() {
  if (!chosenPurpose.value) return;
  busy.value = "purpose";
  notice.value = null;
  try {
    await call(`${API}.set_purpose`, {
      name: props.name,
      purpose: chosenPurpose.value,
    });
    notice.value = {
      ok: true,
      text: __("Purpose changed; the chat went to its team."),
    };
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not changed")) };
  } finally {
    busy.value = "";
  }
  await load();
}

async function readAgain() {
  busy.value = "read";
  notice.value = null;
  try {
    await call(`${API}.read_again`, { name: props.name });
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not read")) };
  } finally {
    busy.value = "";
  }
  await load();
}

async function acceptSuggestion() {
  busy.value = "suggest";
  notice.value = null;
  try {
    await call(`${API}.accept_suggestion`, { name: props.name });
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not done")) };
  } finally {
    busy.value = "";
  }
  await load();
}

async function dismissSuggestion() {
  try {
    await call(`${API}.dismiss_suggestion`, { name: props.name });
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not changed")) };
  }
  await load();
}

async function createLead() {
  busy.value = "lead";
  notice.value = null;
  try {
    const lead = (await call(`${API}.create_lead`, { name: props.name })) as {
      lead: string;
      created: boolean;
    };
    notice.value = {
      ok: true,
      text: lead.created
        ? __("ERP lead {0} made.", lead.lead)
        : __("Linked to the existing ERP lead {0}.", lead.lead),
    };
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("No lead made")) };
  } finally {
    busy.value = "";
  }
  await load();
}

async function summarise() {
  busy.value = "summary";
  notice.value = null;
  try {
    const answer = (await call(`${API}.summarise`, { name: props.name })) as {
      subject: string;
      summary: string;
    };
    notice.value = {
      ok: true,
      text: [answer.subject, answer.summary].filter(Boolean).join(": "),
    };
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not summarised")) };
  } finally {
    busy.value = "";
  }
}

function modeLabel(mode: string) {
  return (
    { Off: __("Off"), Suggest: __("Suggest"), Automatic: __("Automatic") }[
      mode
    ] || mode
  );
}

async function openTemplates() {
  templatesOpen.value = true;
  try {
    const answer = (await call(`${API}.get_templates`, {
      name: props.name,
    })) as { templates: typeof templates.value };
    templates.value = answer.templates;
    if (!chosen.value && templates.value.length)
      chosen.value = templates.value[0].name;
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not loaded")) };
  }
}

async function sendTemplate() {
  if (!chosenTemplate.value) return;
  busy.value = "template";
  notice.value = null;
  try {
    await call(`${API}.send_template`, {
      name: props.name,
      template: chosen.value,
      values: blanks.value.map((b) => b.trim()),
    });
    templatesOpen.value = false;
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not sent")) };
  } finally {
    busy.value = "";
  }
  await load(true);
}

async function takeOver() {
  busy.value = "take";
  notice.value = null;
  try {
    await call(`${API}.take_over`, { name: props.name });
    notice.value = { ok: true, text: __("The chat is yours; the AI stopped.") };
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not taken over")) };
  } finally {
    busy.value = "";
  }
  await load();
}

async function moveToSupport() {
  confirmMove.value = false;
  if (!chat.value?.ticket) return;
  busy.value = "move";
  notice.value = null;
  try {
    await call(`${API}.move_to_support`, { ticket: chat.value.ticket });
    emit("changed");
    router.push({
      name: "TicketAgent",
      params: { ticketId: chat.value.ticket },
    });
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not moved")) };
  } finally {
    busy.value = "";
  }
}

async function markSpam() {
  confirmSpam.value = false;
  busy.value = "spam";
  notice.value = null;
  try {
    await call(`${API}.mark_spam`, { name: props.name });
    notice.value = { ok: true, text: __("Marked as spam; the ticket closed.") };
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not marked")) };
  } finally {
    busy.value = "";
  }
  await load();
}

async function clearSpam() {
  busy.value = "spam";
  notice.value = null;
  try {
    await call(`${API}.clear_spam`, { name: props.name });
    notice.value = {
      ok: true,
      text: __(
        "Not spam any more: the contact's next message opens a new ticket."
      ),
    };
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not changed")) };
  } finally {
    busy.value = "";
  }
  await load();
}

function openTicket(name?: string | Event) {
  const ticket = typeof name === "string" ? name : chat.value?.ticket;
  if (ticket)
    router.push({ name: "TicketAgent", params: { ticketId: ticket } });
}

// the first of a run of messages copied from Chatwoot's history
function startsCopied(i: number) {
  const list = messages.value;
  return !!list[i]?.copied && (i === 0 || !list[i - 1]?.copied);
}

function placeOf(m: Message) {
  if (m.kind === "Activity" || m.from === "System") return "justify-center";
  return m.direction === "In" ? "justify-start" : "justify-end";
}

function bubbleOf(m: Message) {
  if (m.kind === "Note") return "bg-surface-amber-1";
  if (m.direction === "In") return "bg-surface-gray-2";
  return m.from === "AI" ? "bg-surface-blue-1" : "bg-surface-green-1";
}

function whoOf(m: Message) {
  if (m.kind === "Note") return __("Note by {0}", m.author || __("staff"));
  if (m.from === "Customer") return chat.value?.contact_name || __("Customer");
  if (m.from === "AI") return __("AI");
  if (m.kind === "Template")
    return __("Template by {0}", m.author || __("staff"));
  return m.author || __("Staff");
}

function statusText(m: Message) {
  if (m.status === "Failed")
    return __("Failed: {0}", m.error || __("no reason given"));
  return { Sent: "✓", Delivered: "✓✓", Read: __("✓✓ Read") }[m.status] || "";
}

function stateLabel(state: string) {
  return (
    {
      "AI talking": __("AI talking"),
      "With a person": __("With a person"),
      Closed: __("Closed"),
    }[state] || state
  );
}

function timeOf(stamp: string) {
  return stamp ? dateFormat(stamp, "D MMM, HH:mm") : "";
}

// a new message in this chat (or a delivery tick) reloads it at once
const { $socket } = globalStore();
function onLive(event: { conversation: string }) {
  if (event?.conversation === props.name && !sending.value) load();
}

let timer: number | undefined;
onMounted(() => {
  load(true);
  $socket?.on("helpdesk:chat-message", onLive);
  timer = window.setInterval(() => {
    if (!sending.value) load();
  }, REFRESH_MS);
});
onBeforeUnmount(() => {
  $socket?.off("helpdesk:chat-message", onLive);
  window.clearInterval(timer);
});
watch(asNote, () => (notice.value = null));
// typing over the box empties it of the AI's draft
watch(draft, (text) => {
  if (!text.trim()) fromAI.value = false;
});
// a template's blanks: one box per {{n}}
watch(chosenTemplate, (t) => {
  blanks.value = Array.from({ length: t?.blanks || 0 }, () => "");
});
</script>
