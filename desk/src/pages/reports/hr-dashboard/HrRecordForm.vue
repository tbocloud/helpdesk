<template>
  <!-- an HR record laid out as the ERP desk's form: its tabs, sections and columns, with every
       field the person may read, shown, required or locked by the desk's own conditions -->
  <div ref="form" class="flex flex-col gap-4">
    <FormControl
      v-if="answer.named_by_hand"
      v-model="doc.__newname"
      class="max-w-md"
      type="text"
      :label="__('{0} name', answer.doctype)"
      required
    />
    <template v-if="cards">
      <section
        v-for="(tab, i) in tabs"
        :key="tab.label"
        class="rounded-xl border border-outline-gray-2 bg-surface-base"
        :aria-labelledby="`${cardId}-${i}`"
      >
        <h2
          :id="`${cardId}-${i}`"
          class="px-4 pt-4 text-base font-semibold text-ink-gray-9 md:px-5"
        >
          {{ tab.label }}
        </h2>
        <div class="flex flex-col divide-y divide-outline-gray-1">
          <HrRecordSection
            v-for="section in tab.sections"
            :key="sectionKey(section)"
            :section="section"
            v-bind="sectionProps"
            @set="set"
            @create="(field, into) => (setup = { field, into })"
          />
        </div>
      </section>
    </template>
    <Tabs
      v-else-if="tabs.length > 1"
      v-model="tabIndex"
      :tabs="tabs.map((t) => ({ label: t.label }))"
      :class="
        ownCards
          ? OWN_CARDS
          : 'rounded-xl border border-outline-gray-2 bg-surface-base'
      "
    >
      <!-- only the open tab's panel is drawn -->
      <template #tab-panel>
        <div class="flex flex-col divide-y divide-outline-gray-1">
          <HrRecordSection
            v-for="section in activeTab.sections"
            :key="sectionKey(section)"
            :section="section"
            v-bind="sectionProps"
            :start-open="
              (!!$slots.section && extended(section)) ||
              hasField(section, wanted)
            "
            @set="set"
            @show="show"
            @create="(field, into) => (setup = { field, into })"
          >
            <slot v-if="extended(section)" name="section" :section="section" />
          </HrRecordSection>
        </div>
      </template>
    </Tabs>
    <div
      v-else-if="tabs.length"
      class="flex flex-col divide-y divide-outline-gray-1 rounded-xl border border-outline-gray-2 bg-surface-base"
    >
      <HrRecordSection
        v-for="section in tabs[0].sections"
        :key="sectionKey(section)"
        :section="section"
        v-bind="sectionProps"
        :start-open="!!$slots.section && extended(section)"
        @set="set"
        @create="(field, into) => (setup = { field, into })"
      >
        <slot v-if="extended(section)" name="section" :section="section" />
      </HrRecordSection>
    </div>

    <!-- a setup record a Link field points at, made on the spot and then picked -->
    <HrRecordDialog
      v-if="setup"
      v-model:open="setupOpen"
      :doctype="setup.field.options!"
      @created="picked"
    />
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { call, FormControl, Tabs } from "frappe-ui";
import { computed, defineAsyncComponent, nextTick, ref, useId } from "vue";
import HrRecordSection from "./HrRecordSection.vue";
import {
  drawsOwnCards,
  holds,
  isEmpty,
  isShown,
  type Doc,
  type RecordAnswer,
  type RecordField,
  type RecordSection,
} from "./hrRecord";

// the dialog holds a form in turn
const HrRecordDialog = defineAsyncComponent(
  () => import("./HrRecordDialog.vue")
);

const props = defineProps<{
  answer: RecordAnswer;
  /** the record's values, changed in place as the person types */
  doc: Doc;
  /** nothing can be changed (the person may not save it) */
  locked?: boolean;
  /** its tabs as titled cards one under another, for a page that shows them all at once */
  cards?: boolean;
  /** the field whose section the `section` slot adds to, opened at first */
  extendedBy?: string;
}>();

// a tab whose content is cards of its own: the tabs sit in a strip above them, its top edge
// the same as the other tabs' card so nothing moves between them
const OWN_CARDS =
  "gap-4 !overflow-visible [&>[role=tabpanel]]:overflow-visible [&>[role=tablist]]:rounded-xl [&>[role=tablist]]:border [&>[role=tablist]]:border-outline-gray-2 [&>[role=tablist]]:border-t-[3px] [&>[role=tablist]]:[border-top-color:var(--cc-blue)] [&>[role=tablist]]:bg-surface-base";

const form = ref<HTMLElement | null>(null);
const cardId = `hr-card-${useId()}`;

const tabIndex = ref(0);
const tabs = computed(() =>
  props.answer.tabs
    .filter((t) => holds(t.depends_on, props.doc))
    .map((t) => ({
      ...t,
      // one with no field to show is left out, as on the desk (a new employee's profile)
      sections: t.sections.filter(
        (s) =>
          holds(s.depends_on, props.doc) &&
          (extended(s) || s.columns.flat().some((f) => isShown(f, props.doc)))
      ),
    }))
    .filter((t) => t.sections.length)
);

const activeTab = computed(
  () => tabs.value[Math.min(tabIndex.value, tabs.value.length - 1)]
);

const ownCards = computed(() =>
  activeTab.value.sections.every((s) => drawsOwnCards(s, props.doc))
);

/** the field the profile asked for: its section opens even where the desk folds it */
const wanted = ref("");
/** Open the tab a field is on and put the cursor in it. */
async function show(fieldname: string) {
  const index = tabs.value.findIndex((t) =>
    t.sections.some((s) => hasField(s, fieldname))
  );
  if (index < 0) return;
  wanted.value = fieldname;
  tabIndex.value = index;
  await nextTick();
  // the tabs draw the panel a few ticks later, before the next frame
  requestAnimationFrame(() => {
    const field = form.value?.querySelector<HTMLElement>(
      `[data-field="${fieldname}"]`
    );
    field?.scrollIntoView({ block: "center" });
    // a plain input carries data-field itself; other fields hold their control inside
    const controls = "input, button, select, textarea";
    const control = field?.matches(controls)
      ? field
      : field?.querySelector<HTMLElement>(controls);
    control?.focus({ preventScroll: true });
  });
}

const sectionProps = computed(() => ({
  answer: props.answer,
  doc: props.doc,
  locked: props.locked,
  nested: props.cards,
}));

function extended(section: RecordSection) {
  return !!props.extendedBy && hasField(section, props.extendedBy);
}

function hasField(section: RecordSection, fieldname: string) {
  return section.columns.flat().some((f) => f.fieldname === fieldname);
}

function sectionKey(section: RecordSection) {
  return section.columns
    .flat()
    .map((f) => f.fieldname)
    .join(",");
}

/**
 * Set a field on the record or a row (`into`), then fill the fields fetched from it
 * (fetch_from "employee.employee_name") as the desk's form does: from the linked record,
 * emptied with it, and one fetched only if empty left alone once it has a value.
 */
async function set(into: Doc, field: RecordField, value: unknown) {
  into[field.fieldname] = value;
  if (field.fieldtype !== "Link" && field.fieldtype !== "Dynamic Link") return;
  const fields =
    into === props.doc
      ? props.answer.tabs.flatMap((t) =>
          t.sections.flatMap((s) => s.columns.flat())
        )
      : rowFieldsOf(into);
  const fetched = fields.filter((f) =>
    f.fetch_from?.startsWith(`${field.fieldname}.`)
  );
  if (!fetched.length) return;
  const sources = fetched.map((f) => f.fetch_from!.split(".")[1]);
  const doctype =
    field.fieldtype === "Dynamic Link"
      ? into[field.options ?? ""]
      : field.options;
  const values: Doc =
    value && doctype
      ? await call("helpdesk.api.hr_actions.get_hr_link_values", {
          doctype,
          name: value,
          fields: JSON.stringify(sources),
        }).catch(() => ({}))
      : {};
  // the person picked another while this was on its way
  if (into[field.fieldname] !== value) return;
  fetched.forEach((f, i) => {
    if (f.fetch_if_empty && !isEmpty(into[f.fieldname]) && value) return;
    into[f.fieldname] = values[sources[i]] ?? null;
  });
}

/** The fields of the table a row is in. */
function rowFieldsOf(row: Doc) {
  for (const tab of props.answer.tabs)
    for (const field of tab.sections.flatMap((s) => s.columns.flat()))
      if ((props.doc[field.fieldname] ?? []).includes?.(row))
        return props.answer.children[field.options ?? ""] ?? [];
  return [];
}

/** the setup record being made on the spot: its field, and the record or row it goes in */
const setup = ref<{ field: RecordField; into: Doc } | null>(null);
const setupOpen = computed({
  get: () => !!setup.value,
  set: (isOpen) => {
    if (!isOpen) setup.value = null;
  },
});
function picked(name: string) {
  if (setup.value) set(setup.value.into, setup.value.field, name);
}
</script>
