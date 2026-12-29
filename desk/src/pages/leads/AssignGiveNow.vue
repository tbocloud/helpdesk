<template>
  <div
    class="flex flex-col gap-3 px-4 py-3 *:shrink-0 lg:min-h-0 lg:overflow-y-auto"
  >
    <div class="grid gap-2" :class="withDistricts && 'grid-cols-2'">
      <FormControl
        v-model="choice"
        type="select"
        :aria-label="industryMode ? __('Industry') : __('Product')"
        :options="choiceOptions"
        :disabled="giving || (!industryMode && !!department.campaign_product)"
      />
      <FormControl
        v-if="withDistricts"
        v-model="district"
        type="select"
        :aria-label="__('District')"
        :options="districtOptions"
        :disabled="giving || !!department.campaign_district"
      />
    </div>

    <!-- 1. the stages to take from. A group, not a fieldset: a fieldset does not let the list
         shrink to the room there is -->
    <div
      class="flex min-w-0 flex-col gap-2 lg:!shrink"
      :class="listed.length > 3 && 'lg:min-h-[11rem]'"
      role="group"
      :aria-labelledby="fromId"
    >
      <div class="flex items-baseline justify-between gap-2">
        <span
          :id="fromId"
          class="text-sm font-semibold text-ink-gray-9 tabular-nums"
          >{{
            stages.data
              ? __(
                  "1. Which leads? {0} has {1}",
                  department.department,
                  stages.data.total.toLocaleString()
                )
              : __("1. Which leads?")
          }}</span
        >
        <button
          v-if="open.length > 1"
          type="button"
          class="shrink-0 rounded text-sm font-medium text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
          :disabled="giving"
          @click="picked = allPicked ? [] : open.map((row) => row.stage)"
        >
          {{ allPicked ? __("Clear") : __("Pick all") }}
        </button>
      </div>

      <div
        v-if="stages.error"
        class="flex flex-col items-start gap-2 rounded-xl border border-outline-gray-2 p-3"
        role="alert"
      >
        <p class="text-p-sm text-ink-gray-7">
          {{ errorText(stages.error, __("Couldn't count the leads.")) }}
        </p>
        <Button :label="__('Try again')" @click="loadStages" />
      </div>
      <div
        v-else-if="!stages.data"
        class="h-64 animate-pulse rounded-xl bg-surface-gray-2 lg:min-h-0"
        aria-busy="true"
        :aria-label="__('Counting the leads')"
      />
      <div
        v-else-if="listed.length"
        class="flex max-h-80 flex-col overflow-y-auto rounded-xl border border-outline-gray-2 lg:max-h-none lg:min-h-0"
        :class="stages.loading && 'opacity-60'"
      >
        <div
          class="sticky top-0 z-[1] flex shrink-0 items-center gap-2.5 border-b border-outline-gray-1 bg-surface-base px-3 py-1.5 text-xs text-ink-gray-6"
          aria-hidden="true"
        >
          <span class="w-4 shrink-0" />
          <span class="flex-1">{{ __("Stage") }}</span>
          <span class="w-14 text-right">{{ __("Leads") }}</span>
          <span v-if="one" class="w-16 text-right">{{ __("They own") }}</span>
        </div>
        <label
          v-for="row in listed"
          :key="row.stage"
          class="flex min-h-[32px] shrink-0 items-center gap-2.5 border-b border-outline-gray-1 px-3 text-sm last:border-0 focus-within:ring-2 focus-within:ring-inset focus-within:ring-highlight"
          :class="
            !canGive(row)
              ? 'text-ink-gray-5'
              : picked.includes(row.stage)
              ? 'cursor-pointer bg-brand-soft text-brand-ink'
              : 'cursor-pointer text-ink-gray-8 hover:bg-surface-gray-1'
          "
        >
          <Checkbox
            :model-value="picked.includes(row.stage)"
            :disabled="giving || !canGive(row)"
            @update:model-value="tick(row.stage, !!$event)"
          />
          <span class="min-w-0 flex-1 truncate">{{ __(row.stage) }}</span>
          <span
            class="w-14 text-right font-mono tabular-nums"
            :class="canGive(row) && 'font-semibold'"
            >{{ row.leads.toLocaleString() }}</span
          >
          <!-- their own leads: context, not something to give, so it stays gray -->
          <span
            v-if="one"
            class="w-16 text-right font-mono tabular-nums text-ink-gray-6"
            >{{ row.owned.toLocaleString() }}</span
          >
        </label>
      </div>
    </div>

    <!-- 2. how many -->
    <div class="flex flex-col gap-2">
      <label :for="countId" class="text-sm font-semibold text-ink-gray-9">{{
        one ? __("2. How many?") : __("2. How many each?")
      }}</label>
      <div class="flex flex-wrap items-center gap-1.5">
        <input
          :id="countId"
          v-model.number="count"
          type="number"
          min="1"
          :max="MAX_GIVE"
          inputmode="numeric"
          class="h-9 w-20 rounded-[10px] border border-outline-gray-3 bg-surface-base px-3 text-right font-mono text-base tabular-nums text-ink-gray-9 focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand-soft"
          :disabled="giving"
        />
        <button
          v-for="n in quick"
          :key="n.label"
          type="button"
          class="h-9 rounded-full border px-2.5 text-sm tabular-nums focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
          :class="
            count === n.value
              ? 'border-brand bg-brand text-brand-on'
              : 'border-outline-gray-3 bg-surface-base text-ink-gray-8 hover:bg-surface-gray-1'
          "
          :aria-pressed="count === n.value"
          :disabled="giving"
          @click="count = n.value"
        >
          {{ n.label }}
        </button>
      </div>
    </div>

    <!-- what will happen, and whose leads they are now; or what is in the way -->
    <div aria-live="polite">
      <div
        v-if="blocked"
        class="flex items-start gap-2 rounded-lg px-3 py-2 text-p-sm"
        :class="
          blocked.tone === 'danger'
            ? 'bg-danger-soft text-danger'
            : 'bg-surface-gray-1 text-ink-gray-7'
        "
      >
        <LucideTriangleAlert
          v-if="blocked.tone === 'danger'"
          class="mt-0.5 size-4 shrink-0"
          aria-hidden="true"
        />
        <span>{{ blocked.text }}</span>
      </div>
      <div
        v-else-if="found"
        class="flex flex-col gap-1 rounded-lg bg-surface-gray-1 px-3 py-2 text-p-sm text-ink-gray-7 tabular-nums"
      >
        <p class="font-semibold text-ink-gray-9">
          {{
            one
              ? __("{0} leads move to {1}", String(amount), whoLabel)
              : __("{0} leads move to each of {1}", String(amount), whoLabel)
          }}
        </p>
        <p>{{ __("Stages: {0}", stagesText) }}</p>
        <p>{{ __("Now with: {0}", ownersText) }}</p>
      </div>
    </div>

    <ErrorMessage v-if="error" :message="error" role="alert" />
  </div>

  <div
    class="flex shrink-0 flex-col gap-1 rounded-b-xl border-t border-outline-gray-2 bg-surface-base px-4 py-3"
  >
    <Button
      variant="solid"
      size="md"
      :label="giveLabel"
      :loading="giving"
      :disabled="giving || !!blocked || !found"
      @click="give"
    />
    <Button
      variant="ghost"
      :label="__('Pick unassigned leads one by one')"
      :disabled="giving"
      @click="emit('pick-leads', choice, district)"
    />
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { watchDebounced } from "@vueuse/core";
import {
  Button,
  call,
  Checkbox,
  createResource,
  ErrorMessage,
  FormControl,
  toast,
} from "frappe-ui";
import { computed, ref, useId, watch } from "vue";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import {
  byIndustry,
  hasDistricts,
  type DepartmentStages,
  type PlanDepartment,
  type PlanMember,
  type StageLeads,
} from "./callPlans";

/**
 * Give now on Assign leads (docs/leads.md, "Assign leads"): the department's open leads by
 * stage, and so many of the ticked stages to each person picked. Leads other people own can
 * move too, so `pick_department_leads` says first which ones and whose they are; those same
 * leads then go through `assign_leads`. Their daily plan stays as it is.
 */
const props = defineProps<{
  department: PlanDepartment;
  /** the people picked, at least one */
  people: PlanMember[];
}>();
const emit = defineEmits<{
  /** leads were given: the counts on the page are out of date */
  (e: "changed"): void;
  /** open the Unassigned window on this product (or industry) and district */
  (e: "pick-leads", choice: string, district: string): void;
}>();

/** The leads a give would move (`pick_department_leads`). */
interface FoundLeads {
  leads: string[];
  stages: { stage: string; leads: number }[];
  /** user null: unassigned */
  owners: { user: string | null; name: string | null; leads: number }[];
}

// the ERP site refuses more in one call
const MAX_GIVE = 500;
const countId = useId();
const fromId = useId();

const industryMode = computed(() => byIndustry(props.department));
const withDistricts = computed(() => hasDistricts(props.department));
const one = computed(() => props.people.length === 1);
const whoLabel = computed(() =>
  one.value
    ? props.people[0].full_name
    : __("{0} people", String(props.people.length))
);

/** The product, or in industry mode the industry, to give ("" for any). */
const choice = ref(props.department.campaign_product || "");
const district = ref(props.department.campaign_district || "");
const picked = ref<string[]>([]);
const count = ref<number | string>(25);
const giving = ref(false);
const error = ref("");

const choiceOptions = computed(() =>
  industryMode.value
    ? [
        { label: __("Any industry"), value: "" },
        ...(props.department.industries ?? []).map((name) => ({
          label: name,
          value: name,
        })),
      ]
    : [
        { label: __("Any product"), value: "" },
        ...props.department.products.map((p) => ({
          label: p.product_name,
          value: p.product_name,
        })),
      ]
);
const districtOptions = computed(() => [
  { label: __("Any district"), value: "" },
  ...(props.department.districts ?? []).map((name) => ({
    label: name,
    value: name,
  })),
]);

const narrow = computed(() => ({
  department: props.department.department,
  ...(industryMode.value
    ? { industry: choice.value || null }
    : { product: choice.value || null }),
  district: district.value || null,
}));

// ---------- the leads per stage ----------

const stages = createResource<DepartmentStages>({
  url: "helpdesk.api.call_batches.get_department_stages",
});
function loadStages() {
  // an older pick's answer must not land over this one
  stages.abort();
  stages.submit({
    ...narrow.value,
    owner: one.value ? props.people[0].user : null,
  });
}
// asked again when who, what or their lead total changes, not on the page's 15-second reload
watch(
  () =>
    JSON.stringify([narrow.value, props.people.map((m) => [m.user, m.leads])]),
  loadStages,
  { immediate: true }
);

/** Someone else's or nobody's: what a stage still has to give. */
const canGive = (row: StageLeads) => row.leads > row.owned;
const listed = computed(() =>
  (stages.data?.stages ?? []).filter((row: StageLeads) => row.leads)
);
const open = computed(() => listed.value.filter(canGive));
const ticked = computed(() =>
  open.value.filter((row) => picked.value.includes(row.stage))
);
const allPicked = computed(() => ticked.value.length === open.value.length);
const available = computed(() =>
  ticked.value.reduce((sum, row) => sum + row.leads - row.owned, 0)
);

function tick(stage: string, on: boolean) {
  // a ticked box can report twice (the label and the box): never list a stage twice
  picked.value = on
    ? [...new Set([...picked.value, stage])]
    : picked.value.filter((s) => s !== stage);
}

// ---------- how many ----------

const amount = computed(() => Number(count.value));
const need = computed(() => amount.value * props.people.length);
const quick = computed(() => {
  const each = Math.floor(
    Math.min(available.value, MAX_GIVE) / props.people.length
  );
  const chips = [10, 25, 50, 100].map((n) => ({ label: String(n), value: n }));
  // for several people the counts include their own leads, so "all" is not known
  if (!one.value || !each || chips.some((c) => c.value === each)) return chips;
  const label =
    available.value > MAX_GIVE
      ? String(each)
      : __("All {0}", each.toLocaleString());
  return [...chips, { label, value: each }];
});

// ---------- which leads would move ----------

const found = ref<FoundLeads | null>(null);
const findError = ref("");
const askable = computed(
  () =>
    !!ticked.value.length &&
    Number.isInteger(amount.value) &&
    amount.value > 0 &&
    need.value <= MAX_GIVE &&
    need.value <= available.value
);
const question = computed(() =>
  askable.value
    ? JSON.stringify({
        ...narrow.value,
        users: props.people.map((m) => m.user),
        stages: ticked.value.map((row) => row.stage),
        count: amount.value,
      })
    : ""
);
// what was found for another question is never given
watch(question, () => {
  found.value = null;
  findError.value = "";
});
async function find() {
  const asked = question.value;
  if (!asked) return;
  findError.value = "";
  try {
    const result = await call(
      "helpdesk.api.call_batches.pick_department_leads",
      JSON.parse(asked)
    );
    if (asked === question.value) found.value = result;
  } catch (e) {
    if (asked === question.value)
      findError.value = errorText(e, __("Couldn't find the leads. Try again."));
  }
}
watchDebounced(question, find, { debounce: 400 });

const stagesText = computed(() =>
  (found.value?.stages ?? [])
    .map((row) => `${__(row.stage)} ${row.leads}`)
    .join(", ")
);
const ownersText = computed(() =>
  (found.value?.owners ?? [])
    .map((row) => `${row.user ? row.name : __("Unassigned")} (${row.leads})`)
    .join(", ")
);

const blocked = computed<{ text: string; tone: "neutral" | "danger" } | null>(
  () => {
    if (!stages.data)
      return {
        tone: "neutral",
        text: stages.error
          ? __("The leads couldn't be counted.")
          : __("Counting the leads…"),
      };
    if (!stages.data.total)
      return { tone: "neutral", text: __("No open leads match.") };
    if (!open.value.length)
      return {
        tone: "neutral",
        text: __("{0} already owns all of these leads.", whoLabel.value),
      };
    if (!ticked.value.length)
      return { tone: "neutral", text: __("Pick at least one stage above.") };
    if (!Number.isInteger(amount.value) || amount.value < 1)
      return { tone: "neutral", text: __("Say how many leads to give.") };
    if (need.value > MAX_GIVE)
      return {
        tone: "danger",
        text: __("Give at most {0} at a time.", String(MAX_GIVE)),
      };
    if (need.value > available.value) return tooFew(available.value);
    if (findError.value) return { tone: "danger", text: findError.value };
    if (!found.value)
      return { tone: "neutral", text: __("Finding the leads…") };
    if (found.value.leads.length < need.value)
      return tooFew(found.value.leads.length);
    return null;
  }
);
function tooFew(left: number) {
  return {
    tone: "danger" as const,
    text: __(
      "These stages have {0} leads to give, and you need {1}. Pick more stages or lower the amount.",
      left.toLocaleString(),
      need.value.toLocaleString()
    ),
  };
}

const giveLabel = computed(() =>
  blocked.value
    ? __("Assign leads to {0}", whoLabel.value)
    : one.value
    ? __("Assign {0} leads to {1}", String(amount.value), whoLabel.value)
    : __("Assign {0} leads each to {1}", String(amount.value), whoLabel.value)
);

async function give() {
  if (blocked.value || giving.value || !found.value) return;
  error.value = "";
  giving.value = true;
  const { leads } = found.value;
  const each = amount.value;
  let given = 0;
  // how many are in Today's calls now; an older TBO Smart doesn't say
  let queued: number | null = 0;
  try {
    for (const [i, member] of props.people.entries()) {
      const result = await call("helpdesk.api.call_batches.assign_leads", {
        department: props.department.department,
        user: member.user,
        leads: leads.slice(i * each, (i + 1) * each),
      });
      given += Number(result?.assigned) || 0;
      queued =
        queued === null || result?.queued === undefined
          ? null
          : queued + Number(result.queued);
    }
    if (given < leads.length)
      toast.success(
        __(
          "Assigned {0} leads to {1}. The rest had changed meanwhile.",
          String(given),
          whoLabel.value
        )
      );
    else
      toast.success(
        queued === null
          ? __("Assigned {0} leads to {1}", String(given), whoLabel.value)
          : __(
              "Assigned {0} leads to {1}. {2} are in Today's calls now.",
              String(given),
              whoLabel.value,
              String(queued)
            )
      );
    picked.value = [];
  } catch (e) {
    error.value = given
      ? __(
          "Assigned {0} leads, then it stopped: {1}",
          String(given),
          errorText(e, __("the ERP site didn't answer."))
        )
      : errorText(e, __("Couldn't assign the leads. Try again."));
    // some may have moved: the leads found are out of date
    found.value = null;
    find();
  } finally {
    giving.value = false;
    loadStages();
    emit("changed");
  }
}
</script>
