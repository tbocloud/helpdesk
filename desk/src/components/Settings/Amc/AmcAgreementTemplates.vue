<template>
  <AmcAgreementTemplateEditor
    v-if="editing !== null"
    :template="editing || null"
    @back="editing = null"
    @saved="onSaved"
  />
  <SettingsLayoutBase
    v-else
    :title="__('AMC agreements')"
    :description="
      __(
        'The wording of the AMC agreement that Generate agreement makes on a project. Each contract uses the text it names, else the default; the dates, charges and names are filled in from the contract.'
      )
    "
  >
    <template #header-actions>
      <Button variant="solid" :label="__('New text')" @click="editing = ''">
        <template #prefix>
          <LucidePlus class="size-4" aria-hidden="true" />
        </template>
      </Button>
    </template>
    <template #content>
      <SettingsList
        :items="templates.data"
        :label="__('AMC agreement texts')"
        :loading="templates.loading"
        :error="templates.error"
        :empty-icon="LucideFileText"
        :empty-title="__('No agreement texts yet')"
        :empty-message="
          __('Make one, or run a migrate to add the standard text.')
        "
        @retry="templates.reload()"
      >
        <template #default="{ item }">
          <SettingsListItem
            :title="item.template_name"
            :subtitle="__('Changed {0}', dayjs(item.modified).fromNow())"
            @open="editing = item.name"
          >
            <template #badges>
              <TaskyBadge
                v-if="item.is_default"
                tone="brand"
                :label="__('Default')"
              />
            </template>
          </SettingsListItem>
        </template>
      </SettingsList>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import TaskyBadge from "@/components/TaskyBadge.vue";
import { __ } from "@/translation";
import { Button, createListResource, dayjs } from "frappe-ui";
import { ref } from "vue";
import LucideFileText from "~icons/lucide/file-text";
import LucidePlus from "~icons/lucide/plus";
import SettingsList from "../SettingsList.vue";
import SettingsListItem from "../SettingsListItem.vue";
import AmcAgreementTemplateEditor from "./AmcAgreementTemplateEditor.vue";

/** null: the list; "": a new text; a name: that text. */
const editing = ref<string | null>(null);

const templates = createListResource({
  doctype: "HD AMC Agreement Template",
  fields: ["name", "template_name", "is_default", "modified"],
  orderBy: "is_default desc, template_name asc",
  pageLength: 100,
  auto: true,
});

function onSaved() {
  templates.reload();
  editing.value = null;
}
</script>
