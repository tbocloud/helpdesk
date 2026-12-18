<template>
  <!-- a new ERP record from the hub: the form is the doctype's own fields, as the ERP site
       describes them, and the record is created there as the signed-in person; made from
       another record (an Employee from its onboarding) when `fromDoctype` is given -->
  <Dialog
    v-model:open="open"
    :title="
      fromName
        ? __('New {0} from {1}', doctype, fromName)
        : __('New {0}', doctype)
    "
    :message="
      __('Created on the ERP site as you; its own rules and approvals apply.')
    "
    size="xl"
  >
    <div v-if="form.loading" class="flex justify-center py-10">
      <LoadingIndicator class="size-5 text-ink-gray-6" />
    </div>
    <p
      v-else-if="form.error"
      class="rounded-lg bg-danger-soft px-3 py-2.5 text-p-sm text-danger"
      role="alert"
    >
      {{ errorText(form.error, __("Couldn't open the form.")) }}
    </p>
    <form
      v-else-if="fields.length"
      class="grid grid-cols-1 gap-4 sm:grid-cols-2"
      @submit.prevent="save(false)"
    >
      <div
        v-for="field in fields"
        :key="field.fieldname"
        :class="WIDE_TYPES.has(field.fieldtype) ? 'sm:col-span-2' : ''"
      >
        <HrFormField
          v-model="values[field.fieldname]"
          :field="field"
          :filters="linkFilters(field)"
          @create="setup = { field, into: values }"
        />
      </div>

      <!-- rows the record is made of, as the desk's grid fills them (an expense claim's
           expenses): one block per row -->
      <section
        v-for="table in tables"
        :key="table.fieldname"
        class="flex flex-col gap-3 sm:col-span-2"
        :aria-label="table.label"
      >
        <div class="flex items-center justify-between gap-2">
          <h3 class="text-base font-medium text-ink-gray-9">
            {{ table.label }}
            <span v-if="table.reqd" class="text-danger" aria-hidden="true"
              >*</span
            >
          </h3>
          <p
            v-if="tableTotal(table)"
            class="font-mono text-sm tabular-nums text-ink-gray-7"
          >
            {{ __("Total {0}", tableTotal(table)!) }}
          </p>
        </div>
        <fieldset
          v-for="(row, index) in rows[table.fieldname]"
          :key="rowKey(row)"
          class="grid grid-cols-1 gap-3 rounded-lg border border-outline-gray-2 p-3 sm:grid-cols-3"
        >
          <legend class="sr-only">
            {{ __("{0} {1}", table.label, index + 1) }}
          </legend>
          <div
            v-for="field in table.fields"
            :key="field.fieldname"
            :class="WIDE_TYPES.has(field.fieldtype) ? 'sm:col-span-3' : ''"
          >
            <HrFormField
              v-model="row[field.fieldname]"
              :field="field"
              @create="setup = { field, into: row }"
            />
          </div>
          <div class="flex justify-end sm:col-span-3">
            <Button
              variant="ghost"
              :label="__('Remove')"
              :aria-label="__('Remove {0} {1}', table.label, index + 1)"
              @click="rows[table.fieldname].splice(index, 1)"
            >
              <template #prefix>
                <LucideTrash2 class="size-4" aria-hidden="true" />
              </template>
            </Button>
          </div>
        </fieldset>
        <Button class="w-fit" :label="__('Add a row')" @click="addRow(table)">
          <template #prefix>
            <LucidePlus class="size-4" aria-hidden="true" />
          </template>
        </Button>
      </section>
    </form>
    <p
      v-if="saveError"
      class="mt-4 rounded-lg bg-danger-soft px-3 py-2.5 text-p-sm text-danger"
      role="alert"
    >
      {{ saveError }}
    </p>

    <!-- a setup record the field points at, made on the spot and then picked -->
    <HrRecordDialog
      v-if="setup"
      v-model:open="setupOpen"
      :doctype="setup.field.options!"
      @created="picked"
    />

    <template #actions>
      <div class="flex flex-wrap justify-end gap-2">
        <Button :label="__('Cancel')" @click="open = false" />
        <Button
          :variant="submittable ? 'subtle' : 'solid'"
          :label="submittable ? __('Save as draft') : __('Save')"
          :loading="create.loading && !submitting"
          :disabled="!ready || create.loading"
          @click="save(false)"
        />
        <Button
          v-if="submittable"
          variant="solid"
          :label="__('Save and submit')"
          :loading="create.loading && submitting"
          :disabled="!ready || create.loading"
          @click="save(true)"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  createResource,
  Dialog,
  LoadingIndicator,
  toast,
} from "frappe-ui";
import { computed, reactive, ref, watch } from "vue";
import LucidePlus from "~icons/lucide/plus";
import LucideTrash2 from "~icons/lucide/trash-2";
import HrFormField from "./HrFormField.vue";
import {
  isFilled,
  startValue,
  WIDE_TYPES,
  type FormField,
  type FormTable,
} from "./hrForm";

const props = defineProps<{
  doctype: string;
  fromDoctype?: string;
  fromName?: string;
}>();
const open = defineModel<boolean>("open", { required: true });
const emit = defineEmits<{ (e: "created", name: string): void }>();

type Row = Record<string, any>;

const values = reactive<Record<string, any>>({});
const rows = reactive<Record<string, Row[]>>({});
const saveError = ref("");
const submitting = ref(false);

const form = createResource({
  url: "helpdesk.api.hr_actions.get_hr_form",
  makeParams: () => ({
    doctype: props.doctype,
    from_doctype: props.fromDoctype,
    from_name: props.fromName,
  }),
  onSuccess(data: { fields: FormField[]; tables?: FormTable[] }) {
    for (const key of Object.keys(values)) delete values[key];
    for (const key of Object.keys(rows)) delete rows[key];
    for (const f of data.fields) values[f.fieldname] = startValue(f);
    for (const table of data.tables ?? []) {
      rows[table.fieldname] = [];
      // a record that needs rows starts with one to fill
      if (table.reqd) addRow(table);
    }
  },
});
watch(
  open,
  (isOpen) => {
    if (!isOpen) return;
    saveError.value = "";
    form.fetch();
  },
  { immediate: true }
);

const fields = computed<FormField[]>(() => form.data?.fields ?? []);
const tables = computed<FormTable[]>(() => form.data?.tables ?? []);
const submittable = computed(() => !!form.data?.submittable);
const ready = computed(
  () =>
    fields.value.length > 0 &&
    fields.value.every((f) => isFilled(f, values[f.fieldname])) &&
    tables.value.every((table) => {
      const filled = rows[table.fieldname] ?? [];
      return (
        (!table.reqd || filled.length > 0) &&
        filled.every((row) =>
          table.fields.every((f) => isFilled(f, row[f.fieldname]))
        )
      );
    })
);

// each row's own key, kept off the row so it isn't sent: removing a row from the middle
// mustn't hand its inputs (and their search results) to the row after it
const rowKeys = new WeakMap<Row, number>();
let lastKey = 0;
function rowKey(row: Row) {
  if (!rowKeys.has(row)) rowKeys.set(row, ++lastKey);
  return rowKeys.get(row)!;
}

function addRow(table: FormTable) {
  rows[table.fieldname].push(
    Object.fromEntries(table.fields.map((f) => [f.fieldname, startValue(f)]))
  );
}

/** The rows' sum of the table's first amount, for a claim's total; none without one. */
function tableTotal(table: FormTable) {
  const amount = table.fields.find((f) => f.fieldtype === "Currency");
  if (!amount) return null;
  const sum = (rows[table.fieldname] ?? []).reduce(
    (total, row) => total + (Number(row[amount.fieldname]) || 0),
    0
  );
  return sum ? sum.toLocaleString() : null;
}

/** The field's filters with this form's values put in: none for a value not chosen yet. */
function linkFilters(field: FormField) {
  if (!field.link_filters) return null;
  const out: Record<string, unknown> = {};
  for (const [key, want] of Object.entries(field.link_filters)) {
    const value =
      want && typeof want === "object" && "field" in want
        ? values[(want as { field: string }).field]
        : want;
    if (value !== "" && value != null) out[key] = value;
  }
  return out;
}

/** the setup record being made on the spot: its field, and the values or row it goes in */
const setup = ref<{ field: FormField; into: Row } | null>(null);
const setupOpen = computed({
  get: () => !!setup.value,
  set: (isOpen) => {
    if (!isOpen) setup.value = null;
  },
});
function picked(name: string) {
  if (setup.value) setup.value.into[setup.value.field.fieldname] = name;
}

const create = createResource({
  url: "helpdesk.api.hr_actions.create_hr_record",
  onSuccess(data: { name: string }) {
    toast.success(
      submitting.value
        ? __("{0} {1} created and submitted", props.doctype, data.name)
        : __("{0} {1} created", props.doctype, data.name)
    );
    // before closing: a form that opened this one picks the new record while it is still set
    emit("created", data.name);
    open.value = false;
  },
  onError(e: unknown) {
    saveError.value = errorText(e, __("The ERP site didn't take that."));
  },
});

function save(submit: boolean) {
  if (!ready.value || create.loading) return;
  submitting.value = submit;
  saveError.value = "";
  create.submit({
    doctype: props.doctype,
    values: { ...values, ...rows },
    submit: submit ? 1 : 0,
    from_doctype: props.fromDoctype,
    from_name: props.fromName,
  });
}
</script>
