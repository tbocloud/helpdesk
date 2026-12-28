<template>
  <!-- deleting an applicant or an opening: all that goes with it, before HR says yes -->
  <Dialog v-model:open="open" :title="__('Delete {0}?', plan?.title || name)">
    <div
      v-if="load.loading"
      class="h-32 animate-pulse rounded-lg bg-surface-gray-5"
      :aria-label="__('Loading')"
    />
    <div
      v-else-if="load.error"
      class="flex items-center justify-between gap-3 rounded-lg bg-danger-soft px-3 py-2.5 text-p-sm text-danger"
      role="alert"
    >
      {{ errorText(load.error, __("Couldn't read what would be deleted.")) }}
      <Button size="sm" :label="__('Retry')" @click="load.reload()" />
    </div>
    <div
      v-else-if="plan?.blocked"
      class="flex gap-2 rounded-lg bg-warning-soft px-3 py-2.5 text-p-sm text-warning"
      role="alert"
    >
      <LucideLock class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <p>{{ plan.blocked }}</p>
    </div>
    <template v-else>
      <p class="text-p-sm text-ink-gray-7">
        {{
          plan
            ? __(
                "All of this is deleted on the ERP site, or none of it if the ERP site refuses any part. This can't be undone here."
              )
            : __("It is deleted on the ERP site. This can't be undone.")
        }}
      </p>
      <!-- focusable, so the keyboard can scroll it -->
      <div
        v-if="plan"
        class="mt-3 max-h-72 divide-y divide-outline-gray-2 overflow-y-auto rounded-lg border border-outline-gray-2"
        tabindex="0"
        role="region"
        :aria-label="__('What is deleted')"
      >
        <section
          v-for="group in plan.groups"
          :key="group.doctype"
          class="px-3 py-2.5"
        >
          <h3 class="text-sm font-medium text-ink-gray-9">
            {{ GROUP_LABELS[group.doctype] || group.doctype }}
            <span class="font-mono tabular-nums text-ink-gray-6">
              {{ group.rows.length }}
            </span>
          </h3>
          <ul class="mt-1 space-y-0.5">
            <li
              v-for="row in group.rows"
              :key="row.name"
              class="break-words text-p-sm text-ink-gray-7"
            >
              {{ row.label }}
            </li>
          </ul>
        </section>
      </div>
      <FormControl
        v-if="typed !== null"
        v-model="typed"
        class="mt-4"
        type="text"
        autocomplete="off"
        :label="__('Type {0} to delete it', plan!.title)"
      />
    </template>
    <p
      v-if="refused && error"
      class="mt-3 rounded-lg bg-danger-soft px-3 py-2.5 text-p-sm text-danger"
      role="alert"
    >
      {{ error }}
    </p>
    <template #actions>
      <div class="flex flex-wrap justify-end gap-2">
        <Button
          :label="plan?.blocked ? __('Close') : __('Keep it')"
          @click="open = false"
        />
        <Button
          v-if="ready"
          variant="solid"
          theme="red"
          :label="__('Delete')"
          :loading="removing"
          :disabled="!confirmed"
          @click="submit"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, Dialog, FormControl } from "frappe-ui";
import { computed, ref } from "vue";
import LucideLock from "~icons/lucide/lock";
import type { DeletePlan } from "./hrRecord";

const props = defineProps<{
  doctype: string;
  name: string;
  /** why the ERP site refused the last delete */
  error: string;
  remove: (planKey?: string) => Promise<boolean>;
}>();
const open = defineModel<boolean>("open", { required: true });

const GROUP_LABELS: Record<string, string> = {
  "Job Opening": __("Job opening"),
  "Job Applicant": __("Applicants"),
  Interview: __("Interviews"),
  "Interview Feedback": __("Interview feedback"),
  "Job Offer": __("Job offers"),
  "TBO Joining Details": __("Personal details filled in"),
  File: __("Attached files"),
};

// null while the ERP site's TBO Smart is older: only the record itself is deleted then
const load = createResource({
  url: "helpdesk.api.hr_actions.get_hr_delete_plan",
  params: { doctype: props.doctype, name: props.name },
  auto: true,
});
const plan = computed<DeletePlan | null>(() => load.data ?? null);
const ready = computed(
  () => !load.loading && !load.error && !plan.value?.blocked
);

// an opening can take many people with it: its title has to be typed
const title = ref("");
const typed = computed({
  get: () =>
    props.doctype === "Job Opening" && plan.value ? title.value : null,
  set: (value) => (title.value = value ?? ""),
});
const confirmed = computed(
  () => typed.value === null || typed.value.trim() === plan.value!.title.trim()
);

const removing = ref(false);
const refused = ref(false);
async function submit() {
  removing.value = true;
  refused.value = false;
  const done = await props.remove(plan.value?.key);
  removing.value = false;
  if (done) open.value = false;
  else {
    refused.value = true;
    // it may have changed since: show what is there now
    load.reload();
  }
}
</script>
