<template>
  <!-- one of Copilot's messages: a title, a few plain lines, facts, a box to write in, at most two
       buttons and its links (the TBO Copilot panel and the ticket's Copilot chat draw it the same) -->
  <div class="rounded-lg border px-3 py-2 text-base" :class="toneClass">
    <div v-if="card.title" class="mb-1 font-medium text-ink-gray-9">
      {{ card.title }}
    </div>
    <!-- a long link (a Press dashboard address) wraps instead of running past the card -->
    <p
      v-for="(line, i) in card.lines"
      :key="i"
      class="whitespace-pre-line break-words text-ink-gray-8"
    >
      {{ line }}
    </p>
    <ol
      v-if="card.items?.length"
      class="mt-2 divide-y divide-outline-gray-2 border-y border-outline-gray-2"
    >
      <li v-for="(item, i) in card.items" :key="i" class="py-2">
        <div class="flex gap-2">
          <span
            v-if="card.items.length > 1"
            class="min-w-4 shrink-0 tabular-nums text-ink-gray-5"
            >{{ i + 1 }}</span
          >
          <div class="min-w-0 flex-1">
            <p class="break-words font-medium text-ink-gray-9">
              {{ item.title }}
            </p>
            <dl v-if="item.facts?.length" class="mt-0.5 text-sm">
              <div v-for="([k, v], j) in item.facts" :key="j">
                <dt class="inline text-ink-gray-5">{{ k }}:</dt>
                <dd class="ml-1 inline break-words text-ink-gray-8">{{ v }}</dd>
              </div>
            </dl>
            <label
              v-if="item.input"
              class="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm"
            >
              <span class="text-ink-gray-5">{{ item.input.label }}</span>
              <input
                v-model="values[item.input.id]"
                type="date"
                :aria-label="`${item.title}: ${item.input.label}`"
                class="rounded border-outline-gray-2 bg-surface-white py-1 text-sm text-ink-gray-8"
              />
            </label>
            <details v-if="item.text" class="mt-1.5 text-sm">
              <summary
                class="w-fit cursor-pointer rounded text-ink-gray-6 hover:text-ink-gray-9 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
              >
                {{ __("Description") }}
              </summary>
              <p
                class="mt-1 max-h-72 overflow-y-auto whitespace-pre-line break-words text-ink-gray-8"
              >
                {{ item.text }}
              </p>
            </details>
          </div>
        </div>
      </li>
    </ol>
    <dl
      v-if="card.facts?.length"
      class="mt-1.5 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-sm"
    >
      <template v-for="([k, v], i) in card.facts" :key="i">
        <dt class="text-ink-gray-5">{{ k }}</dt>
        <dd class="text-ink-gray-8">{{ v }}</dd>
      </template>
    </dl>
    <template v-if="card.actions?.length">
      <template v-for="field in card.inputs || []" :key="field.id">
        <!-- a list to pick from, e.g. Assign to (Phase 22) -->
        <label v-if="field.type === 'choice'" class="mt-2 block text-sm">
          <span class="text-ink-gray-5">{{ field.label }}</span>
          <select
            v-model="values[field.id]"
            :aria-label="field.label"
            class="mt-1 w-full rounded border-outline-gray-2 bg-surface-white text-sm"
          >
            <option value="" disabled>{{ __("Choose…") }}</option>
            <option
              v-for="[title, value] in field.choices || []"
              :key="value"
              :value="value"
            >
              {{ title }}
            </option>
          </select>
        </label>
        <!-- ticks, several at once: sent as one comma-separated value, as Teams sends them
             (the new-site form's apps, Phase 45) -->
        <fieldset v-else-if="field.type === 'multi'" class="mt-2 text-sm">
          <legend class="text-ink-gray-5">{{ field.label }}</legend>
          <label
            v-for="[title, value] in field.choices || []"
            :key="value"
            class="mt-1 flex items-center gap-2 text-ink-gray-8"
          >
            <input
              type="checkbox"
              :checked="ticked(field.id).includes(value)"
              @change="
                tick(
                  field.id,
                  value,
                  ($event.target as HTMLInputElement).checked
                )
              "
            />
            {{ title }}
          </label>
        </fieldset>
        <!-- a form's field, filled or not (the new-site form, Phase 45): its label stays in sight
             above it, since a filled box hides a placeholder -->
        <label v-else-if="field.value !== undefined" class="mt-2 block text-sm">
          <span class="text-ink-gray-5">{{ field.label }}</span>
          <textarea
            v-model="values[field.id]"
            :aria-label="field.label"
            rows="2"
            class="mt-1 w-full rounded border-outline-gray-2 bg-surface-white text-sm"
          />
        </label>
        <textarea
          v-else
          v-model="values[field.id]"
          :placeholder="field.label"
          :aria-label="field.label"
          rows="2"
          class="mt-2 w-full rounded border-outline-gray-2 bg-surface-white text-sm"
        />
      </template>
    </template>
    <p v-if="status" class="mt-1.5 text-sm text-ink-gray-5">{{ status }}</p>
    <div
      v-if="card.actions?.length || card.links?.length"
      class="mt-2 flex flex-wrap gap-1.5"
    >
      <Button
        v-for="(a, i) in card.actions"
        :key="i"
        size="sm"
        :variant="a.style === 'positive' ? 'solid' : 'subtle'"
        :theme="a.style === 'destructive' ? 'red' : 'gray'"
        :loading="busy"
        @click="emit('press', a, { ...values })"
      >
        {{ a.label }}
      </Button>
      <a
        v-for="([label, url], i) in card.links"
        :key="'l' + i"
        :href="url"
        target="_blank"
        rel="noopener"
        class="inline-flex items-center rounded px-2 py-1 text-sm text-ink-gray-7 underline underline-offset-2 hover:text-ink-gray-9"
        @click="openHere($event, url)"
      >
        {{ label }}
      </a>
    </div>
  </div>
</template>

<script setup lang="ts">
import type { CopilotItem } from "@/stores/copilotChat";
import { Button } from "frappe-ui";
import { computed, reactive } from "vue";
import { useRouter } from "vue-router";

export type CopilotAction = {
  label: string;
  verb: string;
  style?: string;
  data: Record<string, unknown>;
};
export type CopilotCardData = {
  title?: string;
  lines?: string[];
  facts?: [string, string][];
  links?: [string, string][];
  actions?: CopilotAction[];
  inputs?: {
    id: string;
    label: string;
    type?: "text" | "choice" | "multi";
    choices?: [string, string][];
    /** a value already filled in (the new-site form keeps what was typed) */
    value?: string;
  }[];
  tone?: string;
  /** several things on one card: the new tasks a Yes makes */
  items?: CopilotItem[];
};

const props = defineProps<{
  card: CopilotCardData;
  busy?: boolean;
  /** what became of the card's proposal or draft (Done, Sent by …) */
  status?: string | null;
}>();
const emit = defineEmits<{
  press: [action: CopilotAction, inputs: Record<string, string>];
}>();

const values = reactive<Record<string, string>>(
  // a list starts on its "Choose…" line, unless a value is already filled in
  Object.fromEntries([
    ...(props.card.inputs || [])
      .filter((field) => field.type === "choice" || field.value)
      .map((field) => [field.id, field.value || ""]),
    ...(props.card.items || []).flatMap(({ input }) =>
      input ? [[input.id, input.value]] : []
    ),
  ])
);

const router = useRouter();

/** a Helpdesk page opens beside the panel; a new tab stays one click with Ctrl or Cmd away */
function openHere(event: MouseEvent, url: string) {
  if (event.metaKey || event.ctrlKey || event.shiftKey) return;
  const target = new URL(url, window.location.origin);
  const base = "/helpdesk";
  if (target.origin !== window.location.origin) return;
  if (!target.pathname.startsWith(`${base}/`)) return;
  event.preventDefault();
  router.push(target.pathname.slice(base.length) + target.search);
}

function ticked(id: string): string[] {
  return (values[id] || "").split(",").filter(Boolean);
}

function tick(id: string, value: string, on: boolean) {
  const rest = ticked(id).filter((v) => v !== value);
  values[id] = (on ? [...rest, value] : rest).join(",");
}

const toneClass = computed(() => {
  if (props.card.tone === "good")
    return "border-outline-green-2 bg-surface-green-1";
  if (props.card.tone === "warning")
    return "border-outline-amber-2 bg-surface-amber-1";
  return "border-outline-gray-2 bg-surface-white";
});
</script>
