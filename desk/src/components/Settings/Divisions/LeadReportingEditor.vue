<template>
  <SettingsLayoutBase
    :title="name || __('Set up lead reporting')"
    :back-label="backLabel"
    :dirty="dirty"
    :save-label="name ? __('Save changes') : __('Set up')"
    :save-disabled="name ? !dirty : !form.source_name.trim()"
    :saving="saving"
    :loading="!reporting.data"
    :error="reporting.error"
    @retry="retry"
    @back="back"
    @save="save"
  >
    <template #header-actions>
      <Switch v-model="form.enabled" size="sm" :label="__('Enabled')" />
    </template>
    <template #content>
      <div v-if="registry" class="flex flex-col">
        <SettingsSection :title="__('Details')">
          <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <FormControl
              v-model="form.source_name"
              :label="__('Name')"
              :description="
                name
                  ? __('Fixed once saved.')
                  : __('What the hub calls the copy, e.g. TBO ERP.')
              "
              :disabled="!!name"
              maxlength="140"
              required
            />
            <FormControl
              v-model="form.company_label"
              :label="__('Company for leads without one')"
              :description="
                __(
                  'The ERP company that leads with no company are counted under.'
                )
              "
              maxlength="140"
            />
            <FormControl
              v-model="form.lead_doctype"
              :label="__('Lead document type')"
              :description="__('Lead on ERPNext, CRM Lead on Frappe CRM.')"
              maxlength="140"
            />
          </div>
        </SettingsSection>

        <SettingsSection
          :title="__('Connection')"
          :description="
            crmConnection.site_url
              ? __(
                  'Reads {0} with the key in Settings → CRM, the site every company is on.',
                  crmConnection.site_url
                )
              : __('Set up the connection in Settings → CRM first.')
          "
        >
          <SettingsAction
            v-if="name"
            :method="`${API}.test_source`"
            :params="{}"
            :label="__('Test connection')"
            :icon="LucidePlugZap"
            :unsaved="dirty"
            @done="remoteFields.reload()"
          />
        </SettingsSection>

        <SettingsSection
          :title="__('Field mapping')"
          :description="
            __(
              'Which lead fields hold each value. The company splits the leads between the companies. Leave one empty when there is none.'
            )
          "
        >
          <p
            v-if="mappingNote"
            class="flex items-start gap-2 rounded-md bg-surface-gray-2 px-3 py-2 text-p-sm text-ink-gray-7"
          >
            <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <span>{{ mappingNote }}</span>
          </p>
          <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <template
              v-for="(meta, target) in registry.mapped_fields"
              :key="target"
            >
              <FormControl
                v-if="fieldOptions"
                v-model="form[target]"
                type="select"
                :label="meta.label"
                :required="registry.required_fields.includes(target)"
                :options="optionsFor(target, meta.kind)"
              />
              <FormControl
                v-else
                v-model="form[target]"
                :label="meta.label"
                :required="registry.required_fields.includes(target)"
                :placeholder="__('Field name, e.g. {0}', example(meta.kind))"
                autocomplete="off"
              />
            </template>
          </div>
        </SettingsSection>

        <SettingsSection
          :title="__('Status mapping')"
          :description="
            __(
              'Which reporting category each lead status counts as. A status with none counts in Total leads only. Name an ERP company to map a status for that company alone.'
            )
          "
        >
          <div
            v-if="unmapped.length"
            class="flex flex-col gap-2 rounded-md bg-warning-soft px-3 py-2 text-p-sm text-warning"
            role="status"
          >
            <span class="flex items-center gap-2">
              <LucideTriangleAlert class="size-4 shrink-0" aria-hidden="true" />
              {{ __("These statuses have no category yet:") }}
            </span>
            <div class="flex flex-wrap gap-2">
              <Button
                v-for="status in unmapped"
                :key="status.status"
                :label="
                  status.leads
                    ? __(
                        'Map {0} ({1} leads)',
                        status.status,
                        String(status.leads)
                      )
                    : __('Map {0}', status.status)
                "
                @click="addStatus(status.status)"
              />
            </div>
          </div>
          <ul class="flex flex-col gap-2" :aria-label="__('Status mapping')">
            <li
              v-for="(row, i) in form.status_map"
              :key="i"
              class="grid grid-cols-1 items-end gap-2 sm:grid-cols-[1fr_1fr_1fr_auto]"
            >
              <FormControl
                v-model="row.status"
                :label="__('Lead status')"
                autocomplete="off"
              />
              <FormControl
                v-model="row.category"
                type="select"
                :label="__('Counts as')"
                :placeholder="__('Pick a category')"
                :options="categoryOptions"
              />
              <FormControl
                v-model="row.company"
                :label="__('Only for company')"
                :placeholder="__('Every company')"
                autocomplete="off"
              />
              <Button
                variant="ghost"
                class="sm:mb-0.5"
                :aria-label="__('Remove {0}', row.status || __('this row'))"
                @click="form.status_map.splice(i, 1)"
              >
                <template #icon>
                  <LucideX class="size-4" aria-hidden="true" />
                </template>
              </Button>
            </li>
          </ul>
          <div>
            <Button :label="__('Add status')" @click="addStatus('')">
              <template #prefix>
                <LucidePlus class="size-4" aria-hidden="true" />
              </template>
            </Button>
          </div>
        </SettingsSection>

        <SettingsSection
          :title="__('Sync')"
          :description="
            __(
              'The hub copies the mapped fields of the leads, and only those. Every night it reads them all again, which drops the leads deleted there.'
            )
          "
        >
          <FormControl
            v-model="form.sync_every"
            type="select"
            class="w-full sm:w-56"
            :label="__('Read changes every')"
            :options="SYNC_EVERY"
          />
          <template v-if="source">
            <p class="text-p-sm tabular-nums text-ink-gray-7">
              {{ syncSummary(source, (d) => dayjs(d).fromNow()) }}
            </p>
            <div
              v-if="source.last_sync_status === 'Failed'"
              role="alert"
              class="flex items-start gap-2 rounded-md bg-danger-soft px-3 py-2 text-p-sm text-danger"
            >
              <LucideCircleAlert
                class="mt-0.5 size-4 shrink-0"
                aria-hidden="true"
              />
              <span class="min-w-0 flex-1 break-words">{{
                source.last_error
              }}</span>
            </div>
            <div class="flex flex-wrap items-center gap-2">
              <Button
                :label="__('Sync now')"
                :loading="syncing"
                :disabled="dirty || !form.enabled || source.running"
                @click="syncNow(false)"
              />
              <Button
                variant="ghost"
                :label="__('Read every lead again')"
                :disabled="dirty || !form.enabled || source.running"
                @click="syncNow(true)"
              />
              <span v-if="dirty" class="text-p-xs text-ink-gray-6">
                {{ __("Save your changes first.") }}
              </span>
            </div>
          </template>
        </SettingsSection>

        <ConfigHistory
          v-if="name"
          doctype="HD CRM Source"
          :name="name"
          :version="source?.modified"
        />
      </div>
    </template>
  </SettingsLayoutBase>

  <ConfirmDialog
    v-model="confirmLeave"
    :title="__('Leave without saving?')"
    :message="
      __('Your changes on this page haven\'t been saved and will be lost.')
    "
    :on-confirm="() => emit('back')"
    :on-cancel="() => (confirmLeave = false)"
  />
</template>

<script setup lang="ts">
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { useIntervalFn } from "@vueuse/core";
import {
  Button,
  call,
  createResource,
  dayjs,
  FormControl,
  Switch,
  toast,
} from "frappe-ui";
import { computed, reactive, ref, watch } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideInfo from "~icons/lucide/info";
import LucidePlugZap from "~icons/lucide/plug-zap";
import LucidePlus from "~icons/lucide/plus";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import LucideX from "~icons/lucide/x";
import SettingsAction from "../SettingsAction.vue";
import SettingsSection from "../SettingsSection.vue";
import ConfigHistory from "./ConfigHistory.vue";
import {
  LEAD_REPORTING_API,
  LEAD_REPORTING_CACHE,
  syncSummary,
  type LeadReportingData,
  type ReportingSource,
  type StatusRow,
} from "./leadReporting";

interface RemoteField {
  fieldname: string;
  label: string | null;
  fieldtype: string;
  options: string | null;
}

defineProps<{ backLabel: string }>();
const emit = defineEmits<{ back: [] }>();

const API = LEAD_REPORTING_API;

// the setup, what it maps and the CRM connection
const reporting = createResource<LeadReportingData>({
  url: `${API}.get_reporting`,
  cache: LEAD_REPORTING_CACHE,
  auto: true,
});
const source = computed(() => reporting.data?.source || null);
const name = computed(() => source.value?.name || null);
const registry = computed(() => reporting.data?.registry);
const crmConnection = computed(
  () => reporting.data?.crm_connection || { enabled: false, site_url: null }
);

function mappedTargets() {
  return Object.keys(registry.value?.mapped_fields || {});
}

function retry() {
  reporting.reload();
}
const POLL_MS = 5000;
const PLAIN = ["source_name", "company_label", "lead_doctype", "sync_every"];
const SYNC_EVERY = [
  { label: __("15 minutes"), value: "15 minutes" },
  { label: __("Hour"), value: "Hourly" },
  { label: __("6 hours"), value: "Every 6 hours" },
  { label: __("Day"), value: "Daily" },
];

function blank(): Record<string, any> {
  const form: Record<string, any> = {
    source_name: "",
    enabled: true,
    company_label: "",
    lead_doctype: "Lead",
    sync_every: "Hourly",
    status_map: [] as StatusRow[],
  };
  for (const target of mappedTargets()) form[target] = "";
  Object.assign(form, {
    company_field: "company",
    owner_field: "lead_owner",
    status_field: "status",
    source_field: "source",
    created_field: "creation",
  });
  return form;
}

const form = reactive(blank());
const saved = ref(JSON.stringify(form));

function fill(data: ReportingSource) {
  const next = blank();
  for (const key of [...PLAIN, ...mappedTargets()])
    next[key] = data[key] ?? next[key];
  next.enabled = !!data.enabled;
  next.status_map = data.status_map.map((row) => ({ ...row }));
  Object.assign(form, next);
  saved.value = JSON.stringify(form);
}

const dirty = computed(() => JSON.stringify(form) !== saved.value);

// the list shares this resource (same cache key), so it is often loaded already when the
// editor opens: start from it then, or as soon as it arrives; nothing typed is lost
watch(
  registry,
  (now, before) => {
    if (!now || before || dirty.value) return;
    if (source.value) fill(source.value);
    else {
      Object.assign(form, blank());
      saved.value = JSON.stringify(form);
    }
  },
  { immediate: true }
);

// the site's own lead fields, for the mapping pickers
const remoteFields = createResource<{
  ok: boolean;
  fields: RemoteField[];
  message: string;
}>({
  url: `${API}.get_remote_fields`,
  makeParams: () => ({ lead_doctype: form.lead_doctype || "Lead" }),
  auto: true,
});
const fieldOptions = computed(() =>
  remoteFields.data?.ok && remoteFields.data.fields.length
    ? remoteFields.data.fields
    : null
);
const mappingNote = computed(() => {
  if (remoteFields.loading && !remoteFields.data) return "";
  if (!fieldOptions.value)
    return __(
      "Couldn't read the ERP site's lead fields ({0}), so type their names.",
      remoteFields.data?.message ||
        errorText(remoteFields.error, __("no answer"))
    );
  return "";
});

function optionsFor(target: string, kind: string) {
  const types = registry.value?.field_types[kind] || [];
  const fields = (fieldOptions.value || []).filter(
    (f) => types.includes(f.fieldtype) || f.fieldname === form[target]
  );
  const options = fields.map((f) => ({
    label: f.label ? `${__(f.label)} (${f.fieldname})` : f.fieldname,
    value: f.fieldname,
  }));
  return registry.value?.required_fields.includes(target)
    ? options
    : [{ label: __("Not mapped"), value: "" }, ...options];
}

function example(kind: string) {
  return (
    { money: "opportunity_amount", date: "creation", status: "status" }[kind] ||
    "territory"
  );
}

const categoryOptions = computed(() =>
  (registry.value?.categories || []).map((c) => ({ label: __(c), value: c }))
);

/** Statuses on the copied leads, and in the status field's choices, with no row yet. */
const unmapped = computed(() => {
  const mapped = new Set(
    form.status_map.map((row: StatusRow) => row.status.trim())
  );
  const found = new Map<string, number>();
  for (const row of source.value?.statuses || []) {
    if (row.status)
      found.set(row.status, (found.get(row.status) || 0) + row.leads);
  }
  const statusField = fieldOptions.value?.find(
    (f) => f.fieldname === form.status_field
  );
  if (statusField?.fieldtype === "Select") {
    for (const option of (statusField.options || "").split("\n")) {
      if (option.trim() && !found.has(option.trim()))
        found.set(option.trim(), 0);
    }
  }
  return [...found.entries()]
    .filter(([status]) => !mapped.has(status))
    .map(([status, leads]) => ({ status, leads }));
});

function addStatus(status: string) {
  form.status_map.push({ status, category: "", company: "" });
}

const saving = ref(false);
async function save() {
  if (saving.value) return;
  saving.value = true;
  try {
    const values: Record<string, unknown> = {
      ...Object.fromEntries(
        [...PLAIN, ...mappedTargets()].map((k) => [k, form[k]])
      ),
      enabled: form.enabled ? 1 : 0,
      status_map: form.status_map,
    };
    const result = await call(`${API}.save_source`, { values });
    if (result.warning) toast.info(result.warning);
    else toast.success(__("Lead reporting saved"));
    setSource(result.source);
    fill(result.source);
    remoteFields.reload();
  } catch (e) {
    toast.error(errorText(e, __("Couldn't save lead reporting. Try again.")));
  } finally {
    saving.value = false;
  }
}

function setSource(data: ReportingSource) {
  if (reporting.data) reporting.setData({ ...reporting.data, source: data });
}

const syncing = ref(false);
async function syncNow(full: boolean) {
  syncing.value = true;
  try {
    await call(`${API}.sync_source_now`, { full });
    toast.success(full ? __("Reading every lead again") : __("Sync started"));
    if (source.value) setSource({ ...source.value, running: true });
    poll.resume();
  } catch (e) {
    toast.error(errorText(e, __("Couldn't start the sync. Try again.")));
  } finally {
    syncing.value = false;
  }
}

// while a sync runs, its outcome is shown as soon as it is known
const poll = useIntervalFn(
  async () => {
    if (!name.value || dirty.value) return;
    const data: LeadReportingData = await call(`${API}.get_reporting`);
    if (data.source) setSource(data.source);
    if (!data.source?.running) poll.pause();
  },
  POLL_MS,
  { immediate: false }
);
watch(
  () => source.value?.running,
  (running) => (running ? poll.resume() : null),
  { immediate: true }
);

const confirmLeave = ref(false);
function back() {
  if (dirty.value) confirmLeave.value = true;
  else emit("back");
}
</script>
