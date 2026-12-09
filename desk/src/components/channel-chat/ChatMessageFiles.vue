<template>
  <!-- a message's pictures, voice notes, videos, files and locations, with what the AI read
       of them (phase 35) -->
  <div v-for="(f, i) in files" :key="i" class="mt-1">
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
      class="chl-file"
    >
      <LucideFileText class="size-4 shrink-0" aria-hidden="true" />
      <span class="truncate">{{ f.name || __("File") }}</span>
      <span v-if="f.size" class="chl-file-size">{{ sizeOf(f.size) }}</span>
    </a>
    <a
      v-else-if="f.link"
      :href="f.link"
      target="_blank"
      rel="noopener noreferrer"
      class="chl-file"
    >
      <LucideMapPin class="size-4 shrink-0" aria-hidden="true" />
      <span>{{ f.note || __("Location") }}</span>
    </a>
    <div v-else class="chl-quiet italic">
      {{ f.note || __("{0} (not kept)", f.type) }}
    </div>
    <!-- what the AI read of it (phase 35) -->
    <div v-if="f.ai" class="mt-1 text-p-sm">
      <div v-if="f.ai.status === 'Waiting'" class="chl-quiet italic">
        {{ f.type === "Audio" ? __("Turning into text…") : __("Reading…") }}
      </div>
      <template v-else-if="f.ai.status === 'Read'">
        <div v-if="f.type === 'Audio'" class="whitespace-pre-wrap break-words">
          <span
            v-if="f.ai.language"
            class="chl-tag mr-1 rounded px-1 text-xs uppercase"
            >{{ f.ai.language }}</span
          ><span class="chl-quiet">{{ __("Heard") }}:</span>
          {{ f.ai.transcript || __("No words heard.") }}
        </div>
        <div v-if="f.ai.english" class="mt-1 whitespace-pre-wrap break-words">
          <span class="chl-quiet font-medium">{{ __("In English") }}:</span>
          {{ f.ai.english }}
        </div>
        <details v-if="f.ai.reading" class="mt-1">
          <summary class="chl-quiet cursor-pointer text-xs">
            {{
              f.ai.kind
                ? __("What the AI read: {0}", __(f.ai.kind))
                : __("What the AI read")
            }}
          </summary>
          <div
            class="mt-1 max-h-60 overflow-y-auto whitespace-pre-wrap break-words"
          >
            {{ f.ai.reading }}
          </div>
        </details>
        <div
          v-if="Object.keys(f.ai.cv || {}).length"
          class="chl-tag mt-1 rounded-lg px-2 py-1"
        >
          <div class="text-xs font-medium">{{ __("CV, for HR") }}</div>
          <div v-for="(value, key) in f.ai.cv" :key="key" class="text-xs">
            <span class="chl-quiet">{{ cvLabel(key) }}:</span>
            {{ value }}
          </div>
        </div>
        <div v-else-if="f.ai.cv_hidden" class="chl-quiet mt-1 text-xs italic">
          {{ __("A CV: its key facts are shown to the HR team.") }}
        </div>
      </template>
      <div v-else-if="f.ai.note" class="chl-quiet text-xs italic">
        {{ f.ai.note }}
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import LucideFileText from "~icons/lucide/file-text";
import LucideMapPin from "~icons/lucide/map-pin";
import type { FileItem } from "./types";

defineProps<{ files: FileItem[] }>();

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

function sizeOf(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
</script>
