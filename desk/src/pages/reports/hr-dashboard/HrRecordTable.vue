<template>
  <!-- a table of an HR record (an expense claim's expenses, an onboarding's activities): its
       rows with the columns the desk's grid shows; a row opens to all its fields -->
  <section class="flex flex-col gap-2" :aria-labelledby="headingId">
    <div class="flex items-baseline justify-between gap-2">
      <h3 :id="headingId" class="text-sm font-medium text-ink-gray-8">
        {{ label }}
        <span v-if="required" class="text-danger" aria-hidden="true">*</span>
      </h3>
      <span class="font-mono text-xs tabular-nums text-ink-gray-6">{{
        rows.length
      }}</span>
    </div>
    <div
      class="overflow-x-auto rounded-lg border border-outline-gray-2"
      :class="rows.length ? '' : 'border-dashed'"
    >
      <p
        v-if="!rows.length"
        class="px-3 py-4 text-center text-p-sm text-ink-gray-6"
      >
        {{ __("No rows yet.") }}
      </p>
      <table v-else class="w-full min-w-[480px] text-left text-sm">
        <thead>
          <tr
            class="h-9 bg-surface-gray-1 text-xs font-semibold text-ink-gray-6"
          >
            <th scope="col" class="w-10 pl-3 font-semibold">#</th>
            <th
              v-for="column in columns"
              :key="column.fieldname"
              scope="col"
              class="px-2 font-semibold"
              :class="NUMBER_TYPES.has(column.fieldtype) ? 'text-right' : ''"
            >
              {{ column.label }}
            </th>
            <th scope="col" class="w-24 pr-3">
              <span class="sr-only">{{ __("Actions") }}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          <template v-for="(row, index) in rows" :key="rowKey(row)">
            <tr
              class="h-10 border-t border-outline-gray-1"
              :class="ROW_CLASS"
              @click="isRowClick($event) && toggle(row)"
            >
              <td class="pl-3 font-mono text-xs tabular-nums text-ink-gray-6">
                {{ index + 1 }}
              </td>
              <td
                v-for="column in columns"
                :key="column.fieldname"
                class="max-w-[14rem] truncate px-2 text-ink-gray-8"
                :class="
                  NUMBER_TYPES.has(column.fieldtype)
                    ? 'text-right font-mono tabular-nums'
                    : ''
                "
              >
                {{ valueText(column, row[column.fieldname]) }}
              </td>
              <td class="pr-3">
                <div class="flex items-center justify-end gap-1">
                  <Button
                    size="sm"
                    variant="ghost"
                    :label="
                      open.has(row)
                        ? __('Close')
                        : locked
                        ? __('View')
                        : __('Edit')
                    "
                    :aria-expanded="open.has(row)"
                    :aria-label="
                      __(
                        '{0} {1} row {2}',
                        locked ? __('View') : __('Edit'),
                        label,
                        String(index + 1)
                      )
                    "
                    @click="toggle(row)"
                  />
                  <Button
                    v-if="!locked"
                    size="sm"
                    variant="ghost"
                    :aria-label="
                      __('Remove {0} row {1}', label, String(index + 1))
                    "
                    @click="remove(index)"
                  >
                    <template #icon>
                      <LucideTrash2 class="size-4" aria-hidden="true" />
                    </template>
                  </Button>
                </div>
              </td>
            </tr>
            <tr v-if="open.has(row)" class="bg-surface-gray-1">
              <td :colspan="columns.length + 2" class="p-3">
                <div
                  class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3"
                >
                  <template v-for="field in fields" :key="field.fieldname">
                    <div
                      v-if="isShown(field, row, parent)"
                      :class="
                        WIDE_TYPES.has(field.fieldtype)
                          ? 'sm:col-span-2 lg:col-span-3'
                          : ''
                      "
                    >
                      <HrRecordField
                        :model-value="row[field.fieldname]"
                        :field="field"
                        :doc="row"
                        :doctype="doctype"
                        :doc-name="docName"
                        :required="isRequired(field, row, parent)"
                        :locked="
                          locked || isLocked(field, row, docstatus, parent)
                        "
                        :filters="linkFilters(field, row)"
                        @update:model-value="emit('change', row, field, $event)"
                        @create="emit('create', field, row)"
                      />
                    </div>
                  </template>
                </div>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>
    <Button v-if="!locked" class="w-fit" :label="__('Add a row')" @click="add">
      <template #prefix>
        <LucidePlus class="size-4" aria-hidden="true" />
      </template>
    </Button>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button } from "frappe-ui";
import { computed, reactive, useId } from "vue";
import LucidePlus from "~icons/lucide/plus";
import LucideTrash2 from "~icons/lucide/trash-2";
import HrRecordField from "./HrRecordField.vue";
import {
  isLocked,
  isRequired,
  isShown,
  linkFilters,
  newRow,
  NUMBER_TYPES,
  rowKey,
  TABLE_TYPES,
  valueText,
  WIDE_TYPES,
  type Doc,
  type RecordField,
} from "./hrRecord";
import { isRowClick, ROW_CLASS } from "./rowClick";

const MAX_COLUMNS = 5;

const props = defineProps<{
  label: string;
  rows: Doc[];
  fields: RecordField[];
  /** the record the table is on */
  parent: Doc;
  doctype: string;
  docName?: string | null;
  docstatus: number;
  required?: boolean;
  locked?: boolean;
}>();
const emit = defineEmits<{
  /** a row's field changed: the form sets it, and fills what it fetches */
  (e: "change", row: Doc, field: RecordField, value: unknown): void;
  (e: "create", field: RecordField, row: Doc): void;
  (e: "add", row: Doc): void;
  (e: "remove", index: number): void;
}>();

const headingId = `hr-table-${useId()}`;
const open = reactive(new Set<Doc>());

// the columns the desk's grid shows, else the first fields
const columns = computed(() => {
  const plain = props.fields.filter(
    (f) => !TABLE_TYPES.has(f.fieldtype) && f.fieldtype !== "Heading"
  );
  const listed = plain.filter((f) => f.in_list_view);
  return (listed.length ? listed : plain).slice(0, MAX_COLUMNS);
});

function toggle(row: Doc) {
  if (open.has(row)) open.delete(row);
  else open.add(row);
}

// a new row opens, to be filled; the record adds it
function add() {
  const row = newRow(props.fields);
  open.add(row);
  emit("add", row);
}

function remove(index: number) {
  open.delete(props.rows[index]);
  emit("remove", index);
}
</script>
