<template>
  <section
    class="flex flex-col gap-3 border-t border-outline-gray-2 pt-4 first:border-t-0 first:pt-0"
    :aria-labelledby="headingId"
  >
    <header>
      <h3 :id="headingId" class="text-base-medium text-ink-gray-9">
        {{ number }}. {{ section.title }}
      </h3>
      <p v-if="section.intro" class="mt-0.5 text-p-sm text-ink-gray-6">
        {{ section.intro }}
      </p>
    </header>

    <template v-for="(part, index) in section.parts" :key="index">
      <!-- items to tick, each with its notes: what is still to go through first, then what
           an earlier meeting covered -->
      <div v-if="part.kind === 'checks'" class="flex flex-col gap-2">
        <template
          v-for="group in checkGroups(part.items)"
          :key="group.earlier ? 'earlier' : 'now'"
        >
          <p
            v-if="group.earlier"
            class="mt-1 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
          >
            {{ __("Covered in earlier meetings ({0})", group.items.length) }}
          </p>
          <ul class="flex flex-col gap-2">
            <li
              v-for="item in group.items"
              :key="item.id"
              class="flex flex-col gap-1.5 rounded-lg p-2.5 sm:flex-row sm:items-start sm:gap-3"
              :class="
                group.earlier
                  ? 'border border-outline-gray-2'
                  : 'bg-surface-gray-1'
              "
            >
              <div class="flex flex-col gap-1 sm:w-2/5 sm:shrink-0 sm:pt-1.5">
                <Checkbox
                  v-model="check(item.id).done"
                  size="sm"
                  :label="item.label"
                />
                <span
                  v-if="rounds[item.id]"
                  class="ml-6 w-fit rounded-full bg-surface-gray-2 px-2 py-0.5 text-2xs font-medium text-ink-gray-7"
                >
                  {{ meetingLabel(rounds[item.id]) }}
                </span>
              </div>
              <FormControl
                v-model="check(item.id).notes"
                type="text"
                size="sm"
                class="min-w-0 flex-1"
                :placeholder="__('Notes')"
                :aria-label="__('Notes: {0}', item.label)"
              />
            </li>
          </ul>
        </template>
      </div>

      <!-- labelled answers -->
      <div
        v-else-if="part.kind === 'fields'"
        class="grid gap-3"
        :class="part.items[0]?.multiline ? '' : 'sm:grid-cols-2'"
      >
        <FormControl
          v-for="item in part.items"
          :key="item.id"
          v-model="answers[item.id]"
          :type="item.multiline ? 'textarea' : 'text'"
          :rows="item.multiline ? 3 : undefined"
          :label="item.label"
        />
      </div>

      <!-- a table: one card a row, its columns side by side on a wide screen -->
      <div v-else class="flex flex-col gap-2">
        <fieldset
          v-for="(row, rowIndex) in rows(part)"
          :key="rowIndex"
          class="flex flex-col gap-2 rounded-lg bg-surface-gray-1 p-2.5"
        >
          <legend class="sr-only">{{ rowLabel(part, rowIndex) }}</legend>
          <div class="flex items-center justify-between gap-2">
            <div v-if="part.ticks" class="flex flex-wrap items-center gap-2">
              <Checkbox
                v-model="row.done"
                size="sm"
                :label="rowLabel(part, rowIndex)"
              />
              <span
                v-if="rounds[`${part.id}:${rowIndex}`]"
                class="rounded-full bg-surface-gray-2 px-2 py-0.5 text-2xs font-medium text-ink-gray-7"
              >
                {{ meetingLabel(rounds[`${part.id}:${rowIndex}`]) }}
              </span>
            </div>
            <span v-else class="text-sm-medium text-ink-gray-8">
              {{ rowLabel(part, rowIndex) }}
            </span>
            <Button
              v-if="!part.rows.length && rows(part).length > part.blank_rows"
              variant="ghost"
              size="sm"
              :aria-label="__('Remove row {0}', rowIndex + 1)"
              @click="rows(part).splice(rowIndex, 1)"
            >
              <LucideX class="size-4" aria-hidden="true" />
            </Button>
          </div>
          <div class="grid gap-2" :class="COLUMNS[storedColumns(part).length]">
            <FormControl
              v-for="column in storedColumns(part)"
              :key="column.id"
              v-model="row[column.id]"
              type="text"
              size="sm"
              :label="column.label"
            />
          </div>
        </fieldset>
        <Button
          v-if="!part.rows.length && rows(part).length < MAX_TABLE_ROWS"
          class="self-start"
          variant="subtle"
          size="sm"
          :label="__('Add row')"
          @click="rows(part).push(emptyRow(part))"
        >
          <template #prefix>
            <LucidePlus class="size-4" aria-hidden="true" />
          </template>
        </Button>
      </div>
    </template>

    <p
      v-if="section.notice"
      role="note"
      class="flex items-start gap-2 rounded-lg border border-outline-gray-2 p-2.5 text-p-sm text-ink-gray-7"
    >
      <LucideShieldAlert
        class="mt-0.5 size-4 shrink-0 text-warning"
        aria-hidden="true"
      />
      {{ section.notice }}
    </p>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button, Checkbox, FormControl } from "frappe-ui";
import { useId } from "vue";
import LucidePlus from "~icons/lucide/plus";
import LucideShieldAlert from "~icons/lucide/shield-alert";
import LucideX from "~icons/lucide/x";
import {
  emptyRow,
  MAX_TABLE_ROWS,
  meetingLabel,
  storedColumns,
  type Check,
  type ChecklistAnswers,
  type ChecklistItem,
  type ChecklistSection,
  type TablePart,
  type TableRow,
} from "./leadChecklists";

// a table's columns side by side from a small screen up
const COLUMNS: Record<number, string> = {
  1: "",
  2: "sm:grid-cols-2",
  3: "sm:grid-cols-3",
  4: "sm:grid-cols-2 lg:grid-cols-4",
};

const props = defineProps<{
  section: ChecklistSection;
  number: number;
  /** the meeting being filled in (1 for the first) */
  meetingNo: number;
  /** the meeting each item was saved as covered in (savedRounds), as the dialog opened */
  rounds: Record<string, number>;
}>();

/** the checklist's answers, every item already in its shape (formAnswers) */
const answers = defineModel<ChecklistAnswers>("answers", { required: true });

const headingId = `checklist-section-${useId()}`;

function check(id: string) {
  return answers.value[id] as Check;
}

function rows(part: TablePart) {
  return answers.value[part.id] as TableRow[];
}

/** The items still to go through (and those this meeting ticked), then the ones an earlier
 * meeting covered. Ordered by what was saved, so an item doesn't move as it is ticked. */
function checkGroups(items: ChecklistItem[]) {
  const earlier = items.filter(
    (item) => (props.rounds[item.id] ?? props.meetingNo) < props.meetingNo
  );
  return [
    { earlier: false, items: items.filter((item) => !earlier.includes(item)) },
    { earlier: true, items: earlier },
  ].filter((group) => group.items.length);
}

function rowLabel(part: TablePart, index: number) {
  return part.rows[index] ?? __("Row {0}", index + 1);
}
</script>
