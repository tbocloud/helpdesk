<template>
  <!-- what each AMC plan gets, the plan table's rows in the section's text (docs/proposals.md §AMC points) -->
  <div
    v-if="table && points"
    class="flex flex-col gap-3 rounded-lg bg-surface-gray-1 p-3"
  >
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h3 :id="headingId" class="text-sm font-medium text-ink-gray-8">
        {{ __("What each plan includes") }}
      </h3>
      <span class="text-xs text-ink-gray-6">{{
        __("{0} points", String(points.length))
      }}</span>
    </div>

    <div
      v-if="editable && (standard.missing || standard.changed)"
      class="flex flex-wrap items-center justify-between gap-2 rounded-md border border-outline-gray-2 bg-surface-base px-3 py-2"
    >
      <p class="min-w-0 flex-1 text-p-sm text-ink-gray-7">
        {{ standardText }}
      </p>
      <Button :label="__('Use standard points')" @click="useStandard">
        <template #prefix>
          <LucideListChecks class="size-4" aria-hidden="true" />
        </template>
      </Button>
    </div>

    <p v-if="editable" class="text-p-xs text-ink-gray-6">
      {{
        __(
          "Leave a plan's box empty when it doesn't include the point; write “Yes” when it does with nothing to add."
        )
      }}
    </p>

    <ul role="list" class="flex flex-col gap-2" :aria-labelledby="headingId">
      <li
        v-for="(point, i) in points"
        :key="i"
        class="flex flex-col gap-2 rounded-md border border-outline-gray-2 bg-surface-base p-3"
      >
        <div class="flex items-end gap-1">
          <FormControl
            class="min-w-0 flex-1"
            :model-value="shown(i, -1, point.label)"
            :label="__('Point {0}', String(i + 1))"
            maxlength="80"
            :disabled="!editable"
            @update:model-value="setLabel(i, $event)"
            @blur="dropDraft(i, -1)"
          />
          <template v-if="editable">
            <Button
              variant="ghost"
              :label="__('Move {0} up', point.label)"
              :disabled="i === 0"
              @click="move(i, -1)"
            >
              <template #icon>
                <LucideArrowUp class="size-4" aria-hidden="true" />
              </template>
            </Button>
            <Button
              variant="ghost"
              :label="__('Move {0} down', point.label)"
              :disabled="i === points.length - 1"
              @click="move(i, 1)"
            >
              <template #icon>
                <LucideArrowDown class="size-4" aria-hidden="true" />
              </template>
            </Button>
            <Button
              variant="ghost"
              :label="__('Remove {0}', point.label)"
              :disabled="points.length === 1"
              :tooltip="
                points.length === 1 ? __('A plan table needs one point') : ''
              "
              @click="remove(i)"
            >
              <template #icon>
                <LucideTrash2 class="size-4" aria-hidden="true" />
              </template>
            </Button>
          </template>
        </div>
        <div
          class="grid grid-cols-1 gap-2 sm:grid-cols-[repeat(auto-fit,minmax(7.5rem,1fr))]"
        >
          <FormControl
            v-for="(plan, k) in table.plans"
            :key="k"
            :model-value="shown(i, k, cellText(point.cells[k]))"
            :label="plan"
            :placeholder="__('Not included')"
            maxlength="140"
            :disabled="!editable"
            :aria-label="__('{0}: {1}', plan, point.label)"
            @update:model-value="setCell(i, k, $event)"
            @blur="dropDraft(i, k)"
          />
        </div>
      </li>
    </ul>

    <Button
      v-if="editable"
      class="self-start"
      :label="__('Add point')"
      @click="add"
    >
      <template #prefix>
        <LucidePlus class="size-4" aria-hidden="true" />
      </template>
    </Button>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button, FormControl } from "frappe-ui";
import { computed, ref, useId } from "vue";
import LucideArrowDown from "~icons/lucide/arrow-down";
import LucideArrowUp from "~icons/lucide/arrow-up";
import LucideListChecks from "~icons/lucide/list-checks";
import LucidePlus from "~icons/lucide/plus";
import LucideTrash2 from "~icons/lucide/trash-2";
import {
  type AmcPoint,
  amcPoints,
  amcTable,
  standardChanges,
  withAmcPoints,
  withStandardPoints,
} from "./amcFees";

const props = defineProps<{ body: string; editable: boolean }>();
const emit = defineEmits<{ (e: "update:body", value: string): void }>();

const headingId = useId();
const table = computed(() => amcTable(props.body));
const points = computed(() => amcPoints(props.body));
const standard = computed(() =>
  standardChanges(points.value ?? [], table.value?.plans ?? [])
);

const standardText = computed(() => {
  const { missing, changed } = standard.value;
  if (missing && changed)
    return __(
      "{0} of the standard points are missing and {1} are worded differently.",
      String(missing),
      String(changed)
    );
  if (missing)
    return missing === 1
      ? __("1 of the standard points is missing.")
      : __("{0} of the standard points are missing.", String(missing));
  return changed === 1
    ? __("1 standard point is worded differently.")
    : __("{0} standard points are worded differently.", String(changed));
});

/**
 * What is typed in a box while it has focus: the text keeps one line with no spaces at its
 * ends, so "Health " would lose its space before the next word is typed.
 */
const drafts = ref<Record<string, string>>({});
const key = (row: number, col: number) => `${row}:${col}`;

function shown(row: number, col: number, value: string) {
  return drafts.value[key(row, col)] ?? value;
}

function dropDraft(row: number, col: number) {
  const { [key(row, col)]: _, ...rest } = drafts.value;
  drafts.value = rest;
}

/** "–" is how the table says not included; the box shows it empty. */
function cellText(cell?: string) {
  const text = (cell ?? "").trim();
  return ["–", "-"].includes(text) ? "" : text;
}

function write(next: AmcPoint[]) {
  if (!props.editable) return;
  const body = withAmcPoints(props.body, next);
  if (body !== props.body) emit("update:body", body);
}

function copy(): AmcPoint[] {
  return (points.value ?? []).map((p) => ({ ...p, cells: [...p.cells] }));
}

function setLabel(row: number, value: unknown) {
  const text = String(value ?? "");
  drafts.value = { ...drafts.value, [key(row, -1)]: text };
  // an emptied name waits for the next letter rather than becoming "Untitled"
  if (!text.trim()) return;
  const next = copy();
  if (!next[row]) return;
  next[row].label = text;
  write(next);
}

function setCell(row: number, col: number, value: unknown) {
  const text = String(value ?? "");
  drafts.value = { ...drafts.value, [key(row, col)]: text };
  const next = copy();
  if (!next[row]) return;
  next[row].cells[col] = text;
  write(next);
}

function add() {
  drafts.value = {};
  const plans = table.value?.plans ?? [];
  write([...copy(), { label: __("New point"), cells: plans.map(() => "–") }]);
}

function remove(row: number) {
  drafts.value = {};
  write(copy().filter((_, i) => i !== row));
}

function move(row: number, by: number) {
  const next = copy();
  const to = row + by;
  if (to < 0 || to >= next.length) return;
  [next[row], next[to]] = [next[to]!, next[row]!];
  drafts.value = {};
  write(next);
}

function useStandard() {
  drafts.value = {};
  write(withStandardPoints(copy(), table.value?.plans ?? []));
}
</script>
