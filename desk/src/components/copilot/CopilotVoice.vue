<template>
  <!-- speak instead of typing: the browser records, TBO AI writes it down, and the words land in
       the message box to be read before they are sent -->
  <div class="flex items-center gap-1.5">
    <Button
      size="sm"
      :variant="recording ? 'solid' : 'ghost'"
      :theme="recording ? 'red' : 'gray'"
      :loading="working"
      :disabled="disabled || !supported"
      :aria-pressed="recording"
      :aria-label="recording ? __('Stop and write it down') : __('Speak')"
      :tooltip="
        supported
          ? recording
            ? __('Stop and write it down')
            : __('Speak in Malayalam, English or another language')
          : __('This browser can\'t record')
      "
      @click="recording ? stop() : start()"
    >
      <template #icon>
        <LucideSquare v-if="recording" class="size-3.5" aria-hidden="true" />
        <LucideMic v-else class="size-4" aria-hidden="true" />
      </template>
    </Button>
    <template v-if="recording">
      <span class="text-p-sm tabular-nums text-ink-gray-7" role="status">
        {{ __("Listening {0}", clock) }}
      </span>
      <Button size="sm" variant="ghost" :label="__('Cancel')" @click="cancel" />
    </template>
    <span v-else-if="working" class="text-p-sm text-ink-gray-7" role="status">
      {{ __("Writing it down…") }}
    </span>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button, toast } from "frappe-ui";
import { computed, onBeforeUnmount, ref } from "vue";
import LucideMic from "~icons/lucide/mic";
import LucideSquare from "~icons/lucide/square";

defineProps<{ disabled?: boolean }>();
const emit = defineEmits<{ text: [heard: string] }>();

const MAX_SECONDS = 120;
const supported =
  !!navigator.mediaDevices?.getUserMedia && "MediaRecorder" in window;
const recording = ref(false);
const working = ref(false);
const seconds = ref(0);
const clock = computed(
  () =>
    `${Math.floor(seconds.value / 60)}:${String(seconds.value % 60).padStart(
      2,
      "0"
    )}`
);

let recorder: MediaRecorder | null = null;
let stream: MediaStream | null = null;
let chunks: Blob[] = [];
let timer: number | undefined;
let gone = false;

async function start() {
  if (recording.value || working.value) return;
  working.value = true;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
      },
    });
  } catch (error) {
    toast.error(
      (error as Error)?.name === "NotFoundError"
        ? __("No microphone was found.")
        : __(
            "The microphone is blocked for this site. Allow it from the lock icon in the address bar, then try again."
          )
    );
    return;
  } finally {
    working.value = false;
  }
  // the panel closed while the browser asked for the microphone
  if (gone) return release();
  chunks = [];
  recorder = new MediaRecorder(stream);
  recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  recorder.start(250);
  seconds.value = 0;
  recording.value = true;
  timer = window.setInterval(() => {
    if (++seconds.value >= MAX_SECONDS) stop();
  }, 1000);
}

function release() {
  window.clearInterval(timer);
  recording.value = false;
  stream?.getTracks().forEach((t) => t.stop());
  stream = null;
}

function cancel() {
  if (recorder?.state === "recording") recorder.stop();
  recorder = null;
  release();
}

async function stop() {
  const active = recorder;
  if (!active || active.state !== "recording") return;
  const done = new Promise((r) => (active.onstop = r));
  active.stop();
  await done;
  recorder = null;
  release();
  await write(new Blob(chunks, { type: active.mimeType }));
}

async function write(clip: Blob) {
  working.value = true;
  try {
    const form = new FormData();
    form.append("file", clip, "voice.webm");
    const response = await fetch(
      "/api/method/helpdesk.api.copilot_chat.transcribe",
      {
        method: "POST",
        headers: { "X-Frappe-CSRF-Token": (window as any).csrf_token || "" },
        body: form,
      }
    );
    const answer = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(reasonOf(answer));
    const text = String(answer.message?.text || "").trim();
    if (text) emit("text", text);
    else toast.error(__("Nothing was heard. Try again, closer to the mic."));
  } catch (error) {
    toast.error(
      (error as Error)?.message ||
        __("The recording could not be written down.")
    );
  } finally {
    working.value = false;
  }
}

/** Frappe's own words for a refusal, else none */
function reasonOf(answer: { _server_messages?: string }): string {
  try {
    const first = JSON.parse(JSON.parse(answer._server_messages || "[]")[0]);
    return String(first.message || "").replace(/<[^>]*>/g, "");
  } catch {
    return "";
  }
}

onBeforeUnmount(() => {
  gone = true;
  cancel();
});
</script>
