<template>
  <div ref="chatRoot" class="relative flex h-full min-h-0">
    <div class="flex min-w-0 flex-1 flex-col">
      <!-- header -->
      <div
        class="flex items-center gap-2 border-b border-outline-gray-2 py-2.5 pl-3 pr-3 md:pl-5"
      >
        <Button
          class="md:hidden"
          variant="ghost"
          icon="lucide-arrow-left"
          :aria-label="__('Back')"
          @click="emit('back')"
        />
        <div v-if="chat" class="min-w-0 flex-1">
          <h2
            class="truncate text-lg font-semibold leading-snug text-ink-gray-9"
          >
            {{ chat.customer || chat.user }}
          </h2>
          <div class="truncate text-p-sm text-ink-gray-6">
            {{ [chat.user, stateText].filter(Boolean).join(" · ") }}
          </div>
        </div>
        <div v-if="chat" class="ml-auto flex shrink-0 items-center gap-1.5">
          <Button
            v-if="data?.can_take_over"
            variant="outline"
            :label="__('I\'ll answer')"
            :loading="busy"
            @click="takeOver"
          />
          <Button
            v-if="chat.ticket"
            variant="ghost"
            :label="__('Ticket #{0}', chat.ticket)"
            @click="openTicket(chat.ticket)"
          />
          <Button
            variant="ghost"
            icon="lucide-panel-right"
            :aria-label="__('Details')"
            :aria-pressed="infoOpen"
            @click="toggleInfo"
          />
        </div>
      </div>

      <div
        v-if="notice"
        class="mx-4 mt-2 rounded-lg px-3 py-2 text-p-sm"
        :class="
          notice.warn
            ? 'bg-surface-amber-1 text-ink-gray-8'
            : notice.ok
            ? 'bg-surface-green-1 inbox-ok'
            : 'bg-surface-red-1 inbox-alert'
        "
      >
        {{ notice.text }}
      </div>

      <!-- messages -->
      <div
        ref="scroller"
        class="chl chl-whatsapp chl-wide min-h-0 flex-1 overflow-y-auto px-4 py-3 md:px-8"
        role="log"
        :aria-label="__('ERP support chat')"
      >
        <div v-if="!data && loading" class="text-p-sm text-ink-gray-6">
          {{ __("Loading…") }}
        </div>
        <div
          v-for="m in messages"
          :key="m.name"
          class="mb-3 flex"
          :class="placeOf(m)"
        >
          <!-- Copilot's stages and the system's lines -->
          <div v-if="m.from === 'System'" class="chl-system">
            {{ m.card?.title ? m.card.title + ": " : "" }}{{ m.text }}
            <span class="chl-system-time">· {{ timeOf(m.at) }}</span>
          </div>
          <div
            v-else
            class="flex max-w-[78%] flex-col md:max-w-[70%]"
            :class="m.from === 'Customer' ? 'items-start' : 'items-end'"
          >
            <div class="chl-bubble chl-alone max-w-full" :class="bubbleOf(m)">
              <div
                v-if="m.from !== 'Customer'"
                class="chl-name"
                :class="
                  m.from === 'Assistant' ? 'chl-name-ai' : 'chl-name-staff'
                "
              >
                {{ whoOf(m) }}
              </div>
              <div
                v-if="m.text"
                class="chl-text whitespace-pre-wrap break-words"
              >
                {{ m.text }}
              </div>
              <!-- a card, read-only: what the customer saw -->
              <div
                v-if="
                  m.card && (m.card.facts?.length || m.card.actions?.length)
                "
                class="mt-1 rounded-lg border border-outline-gray-2 bg-surface-white px-2 py-1.5 text-p-sm"
              >
                <div
                  v-for="(f, i) in m.card.facts || []"
                  :key="i"
                  class="text-ink-gray-7"
                >
                  <span class="text-ink-gray-5">{{ f[0] }}:</span> {{ f[1] }}
                </div>
                <div
                  v-if="m.card.actions?.length"
                  class="mt-1 flex flex-wrap gap-1"
                >
                  <span
                    v-for="(a, i) in m.card.actions"
                    :key="i"
                    class="rounded border border-outline-gray-2 px-2 py-0.5 text-xs text-ink-gray-6"
                    :title="__('The customer saw this button')"
                    >{{ a.label }}</span
                  >
                </div>
              </div>
              <!-- ours open here (a picture shows); the customer's stay on their site -->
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
                <a
                  v-else-if="f.url"
                  :href="f.url"
                  target="_blank"
                  rel="noopener"
                  class="inbox-link text-p-sm"
                  >{{ f.name || __("File") }}</a
                >
                <div v-else class="text-p-sm text-ink-gray-6">
                  📎 {{ f.name }}
                </div>
              </div>
              <div class="chl-meta chl-corner">
                {{ timeOf(m.at) }}
                <template v-if="m.from !== 'Customer'">
                  <LucideCheckCheck
                    v-if="m.delivered"
                    class="size-3.5 chl-tick"
                    :aria-label="__('Delivered')"
                  />
                  <LucideClock
                    v-else
                    class="size-3 chl-tick"
                    :aria-label="__('not delivered yet')"
                  />
                </template>
              </div>
            </div>
          </div>
        </div>
      </div>

      <InboxComposer
        v-model="draft"
        :note-allowed="false"
        :sending="sending"
        :locked="chat?.state === 'Closed'"
        :placeholder="
          chat?.state === 'Closed'
            ? __('This chat is closed')
            : __('Reply in the customer\'s ERP chat')
        "
        :can-send="
          (!!draft.trim() || attachments.length > 0) && chat?.state !== 'Closed'
        "
        @send="send"
      >
        <template #above>
          <div
            v-if="data && !data.can_send_files && chat?.state !== 'Closed'"
            class="mb-2 rounded-lg bg-surface-amber-1 px-3 py-2 text-p-sm text-ink-gray-8"
          >
            {{
              __(
                "This customer's site needs the app update to receive files (TBO Support Client). Files you attach go on the ticket only."
              )
            }}
          </div>
          <div v-if="attachments.length" class="mb-2 flex flex-wrap gap-2">
            <span
              v-for="(f, i) in attachments"
              :key="f.file_url"
              class="flex items-center gap-1 rounded bg-surface-gray-3 px-2 py-1 text-p-sm text-ink-gray-8"
            >
              {{ f.file_name }}
              <button
                type="button"
                class="text-ink-gray-6 hover:text-ink-gray-9"
                :aria-label="__('Remove {0}', f.file_name)"
                @click="attachments.splice(i, 1)"
              >
                ×
              </button>
            </span>
          </div>
        </template>
        <template #tools>
          <FileUploader
            :upload-args="{ private: true }"
            :file-types="FILE_TYPES"
            @success="(f) => attachments.push(f)"
          >
            <template #default="{ openFileSelector, uploading }">
              <Button
                variant="ghost"
                icon="lucide-paperclip"
                :aria-label="__('Attach a picture or PDF')"
                :loading="uploading"
                :disabled="uploading || sending || chat?.state === 'Closed'"
                @click="openFileSelector()"
              />
            </template>
          </FileUploader>
        </template>
        <template #below>
          <p
            v-if="data?.can_take_over"
            class="mt-1.5 text-p-sm text-ink-gray-6"
          >
            {{ __("Sending takes the chat over from the AI.") }}
          </p>
        </template>
      </InboxComposer>
    </div>

    <!-- what the AI gathered, where the user was, the ticket -->
    <aside
      v-if="data && infoOpen"
      class="inbox-side overflow-y-auto border-l border-outline-gray-2 px-4 pb-4"
      :class="infoPlace"
      :aria-label="__('About this chat')"
    >
      <div v-if="noInfo" class="flex justify-end pt-2">
        <Button
          variant="ghost"
          icon="lucide-x"
          :aria-label="__('Close details')"
          @click="toggleInfo"
        />
      </div>
      <section>
        <h3>{{ __("Customer") }}</h3>
        <dl>
          <dt>{{ __("Name") }}</dt>
          <dd>{{ chat?.customer || "—" }}</dd>
          <dt>{{ __("Person") }}</dt>
          <dd>{{ chat?.user }}</dd>
          <template v-if="data.context.roles.length">
            <dt>{{ __("Roles") }}</dt>
            <dd>{{ data.context.roles.join(", ") }}</dd>
          </template>
          <template v-if="chat?.site">
            <dt>{{ __("Site") }}</dt>
            <dd>{{ chat.site }}</dd>
          </template>
        </dl>
      </section>
      <section
        v-if="data.context.doctype || data.context.page || data.context.error"
      >
        <h3>{{ __("Where they were") }}</h3>
        <p
          v-if="data.context.doctype || data.context.page"
          class="text-p-sm text-ink-gray-8"
        >
          {{
            data.context.doctype
              ? `${data.context.doctype} ${data.context.docname}`
              : data.context.page
          }}
        </p>
        <p
          v-if="data.context.error"
          class="mt-2 break-words rounded-lg bg-surface-gray-2 px-3 py-2 text-p-sm text-ink-gray-8"
        >
          {{ data.context.error }}
        </p>
      </section>
      <section v-if="data.gathered.length">
        <h3>{{ __("What the AI gathered") }}</h3>
        <div v-for="g in data.gathered" :key="g.label" class="mb-2">
          <div class="text-xs text-ink-gray-6">{{ g.label }}</div>
          <div
            class="whitespace-pre-wrap break-words text-p-sm text-ink-gray-9"
          >
            {{ g.value }}
          </div>
        </div>
      </section>
      <section>
        <h3>{{ __("Ticket") }}</h3>
        <template v-if="data.ticket">
          <button
            type="button"
            class="inbox-link"
            @click="openTicket(data.ticket.name)"
          >
            #{{ data.ticket.name }} {{ data.ticket.subject }}
          </button>
          <p class="mt-1 text-p-sm text-ink-gray-7">
            {{ data.ticket.status }} · {{ data.ticket.priority }} ·
            {{
              data.ticket.assignees.map((a) => a.name).join(", ") ||
              __("Nobody yet")
            }}
          </p>
        </template>
        <p v-else class="text-p-sm text-ink-gray-6">
          {{ __("No ticket yet.") }}
        </p>
      </section>
      <section v-if="data.open_tickets.length">
        <h3>{{ __("The customer's open tickets") }}</h3>
        <button
          v-for="t in data.open_tickets"
          :key="t.name"
          type="button"
          class="inbox-link mb-1 block"
          @click="openTicket(t.name)"
        >
          #{{ t.name }} {{ t.subject }} ({{ t.status }})
        </button>
      </section>
    </aside>
  </div>
</template>

<script setup lang="ts">
import InboxComposer from "@/components/inbox/InboxComposer.vue";
// its styles draw the bubbles here too
import "@/components/channel-chat/ChannelChat.vue";
import { useChatInfo } from "@/composables/chatInfo";
import { globalStore } from "@/stores/globalStore";
import { __ } from "@/translation";
import { dateFormat, errorText } from "@/utils";
import { Button, FileUploader, call } from "frappe-ui";
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import LucideCheckCheck from "~icons/lucide/check-check";
import LucideClock from "~icons/lucide/clock";

const API = "helpdesk.api.customer_chats";
const REFRESH_MS = 60000;
// what a customer's chat takes from us (the hub and the site check it again)
const FILE_TYPES = [".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf"];

type Card = {
  title?: string;
  lines?: string[];
  facts?: [string, string][];
  actions?: { label: string }[];
};
type Message = {
  name: string;
  from: "Customer" | "Assistant" | "Agent" | "System";
  kind: string;
  text: string;
  card: Card | null;
  files: { name: string; url: string; type: string }[];
  delivered: boolean;
  at: string;
};
type Data = {
  chat: {
    name: string;
    customer: string;
    site: string;
    user: string;
    state: string;
    asked_for_person: boolean;
    ticket: string;
  };
  context: {
    page: string;
    doctype: string;
    docname: string;
    roles: string[];
    error: string;
  };
  gathered: { label: string; value: string }[];
  ticket: {
    name: string;
    subject: string;
    status: string;
    priority: string;
    assignees: { name: string }[];
  } | null;
  open_tickets: { name: string; subject: string; status: string }[];
  messages: Message[];
  can_take_over: boolean;
  can_send_files: boolean;
};

const { chatRoot, noInfo, infoOpen, infoPlace, toggleInfo } = useChatInfo();
const props = defineProps<{ name: string }>();
const emit = defineEmits<{ (e: "back"): void; (e: "changed"): void }>();
const router = useRouter();

const data = ref<Data | null>(null);
const loading = ref(false);
const sending = ref(false);
const busy = ref(false);
const notice = ref<{ ok: boolean; warn?: boolean; text: string } | null>(null);
const draft = ref("");
const attachments = ref<{ file_url: string; file_name: string }[]>([]);
const scroller = ref<HTMLElement | null>(null);

const chat = computed(() => data.value?.chat || null);
const messages = computed(() => data.value?.messages || []);
const stateText = computed(() => {
  if (!chat.value) return "";
  if (chat.value.asked_for_person && chat.value.state !== "Closed")
    return __("Asked for a person");
  return (
    {
      "AI talking": __("The AI is answering"),
      "Waiting for a person": __("Waiting for a person"),
      "Ticket raised": __("Ticket raised"),
      "With a person": __("With a person"),
      Closed: __("Closed"),
    }[chat.value.state] || chat.value.state
  );
});

async function load(scroll = false) {
  loading.value = true;
  const el = scroller.value;
  const atBottom = !el || el.scrollHeight - el.scrollTop - el.clientHeight < 40;
  try {
    data.value = (await call(`${API}.get_customer_chat`, {
      name: props.name,
    })) as Data;
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not loaded")) };
  } finally {
    loading.value = false;
  }
  if (scroll || atBottom) {
    await nextTick();
    if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight;
  }
}

async function takeOver() {
  busy.value = true;
  notice.value = null;
  try {
    await call(`${API}.take_over`, { name: props.name });
    notice.value = {
      ok: true,
      text: __("The chat is yours; the AI stopped and the customer sees you."),
    };
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not taken over")) };
  } finally {
    busy.value = false;
  }
  await load(true);
}

async function send() {
  const text = draft.value.trim();
  const files = attachments.value.map((f) => f.file_url);
  if ((!text && !files.length) || sending.value) return;
  sending.value = true;
  notice.value = null;
  try {
    const answer = (await call(`${API}.send_reply`, {
      name: props.name,
      text,
      files,
    })) as { note?: string };
    // only what was sent is cleared: text typed or files added meanwhile stay
    if (draft.value.trim() === text) draft.value = "";
    attachments.value = attachments.value.filter(
      (f) => !files.includes(f.file_url)
    );
    // a site without the app update got the text only: the person is told
    if (answer?.note)
      notice.value = { ok: true, warn: true, text: answer.note };
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not sent")) };
  } finally {
    sending.value = false;
  }
  await load(true);
}

function openTicket(ticket: string) {
  if (ticket)
    router.push({ name: "TicketAgent", params: { ticketId: ticket } });
}

function placeOf(m: Message) {
  if (m.from === "System") return "justify-center";
  return m.from === "Customer" ? "justify-start" : "justify-end";
}

function bubbleOf(m: Message) {
  if (m.from === "Customer") return "chl-in";
  return m.from === "Assistant" ? "chl-out chl-ai" : "chl-out";
}

function whoOf(m: Message) {
  if (m.from === "Customer") return chat.value?.user || __("Customer");
  if (m.from === "Assistant") return __("AI");
  return m.card?.title || __("TBO Support");
}

function timeOf(stamp: string) {
  return stamp ? dateFormat(stamp, "D MMM, HH:mm") : "";
}

const { $socket } = globalStore();
function onLive(event: { conversation: string }) {
  if (event?.conversation === props.name && !sending.value) load();
}

let timer: number | undefined;
onMounted(() => {
  load(true);
  $socket?.on("helpdesk:customer-chat", onLive);
  timer = window.setInterval(() => {
    if (!sending.value) load();
  }, REFRESH_MS);
});
onBeforeUnmount(() => {
  $socket?.off("helpdesk:customer-chat", onLive);
  window.clearInterval(timer);
});
</script>
