<template>
  <!-- the list scrolls; the Assign button stays in view under it -->
  <form
    class="flex min-h-0 flex-1 flex-col"
    novalidate
    @submit.prevent="assign"
  >
    <div class="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto p-4">
      <p
        v-if="replaceNote"
        class="flex items-start gap-2 rounded-lg bg-surface-gray-1 px-3 py-2.5 text-p-sm text-ink-gray-7"
      >
        <LucideInfo
          class="mt-0.5 size-4 shrink-0 text-ink-gray-6"
          aria-hidden="true"
        />
        <span>{{ replaceNote }}</span>
      </p>

      <fieldset class="flex min-w-0 flex-col gap-3">
        <legend
          class="mb-3 flex w-full items-baseline justify-between gap-3 tabular-nums"
        >
          <span class="text-lg font-semibold text-ink-gray-9">
            {{ __("Targets for {0}", monthTitle(month)) }}
          </span>
          <span v-if="criteria.length" class="text-sm text-ink-gray-6">
            {{
              criteria.length === 1
                ? __("1 target")
                : __("{0} targets", String(criteria.length))
            }}
          </span>
        </legend>
        <TaskyState
          v-if="!criteria.length"
          class="rounded-xl border border-dashed border-outline-gray-3 py-8"
          :icon="LucideListPlus"
          :title="__('No targets on the list')"
          :message="
            __('Add one below to give these people something to aim for.')
          "
        />
        <!-- one card a target: number, name and kind on top, the figure under it -->
        <ol v-else class="flex flex-col gap-3">
          <li
            v-for="(row, index) in criteria"
            :key="row.key"
            class="flex min-w-0 flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-3.5"
          >
            <div class="flex min-w-0 items-center gap-2.5">
              <span
                class="inline-flex size-6 shrink-0 items-center justify-center rounded-md bg-surface-gray-2 text-xs font-semibold text-ink-gray-6 tabular-nums"
                aria-hidden="true"
                >{{ index + 1 }}</span
              >
              <label
                :for="inputId(row)"
                class="min-w-0 flex-1 truncate text-sm font-semibold text-ink-gray-9"
                :title="row.criterion"
                >{{ row.criterion }}</label
              >
              <span
                class="inline-flex h-5 shrink-0 items-center whitespace-nowrap rounded-md px-1.5 text-xs font-medium"
                :class="VALUE_TYPE_LOOK[row.value_type].tile"
              >
                {{
                  row.info_only
                    ? __("Info only")
                    : VALUE_TYPE_LOOK[row.value_type].label
                }}
              </span>
              <Button
                variant="ghost"
                :aria-label="__('Remove {0}', row.criterion)"
                @click="remove(row.key)"
              >
                <template #icon>
                  <LucideX class="size-4 text-ink-gray-6" />
                </template>
              </Button>
            </div>
            <FormControl
              v-if="row.value_type !== 'Text'"
              :id="inputId(row)"
              v-model="row.target"
              type="number"
              size="md"
              min="0"
              :max="row.value_type === 'Percent' ? 100 : undefined"
              step="any"
              inputmode="decimal"
              class="[&_input]:h-10 [&_input]:font-mono [&_input]:text-base [&_input]:tabular-nums"
              :class="problems[row.key] && '[&_input]:!border-danger'"
              :placeholder="PLACEHOLDERS[row.value_type]"
              :aria-invalid="!!problems[row.key]"
              :aria-describedby="problems[row.key] ? problemId(row) : undefined"
            >
              <template v-if="row.value_type !== 'Percent'" #prefix>
                <span class="text-sm text-ink-gray-6">{{
                  row.value_type === "Amount" ? symbol : "#"
                }}</span>
              </template>
              <template v-else #suffix>
                <span class="text-sm text-ink-gray-6">%</span>
              </template>
            </FormControl>
            <FormControl
              v-else
              :id="inputId(row)"
              v-model="row.target"
              type="textarea"
              :rows="2"
              :class="problems[row.key] && '[&_textarea]:!border-danger'"
              :placeholder="textPlaceholder(row)"
              :aria-invalid="!!problems[row.key]"
              :aria-describedby="problems[row.key] ? problemId(row) : undefined"
            />
            <p
              v-if="problems[row.key]"
              :id="problemId(row)"
              class="-mt-1 flex items-center gap-1 text-xs text-danger"
            >
              <LucideCircleAlert class="size-3.5 shrink-0" aria-hidden="true" />
              {{ problems[row.key] }}
            </p>
            <!-- what counts towards it, so the head knows what they ask for -->
            <div
              v-if="row.value_type !== 'Text'"
              class="flex min-w-0 flex-col gap-1.5"
            >
              <div class="flex min-w-0 items-center gap-2">
                <label
                  :for="measureId(row)"
                  class="shrink-0 text-xs font-medium text-ink-gray-6"
                  >{{ __("Counts") }}</label
                >
                <FormControl
                  :id="measureId(row)"
                  v-model="row.measure"
                  type="select"
                  size="sm"
                  class="min-w-0 flex-1"
                  :options="measureOptions(row.value_type)"
                />
              </div>
              <TargetProgress
                v-if="rowResult(row)"
                class="mt-1"
                :criterion="row"
                :result="rowResult(row)!"
                :progress="progress!"
                :owner="savedFor!.full_name"
                :link="
                  auth.canUseLeads
                    ? leadsLink(row, progress!, savedFor!.user)
                    : null
                "
              />
            </div>
            <KpiStatus
              v-else-if="savedFor && isKpi(row) && row.kpi_status !== undefined"
              :criterion="row"
              :month="month"
              mode="head"
              :employee="savedFor.user"
              @changed="emit('assigned')"
            />
          </li>
        </ol>
      </fieldset>

      <!-- a removed target, or a standard one not on the list, comes back as it was -->
      <div
        v-if="restorable.length"
        class="flex flex-col gap-2 border-t border-outline-gray-2 pt-4"
        role="group"
        :aria-labelledby="restoreHeading"
      >
        <h3 :id="restoreHeading" class="text-sm font-semibold text-ink-gray-9">
          {{ __("Add back a target") }}
        </h3>
        <ul class="flex flex-wrap gap-2">
          <li v-for="item in restorable" :key="item.criterion">
            <Button
              :disabled="criteria.length >= MAX_CRITERIA"
              :aria-label="__('Add back {0}', item.criterion)"
              @click="restore(item)"
            >
              <template #prefix>
                <LucidePlus class="size-4" aria-hidden="true" />
              </template>
              {{ item.criterion }}
              <span class="text-ink-gray-5">·</span>
              <span class="text-ink-gray-6">{{
                item.info_only
                  ? __("Info only")
                  : VALUE_TYPE_LOOK[item.value_type].label
              }}</span>
            </Button>
          </li>
        </ul>
      </div>

      <!-- the head's own targets, beyond the five -->
      <div
        class="flex flex-col gap-2 border-t border-outline-gray-2 pt-4"
        role="group"
        :aria-labelledby="addHeading"
      >
        <h3 :id="addHeading" class="text-sm font-semibold text-ink-gray-9">
          {{ __("Add a target") }}
        </h3>
        <div class="grid grid-cols-[minmax(0,1fr)_8rem_auto] items-start gap-2">
          <FormControl
            v-model="newName"
            type="text"
            size="md"
            :placeholder="__('e.g. Demos given')"
            :aria-label="__('Name of the new target')"
            :aria-invalid="!!addProblem"
            :aria-describedby="addProblem ? addProblemId : undefined"
            @keydown.enter.prevent="add"
          />
          <FormControl
            v-model="newType"
            type="select"
            size="md"
            :aria-label="__('What kind of figure it is')"
            :options="typeOptions"
          />
          <Button
            size="md"
            :label="__('Add')"
            :disabled="criteria.length >= MAX_CRITERIA"
            @click="add"
          >
            <template #prefix>
              <LucidePlus class="size-4" />
            </template>
          </Button>
        </div>
        <p
          v-if="addProblem"
          :id="addProblemId"
          class="flex items-center gap-1 text-xs text-danger"
          role="alert"
        >
          <LucideCircleAlert class="size-3.5 shrink-0" aria-hidden="true" />
          {{ addProblem }}
        </p>
        <p
          v-else-if="criteria.length >= MAX_CRITERIA"
          class="text-xs text-ink-gray-6"
        >
          {{
            __("That's the most a month can have: {0}.", String(MAX_CRITERIA))
          }}
        </p>
      </div>
    </div>

    <div class="flex flex-col gap-2 rounded-b-xl bg-surface-base p-4 pt-2">
      <ErrorMessage v-if="error" :message="error" role="alert" />
      <Button
        type="submit"
        variant="solid"
        size="lg"
        class="w-full"
        :label="assignLabel"
        :loading="saving"
        :disabled="!criteria.length"
      >
        <template #prefix>
          <LucideUserCheck class="size-4" />
        </template>
      </Button>
      <!-- one person's saved targets can be taken back, e.g. given to the wrong person -->
      <template v-if="savedFor">
        <div
          v-if="confirmingRemove"
          class="flex flex-col gap-2 rounded-lg bg-danger-soft px-3 py-2.5"
          role="alertdialog"
          :aria-label="__('Remove targets')"
        >
          <p class="text-p-sm text-danger">
            {{
              __(
                "Remove {0}'s targets for {1}? They won't see them any more.",
                savedFor.full_name,
                monthTitle(month)
              )
            }}
          </p>
          <div class="grid grid-cols-2 gap-2">
            <Button
              variant="solid"
              :label="__('Keep them')"
              :disabled="removing"
              @click="confirmingRemove = false"
            />
            <Button
              variant="outline"
              theme="red"
              :label="__('Yes, remove')"
              :loading="removing"
              :disabled="removing"
              @click="removeTargets"
            />
          </div>
        </div>
        <Button
          v-else
          variant="ghost"
          theme="red"
          class="w-full"
          :label="__('Remove targets')"
          :disabled="saving"
          @click="confirmingRemove = true"
        >
          <template #prefix>
            <LucideTrash2 class="size-4" />
          </template>
        </Button>
      </template>
    </div>
  </form>
</template>

<script setup lang="ts">
import TaskyState from "@/components/TaskyState.vue";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, call, ErrorMessage, FormControl, toast } from "frappe-ui";
import { computed, nextTick, reactive, ref, useId } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideInfo from "~icons/lucide/info";
import LucideListPlus from "~icons/lucide/list-plus";
import LucidePlus from "~icons/lucide/plus";
import LucideTrash2 from "~icons/lucide/trash-2";
import LucideUserCheck from "~icons/lucide/user-check";
import LucideX from "~icons/lucide/x";
import KpiStatus from "./KpiStatus.vue";
import TargetProgress from "./TargetProgress.vue";
import {
  currencySymbol,
  isKpi,
  leadsLink,
  MEASURE_LOOK,
  monthTitle,
  progressOf,
  VALUE_TYPE_LOOK,
  type Criterion,
  type Measure,
  type Progress,
  type TargetPerson,
  type TeamTargets,
  type ValueType,
} from "./salesTargets";

const props = defineProps<{
  month: string;
  currency: string;
  valueTypes: ValueType[];
  /** what the criteria start as: the one person's saved targets, else the defaults */
  start: Criterion[];
  /** the month's standard targets, offered back when one isn't on the list */
  defaults: TeamTargets["defaults"];
  people: TargetPerson[];
  /** the measures that fit each value type */
  measures: Record<ValueType, Measure[]>;
  /** the one person picked, when the form opened on their saved targets */
  savedFor: TargetPerson | null;
  /** their progress for the month, counted from their leads (null: none to show) */
  progress: Progress | null;
}>();
const emit = defineEmits<{ assigned: []; removed: [] }>();

// the server keeps to as many (helpdesk.sales_targets.MAX_CRITERIA)
const MAX_CRITERIA = 30;
const PLACEHOLDERS: Record<ValueType, string> = {
  Amount: "500000",
  Number: "20",
  Percent: "90",
  Text: "",
};
// what an information-only target usually holds, by its name
const INFO_PLACEHOLDERS: Record<string, string> = {
  industry: __("e.g. Solar, Hospitality"),
  location: __("e.g. Ernakulam, Thrissur"),
};
function textPlaceholder(row: Row) {
  if (!row.info_only) return __("e.g. 3 case studies published");
  return INFO_PLACEHOLDERS[row.criterion.toLowerCase()] ?? "";
}

type Row = Criterion & { key: number };

const formId = useId();
const addHeading = useId();
const restoreHeading = useId();
const addProblemId = useId();
let nextKey = 0;
const criteria = ref<Row[]>(props.start.map((c) => ({ ...c, key: nextKey++ })));
const problems = reactive<Record<number, string>>({});
const symbol = computed(() => currencySymbol(props.currency));
const typeOptions = computed(() => [
  ...props.valueTypes.map((t) => ({
    label: VALUE_TYPE_LOOK[t].label,
    value: t,
  })),
  { label: __("Text, info only"), value: "Info" },
]);

const auth = useAuthStore();
const inputId = (row: Row) => `${formId}-target-${row.key}`;
const measureId = (row: Row) => `${formId}-measure-${row.key}`;

function measureOptions(type: ValueType) {
  return [
    { label: __("Nothing: a target only"), value: "" },
    ...(props.measures[type] ?? []).map((m) => ({
      label: MEASURE_LOOK[m].label,
      value: m,
    })),
  ];
}

// what each saved target counted from, so a measure changed in the form shows no stale count
const savedMeasure = Object.fromEntries(
  props.start.map((c) => [c.criterion, c.measure || ""])
);
/** The row's progress, live against the figure as it is edited. */
function rowResult(row: Row) {
  const measured = props.progress?.criteria?.[row.criterion];
  if (!measured || !row.measure || savedMeasure[row.criterion] !== row.measure)
    return null;
  return progressOf(row, measured, props.progress!, props.currency);
}
const problemId = (row: Row) => `${formId}-problem-${row.key}`;

const sameName = (a: string, b: string) => a.toLowerCase() === b.toLowerCase();
const onList = (name: string) =>
  criteria.value.some((c) => sameName(c.criterion, name));

/** removed here, kept with what was typed in them, so adding one back loses nothing */
const removed = ref<Row[]>([]);

function remove(key: number) {
  const row = criteria.value.find((c) => c.key === key);
  criteria.value = criteria.value.filter((c) => c.key !== key);
  delete problems[key];
  if (row && !removed.value.some((r) => sameName(r.criterion, row.criterion)))
    removed.value.push(row);
}

/** What can come back: the ones removed here, then the standard ones not on the list. */
const restorable = computed<Criterion[]>(() => {
  const back: Criterion[] = removed.value.filter((r) => !onList(r.criterion));
  for (const d of props.defaults) {
    if (
      !onList(d.criterion) &&
      !back.some((r) => sameName(r.criterion, d.criterion))
    )
      back.push({ ...d, target: null });
  }
  return back;
});

function restore(item: Criterion) {
  if (criteria.value.length >= MAX_CRITERIA || onList(item.criterion)) return;
  removed.value = removed.value.filter(
    (r) => !sameName(r.criterion, item.criterion)
  );
  const row: Row = { ...item, key: nextKey++ };
  criteria.value.push(row);
  nextTick(() => document.getElementById(inputId(row))?.focus());
}

// ---------- adding a target ----------

const newName = ref("");
// "Info" is a Text target that is information only
const newType = ref<ValueType | "Info">("Number");
const addProblem = ref("");

function add() {
  const name = newName.value.trim();
  if (!name) {
    addProblem.value = __("Give the target a name.");
    return;
  }
  if (onList(name)) {
    addProblem.value = __("{0} is already on the list.", name);
    return;
  }
  // a removed or standard target typed by name comes back with its kind and what it counts
  const known = restorable.value.find((c) => sameName(c.criterion, name));
  if (known) {
    restore(known);
    newName.value = "";
    addProblem.value = "";
    return;
  }
  const info = newType.value === "Info";
  const row: Row = {
    criterion: name,
    value_type: info ? "Text" : (newType.value as ValueType),
    target: null,
    measure: "",
    info_only: info ? 1 : 0,
    key: nextKey++,
  };
  criteria.value.push(row);
  newName.value = "";
  addProblem.value = "";
  // straight on to its figure
  nextTick(() => document.getElementById(inputId(row))?.focus());
}

// ---------- assigning ----------

const saving = ref(false);
const error = ref("");

const assignLabel = computed(() =>
  props.people.length === 1
    ? __("Assign to {0}", props.people[0].full_name)
    : __("Assign to {0} people", String(props.people.length))
);

/** Who already has targets for the month, and so has them replaced. */
const replaceNote = computed(() => {
  const had = props.people.filter((p) => p.target);
  const month = monthTitle(props.month);
  if (!had.length) return "";
  if (props.people.length === 1)
    return __(
      "These are {0}'s targets for {1}. Change any figure, then assign to save them.",
      had[0].full_name,
      month
    );
  return __(
    "{0} of the {1} people already have targets for {2}. Assigning replaces theirs with these.",
    String(had.length),
    String(props.people.length),
    month
  );
});

function problemOf(row: Row) {
  const blank = row.target === null || String(row.target).trim() === "";
  if (blank) return __("Fill in a figure, or remove this target.");
  if (row.value_type === "Text") return "";
  const value = Number(row.target);
  if (Number.isNaN(value)) return __("Enter a number.");
  if (value < 0) return __("The target can't be below 0.");
  if (row.value_type === "Percent" && value > 100)
    return __("A percent can't be over 100.");
  return "";
}

function check() {
  let first: Row | undefined;
  for (const row of criteria.value) {
    const problem = problemOf(row);
    if (problem) {
      problems[row.key] = problem;
      first ??= row;
    } else delete problems[row.key];
  }
  if (first) document.getElementById(inputId(first))?.focus();
  return !first;
}

async function assign() {
  error.value = "";
  if (saving.value || !check()) return;
  saving.value = true;
  try {
    const result = await call("helpdesk.api.sales_targets.assign_targets", {
      month: props.month,
      employees: props.people.map((p) => p.user),
      criteria: criteria.value.map(
        ({ criterion, value_type, target, measure, info_only }) => ({
          criterion,
          value_type,
          target:
            value_type === "Text" ? String(target).trim() : Number(target),
          measure: value_type === "Text" ? "" : measure || "",
          info_only: value_type === "Text" && info_only ? 1 : 0,
        })
      ),
    });
    toast.success(
      result.assigned === 1
        ? __(
            "Targets for {0} assigned to {1}",
            monthTitle(props.month),
            props.people[0].full_name
          )
        : __(
            "Targets for {0} assigned to {1} people",
            monthTitle(props.month),
            String(result.assigned)
          )
    );
    emit("assigned");
  } catch (e) {
    error.value = errorText(
      e,
      __("Couldn't assign the targets. Check your connection and try again.")
    );
  } finally {
    saving.value = false;
  }
}

// ---------- removing ----------

const confirmingRemove = ref(false);
const removing = ref(false);

async function removeTargets() {
  if (!props.savedFor || removing.value) return;
  error.value = "";
  removing.value = true;
  try {
    await call("helpdesk.api.sales_targets.remove_targets", {
      month: props.month,
      employee: props.savedFor.user,
    });
    toast.success(
      __(
        "Targets for {0} removed from {1}",
        monthTitle(props.month),
        props.savedFor.full_name
      )
    );
    emit("removed");
  } catch (e) {
    error.value = errorText(
      e,
      __("Couldn't remove the targets. Check your connection and try again.")
    );
  } finally {
    removing.value = false;
    confirmingRemove.value = false;
  }
}
</script>
