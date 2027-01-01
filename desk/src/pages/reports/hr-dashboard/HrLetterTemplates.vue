<template>
  <!-- the letters a job offer can go in (docs/hr-dashboard.md, "HR's own letters") -->
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Offer letters')"
      :subtitle="__('The letters a job offer can go in')"
    >
      <template v-if="letters.data?.can.create" #right-header>
        <Button
          size="md"
          variant="solid"
          :label="__('New letter')"
          :route="{ name: 'HrLetterTemplate', params: { name: 'new' } }"
        >
          <template #prefix>
            <LucidePlus class="size-[18px]" aria-hidden="true" />
          </template>
        </Button>
      </template>
    </LayoutHeader>

    <div class="min-h-0 flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <div
          v-if="letters.error"
          class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-p-sm text-danger"
          role="alert"
        >
          {{ errorText(letters.error, __("Couldn't read the letters.")) }}
          <Button size="sm" :label="__('Retry')" @click="letters.reload()" />
        </div>
        <div
          v-else-if="!letters.data"
          class="h-48 animate-pulse rounded-xl bg-surface-gray-3"
          aria-busy="true"
          :aria-label="__('Loading')"
        />
        <ul
          v-else
          class="divide-y divide-outline-gray-2 overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base"
          role="list"
        >
          <li
            v-for="letter in letters.data.letters"
            :key="letter.name"
            class="flex flex-wrap items-center gap-3 px-4 py-3"
            :class="letter.built_in ? '' : ROW_CLASS"
            @click="openRow($event, letterRoute(letter))"
          >
            <div class="min-w-0 flex-1">
              <router-link
                v-if="!letter.built_in"
                :to="letterRoute(letter)!"
                class="rounded text-base-medium text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                >{{ letter.label }}</router-link
              >
              <p v-else class="text-base-medium text-ink-gray-9">
                {{ letter.label }}
              </p>
              <p class="mt-1 text-p-sm text-ink-gray-6">
                {{ usedFor(letter) }}
              </p>
            </div>
            <Badge
              v-if="letter.built_in"
              :label="__('Built in')"
              theme="gray"
              variant="subtle"
            />
            <Badge
              v-else-if="!letter.enabled"
              :label="__('Off')"
              theme="gray"
              variant="subtle"
            />
            <Button
              v-if="letters.data.can.create"
              size="sm"
              :label="__('Copy')"
              :aria-label="__('Make a new letter from {0}', letter.label)"
              :tooltip="__('Make a new letter from this one')"
              :route="{
                name: 'HrLetterTemplate',
                params: { name: 'new' },
                query: { start: letter.name },
              }"
            />
          </li>
        </ul>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Badge, Button } from "frappe-ui";
import LucidePlus from "~icons/lucide/plus";
import { offerLetters, type LetterTemplate } from "./hrOffer";
import { ROW_CLASS, useOpenRow } from "./rowClick";

const letters = offerLetters();
const openRow = useOpenRow();

// a built-in letter can only be copied, so it has no page
function letterRoute(letter: LetterTemplate) {
  return letter.built_in
    ? null
    : { name: "HrLetterTemplate", params: { name: letter.name } };
}

function usedFor(letter: LetterTemplate) {
  if (letter.name === "standard")
    return __("Every role without another letter");
  return letter.used_for
    ? __("Used for: {0}", letter.used_for)
    : __("Only when picked on an offer");
}
</script>
