<template>
  <div class="flex min-h-0 flex-col overflow-y-auto">
    <div
      class="flex items-center gap-2 border-b border-outline-gray-2 px-4 py-3"
    >
      <Button
        class="md:hidden"
        variant="ghost"
        icon="arrow-left"
        :aria-label="__('Back')"
        @click="emit('back')"
      />
      <h2 class="text-lg font-semibold text-ink-gray-9">
        {{ __("Ask the AI") }}
      </h2>
    </div>
    <div class="flex flex-col gap-4 p-4">
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "Type a customer's question to see the reply the TBO Chat AI would give from company knowledge, and which items it used. Nothing is sent to anyone."
          )
        }}
      </p>
      <FormControl
        v-model="question"
        type="textarea"
        :rows="3"
        :label="__('The customer asks')"
        :placeholder="__('How much is the ERPNext training?')"
        @keydown.enter.ctrl.prevent="ask"
        @keydown.enter.meta.prevent="ask"
      />
      <div class="flex flex-wrap items-end gap-2">
        <FormControl
          v-model="purpose"
          type="select"
          class="w-48"
          :label="__('Purpose')"
          :options="purposeOptions"
        />
        <Button
          variant="solid"
          icon-left="lucide-sparkles"
          :label="__('Ask')"
          :loading="asking"
          :disabled="!question.trim()"
          @click="ask"
        />
      </div>
      <div
        v-if="error"
        class="rounded-lg bg-surface-red-1 px-3 py-2 text-p-sm text-ink-red-4"
      >
        {{ error }}
      </div>

      <template v-if="result">
        <div>
          <div class="mb-1 flex items-center gap-2">
            <span class="text-sm font-medium text-ink-gray-8">{{
              __("The AI would reply")
            }}</span>
            <Badge
              :label="stepLabel(result.step)"
              :theme="result.step === 'answer' ? 'green' : 'orange'"
              size="sm"
            />
          </div>
          <div
            class="whitespace-pre-wrap rounded-lg bg-surface-blue-1 px-3 py-2 text-p-base text-ink-gray-9"
          >
            {{ result.reply || __("(no reply)") }}
          </div>
        </div>
        <ul
          v-if="result.notes.length"
          class="flex flex-col gap-1 rounded-lg bg-surface-amber-1 px-3 py-2 text-p-sm text-ink-amber-3"
        >
          <li v-for="note in result.notes" :key="note">{{ note }}</li>
        </ul>
        <details v-if="result.before_filter" class="text-p-sm text-ink-gray-6">
          <summary class="cursor-pointer">
            {{ __("What the AI wrote before the safety filter") }}
          </summary>
          <p class="mt-1 whitespace-pre-wrap">{{ result.before_filter }}</p>
        </details>
        <div>
          <div class="mb-1 text-sm font-medium text-ink-gray-8">
            {{ __("Items it used") }}
          </div>
          <p v-if="!result.used.length" class="text-p-sm text-ink-gray-5">
            {{ __("None.") }}
          </p>
          <ItemList :items="result.used" @open="(n) => emit('open', n)" />
        </div>
        <div>
          <div class="mb-1 text-sm font-medium text-ink-gray-8">
            {{ __("Items it was given") }}
          </div>
          <p v-if="!result.found.length" class="text-p-sm text-ink-gray-5">
            {{
              __(
                "None matched: the AI would have nothing of company knowledge to answer from."
              )
            }}
          </p>
          <ItemList :items="result.found" @open="(n) => emit('open', n)" />
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Badge, Button, FormControl, call } from "frappe-ui";
import { computed, defineComponent, h, ref } from "vue";
import type { AskResult, UsedItem } from "./knowledge";

const props = defineProps<{ purposes: string[] }>();
const emit = defineEmits<{
  (e: "open", name: string): void;
  (e: "back"): void;
}>();

const question = ref("");
const purpose = ref("");
const asking = ref(false);
const error = ref("");
const result = ref<AskResult | null>(null);

const purposeOptions = computed(() => [
  { label: __("Any purpose"), value: "" },
  ...props.purposes.map((p) => ({ label: __(p), value: p })),
]);

const STEPS: Record<string, string> = {
  answer: __("Answer"),
  question: __("A question back"),
  handover: __("Hands over to a person"),
  summary: __("Raises a ticket"),
  record: __("Asks for a screenshot"),
  error: __("No answer"),
};

function stepLabel(step: string) {
  return STEPS[step] || step;
}

async function ask() {
  if (!question.value.trim() || asking.value) return;
  asking.value = true;
  error.value = "";
  try {
    result.value = (await call("helpdesk.api.company_knowledge.ask", {
      question: question.value,
      purpose: purpose.value || null,
    })) as AskResult;
  } catch (err) {
    error.value = errorText(err, __("The AI didn't answer"));
  } finally {
    asking.value = false;
  }
}

// an item opens in the editor; a knowledge base article in its own page
const ItemList = defineComponent({
  props: { items: { type: Array as () => UsedItem[], required: true } },
  emits: ["open"],
  setup(listProps, { emit: emitOpen }) {
    return () =>
      h(
        "ul",
        { class: "flex flex-col gap-1" },
        listProps.items.map((item) =>
          h("li", { key: item.name }, [
            item.source === "Company knowledge"
              ? h(
                  "button",
                  {
                    type: "button",
                    class:
                      "text-left text-p-sm text-ink-gray-8 underline-offset-2 hover:underline",
                    onClick: () => emitOpen("open", item.name),
                  },
                  `${item.title} · ${__(item.kind)} · ${item.name}`
                )
              : h(
                  "a",
                  {
                    class:
                      "text-p-sm text-ink-gray-8 underline-offset-2 hover:underline",
                    href: `/helpdesk/kb/articles/${item.name}`,
                    target: "_blank",
                  },
                  `${item.title} · ${__("Knowledge base")}`
                ),
          ])
        )
      );
  },
});
</script>
