<template>
  <SettingsLayoutBase
    :title="
      template ? form.template_name || template : __('New agreement text')
    "
    :back-label="__('Back to AMC agreements')"
    :dirty="dirty"
    :save-label="template ? __('Save changes') : __('Create text')"
    :save-disabled="!!template && !dirty"
    :saving="saving"
    :loading="!loaded && !detail.error"
    :error="detail.error"
    @retry="load"
    @back="back"
    @save="save"
  >
    <template #header-actions>
      <!-- the default stays until another text is made the default -->
      <TaskyBadge
        v-if="wasDefault"
        tone="brand"
        :label="__('Default')"
        :title="__('Make another text the default to change this one.')"
      />
      <Switch
        v-else
        v-model="form.is_default"
        size="sm"
        :label="__('Make default')"
      />
    </template>
    <template #content>
      <div class="flex flex-col gap-5">
        <TextInput
          v-model="form.template_name"
          :label="__('Name')"
          :placeholder="__('e.g. ERPNext AMC')"
          required
          maxlength="140"
        />
        <div class="flex flex-col gap-1.5">
          <span class="text-xs text-ink-gray-5">{{
            __("Filled in from the contract:")
          }}</span>
          <p class="font-mono text-p-xs text-ink-gray-6">
            {{ placeholderList }}
          </p>
        </div>
        <div class="flex flex-col gap-1.5">
          <span id="amc-agreement-text" class="text-xs text-ink-gray-5">{{
            __("Agreement text")
          }}</span>
          <TextEditor
            v-if="loaded"
            :content="form.body"
            :fixed-menu="true"
            aria-labelledby="amc-agreement-text"
            editor-class="prose-sm max-w-none min-h-[28rem] px-4 py-3"
            class="rounded-lg border border-outline-gray-2"
            @change="(value: string) => (form.body = value)"
          />
          <p class="text-p-xs text-ink-gray-5">
            {{
              __(
                "Tables (the SLA, the signatures) are edited from the toolbar. A changed text is used the next time an agreement is generated; agreements already made don't change."
              )
            }}
          </p>
        </div>
        <p v-if="error" role="alert" class="text-p-sm text-danger">
          {{ error }}
        </p>
        <div v-if="template && !wasDefault">
          <Button
            variant="ghost"
            theme="red"
            :label="__('Delete this text')"
            @click="confirmDelete = true"
          >
            <template #prefix>
              <LucideTrash2 class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </div>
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
  <ConfirmDialog
    v-model="confirmDelete"
    :title="__('Delete this agreement text?')"
    :message="
      __(
        'Contracts that use it go back to the default text. Agreements already generated keep their wording.'
      )
    "
    :on-confirm="remove"
    :on-cancel="() => (confirmDelete = false)"
  />
</template>

<script setup lang="ts">
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import TaskyBadge from "@/components/TaskyBadge.vue";
import { AMC_AGREEMENT_PLACEHOLDERS } from "@/composables/supportHours";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  Switch,
  TextEditor,
  TextInput,
  call,
  createResource,
  toast,
} from "frappe-ui";
import { computed, reactive, ref } from "vue";
import LucideTrash2 from "~icons/lucide/trash-2";

const DOCTYPE = "HD AMC Agreement Template";

const props = defineProps<{
  /** the text to edit; a new one (starting from the default's words) when empty */
  template: string | null;
}>();

const emit = defineEmits<{ back: []; saved: [] }>();

const form = reactive({ template_name: "", is_default: false, body: "" });
const initial = ref("");
const loaded = ref(false);
const wasDefault = ref(false);
const saving = ref(false);
const error = ref("");
const confirmLeave = ref(false);
const confirmDelete = ref(false);

const placeholderList = AMC_AGREEMENT_PLACEHOLDERS.map(
  (p) => "{{ " + p + " }}"
).join("  ");

// an existing text, or the default one a new text starts from
const detail = createResource({
  url: "frappe.client.get_list",
  makeParams: () => ({
    doctype: DOCTYPE,
    filters: props.template ? { name: props.template } : { is_default: 1 },
    fields: ["name", "template_name", "is_default", "body"],
    limit_page_length: 1,
  }),
  onSuccess(
    rows: { template_name: string; is_default: 0 | 1; body: string }[]
  ) {
    const row = rows[0];
    Object.assign(
      form,
      props.template && row
        ? {
            template_name: row.template_name,
            is_default: !!row.is_default,
            body: row.body || "",
          }
        : { template_name: "", is_default: false, body: row?.body || "" }
    );
    wasDefault.value = !!props.template && !!row?.is_default;
    initial.value = JSON.stringify(form);
    loaded.value = true;
  },
});
load();

function load() {
  loaded.value = false;
  detail.reload();
}

const dirty = computed(
  () => loaded.value && JSON.stringify(form) !== initial.value
);

function back() {
  if (dirty.value) confirmLeave.value = true;
  else emit("back");
}

async function save() {
  error.value = "";
  const values = {
    template_name: form.template_name.trim(),
    is_default: form.is_default ? 1 : 0,
    body: form.body,
  };
  if (!values.template_name) {
    error.value = __("Give the text a name.");
    return;
  }
  saving.value = true;
  try {
    if (props.template) {
      await call("frappe.client.set_value", {
        doctype: DOCTYPE,
        name: props.template,
        fieldname: values,
      });
    } else {
      await call("frappe.client.insert", {
        doc: { doctype: DOCTYPE, ...values },
      });
    }
    toast.success(
      props.template ? __("Agreement text saved") : __("Agreement text created")
    );
    initial.value = JSON.stringify(form);
    emit("saved");
  } catch (e) {
    error.value = errorText(e, __("Couldn't save the agreement text."));
  } finally {
    saving.value = false;
  }
}

async function remove() {
  try {
    await call("frappe.client.delete", {
      doctype: DOCTYPE,
      name: props.template,
    });
    toast.success(__("Agreement text deleted"));
    emit("saved");
  } catch (e) {
    confirmDelete.value = false;
    error.value = errorText(e, __("Couldn't delete the agreement text."));
  }
}
</script>
