<template>
  <Dialog
    v-model:open="open"
    :title="__('Overtime sheet')"
    size="xl"
    :dismissible="false"
  >
    <form
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="submit"
    >
      <p class="text-p-base text-ink-gray-7">
        {{
          __(
            "For time worked before or after the work day, or on a day off. It counts once your lead or manager approves it."
          )
        }}
      </p>
      <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <TextInput
          v-model="date"
          type="date"
          :label="__('Day')"
          :min="form.data?.oldest"
          :max="form.data?.today"
          :description="dayLine"
          required
        />
        <TextInput
          v-model="from"
          type="time"
          :label="__('Started at')"
          :description="untilLine"
          required
        />
      </div>

      <fieldset
        v-for="(row, index) in rows"
        :key="row.key"
        class="flex flex-col gap-3 rounded-lg border border-outline-gray-2 p-3"
      >
        <legend class="sr-only">{{ __("Task {0}", String(index + 1)) }}</legend>
        <div class="flex items-end gap-2">
          <!-- the list opens outside the dialog, hence :dismissible="false" -->
          <Autocomplete
            class="min-w-0 flex-1"
            :label="__('Task')"
            :placeholder="__('Choose a task')"
            :options="taskOptions"
            :loading="form.loading"
            :model-value="row.task || null"
            @update:model-value="
              (v: { value: string } | string | null) =>
                (row.task = (typeof v === 'string' ? v : v?.value) || '')
            "
          />
          <Button
            v-if="rows.length > 1"
            variant="ghost"
            :aria-label="__('Remove this task')"
            @click="rows.splice(index, 1)"
          >
            <template #icon>
              <LucideX class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </div>
        <div class="grid grid-cols-1 gap-3 sm:grid-cols-[200px_1fr]">
          <EstimateInput v-model="row.hours" :label="__('Time')" />
          <TextInput v-model="row.done" :label="__('What you did')" required />
        </div>
      </fieldset>
      <Button
        class="self-start"
        variant="ghost"
        :label="__('Add another task')"
        @click="addRow()"
      >
        <template #prefix>
          <LucidePlus class="size-4" aria-hidden="true" />
        </template>
      </Button>

      <Textarea
        v-model="reason"
        :label="__('Why could it not wait for the next work day?')"
        :rows="2"
        required
      />
      <p
        v-if="problem"
        role="alert"
        class="rounded-md bg-danger-soft px-3 py-2 text-p-sm text-danger"
      >
        {{ problem }}
      </p>
    </form>
    <template #actions="{ close }">
      <div class="flex justify-end gap-2">
        <Button :label="__('Cancel')" @click="close" />
        <Button
          variant="solid"
          type="submit"
          :form="formId"
          :label="
            total
              ? __('Ask for {0}', formatEstimate(total))
              : __('Ask for overtime')
          "
          :loading="saving.loading"
          :disabled="!ready"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Autocomplete,
  Button,
  Dialog,
  TextInput,
  Textarea,
  createResource,
  dayjs,
  toast,
} from "frappe-ui";
import { computed, ref, useId, watch } from "vue";
import LucidePlus from "~icons/lucide/plus";
import LucideX from "~icons/lucide/x";
import { formatEstimate } from "../taskMeta";
import EstimateInput from "./EstimateInput.vue";

interface FormDay {
  date: string;
  /** hours already on the normal day */
  normal: number;
  limit: number;
  /** when the work day ends; none on a day off */
  closes: string | null;
}
interface FormData {
  today: string;
  oldest: string;
  days: FormDay[];
  tasks: { name: string; subject: string }[];
}

const open = defineModel<boolean>("open", { default: false });
const emit = defineEmits<{ asked: [] }>();

const formId = `overtime-${useId()}`;
const date = ref("");
const from = ref("");
const reason = ref("");
const problem = ref("");
let nextKey = 0;
const rows = ref<
  { key: number; task: string; hours: number | string; done: string }[]
>([]);
function addRow() {
  rows.value.push({ key: nextKey++, task: "", hours: 0, done: "" });
}

const form = createResource({
  url: "helpdesk.api.task_time.get_overtime_form",
  onSuccess: (data: FormData) => {
    date.value = data.today;
  },
  onError(error: any) {
    problem.value = errorText(error, __("Couldn't load your tasks."));
  },
});
watch(open, (value) => {
  if (!value) return;
  rows.value = [];
  addRow();
  reason.value = "";
  problem.value = "";
  date.value = "";
  form.fetch();
});

const chosen = computed<FormDay | undefined>(() =>
  (form.data as FormData | undefined)?.days.find((d) => d.date === date.value)
);
// it usually starts when the work day ends
watch(chosen, (day) => {
  if (day) from.value = day.closes ? dayjs(day.closes).format("HH:mm") : "";
});
const dayLine = computed(() => {
  const day = chosen.value;
  if (!day) return "";
  return day.closes
    ? __("{0} on the normal day", formatEstimate(day.normal))
    : __("A day off");
});
const total = computed(
  () =>
    Math.round(
      rows.value.reduce((n, r) => n + (Number(r.hours) || 0), 0) * 100
    ) / 100
);
const untilLine = computed(() =>
  from.value && total.value
    ? __(
        "Until {0}",
        dayjs(`${date.value}T${from.value}`)
          .add(Math.round(total.value * 60), "minute")
          .format("HH:mm")
      )
    : ""
);
const taskOptions = computed(() =>
  ((form.data as FormData | undefined)?.tasks ?? []).map((t) => ({
    label: t.subject,
    value: t.name,
  }))
);
const ready = computed(
  () =>
    !!date.value &&
    !!from.value &&
    !!reason.value.trim() &&
    rows.value.every((r) => r.task && Number(r.hours) > 0 && r.done.trim())
);

const saving = createResource({
  url: "helpdesk.api.task_time.submit_overtime",
  onSuccess() {
    toast.success(__("Sent for approval"));
    open.value = false;
    emit("asked");
  },
  onError(error: any) {
    problem.value = errorText(error, __("Couldn't send it. Try again."));
  },
});
function submit() {
  if (!ready.value || saving.loading) return;
  problem.value = "";
  saving.submit({
    work_date: date.value,
    from_time: from.value,
    reason: reason.value,
    tasks: rows.value.map((r) => ({
      task: r.task,
      hours: Number(r.hours),
      work_done: r.done,
    })),
  });
}
</script>
