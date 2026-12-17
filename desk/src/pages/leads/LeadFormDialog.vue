<template>
  <Dialog
    :open="open"
    :title="lead ? __('Edit lead') : __('New lead')"
    size="xl"
    @update:open="(value: boolean) => emit('update:open', value)"
  >
    <TaskyState
      v-if="leadOptions.error && !options"
      error
      :icon="LucideCircleAlert"
      :title="__('Couldn\'t load the form')"
      :message="
        errorText(leadOptions.error, __('Check your connection and try again.'))
      "
    >
      <Button :label="__('Try again')" @click="leadOptions.reload()" />
    </TaskyState>

    <form
      v-else
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="submit"
    >
      <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <FormControl
          v-model="form.lead_name"
          :label="__('Contact name')"
          maxlength="140"
          required
          autocomplete="off"
        />
        <FormControl
          v-model="form.company_name"
          :label="__('Company')"
          maxlength="140"
          autocomplete="off"
        />
        <FormControl
          v-model="form.email_id"
          type="email"
          :label="__('Email')"
          autocomplete="off"
          @blur="checkSoon"
        />
        <FormControl
          v-model="form.mobile_no"
          type="tel"
          :label="__('Mobile')"
          :required="!props.lead"
          autocomplete="off"
          @blur="checkSoon"
        />
        <FormControl
          v-model="form.source"
          type="select"
          :label="__('Source')"
          :options="choices(options?.sources, __('Not set'))"
        />
        <FormControl
          v-model="form.segment"
          type="select"
          :label="__('Segment')"
          :options="choices(options?.segments, __('Not set'))"
        />
        <FormControl
          v-model="form.territory"
          type="select"
          :label="__('Territory')"
          :options="choices(options?.territories, __('Not set'))"
        />
        <LeadCategoryFields
          v-model:industry="form.industry"
          v-model:state="form.state"
          v-model:district="form.district"
          v-model:org-size="form.org_size"
          :options="options"
        />
        <FormControl
          v-if="departmentChoices.length"
          v-model="form.tbo_department"
          type="select"
          :label="__('Department')"
          :options="departmentChoices"
          @update:model-value="typeOfDepartment"
        />
        <!-- the department's type unless changed; it picks the first meeting's checklists.
             Only where the ERP site has types (an older TBO Smart refuses the field) -->
        <FormControl
          v-if="options?.lead_types?.length"
          v-model="form.tbo_lead_type"
          type="select"
          :label="__('Lead type')"
          :options="leadTypeChoices"
        />
        <!-- only where the department has products, and only managers and its head set one -->
        <FormControl
          v-if="productChoices.length"
          v-model="form.product"
          type="select"
          :label="__('Product')"
          :options="productChoices"
        />
        <div class="flex flex-col gap-1.5">
          <!-- Combobox layers inside the dialog, so Escape and clicking outside still close it -->
          <Combobox
            :label="__('Owner')"
            :options="ownerOptions"
            :placeholder="
              roundRobin
                ? __('Assigned automatically (round robin)')
                : __('You, unless you pick someone')
            "
            :empty-text="__('No one with a sales account')"
            :loading="leadOptions.loading"
            :model-value="form.lead_owner || null"
            @update:model-value="(v: string | null) => (form.lead_owner = v || '')"
          />
          <p v-if="roundRobin" class="text-p-xs text-ink-gray-6">
            {{
              __(
                "Leave it empty: the next member of {0} gets this lead, in turn.",
                form.tbo_department
              )
            }}
          </p>
        </div>
        <FormControl
          v-model="form.next_follow_up"
          type="date"
          :label="__('Next follow-up')"
        />
        <!-- the KSA lead report's fields, kept on the lead (docs/weekly-lead-report.md) -->
        <template v-if="withSheet">
          <FormControl
            v-model="sheet.designation"
            type="text"
            maxlength="140"
            :label="__('Designation')"
            :disabled="sheetLoading"
          />
          <FormControl
            v-model="sheet.requirement"
            type="select"
            :label="__('Requirement')"
            :options="requirementOptions"
            :disabled="sheetLoading"
          />
          <FormControl
            v-model="sheet.conversion"
            type="select"
            :label="__('Conversion possibility')"
            :options="conversionOptions"
            :disabled="sheetLoading"
          />
          <FormControl
            v-model="sheet.visits"
            type="number"
            min="0"
            :max="MAX_VISITS"
            :label="__('Visits this week')"
            :disabled="sheetLoading"
          />
          <FormControl
            v-model="sheet.follow_up"
            type="select"
            :label="__('Follow-up plan')"
            :options="followUpOptions"
            :disabled="sheetLoading"
          />
        </template>
      </div>

      <FormControl
        v-if="!lead"
        v-model="remarks"
        type="textarea"
        :label="__('Remarks')"
        :rows="3"
        :description="__('Saved as the lead\'s first note.')"
      />
      <DuplicateLeadsNotice
        :matches="duplicates"
        :can-add-contact="!lead && blockedByPhone"
        :title="
          blockedByPhone
            ? __('This number is already on a lead: work that one instead')
            : lead
            ? __('Other leads share these details')
            : __('This may already be a lead')
        "
        @add-contact="askAddContact"
      />

      <p v-if="!lead" class="text-p-xs text-ink-gray-6">
        {{
          __("The lead is created in ERPNext on the ERP site, under your name.")
        }}
      </p>

      <div
        v-if="errorMessage"
        role="alert"
        class="flex items-start gap-2 rounded-md bg-danger-soft px-3 py-2 text-p-sm text-danger"
      >
        <LucideCircleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <span>{{ errorMessage }}</span>
      </div>
    </form>

    <template #actions="{ close }">
      <div class="flex justify-end gap-2">
        <Button :label="__('Cancel')" @click="close" />
        <Button
          variant="solid"
          type="submit"
          :form="formId"
          :label="submitLabel"
          :loading="saving"
          :disabled="(!!leadOptions.error && !options) || blockedByPhone"
        />
      </div>
    </template>
  </Dialog>

  <!-- asked before anything is saved: the person goes on the lead that has the number -->
  <Dialog
    :open="!!contactFor"
    :title="__('Add as a contact?')"
    size="md"
    @update:open="(value: boolean) => !value && (contactFor = null)"
  >
    <div
      v-if="contactFor"
      class="flex flex-col gap-3 text-p-sm text-ink-gray-8"
    >
      <p>
        {{
          __(
            "No new lead is made. {0} goes on {1} as a contact, in a note on its timeline:",
            form.lead_name.trim() || __("This person"),
            contactFor.lead_name || contactFor.name
          )
        }}
      </p>
      <dl
        class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 rounded-lg border border-outline-gray-2 px-3 py-2.5"
      >
        <template v-for="row in contactRows" :key="row.label">
          <dt class="text-ink-gray-5">{{ row.label }}</dt>
          <dd class="min-w-0 break-words">{{ row.value }}</dd>
        </template>
      </dl>
      <FormControl
        v-if="canFillEmail"
        v-model="fillEmail"
        type="checkbox"
        :label="
          __(
            'Also save {0} as the lead\'s email (it has none)',
            form.email_id.trim()
          )
        "
      />
      <p v-if="!form.lead_name.trim()" role="alert" class="text-danger">
        {{ __("Type the contact's name in the form first.") }}
      </p>
      <p v-if="contactError" role="alert" class="text-danger">
        {{ contactError }}
      </p>
    </div>
    <template #actions>
      <div class="flex justify-end gap-2">
        <Button :label="__('Back')" @click="contactFor = null" />
        <Button
          variant="solid"
          :label="__('Add contact')"
          :loading="addingContact"
          :disabled="!form.lead_name.trim()"
          @click="addContact"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import TaskyState from "@/components/TaskyState.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { useAuthStore } from "@/stores/auth";
import { useDebounceFn } from "@vueuse/core";
import { Button, Combobox, call, Dialog, FormControl, toast } from "frappe-ui";
import { computed, reactive, ref, useId, watch } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import {
  choices,
  keepUnsavedNote,
  isRoundRobin,
  type DuplicateLead,
  LEAD_FORM_FIELDS,
  loadLeadOptions,
  leadDepartments,
  leadOptions,
  leadTypes,
  ownDepartment,
  usableDepartments,
  canSetProduct,
  productsOf,
  type LeadDepartment,
  type LeadForm,
  type LeadOptions,
  type LeadRow,
} from "./leads";
import {
  CONVERSIONS,
  FOLLOW_UPS,
  MAX_VISITS,
  optionsOf,
  REQUIREMENTS,
  WEEKLY_API,
  type WeekRow,
} from "@/pages/weekly-lead-report/weeklyLeadReport";
import DuplicateLeadsNotice from "./DuplicateLeadsNotice.vue";
import LeadCategoryFields from "./LeadCategoryFields.vue";

const props = defineProps<{
  open: boolean;
  /** the lead to edit; a new lead without it */
  lead?: (LeadRow & Partial<LeadForm>) | null;
}>();
const emit = defineEmits<{
  (e: "update:open", value: boolean): void;
  (e: "saved", name: string): void;
}>();

const formId = `lead-form-${useId()}`;
const options = computed(() => leadOptions.data as LeadOptions | undefined);
const errorMessage = ref("");

function blank(): LeadForm {
  return Object.fromEntries(
    LEAD_FORM_FIELDS.map((field) => [field, ""])
  ) as unknown as LeadForm;
}

const form = reactive<LeadForm>(blank());
// not a lead field: the ERP site's create takes only those, so remarks go in as a note
const remarks = ref("");

// the KSA lead report's fields: TBO Smart's create and update don't take them, so they
// are written to the lead after it (helpdesk.api.weekly_lead_report.update_lead)
const withSheet = computed(() => useAuthStore().hasWeeklyLeadReport);
// the form's text values; visits go to the server as a number
interface SheetForm {
  designation: string;
  requirement: string;
  conversion: string;
  visits: string;
  follow_up: string;
}
const blankSheet = (): SheetForm => ({
  designation: "",
  requirement: "",
  conversion: "",
  visits: "",
  follow_up: "",
});
const sheet = reactive<SheetForm>(blankSheet());
const sheetBefore = ref<SheetForm>(blankSheet());
const sheetLoading = ref(false);
const requirementOptions = optionsOf(REQUIREMENTS);
const conversionOptions = optionsOf(CONVERSIONS);
const followUpOptions = optionsOf(FOLLOW_UPS);

/** The lead's sheet fields, to edit them. */
async function loadSheet(lead: string, opened: number) {
  sheetLoading.value = true;
  try {
    const found: WeekRow = await call(`${WEEKLY_API}.get_lead_sheet`, { lead });
    if (opened !== opening) return;
    const values: SheetForm = {
      designation: found.designation,
      requirement: found.requirement,
      conversion: found.conversion,
      visits: found.visits ? String(found.visits) : "",
      follow_up: found.follow_up,
    };
    Object.assign(sheet, values);
    sheetBefore.value = values;
  } catch {
    // the fields stay empty and unchanged, so saving leaves the lead's as they are
  } finally {
    if (opened === opening) sheetLoading.value = false;
  }
}

/** The sheet fields that changed (all filled ones on a new lead). */
function sheetChanges(): Record<string, string | number> {
  if (!withSheet.value || sheetLoading.value) return {};
  const changes: Record<string, string | number> = {};
  for (const key of Object.keys(sheet) as (keyof SheetForm)[]) {
    const value = String(sheet[key] ?? "").trim();
    if (value === sheetBefore.value[key]) continue;
    changes[key] = key === "visits" ? Math.trunc(Number(value) || 0) : value;
  }
  return changes;
}
// bumped on each open, so a save that finishes after the form was closed and opened
// again leaves that form alone
let opening = 0;

// the department hands out ownerless leads in turn: the owner may stay empty
const roundRobin = computed(
  () => !props.lead && isRoundRobin(options.value, form.tbo_department)
);

// leads that share the typed email or phone (the ERP site finds them, only the ones the
// person may see). A phone match stops the lead: a number belongs to one lead, so that lead
// is the one to work (docs/leads.md, "One lead per number"). An email match alone is a likely
// repeat: creating needs a second, explicit "Create anyway"; a company match is shown only
const duplicates = ref<DuplicateLead[]>([]);
// the ERP site refused as a repeat (by email) of a lead the person may not see: no match is
// listed, but the same "Create anyway" applies
const refusedAsRepeat = ref(false);
let checkedFor = "";

const phoneTaken = computed(() =>
  duplicates.value.some((d) => d.matched_on.includes("phone"))
);
// a new lead with a taken number, or an edit that changes the number to one
const blockedByPhone = computed(
  () =>
    phoneTaken.value &&
    (!props.lead ||
      form.mobile_no.trim() !== (props.lead.mobile_no || "").trim())
);
const likelyRepeat = computed(
  () =>
    !props.lead &&
    !phoneTaken.value &&
    duplicates.value.some((d) => d.matched_on.includes("email"))
);
const needsConfirm = computed(
  () => likelyRepeat.value || refusedAsRepeat.value
);
const submitLabel = computed(() => {
  if (props.lead) return __("Save changes");
  return needsConfirm.value ? __("Create anyway") : __("Create lead");
});

/** Asks the ERP site once per set of typed details; an older one (or a failure) just
 * means no warning, the ERP site still refuses a repeat when it creates the lead. */
function currentKey() {
  return `${form.email_id.trim()}|${form.mobile_no.trim()}`;
}

async function checkDuplicates() {
  const email = form.email_id.trim();
  const phone = form.mobile_no.trim();
  const key = currentKey();
  if (key === checkedFor) return;
  checkedFor = key;
  // the form may be closed and opened again, with the same email, before the answer comes
  const opened = opening;
  const current = () => opened === opening && checkedFor === key;
  refusedAsRepeat.value = false;
  if (!email && !phone) {
    duplicates.value = [];
    return;
  }
  try {
    const result = await call("helpdesk.api.leads.find_duplicate_leads", {
      email,
      phone,
      company: form.company_name.trim(),
      exclude: props.lead?.name,
    });
    // the person kept typing while it was asked
    if (current()) duplicates.value = result?.matches ?? [];
  } catch {
    if (current()) duplicates.value = [];
  }
}
const checkSoon = useDebounceFn(checkDuplicates, 300);

// the lead whose number was typed, while "Add as a contact?" is asked
const contactFor = ref<DuplicateLead | null>(null);
const fillEmail = ref(true);
const addingContact = ref(false);
const contactError = ref("");
// offered only when the lead has no email and one was typed
const canFillEmail = computed(
  () => !!form.email_id.trim() && !contactFor.value?.email_id
);
const contactRows = computed(() =>
  [
    { label: __("Name"), value: form.lead_name.trim() },
    { label: __("Number"), value: form.mobile_no.trim() },
    { label: __("Email"), value: form.email_id.trim() },
    { label: __("Company"), value: form.company_name.trim() },
    { label: __("Remarks"), value: remarks.value.trim() },
  ].filter((row) => row.value)
);
function askAddContact(match: DuplicateLead) {
  contactError.value = "";
  fillEmail.value = true;
  contactFor.value = match;
}
async function addContact() {
  const target = contactFor.value;
  if (!target || addingContact.value) return;
  addingContact.value = true;
  contactError.value = "";
  try {
    const result = await call("helpdesk.api.leads.add_lead_contact", {
      lead: target.name,
      contact_name: form.lead_name.trim(),
      number: form.mobile_no.trim(),
      email: form.email_id.trim(),
      company: form.company_name.trim(),
      remarks: remarks.value.trim(),
      fill_email: canFillEmail.value && fillEmail.value ? 1 : 0,
    });
    const leadName = target.lead_name || target.name;
    toast.success(
      canFillEmail.value && fillEmail.value && !result?.email_filled
        ? __(
            "Added as a contact on {0}; the email couldn't be saved on it.",
            leadName
          )
        : __("Added as a contact on {0}.", leadName)
    );
    contactFor.value = null;
    emit("update:open", false);
    // the list opens the lead, where the note is
    emit("saved", target.name);
  } catch (e) {
    contactError.value = errorText(
      e,
      __("Couldn't add the contact. Try again.")
    );
  } finally {
    addingContact.value = false;
  }
}

// a fresh form each time it opens: the lead's values, or empty
watch(
  () => props.open,
  (open) => {
    if (!open) return;
    opening++;
    errorMessage.value = "";
    remarks.value = "";
    duplicates.value = [];
    refusedAsRepeat.value = false;
    checkedFor = "";
    const values = blank();
    for (const field of LEAD_FORM_FIELDS) {
      values[field] = String(props.lead?.[field] ?? "");
    }
    Object.assign(form, values);
    Object.assign(sheet, blankSheet());
    sheetBefore.value = blankSheet();
    sheetLoading.value = false;
    if (withSheet.value && props.lead) loadSheet(props.lead.name, opening);
    loadLeadOptions();
    if (options.value?.departments?.length && !leadDepartments.loading)
      leadDepartments.fetch();
    startInOwnDepartment();
  },
  { immediate: true }
);

const departmentChoices = computed(() => {
  const list = usableDepartments(options.value, form.tbo_department).map(
    (d) => ({
      label: d.lead_type ? `${d.name} · ${d.lead_type}` : d.name,
      value: d.name,
    })
  );
  return list.length ? [{ label: __("Not set"), value: "" }, ...list] : [];
});

const auth = useAuthStore();
const mayPickProduct = computed(
  () =>
    !!form.tbo_department &&
    canSetProduct(options.value, form.tbo_department, auth.isManager)
);
/** The department's products that are on, and the lead's own while it stays in that department. */
const departmentProducts = computed(() =>
  productsOf(
    options.value,
    form.tbo_department,
    form.tbo_department === props.lead?.tbo_department
      ? String(props.lead?.product ?? "")
      : ""
  )
);
const productChoices = computed(() =>
  mayPickProduct.value && departmentProducts.value.length
    ? choices(departmentProducts.value, __("Not set"))
    : []
);

// another department's product doesn't carry over (a person who may not set one is left alone)
watch(
  () => form.tbo_department,
  () => {
    if (
      form.product &&
      mayPickProduct.value &&
      !departmentProducts.value.includes(form.product)
    )
      form.product = "";
  }
);

const leadTypeChoices = computed(() =>
  choices(
    [
      ...leadTypes(options.value),
      // a type the ERP site no longer lists stays on the lead until changed
      ...(form.tbo_lead_type &&
      !leadTypes(options.value).includes(form.tbo_lead_type)
        ? [form.tbo_lead_type]
        : []),
    ],
    __("Not set")
  )
);

/** Picking a department gives the lead its type, which the person may still change. */
function typeOfDepartment(name: string) {
  const type = options.value?.departments?.find(
    (d) => d.name === name
  )?.lead_type;
  if (type) form.tbo_lead_type = type;
}

// a new lead starts in the person's only department, once the options are there
function startInOwnDepartment() {
  if (props.open && !props.lead && !form.tbo_department) {
    form.tbo_department = ownDepartment(options.value);
    typeOfDepartment(form.tbo_department);
  }
}
watch(options, startInOwnDepartment);

/** The picked department's heads and members: who the owner picker puts first. */
const departmentPeople = computed(() => {
  const department = (
    leadDepartments.data?.departments as LeadDepartment[] | undefined
  )?.find((d) => d.name === form.tbo_department);
  return new Set(
    [...(department?.heads ?? []), ...(department?.members ?? [])].map(
      (p) => p.user
    )
  );
});

const ownerOptions = computed(() => {
  const owners = (options.value?.owners ?? []).map((o) => ({
    label: o.full_name || o.email,
    value: o.email,
    description: o.full_name ? o.email : undefined,
  }));
  if (!departmentPeople.value.size) return owners;
  const inDepartment = owners.filter((o) =>
    departmentPeople.value.has(o.value)
  );
  if (!inDepartment.length) return owners;
  // frappe-ui's Combobox reads a group's `options`; any other key breaks the dialog
  return [
    { group: __("In {0}", form.tbo_department), options: inDepartment },
    {
      group: __("Everyone else"),
      options: owners.filter((o) => !departmentPeople.value.has(o.value)),
    },
  ];
});

/** Only what changed on an edit; every filled field on a new lead. */
function payload() {
  const data: Partial<LeadForm> = {};
  for (const field of LEAD_FORM_FIELDS) {
    const value = form[field].trim();
    const before = String(props.lead?.[field] ?? "");
    if (props.lead ? value !== before : value) data[field] = value;
  }
  return data;
}

function validate() {
  if (!form.lead_name.trim()) return __("Give the contact's name.");
  // a new lead needs a number to call; the email is optional
  if (!props.lead && !form.mobile_no.trim())
    return __("Give the mobile number.");
  if (form.email_id.trim() && !/^\S+@\S+\.\S+$/.test(form.email_id.trim()))
    return __("Check the email address; it looks incomplete.");
  return "";
}

const saving = ref(false);

async function submit() {
  if (saving.value) return;
  errorMessage.value = validate();
  if (errorMessage.value) return;
  const opened = opening;
  if (!props.lead) {
    // not left the field yet: check now, and stop to show a likely repeat first
    const shown = likelyRepeat.value && checkedFor === currentKey();
    await checkDuplicates();
    // closed and opened again meanwhile: that form is sent by its own click
    if (opened !== opening) return;
    if (likelyRepeat.value && !shown) return;
  } else if (form.mobile_no.trim() !== (props.lead.mobile_no || "").trim()) {
    await checkDuplicates();
    if (opened !== opening) return;
  }
  if (blockedByPhone.value) {
    errorMessage.value = __(
      "This number is already on another lead. Open that lead instead of making a second one."
    );
    return;
  }
  const data = payload();
  const sheetData = sheetChanges();
  const sheetChanged = !!Object.keys(sheetData).length;
  if (props.lead && !Object.keys(data).length && !sheetChanged) {
    emit("update:open", false);
    return;
  }
  // create or update is decided now, from the lead the dialog has at this moment
  const lead = props.lead;
  const note = lead ? "" : remarks.value.trim();
  saving.value = true;
  const save =
    lead && !Object.keys(data).length
      ? // only the sheet fields changed: nothing for TBO Smart
        Promise.resolve({ name: lead.name })
      : call(
          lead
            ? "helpdesk.api.leads.update_lead"
            : "helpdesk.api.leads.create_lead",
          lead
            ? { name: lead.name, data }
            : { data, allow_duplicate: needsConfirm.value ? 1 : 0 }
        );
  save
    .then(async (result: { name?: string } | null) => {
      const saved = result?.name || lead?.name;
      if (sheetChanged && saved) {
        // the lead is saved, so a failure here mustn't send the person back to save it again
        await call(`${WEEKLY_API}.update_lead`, {
          lead: saved,
          values: sheetData,
        }).catch((e: unknown) =>
          toast.warning(
            errorText(
              e,
              __(
                "The lead report fields weren't saved. Edit the lead to add them again."
              )
            )
          )
        );
      }
      if (note && result?.name) {
        const name = result.name;
        // the lead exists now, so a failed note mustn't send the person back to create it again
        await call("helpdesk.api.leads.add_note", { name, note }).catch(() => {
          toast.warning(
            keepUnsavedNote(name, note)
              ? __(
                  "The remarks weren't saved. They're in the lead's note box to add again."
                )
              : __(
                  "The remarks weren't saved. They're in the lead's note box: add them before reloading the page, or they'll be lost."
                )
          );
        });
      }
      toast.success(lead ? __("Lead saved") : __("Lead created"));
      if (opened !== opening) return;
      emit("saved", result?.name || lead?.name || "");
      emit("update:open", false);
    })
    .catch((e: unknown) => {
      if (opened !== opening) return;
      errorMessage.value = errorText(
        e,
        __("Couldn't save the lead. Check your connection and try again.")
      );
      // a number another lead has is never created anyway ("... a number belongs to one lead")
      if (!lead && /possible duplicate/i.test(errorMessage.value))
        refusedAsRepeat.value = !/belongs to one lead/i.test(
          errorMessage.value
        );
    })
    .finally(() => (saving.value = false));
}
</script>
