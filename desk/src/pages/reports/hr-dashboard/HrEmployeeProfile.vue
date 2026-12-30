<template>
  <!-- an employee at a glance, in place of the profile HRMS draws only on the desk: their
       job, manager and contact details, under the panel with their photo (HrEmployeeHero);
       each is changed on the form's other tabs, where Add opens one still empty -->
  <div class="grid gap-4 xl:grid-cols-3">
    <div class="flex min-w-0 flex-col gap-4 xl:col-span-2">
      <section
        class="flex-1 rounded-xl border border-outline-gray-2 bg-surface-base p-4 md:p-5"
        style="--accent: var(--cc-cyan)"
        aria-labelledby="hr-profile-job"
      >
        <h2 id="hr-profile-job" class="text-base font-semibold text-ink-gray-9">
          {{ __("Job details") }}
        </h2>
        <dl
          class="mt-4 grid grid-cols-1 gap-x-6 gap-y-5 sm:grid-cols-2 lg:grid-cols-3"
        >
          <div v-for="fact in job" :key="fact.name" class="min-w-0">
            <dt class="text-xs text-ink-gray-6">{{ fact.label }}</dt>
            <dd class="mt-1 break-words text-base font-medium text-ink-gray-9">
              <button
                v-if="fact.canAdd"
                type="button"
                :class="LINK"
                :aria-label="__('Add {0}', fact.label)"
                @click="emit('show', fact.name)"
              >
                {{ __("Add") }}
              </button>
              <template v-else>{{ fact.value }}</template>
            </dd>
          </div>
        </dl>
      </section>
      <section
        v-if="doc.reports_to && fields.has('reports_to')"
        class="rounded-xl border border-outline-gray-2 bg-surface-base p-4 md:p-5"
        style="--accent: var(--cc-violet)"
        aria-labelledby="hr-profile-manager"
      >
        <h2
          id="hr-profile-manager"
          class="text-base font-semibold text-ink-gray-9"
        >
          {{ __("Reports to") }}
        </h2>
        <RouterLink
          :to="recordRoute('Employee', doc.reports_to)"
          class="group mt-3 flex items-center gap-3 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
        >
          <PersonAvatar :name="managerName" size="xl" />
          <span
            class="min-w-0 flex-1 break-words text-base font-semibold text-ink-gray-9 group-hover:underline"
          >
            {{ managerName }}
          </span>
          <LucideChevronRight
            class="size-4 shrink-0 text-ink-gray-6"
            aria-hidden="true"
          />
        </RouterLink>
      </section>
    </div>
    <section
      v-if="contact.length"
      class="min-w-0 rounded-xl border border-outline-gray-2 bg-surface-base p-4 md:p-5"
      style="--accent: var(--cc-blue)"
      aria-labelledby="hr-profile-contact"
    >
      <h2
        id="hr-profile-contact"
        class="text-base font-semibold text-ink-gray-9"
      >
        {{ __("Contact") }}
      </h2>
      <dl class="mt-4 flex flex-col gap-5">
        <div
          v-for="fact in contact"
          :key="fact.name"
          class="flex min-w-0 items-center gap-3"
        >
          <component
            :is="CONTACT_ICONS[fact.name]"
            class="size-[18px] shrink-0 text-ink-gray-6"
            aria-hidden="true"
          />
          <div class="min-w-0">
            <dt class="text-xs text-ink-gray-6">{{ fact.label }}</dt>
            <dd class="mt-1 break-words text-base font-medium text-ink-gray-9">
              <button
                v-if="fact.canAdd"
                type="button"
                :class="LINK"
                :aria-label="__('Add {0}', fact.label)"
                @click="emit('show', fact.name)"
              >
                {{ __("Add") }}
              </button>
              <a
                v-else-if="fact.href"
                :href="fact.href"
                class="break-all"
                :class="LINK"
                >{{ fact.value }}</a
              >
              <template v-else>{{ fact.value }}</template>
            </dd>
          </div>
        </div>
      </dl>
    </section>
  </div>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { __ } from "@/translation";
import { createResource } from "frappe-ui";
import { computed, watch, type Component } from "vue";
import LucideCake from "~icons/lucide/cake";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideMail from "~icons/lucide/mail";
import LucidePhone from "~icons/lucide/phone";
import {
  isEmpty,
  isLocked,
  isShown,
  recordRoute,
  valueText,
  type Doc,
  type RecordAnswer,
} from "./hrRecord";

const props = defineProps<{
  answer: RecordAnswer;
  doc: Doc;
  locked?: boolean;
}>();
const emit = defineEmits<{
  /** open a field on its own tab, to fill it in */
  (e: "show", fieldname: string): void;
}>();

const LINK =
  "rounded font-medium text-brand-ink underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight";

// the ID, department and branch are in the panel above, on every tab
const JOB_FIELDS = [
  "designation",
  "date_of_joining",
  "employment_type",
  "grade",
  "default_shift",
  "holiday_list",
  "notice_number_of_days",
];
const CONTACT_ICONS: Record<string, Component> = {
  company_email: LucideMail,
  personal_email: LucideMail,
  cell_number: LucidePhone,
  date_of_birth: LucideCake,
};
const LINKS: Record<string, string> = {
  company_email: "mailto:",
  personal_email: "mailto:",
  cell_number: "tel:",
};

// only the fields the ERP site lays out for this person: what they may read
const fields = computed(
  () =>
    new Map(
      props.answer.tabs
        .flatMap((t) => t.sections.flatMap((s) => s.columns.flat()))
        .map((f) => [f.fieldname, f])
    )
);
// Reports to holds an employee's ID; the profile names them
const manager = createResource({
  url: "helpdesk.api.hr_actions.get_hr_link_values",
  makeParams: () => ({
    doctype: "Employee",
    name: props.doc.reports_to,
    fields: JSON.stringify(["name", "employee_name"]),
  }),
});
watch(
  () => props.doc.reports_to,
  (id) => id && manager.fetch(),
  { immediate: true }
);

const managerName = computed(() =>
  manager.data?.name === props.doc.reports_to
    ? manager.data.employee_name
    : props.doc.reports_to
);

function facts(names: string[]) {
  return names.flatMap((name) => {
    const field = fields.value.get(name);
    if (!field) return [];
    const value = props.doc[name];
    return [
      {
        name,
        label: field.label ?? name,
        value: valueText(field, value),
        href: LINKS[name] && value ? `${LINKS[name]}${value}` : null,
        canAdd:
          isEmpty(value) &&
          !props.locked &&
          isShown(field, props.doc) &&
          !isLocked(field, props.doc, Number(props.doc.docstatus ?? 0)),
      },
    ];
  });
}
const job = computed(() => facts(JOB_FIELDS));
const contact = computed(() => facts(Object.keys(CONTACT_ICONS)));
</script>
