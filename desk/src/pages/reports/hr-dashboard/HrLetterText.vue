<template>
  <!-- a letter's text, a section at a time, changed for one offer only -->
  <section
    v-if="standard.length"
    class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4 md:p-5"
    :aria-label="__('Letter text')"
  >
    <div class="flex flex-wrap items-center justify-between gap-2">
      <p class="text-p-sm text-ink-gray-7">
        {{
          __(
            "Open a section to change the letter's text. It changes for this offer only."
          )
        }}
      </p>
      <Button
        v-if="editable && own"
        size="sm"
        variant="ghost"
        :label="__('Reset all')"
        :tooltip="__('Put the whole letter back to the standard text')"
        @click="emit('change', standard)"
      />
    </div>
    <p
      v-if="editable && needsDuties"
      class="flex items-start gap-2 text-p-sm text-warning"
      role="status"
    >
      <LucideTriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      {{ dutiesNote }}
    </p>
    <ProposalBlocks
      :sections="sections"
      :editable="editable"
      :guidance="{}"
      :section-types="['Custom']"
      :hint="hint"
      :reset-label="__('Reset to the standard text')"
      collapsed
      @update:sections="emit('change', $event)"
      @regenerate="resetSection"
      @active="(index, top) => emit('active', index, top)"
    />
  </section>
</template>

<script setup lang="ts">
import ProposalBlocks from "@/pages/leads/ProposalBlocks.vue";
import { __ } from "@/translation";
import { Button } from "frappe-ui";
import { computed } from "vue";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import type { LetterSection } from "./hrOffer";

const props = defineProps<{
  /** the hub's own text */
  standard: LetterSection[];
  /** HR's, when it differs */
  own?: LetterSection[];
  editable: boolean;
  /** what a text can name in braces */
  placeholders: string[];
  /** the job's duties are still to write, and what that holds up */
  needsDuties: boolean;
  dutiesNote: string;
}>();
const emit = defineEmits<{
  (e: "change", sections: LetterSection[]): void;
  /** a section being edited, and how far down the window it sits */
  (e: "active", index: number, top: number): void;
}>();

const sections = computed(() =>
  (props.own ?? props.standard).map((section) => {
    const standard = standardOf(section);
    const edited =
      !!standard &&
      (standard.heading !== section.heading || standard.body !== section.body);
    return { ...section, edited: Number(edited), rebuildable: edited };
  })
);
function standardOf(section: LetterSection) {
  return props.standard.find((s) => !!s.key && s.key === section.key);
}
function resetSection(index: number) {
  emit(
    "change",
    sections.value.map((s, i) => (i === index ? standardOf(s) ?? s : s))
  );
}
const hint = computed(() =>
  __(
    "A blank line starts a paragraph; “- ” a list item; “## ” a subheading; **two stars** bold. These fill in from the offer: {0}.",
    props.placeholders.map((p) => `{${p}}`).join(", ")
  )
);
</script>
