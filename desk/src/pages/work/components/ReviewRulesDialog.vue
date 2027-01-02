<template>
  <Dialog
    v-model="show"
    :options="{ title: __('How this works'), size: '2xl' }"
  >
    <template #body-content>
      <div class="flex flex-col gap-5 text-p-base text-ink-gray-7">
        <section>
          <h3 class="text-base font-semibold text-ink-gray-9">
            {{ __("What is measured") }}
          </h3>
          <dl class="mt-2 flex flex-col gap-2">
            <div v-for="part in PARTS" :key="part.key">
              <dt class="text-sm font-medium text-ink-gray-9">
                {{ part.label }}
              </dt>
              <dd class="text-p-sm">{{ part.about }}</dd>
            </div>
          </dl>
        </section>
        <section v-for="list in LISTS" :key="list.title">
          <h3 class="text-base font-semibold text-ink-gray-9">
            {{ list.title }}
          </h3>
          <ul class="mt-2 flex list-disc flex-col gap-1 pl-5 text-p-sm">
            <li v-for="line in list.lines" :key="line">{{ line }}</li>
          </ul>
        </section>
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Dialog } from "frappe-ui";
import { PARTS } from "../performanceReviewMeta";

const show = defineModel<boolean>({ required: true });

const LISTS = [
  {
    title: __("Who hears what"),
    lines: [
      __("On Monday each person gets their own week first, and can answer."),
      __("After two weak weeks in a row their lead hears of it."),
      __("After three, management hears of it. People decide, never the AI."),
    ],
  },
  {
    title: __("Not held against anyone"),
    lines: [
      __("Work on hold, which waits on someone else"),
      __("Leave and holidays"),
      __("A task whose client changed what they want"),
      __("A planned time the lead agreed was too short"),
    ],
  },
  {
    title: __("Never looked at"),
    lines: [
      __("Screen, keyboard, microphone, camera or location"),
      __("Anything the person can't see on their own page"),
    ],
  },
];
</script>
