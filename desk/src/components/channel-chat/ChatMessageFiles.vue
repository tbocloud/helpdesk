<template>
  <!-- a message's pictures, voice notes, videos, files and locations -->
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
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import LucideFileText from "~icons/lucide/file-text";
import LucideMapPin from "~icons/lucide/map-pin";
import type { FileItem } from "./types";

defineProps<{ files: FileItem[] }>();

function sizeOf(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
</script>
