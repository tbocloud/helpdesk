<template>
  <!-- a section of an HR record's form: its heading (folding where the desk folds it) and its
       columns of fields; a table spans the section -->
  <section
    class="flex flex-col gap-4"
    :class="drawsOwnCards(section, doc) ? '' : 'p-4 md:p-5'"
    :aria-labelledby="section.label ? headingId : undefined"
  >
    <component
      :is="nested ? 'h3' : 'h2'"
      v-if="section.label"
      :id="headingId"
      :class="
        nested
          ? 'text-base-medium text-ink-gray-8'
          : 'text-base font-semibold text-ink-gray-9'
      "
    >
      <button
        v-if="section.collapsible"
        type="button"
        class="flex items-center gap-1.5 rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
        :aria-expanded="open"
        @click="open = !open"
      >
        <LucideChevronRight
          class="size-4 transition-transform motion-reduce:transition-none"
          :class="open ? 'rotate-90' : ''"
          aria-hidden="true"
        />
        {{ section.label }}
      </button>
      <template v-else>{{ section.label }}</template>
    </component>
    <!-- what a page adds to this section, above its fields (an Employee's accounts in
         User Details) -->
    <slot v-if="open" />
    <div
      v-if="open"
      class="grid grid-cols-1 gap-x-6 gap-y-4"
      :class="COLUMNS[across]"
    >
      <div
        v-for="(column, c) in section.columns"
        :key="c"
        class="flex min-w-0 flex-col gap-4"
        :class="column.some(isTable) ? SPAN[across] : ''"
      >
        <template v-for="field in column" :key="field.fieldname">
          <template v-if="isShown(field, doc)">
            <HrEmployeeProfile
              v-if="field.fieldtype === 'Vue Component'"
              :answer="answer"
              :doc="doc"
              :locked="locked"
              @show="emit('show', $event)"
            />
            <HrRecordTable
              v-else-if="isTable(field)"
              :data-field="field.fieldname"
              :label="field.label ?? field.fieldname"
              :rows="doc[field.fieldname] ?? []"
              :fields="answer.children[field.options ?? ''] ?? []"
              :parent="doc"
              :doctype="answer.doctype"
              :doc-name="docName"
              :docstatus="docstatus"
              :required="isRequired(field, doc)"
              :locked="locked || isLocked(field, doc, docstatus)"
              @change="(row, f, value) => emit('set', row, f, value)"
              @create="(f, row) => emit('create', f, row)"
              @add="
                (row) =>
                  emit('set', doc, field, [
                    ...(doc[field.fieldname] ?? []),
                    row,
                  ])
              "
              @remove="
                (index) =>
                  emit(
                    'set',
                    doc,
                    field,
                    (doc[field.fieldname] ?? []).filter((_: Doc, i: number) => i !== index)
                  )
              "
            />
            <HrCareersLink
              v-else-if="
                answer.doctype === 'Job Opening' && field.fieldname === 'route'
              "
              :answer="answer"
            />
            <HrRecordField
              v-else
              :data-field="field.fieldname"
              :model-value="doc[field.fieldname]"
              :field="field"
              :doc="doc"
              :doctype="answer.doctype"
              :doc-name="docName"
              :required="isRequired(field, doc)"
              :locked="locked || isLocked(field, doc, docstatus)"
              :filters="linkFilters(field, doc)"
              @update:model-value="emit('set', doc, field, $event)"
              @create="emit('create', field, doc)"
            />
          </template>
        </template>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, useId } from "vue";
import LucideChevronRight from "~icons/lucide/chevron-right";
import HrEmployeeProfile from "./HrEmployeeProfile.vue";
import HrRecordField from "./HrRecordField.vue";
import HrRecordTable from "./HrRecordTable.vue";
import HrCareersLink from "./HrCareersLink.vue";
import {
  drawsOwnCards,
  isLocked,
  isRequired,
  isShown,
  linkFilters,
  TABLE_TYPES,
  type Doc,
  type RecordAnswer,
  type RecordField,
  type RecordSection,
} from "./hrRecord";

// the section's columns side by side on wider screens, as the desk lays them out
const COLUMNS: Record<number, string> = {
  1: "",
  2: "md:grid-cols-2",
  3: "md:grid-cols-3",
  4: "md:grid-cols-2 xl:grid-cols-4",
};
// a column holding a table takes the section's width
const SPAN: Record<number, string> = {
  1: "",
  2: "md:col-span-2",
  3: "md:col-span-3",
  4: "md:col-span-2 xl:col-span-4",
};

const props = defineProps<{
  section: RecordSection;
  answer: RecordAnswer;
  doc: Doc;
  locked?: boolean;
  /** in a titled card half the page wide: a smaller heading, two columns at most */
  nested?: boolean;
  /** opens a folding section at first, for what the page adds to it */
  startOpen?: boolean;
}>();
const emit = defineEmits<{
  (e: "set", into: Doc, field: RecordField, value: unknown): void;
  (e: "create", field: RecordField, into: Doc): void;
  /** the profile asks for a field, to fill it in where the form has it */
  (e: "show", fieldname: string): void;
}>();

const headingId = `hr-section-${useId()}`;
// a folding section starts folded, as on the desk; one without a heading can't be opened
const open = ref(
  props.startOpen || !(props.section.collapsible && props.section.label)
);
const across = computed(() =>
  Math.min(props.section.columns.length, props.nested ? 2 : 4)
);
const docstatus = computed(() => Number(props.doc.docstatus ?? 0));
const docName = computed(() => (props.doc.__islocal ? null : props.doc.name));

function isTable(field: RecordField) {
  return TABLE_TYPES.has(field.fieldtype);
}
</script>
