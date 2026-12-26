<template>
  <!-- a new date and time for an interview still to be held -->
  <Dialog v-model:open="open" :title="__('Reschedule interview')">
    <p class="mb-4 text-p-sm text-ink-gray-7">
      {{
        __("Now {0}, {1} to {2}.", was.scheduled_on, was.from_time, was.to_time)
      }}
    </p>
    <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
      <HrRecordField
        v-for="field in asked.filter((f) => isShown(f, values))"
        :key="field.fieldname"
        v-model="values[field.fieldname]"
        :class="field.fieldname === 'scheduled_on' ? 'sm:col-span-2' : ''"
        :field="field"
        :doc="values"
        doctype="Interview"
        :required="isRequired(field, values)"
      />
    </div>
    <p
      v-if="problem || error"
      class="mt-4 rounded-lg bg-danger-soft px-3 py-2.5 text-p-sm text-danger"
      role="alert"
    >
      {{ problem || error }}
    </p>
    <template #actions>
      <div class="flex flex-wrap justify-end gap-2">
        <Button :label="__('Cancel')" @click="open = false" />
        <Button
          variant="solid"
          :label="__('Reschedule')"
          :loading="saving"
          :disabled="!complete || !moved || !!problem"
          @click="reschedule"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button, Dialog, toast } from "frappe-ui";
import { computed, reactive, ref } from "vue";
import HrRecordField from "./HrRecordField.vue";
import {
  INTERVIEW_PLACE,
  INTERVIEW_TIMES,
  isEmpty,
  isRequired,
  isShown,
  timesProblem,
  valueText,
  type Doc,
  type RecordField,
} from "./hrRecord";

const props = defineProps<{
  doc: Doc;
  fields: RecordField[];
  error: string;
  save: (values: Doc) => Promise<boolean>;
}>();
const open = defineModel<boolean>("open", { required: true });

// a new time often comes with a new link or place
const asked = [...INTERVIEW_TIMES, ...INTERVIEW_PLACE].flatMap(
  (name) => props.fields.find((f) => f.fieldname === name) ?? []
);
const values = reactive<Doc>(
  Object.fromEntries(
    asked.map(({ fieldname }) => [fieldname, props.doc[fieldname]])
  )
);
// as it was when the dialog opened: saving changes the record under it
const before = { ...values };
const was = Object.fromEntries(
  asked.map((f) => [f.fieldname, valueText(f, before[f.fieldname])])
);

const complete = computed(() =>
  asked.every(
    (f) =>
      !isShown(f, values) ||
      !isRequired(f, values) ||
      !isEmpty(values[f.fieldname])
  )
);
const moved = computed(() =>
  asked.some((f) => values[f.fieldname] !== before[f.fieldname])
);
const problem = computed(() => timesProblem(values.from_time, values.to_time));

const saving = ref(false);
async function reschedule() {
  saving.value = true;
  const saved = await props.save({ ...values });
  saving.value = false;
  if (!saved) return;
  toast.success(__("Interview rescheduled"));
  open.value = false;
}
</script>
