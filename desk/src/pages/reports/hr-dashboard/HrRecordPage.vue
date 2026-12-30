<template>
  <!-- an HR record's own page (docs/hr-dashboard.md, "A record's own page"): every field the
       person may read, laid out as the ERP desk's form, and what they may do to it there -->
  <div class="flex h-full flex-col">
    <!-- an employee's name heads their own panel below, so the header holds the way back -->
    <LayoutHeader
      :title="accounts ? undefined : title"
      :subtitle="accounts ? undefined : subtitle"
    >
      <template v-if="accounts" #left-header>
        <Button
          variant="ghost"
          :label="__('Back to {0}', listLabel)"
          @click="back"
        >
          <template #prefix>
            <LucideArrowLeft class="size-4" aria-hidden="true" />
          </template>
        </Button>
      </template>
      <template #right-header>
        <Badge
          v-if="state"
          :label="state.label"
          :theme="state.theme"
          variant="subtle"
          size="lg"
        />
        <Dropdown v-if="moreActions.length" :options="moreActions">
          <Button size="md" :aria-label="__('More actions')">
            <template #icon>
              <LucideEllipsis class="size-[18px]" aria-hidden="true" />
            </template>
          </Button>
        </Dropdown>
        <Dropdown v-if="flowActions.length && !changed" :options="flowActions">
          <Button
            size="md"
            :label="__('Actions')"
            :loading="acting.loading || running.loading"
          >
            <template #suffix>
              <LucideChevronDown class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </Dropdown>
        <HrHiringActions
          v-if="hiring"
          :key="doc.name"
          :doctype="doctype"
          :doc="doc"
          :fields="fields"
          :editable="editable"
          :error="error"
          :save="saveValues"
        />
        <Button
          v-if="hasLeft"
          size="md"
          :label="__('Experience certificate')"
          @click="
            router.push({
              name: 'HrExperienceCertificate',
              params: { name: doc.name },
            })
          "
        >
          <template #prefix>
            <LucideAward class="size-4" aria-hidden="true" />
          </template>
        </Button>
        <Button
          v-if="primary"
          size="md"
          variant="solid"
          :label="primary.label"
          :loading="saving.loading"
          @click="primary.run"
        />
      </template>
    </LayoutHeader>

    <div class="min-h-0 flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <Button
          v-if="!accounts"
          class="w-fit"
          variant="ghost"
          :label="__('Back to {0}', listLabel)"
          @click="back"
        >
          <template #prefix>
            <LucideArrowLeft class="size-4" aria-hidden="true" />
          </template>
        </Button>

        <div
          v-if="load.loading && !answer"
          class="h-96 animate-pulse rounded-xl bg-surface-gray-5"
          :aria-label="__('Loading')"
        />
        <div
          v-else-if="load.error && !answer"
          class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-p-sm text-danger"
          role="alert"
        >
          {{ errorText(load.error, __("Couldn't open {0}.", doctype)) }}
          <Button size="sm" :label="__('Retry')" @click="load.reload()" />
        </div>
        <template v-else-if="answer">
          <p
            v-if="error"
            class="rounded-xl bg-danger-soft px-4 py-3 text-p-sm text-danger"
            role="alert"
          >
            {{ error }}
          </p>
          <p
            v-else-if="doc.amended_from && isNew"
            class="rounded-xl bg-surface-gray-1 px-4 py-3 text-p-sm text-ink-gray-7"
          >
            {{
              __(
                "Amending {0}: change what was wrong, then save; it is saved as a new record.",
                doc.amended_from
              )
            }}
          </p>
          <template v-if="doctype === 'Job Offer' && !isNew" :key="doc.name">
            <HrOfferAnswer :name="doc.name" />
            <HrOfferEmails :name="doc.name" />
          </template>
          <HrEmployeeHero
            v-if="accounts"
            :key="doc.name"
            :doc="doc"
            :fields="fields"
            :locked="!editable"
            @photo="doc.image = $event"
          />
          <!-- an Employee's Microsoft 365 and hub accounts, in their User Details (the
               section of user_id), else above the form -->
          <HrMicrosoft365Account
            v-if="accounts && !userSection"
            :key="doc.name"
            :employee="doc.name"
            :record="doc"
            @created="reread"
          />
          <HrRecordForm
            :answer="answer"
            :doc="doc"
            :locked="!editable"
            :extended-by="accounts ? USER_FIELD : undefined"
          >
            <template #section>
              <HrMicrosoft365Account
                :key="doc.name"
                :employee="doc.name"
                :record="doc"
                @created="reread"
              />
            </template>
          </HrRecordForm>
          <p class="text-xs leading-relaxed text-ink-gray-6">
            {{
              __(
                "Read from the ERP site and saved there as you: its permissions, workflows and validations apply."
              )
            }}
          </p>
        </template>
      </div>
    </div>

    <Dialog
      v-model:open="confirming"
      :title="confirmText.title"
      :message="confirmText.message"
    >
      <template #actions>
        <div class="flex justify-end gap-2">
          <Button :label="__('Keep it')" @click="confirming = null" />
          <Button
            variant="solid"
            theme="red"
            :label="confirmText.button"
            :loading="acting.loading"
            @click="confirmed"
          />
        </div>
      </template>
    </Dialog>
    <HrDeleteDialog
      v-if="deleting"
      v-model:open="deleting"
      :doctype="doctype"
      :name="doc.name"
      :error="error"
      :remove="remove"
    />
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { useEventListener } from "@vueuse/core";
import { Badge, Button, Dialog, Dropdown, toast } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter } from "vue-router";
import LucideArrowLeft from "~icons/lucide/arrow-left";
import LucideAward from "~icons/lucide/award";
import LucideChevronDown from "~icons/lucide/chevron-down";
import LucideEllipsis from "~icons/lucide/ellipsis";
import HrDeleteDialog from "./HrDeleteDialog.vue";
import HrEmployeeHero from "./HrEmployeeHero.vue";
import HrHiringActions from "./HrHiringActions.vue";
import HrMicrosoft365Account from "./HrMicrosoft365Account.vue";
import HrOfferAnswer from "./HrOfferAnswer.vue";
import HrOfferEmails from "./HrOfferEmails.vue";
import HrRecordForm from "./HrRecordForm.vue";
import { careersUrl, HIRING_DOCTYPES, recordRoute, stateOf } from "./hrRecord";
import { HR_STEP_KEYS, hrListsOf, hrStageRoute } from "./hrStepRoutes";
import { useHrRecord } from "./useHrRecord";

const props = defineProps<{
  doctype: string;
  /** "new" for a record not saved yet */
  name: string;
  fromDoctype?: string;
  fromName?: string;
}>();

const router = useRouter();
const {
  answer,
  doc,
  error,
  load,
  saving,
  acting,
  running,
  run,
  isNew,
  changed,
  editable,
  fields,
  reread,
  save,
  saveValues,
  act,
} = useHrRecord(() => ({
  doctype: props.doctype,
  name: props.name === "new" ? null : props.name,
  fromDoctype: props.fromDoctype,
  fromName: props.fromName,
}));

// the route names the record shown: read it when it names another (a save or an amendment
// sets the route to the record already in hand, which needs no reading)
watch(
  () => props.name,
  (name) => {
    const wanted = name === "new" ? null : name;
    const shown = !answer.value || doc.value.__islocal ? null : doc.value.name;
    if (!answer.value || wanted !== shown) load.fetch();
  },
  { immediate: true }
);

const docstatus = computed(() => Number(doc.value.docstatus ?? 0));

// a saved Employee's accounts, made from its page (docs/employee-onboarding.md)
const USER_FIELD = "user_id";
const accounts = computed(
  () => props.doctype === "Employee" && !isNew.value && !!doc.value.name
);
// saved as Left, so the certificate reads what the page shows
const hasLeft = computed(
  () => accounts.value && doc.value.status === "Left" && !changed.value
);
const userSection = computed(() =>
  answer.value?.tabs.some((t) =>
    t.sections.some((s) =>
      s.columns.flat().some((f) => f.fieldname === USER_FIELD)
    )
  )
);
const permissions = computed(() => answer.value?.permissions);
const title = computed(() => {
  if (isNew.value) return __("New {0}", props.doctype);
  const field = answer.value?.title_field;
  return (field && doc.value[field]) || doc.value.name || props.name;
});
const subtitle = computed(() =>
  isNew.value || !doc.value.name
    ? props.doctype
    : `${props.doctype} · ${doc.value.name}`
);
const state = computed(() =>
  answer.value ? stateOf(answer.value, doc.value) : null
);

// the list this record type has under a step, to go back to; else the browser's last page
const stage = computed(() => {
  const step = HR_STEP_KEYS.find((s) => hrListsOf(s).includes(props.doctype));
  return step ? { name: hrStageRoute(step, props.doctype) } : null;
});
const listLabel = computed(() => (stage.value ? props.doctype : __("HR")));
function back() {
  if (stage.value) router.push(stage.value);
  else router.back();
}

/** what the main button does now: save a change, submit a saved draft, or update */
const primary = computed(() => {
  const can = permissions.value;
  if (!can) return null;
  if (docstatus.value === 0 && can.save && (changed.value || isNew.value))
    return { label: __("Save"), run: () => saveAs("Save") };
  if (docstatus.value === 0 && can.submit)
    return { label: __("Submit"), run: () => saveAs("Submit") };
  if (docstatus.value === 1 && can.update && changed.value)
    return { label: __("Update"), run: () => saveAs("Update") };
  return null;
});

async function saveAs(action: "Save" | "Submit" | "Update") {
  const wasNew = isNew.value;
  const saved = await save(action);
  if (!saved) return;
  const done = {
    Save: __("{0} saved", saved.doc.name),
    Submit: __("{0} submitted", saved.doc.name),
    Update: __("{0} updated", saved.doc.name),
  };
  toast.success(done[action]);
  if (wasNew) router.replace(recordRoute(props.doctype, saved.doc.name));
}

// an applicant's interviews and job offer, and each of those records' next step
const hiring = computed(
  () =>
    HIRING_DOCTYPES.has(props.doctype) &&
    !!answer.value &&
    !isNew.value &&
    !changed.value
);

// the workflow's actions, and the desk form's buttons (a payroll entry's Get Employees)
const flowActions = computed(() => [
  ...(answer.value?.workflow?.actions ?? []).map((action) => ({
    label: action,
    onClick: async () => {
      if (await act("workflow", action)) toast.success(__("{0}: done", action));
    },
  })),
  ...(answer.value?.methods ?? []).map(({ method, label }) => ({
    label,
    onClick: async () => {
      const done = await run(method);
      if (done) toast.success(done.message || __("{0}: done", label));
    },
  })),
]);

const confirming = ref<"cancel" | "delete" | null>(null);
const confirmText = computed(() =>
  confirming.value === "delete"
    ? {
        title: __("Delete {0}?", doc.value.name),
        message: __("It is deleted on the ERP site. This can't be undone."),
        button: __("Delete"),
      }
    : {
        title: __("Cancel {0}?", doc.value.name),
        message: __(
          "A cancelled record can't be changed again; you can amend it into a new one."
        ),
        button: __("Cancel it"),
      }
);

// a change not saved isn't lost by leaving the page, but a deleted record has nothing to keep
let deleted = false;
function mayLeave() {
  return (
    deleted ||
    !changed.value ||
    !editable.value ||
    window.confirm(__("Leave without saving your changes?"))
  );
}
onBeforeRouteLeave(mayLeave);
// to another record on this same page (an employee's manager)
onBeforeRouteUpdate(mayLeave);
useEventListener(window, "beforeunload", (event: BeforeUnloadEvent) => {
  if (changed.value && editable.value && !deleted) event.preventDefault();
});

async function confirmed() {
  if (confirming.value === "delete") {
    await remove();
    confirming.value = null;
    return;
  }
  const done = await act("cancel");
  confirming.value = null;
  if (done) toast.success(__("{0} cancelled", doc.value.name));
}

// an applicant or an opening goes with all that was made while hiring, listed first
const DELETED_WITH_RECORDS = new Set(["Job Applicant", "Job Opening"]);
const deleting = ref(false);
/** delete the record (with its plan's records); whether the ERP site did */
async function remove(planKey?: string) {
  if (!(await act("delete", undefined, planKey))) return false;
  toast.success(__("{0} deleted", title.value));
  deleted = true;
  back();
  return true;
}

async function amend() {
  const amendment = await act("amend");
  if (amendment) router.replace(recordRoute(props.doctype, "new"));
}

const careersPage = computed(() => answer.value && careersUrl(answer.value));

const moreActions = computed(() => {
  const can = permissions.value;
  if (!can || isNew.value) return [];
  return [
    can.amend && { label: __("Amend"), onClick: amend },
    can.cancel && {
      label: __("Cancel"),
      onClick: () => (confirming.value = "cancel"),
    },
    careersPage.value && {
      label: __("View on the careers site"),
      onClick: () => window.open(careersPage.value!, "_blank", "noopener"),
    },
    answer.value?.erp_url && {
      label: __("Open on the ERP site"),
      onClick: () =>
        window.open(
          `${answer.value!.erp_url}/app/${props.doctype
            .toLowerCase()
            .replace(/ /g, "-")}/${encodeURIComponent(doc.value.name)}`,
          "_blank",
          "noopener"
        ),
    },
    can.delete && {
      label: __("Delete"),
      onClick: () => {
        if (DELETED_WITH_RECORDS.has(props.doctype)) deleting.value = true;
        else confirming.value = "delete";
      },
    },
  ].filter(Boolean) as { label: string; onClick: () => void }[];
});
</script>
