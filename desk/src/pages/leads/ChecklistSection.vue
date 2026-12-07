<template>
  <section
    class="flex flex-col gap-3 border-t border-outline-gray-2 pt-4 first:border-t-0 first:pt-0"
    :aria-labelledby="headingId"
  >
    <header>
      <h3 :id="headingId" class="text-base-medium text-ink-gray-9">
        <button
          type="button"
          class="flex w-full items-center gap-2 rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
          :aria-expanded="open"
          :aria-controls="bodyId"
          @click="open = !open"
        >
          <LucideChevronRight
            class="size-4 shrink-0 text-ink-gray-6 transition-transform"
            :class="{ 'rotate-90': open }"
            aria-hidden="true"
          />
          {{ number }}. {{ section.title }}
          <span
            v-if="!open && progress"
            class="font-mono text-xs font-normal tabular-nums text-ink-gray-6"
          >
            {{ progress }}
          </span>
        </button>
      </h3>
      <p v-if="section.intro && open" class="mt-0.5 text-p-sm text-ink-gray-6">
        {{ section.intro }}
      </p>
    </header>

    <div v-show="open" :id="bodyId" class="flex flex-col gap-3">
      <template v-for="(part, index) in section.parts" :key="index">
        <!-- items to go through, each with its notes: what is still to go through first,
             then what an earlier meeting covered; then the rows added for what isn't listed -->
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
                  <span class="text-p-sm text-ink-gray-8">{{
                    item.label
                  }}</span>
                  <span
                    v-if="rounds[item.id]"
                    class="w-fit rounded-full bg-surface-gray-2 px-2 py-0.5 text-2xs font-medium text-ink-gray-7"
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
          <ul v-if="rows(part).length" class="flex flex-col gap-2">
            <li
              v-for="(row, rowIndex) in rows(part)"
              :key="rowIndex"
              class="flex flex-col gap-1.5 rounded-lg bg-surface-gray-1 p-2.5 sm:flex-row sm:items-start sm:gap-3"
            >
              <div class="flex flex-col gap-1 sm:w-2/5 sm:shrink-0">
                <FormControl
                  v-model="row.topic"
                  type="text"
                  size="sm"
                  :placeholder="__('Item')"
                  :aria-label="__('Item {0}', rowIndex + 1)"
                />
                <span
                  v-if="rounds[`${part.id}:${rowIndex}`]"
                  class="w-fit rounded-full bg-surface-gray-2 px-2 py-0.5 text-2xs font-medium text-ink-gray-7"
                >
                  {{ meetingLabel(rounds[`${part.id}:${rowIndex}`]) }}
                </span>
              </div>
              <div class="flex min-w-0 flex-1 items-start gap-2">
                <FormControl
                  v-model="row.notes"
                  type="text"
                  size="sm"
                  class="min-w-0 flex-1"
                  :placeholder="__('Notes')"
                  :aria-label="__('Notes: item {0}', rowIndex + 1)"
                />
                <Button
                  variant="ghost"
                  size="sm"
                  :aria-label="__('Remove item {0}', rowIndex + 1)"
                  @click="removeRow(part, rowIndex)"
                >
                  <LucideX class="size-4" aria-hidden="true" />
                </Button>
              </div>
            </li>
          </ul>
          <Button
            v-if="rows(part).length < MAX_TABLE_ROWS"
            class="self-start"
            variant="subtle"
            size="sm"
            :label="__('Add row')"
            @click="rows(part).push(addedRow())"
          >
            <template #prefix>
              <LucidePlus class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </div>

        <!-- boxes to tick, side by side; with notes, the ones ticked listed below with theirs -->
        <div v-else-if="part.kind === 'picks'" class="flex flex-col gap-2">
          <div
            class="grid gap-x-4 gap-y-2 rounded-lg bg-surface-gray-1 p-2.5 sm:grid-cols-2 lg:grid-cols-3"
          >
            <div
              v-for="item in part.items"
              :key="item.id"
              class="flex items-center gap-2"
            >
              <Checkbox
                v-model="pick(item.id).done"
                size="sm"
                :label="item.label"
              />
              <span
                v-if="rounds[item.id]"
                class="w-fit rounded-full bg-surface-gray-2 px-2 py-0.5 text-2xs font-medium text-ink-gray-7"
              >
                {{ meetingLabel(rounds[item.id]) }}
              </span>
            </div>
          </div>
          <template v-if="part.notes">
            <div
              v-for="item in part.items.filter((i) => pick(i.id).done)"
              :key="item.id"
              class="flex flex-col gap-1.5 sm:flex-row sm:items-center sm:gap-3"
            >
              <span class="text-p-sm text-ink-gray-8 sm:w-2/5 sm:shrink-0">
                {{ item.label }}
              </span>
              <FormControl
                v-model="pick(item.id).notes"
                type="text"
                size="sm"
                class="min-w-0 flex-1"
                :placeholder="__('Notes')"
                :aria-label="__('Notes: {0}', item.label)"
              />
            </div>
          </template>
        </div>

        <!-- Yes / No questions, a Yes asking for its detail (a link, say) or a file -->
        <ul v-else-if="part.kind === 'yesno'" class="flex flex-col gap-2">
          <li
            v-for="item in part.items"
            :key="item.id"
            class="flex flex-col gap-2 rounded-lg bg-surface-gray-1 p-2.5"
          >
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex flex-wrap items-center gap-2">
                <span
                  :id="`${headingId}-${item.id}`"
                  class="text-p-sm text-ink-gray-8"
                >
                  {{ item.label }}
                </span>
                <span
                  v-if="rounds[item.id]"
                  class="w-fit rounded-full bg-surface-gray-2 px-2 py-0.5 text-2xs font-medium text-ink-gray-7"
                >
                  {{ meetingLabel(rounds[item.id]) }}
                </span>
              </div>
              <TabButtons
                v-model="yesNo(item.id).answer"
                :buttons="YES_NO"
                :aria-labelledby="`${headingId}-${item.id}`"
              />
            </div>
            <FormControl
              v-if="item.detail && yesNo(item.id).answer === 'Yes'"
              v-model="yesNo(item.id).detail"
              type="text"
              size="sm"
              :label="item.detail"
            />
            <div
              v-if="item.attach && yesNo(item.id).answer === 'Yes'"
              class="flex flex-wrap items-center gap-2"
            >
              <template v-if="yesNo(item.id).file">
                <LucidePaperclip
                  class="size-4 shrink-0 text-ink-gray-5"
                  aria-hidden="true"
                />
                <a
                  v-if="yesNo(item.id).file_url"
                  :href="yesNo(item.id).file_url"
                  target="_blank"
                  rel="noopener"
                  class="min-w-0 truncate text-sm text-brand-ink underline-offset-2 hover:underline"
                  >{{ yesNo(item.id).file_name }}</a
                >
                <Button
                  size="sm"
                  variant="ghost"
                  :label="__('Remove')"
                  :aria-label="__('Remove the file: {0}', item.label)"
                  @click="removeFile(item.id)"
                />
              </template>
              <template v-else>
                <Button
                  size="sm"
                  :label="item.attach"
                  :loading="uploading === item.id"
                  @click="fileInputs[item.id]?.click()"
                >
                  <template #prefix
                    ><LucidePaperclip class="size-4" aria-hidden="true"
                  /></template>
                </Button>
                <input
                  :ref="(el) => (fileInputs[item.id] = el as HTMLInputElement)"
                  type="file"
                  class="sr-only"
                  tabindex="-1"
                  :aria-label="item.attach"
                  @change="attachFile(item.id, $event)"
                />
              </template>
            </div>
          </li>
        </ul>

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

        <!-- a fixed table: one card a row, its columns side by side on a wide screen -->
        <div v-else-if="part.rows.length" class="flex flex-col gap-2">
          <fieldset
            v-for="(row, rowIndex) in rows(part)"
            :key="rowIndex"
            class="flex flex-col gap-2 rounded-lg bg-surface-gray-1 p-2.5"
          >
            <legend class="sr-only">{{ part.rows[rowIndex] }}</legend>
            <div class="flex flex-wrap items-center gap-2">
              <span class="text-sm-medium text-ink-gray-8">
                {{ part.rows[rowIndex] }}
              </span>
              <span
                v-if="rounds[`${part.id}:${rowIndex}`]"
                class="w-fit rounded-full bg-surface-gray-2 px-2 py-0.5 text-2xs font-medium text-ink-gray-7"
              >
                {{ meetingLabel(rounds[`${part.id}:${rowIndex}`]) }}
              </span>
            </div>
            <div
              class="grid gap-2"
              :class="COLUMNS[storedColumns(part).length]"
            >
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
        </div>

        <!-- an open table: a line a row, the column names over the first; with a wide
             column (notes) a card a row, that column below the others -->
        <div v-else class="flex flex-col gap-2">
          <div
            v-for="(row, rowIndex) in rows(part)"
            :key="rowIndex"
            role="group"
            :aria-label="__('Row {0}', rowIndex + 1)"
            class="flex flex-col gap-2"
            :class="{
              'rounded-lg bg-surface-gray-1 p-2.5': wideColumns(part).length,
            }"
          >
            <div class="flex items-end gap-2">
              <div
                class="grid min-w-0 flex-1 gap-2"
                :class="COLUMNS[narrowColumns(part).length]"
              >
                <FormControl
                  v-for="column in narrowColumns(part)"
                  :key="column.id"
                  v-model="row[column.id]"
                  type="text"
                  size="sm"
                  :label="
                    rowIndex === 0 || wideColumns(part).length
                      ? column.label
                      : undefined
                  "
                  :placeholder="column.label"
                  :aria-label="`${column.label}, ${__(
                    'row {0}',
                    rowIndex + 1
                  )}`"
                />
              </div>
              <Button
                variant="ghost"
                size="sm"
                :disabled="rows(part).length === 1"
                :aria-label="__('Remove row {0}', rowIndex + 1)"
                @click="removeRow(part, rowIndex)"
              >
                <LucideX class="size-4" aria-hidden="true" />
              </Button>
            </div>
            <FormControl
              v-for="column in wideColumns(part)"
              :key="column.id"
              v-model="row[column.id]"
              type="text"
              size="sm"
              :placeholder="column.label"
              :aria-label="`${column.label}, ${__('row {0}', rowIndex + 1)}`"
            />
          </div>
          <Button
            v-if="rows(part).length < MAX_TABLE_ROWS"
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
    </div>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import {
  Button,
  Checkbox,
  FileUploadHandler,
  FormControl,
  TabButtons,
  toast,
} from "frappe-ui";
import { computed, ref, useId } from "vue";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucidePaperclip from "~icons/lucide/paperclip";
import LucidePlus from "~icons/lucide/plus";
import LucideShieldAlert from "~icons/lucide/shield-alert";
import LucideX from "~icons/lucide/x";
import {
  addedRow,
  emptyRow,
  isCovered,
  MAX_TABLE_ROWS,
  meetingLabel,
  storedColumns,
  trackedAnswers,
  type Check,
  type ChecklistAnswers,
  type ChecklistItem,
  type ChecklistSection,
  type ChecksPart,
  type TablePart,
  type Pick,
  type TableRow,
  type YesNo,
} from "./leadChecklists";

const YES_NO = [
  { label: __("Yes"), value: "Yes" },
  { label: __("No"), value: "No" },
];

// a table's columns side by side from a small screen up
const COLUMNS: Record<number, string> = {
  1: "",
  2: "sm:grid-cols-2",
  3: "sm:grid-cols-3",
  4: "sm:grid-cols-2 lg:grid-cols-4",
  5: "sm:grid-cols-2 lg:grid-cols-5",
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
const bodyId = `${headingId}-body`;
// shut until opened, so the checklist reads as a list of its sections
const open = ref(false);

/** What a shut section's heading says of it: its answers and items written in, out of all. */
const progress = computed(() => {
  let done = 0;
  let total = 0;
  for (const part of props.section.parts) {
    if (part.kind === "fields") {
      total += part.items.length;
      done += part.items.filter((item) =>
        String(answers.value[item.id] ?? "").trim()
      ).length;
    } else {
      const tracked = trackedAnswers(part, answers.value);
      total += tracked.length;
      done += tracked.filter(isCovered).length;
    }
  }
  return total ? __("{0} of {1} answered", done, total) : "";
});

function check(id: string) {
  return answers.value[id] as Check;
}

function pick(id: string) {
  return answers.value[id] as Pick;
}

function narrowColumns(part: TablePart) {
  return storedColumns(part).filter((column) => !column.wide);
}

function wideColumns(part: TablePart) {
  return storedColumns(part).filter((column) => column.wide);
}

function yesNo(id: string) {
  return answers.value[id] as YesNo;
}

// the yes / no item whose file is uploading, and each item's hidden file picker
const uploading = ref("");
const fileInputs: Record<string, HTMLInputElement | null> = {};

/** Uploaded private and unattached; saving the checklist attaches it to the checklist. */
async function attachFile(id: string, event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  uploading.value = id;
  try {
    const uploaded = await new FileUploadHandler().upload(file, {
      private: true,
    });
    Object.assign(yesNo(id), {
      file: uploaded.name,
      file_url: uploaded.file_url,
      file_name: uploaded.file_name,
    });
  } catch {
    toast.error(__("Couldn't upload {0}", file.name));
  } finally {
    uploading.value = "";
  }
}

function removeFile(id: string) {
  Object.assign(yesNo(id), { file: "", file_url: "", file_name: "" });
}

/** A table's rows, or the rows added to a list of checks. */
function rows(part: TablePart | ChecksPart) {
  return answers.value[part.id] as TableRow[];
}

function removeRow(part: TablePart | ChecksPart, index: number) {
  rows(part).splice(index, 1);
}

/** The items still to go through (and those covered at this meeting), then the ones an
 * earlier meeting covered. Ordered by what was saved, so an item doesn't move as it is
 * written in. */
function checkGroups(items: ChecklistItem[]) {
  const earlier = items.filter(
    (item) => (props.rounds[item.id] ?? props.meetingNo) < props.meetingNo
  );
  return [
    { earlier: false, items: items.filter((item) => !earlier.includes(item)) },
    { earlier: true, items: earlier },
  ].filter((group) => group.items.length);
}
</script>
