<template>
  <div class="flex h-full flex-col">
    <LayoutHeader>
      <template #left-header>
        <div class="text-lg-medium text-ink-gray-9">
          {{ __("Meeting types") }}
        </div>
      </template>
      <template #right-header>
        <Button
          v-if="canEdit"
          variant="solid"
          :label="__('New type')"
          :icon-left="LucidePlus"
          @click="edit(null)"
        />
      </template>
    </LayoutHeader>

    <div class="min-h-0 flex-1 overflow-y-auto px-4 py-4 md:px-6">
      <p class="mb-3 max-w-2xl text-p-sm text-ink-gray-6">
        {{
          __(
            "Types group meetings on the Meeting calendar. Picking a type when scheduling sets the meeting's usual length. A type with an approver, or branches each with their approver, waits for that approval before the meeting can start."
          )
        }}
      </p>

      <div v-if="!types.data && !types.error" aria-hidden="true">
        <div
          v-for="i in 3"
          :key="i"
          class="mb-2 h-14 animate-pulse rounded-lg bg-surface-gray-2"
        />
      </div>

      <TaskyState
        v-else-if="types.error"
        error
        :icon="LucideCircleAlert"
        :title="__('Couldn\'t load the meeting types')"
        :message="
          errorText(types.error, __('Check your connection and try again.'))
        "
      >
        <Button :label="__('Retry')" @click="types.reload()" />
      </TaskyState>

      <TaskyState
        v-else-if="!typeList.length"
        :icon="LucideShapes"
        :title="__('No meeting types yet')"
        :message="
          canEdit
            ? __('Add types such as Team meeting, Client review or One-to-one.')
            : __('An Agent Manager can add them.')
        "
      />

      <ul
        v-else
        role="list"
        class="max-w-2xl overflow-hidden rounded-lg border border-outline-gray-2 bg-surface-base"
      >
        <li
          v-for="type in typeList"
          :key="type.name"
          class="flex items-center gap-3 border-b border-outline-gray-1 px-4 py-3 last:border-b-0"
        >
          <div class="flex min-w-0 flex-1 flex-col">
            <span class="flex items-center gap-2 text-base text-ink-gray-9">
              <span class="truncate">{{ type.name }}</span>
              <span
                v-if="type.disabled"
                class="rounded px-1.5 text-2xs text-ink-gray-6 ring-1 ring-inset ring-outline-gray-3"
              >
                {{ __("Off") }}
              </span>
            </span>
            <span class="truncate text-p-xs text-ink-gray-6">
              <span class="font-mono tabular-nums">
                {{ __("{0} min", String(type.default_duration)) }}
              </span>
              <template v-if="type.description">
                · {{ type.description }}
              </template>
            </span>
            <span
              v-if="type.branches.length || type.approver"
              class="truncate text-p-xs text-ink-gray-6"
            >
              {{
                type.branches.length
                  ? __(
                      "Branches: {0}",
                      type.branches
                        .map((b) => `${b.branch} (${b.approver_name})`)
                        .join(", ")
                    )
                  : __("Approved by {0}", type.approver_name || "")
              }}
            </span>
          </div>
          <Button
            v-if="canEdit"
            variant="ghost"
            :label="__('Edit')"
            :aria-label="__('Edit {0}', type.name)"
            @click="edit(type)"
          />
          <Button
            v-if="canEdit"
            variant="ghost"
            theme="red"
            :label="__('Delete')"
            :aria-label="__('Delete {0}', type.name)"
            @click="askDelete(type)"
          />
        </li>
      </ul>
    </div>

    <Dialog
      v-model:open="showForm"
      :title="editing ? __('Edit meeting type') : __('New meeting type')"
      size="lg"
    >
      <form
        :id="formId"
        class="flex flex-col gap-4"
        novalidate
        @submit.prevent="save"
      >
        <TextInput
          v-model="form.name"
          :label="__('Name')"
          :disabled="!!editing"
          maxlength="140"
          required
        />
        <TextInput
          v-model="form.duration"
          type="number"
          min="5"
          max="480"
          step="5"
          :label="__('Usual length (minutes)')"
          required
        />
        <Textarea
          v-model="form.description"
          :label="__('Description (optional)')"
          :rows="2"
        />
        <FormControl
          v-model="form.approver"
          type="select"
          :label="
            form.branches.length
              ? __('Approver (when a branch has none)')
              : __('Approver (optional)')
          "
          :options="approverOptions"
          :description="
            __(
              'Asked to approve each meeting of this type, in TBO Support and by email. The meeting can start once approved.'
            )
          "
        />

        <!-- departments under the type, each approving its own meetings -->
        <fieldset class="flex flex-col gap-2">
          <legend class="mb-1 text-xs text-ink-gray-5">
            {{ __("Branches (optional)") }}
          </legend>
          <p v-if="!form.branches.length" class="text-p-xs text-ink-gray-5">
            {{
              __(
                "E.g. Internal meeting: DM department, ERP department. Scheduling a meeting of this type then asks for the branch, and its approver approves."
              )
            }}
          </p>
          <div
            v-for="(row, i) in form.branches"
            :key="i"
            class="grid grid-cols-[1fr_1fr_auto] items-end gap-2"
          >
            <TextInput
              v-model="row.branch"
              :label="i === 0 ? __('Branch') : undefined"
              :aria-label="__('Branch {0}', String(i + 1))"
              :placeholder="__('e.g. DM department')"
              maxlength="140"
            />
            <FormControl
              v-model="row.approver"
              type="select"
              :label="i === 0 ? __('Approver') : undefined"
              :aria-label="__('Approver of branch {0}', String(i + 1))"
              :options="branchApproverOptions"
            />
            <Button
              variant="ghost"
              :aria-label="__('Remove branch {0}', row.branch || String(i + 1))"
              @click="form.branches.splice(i, 1)"
            >
              <template #icon>
                <LucideX class="size-4" aria-hidden="true" />
              </template>
            </Button>
          </div>
          <Button
            class="self-start"
            variant="subtle"
            :label="__('Add branch')"
            :icon-left="LucidePlus"
            @click="form.branches.push({ branch: '', approver: '' })"
          />
        </fieldset>

        <label class="flex items-center gap-2 text-sm text-ink-gray-8">
          <input
            v-model="form.disabled"
            type="checkbox"
            class="rounded border-outline-gray-3 text-ink-gray-9 focus-visible:ring-2 focus-visible:ring-outline-gray-4"
          />
          {{ __("Turned off: can't be picked for new meetings") }}
        </label>
        <p v-if="error" role="alert" class="text-p-sm text-danger">
          {{ error }}
        </p>
      </form>
      <template #actions="{ close }">
        <div class="flex justify-end gap-2">
          <Button :label="__('Cancel')" @click="close" />
          <Button
            variant="solid"
            type="submit"
            :form="formId"
            :label="__('Save')"
            :loading="saving"
            :disabled="!form.name.trim() || !form.duration || !branchesComplete"
          />
        </div>
      </template>
    </Dialog>

    <Dialog
      v-model:open="showDelete"
      :title="__('Delete meeting type')"
      size="sm"
    >
      <div class="flex flex-col gap-3">
        <p class="text-p-base text-ink-gray-8">
          {{
            __(
              "Delete {0}? A type that meetings already use can't be deleted; turn it off instead.",
              deleting?.name ?? ""
            )
          }}
        </p>
        <p v-if="deleteError" role="alert" class="text-p-sm text-danger">
          {{ deleteError }}
        </p>
      </div>
      <template #actions="{ close }">
        <div class="flex justify-end gap-2">
          <Button :label="__('Cancel')" @click="close" />
          <Button
            v-if="deleteError && deleting && !deleting.disabled"
            :label="__('Turn it off')"
            :loading="saving"
            @click="turnOff"
          />
          <Button
            variant="solid"
            theme="red"
            :label="__('Delete')"
            :loading="removing"
            :disabled="!!deleteError"
            @click="remove"
          />
        </div>
      </template>
    </Dialog>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import TaskyState from "@/components/TaskyState.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  Dialog,
  FormControl,
  TextInput,
  Textarea,
  call,
  createResource,
  toast,
} from "frappe-ui";
import { computed, reactive, ref, useId } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucidePlus from "~icons/lucide/plus";
import LucideShapes from "~icons/lucide/shapes";
import LucideX from "~icons/lucide/x";

interface Branch {
  branch: string;
  approver: string;
  approver_name?: string;
}

interface MeetingType {
  name: string;
  default_duration: number;
  description: string | null;
  disabled: 0 | 1;
  approver: string | null;
  approver_name: string | null;
  branches: Branch[];
}

const types = createResource({
  url: "helpdesk.api.meetings.get_meeting_types",
  auto: true,
  onError() {},
});
const typeList = computed<MeetingType[]>(() => types.data?.types ?? []);
// the roles that may write HD Meeting Type (Agent Managers, System Managers)
const canEdit = computed<boolean>(() => !!types.data?.can_edit);

const people = computed<{ user: string; full_name: string }[]>(
  () => types.data?.people ?? []
);
const approverOptions = computed(() => [
  { label: __("No approval needed"), value: "" },
  ...people.value.map((p) => ({ label: p.full_name, value: p.user })),
]);
const branchApproverOptions = computed(() => [
  { label: __("Pick the approver"), value: "" },
  ...people.value.map((p) => ({ label: p.full_name, value: p.user })),
]);

const formId = `meeting-type-${useId()}`;
const showForm = ref(false);
const editing = ref<MeetingType | null>(null);
const form = reactive({
  name: "",
  duration: "30",
  description: "",
  disabled: false,
  approver: "",
  branches: [] as Branch[],
});
const saving = ref(false);
const error = ref("");

/** every branch named, with its approver */
const branchesComplete = computed(() =>
  form.branches.every((b) => b.branch.trim() && b.approver)
);

function edit(type: MeetingType | null) {
  editing.value = type;
  form.name = type?.name ?? "";
  form.duration = String(type?.default_duration ?? 30);
  form.description = type?.description ?? "";
  form.disabled = !!type?.disabled;
  form.approver = type?.approver ?? "";
  form.branches = (type?.branches ?? []).map((b) => ({
    branch: b.branch,
    approver: b.approver,
  }));
  error.value = "";
  showForm.value = true;
}

const showDelete = ref(false);
const deleting = ref<MeetingType | null>(null);
const removing = ref(false);
const deleteError = ref("");

function askDelete(type: MeetingType) {
  deleting.value = type;
  deleteError.value = "";
  showDelete.value = true;
}

async function remove() {
  if (!deleting.value) return;
  removing.value = true;
  deleteError.value = "";
  try {
    await call("frappe.client.delete", {
      doctype: "HD Meeting Type",
      name: deleting.value.name,
    });
    toast.success(__("Meeting type {0} deleted.", deleting.value.name));
    showDelete.value = false;
    types.reload();
  } catch (e) {
    deleteError.value = errorText(e, __("Couldn't delete the meeting type."));
  } finally {
    removing.value = false;
  }
}

function valuesOf(type: MeetingType, disabled: boolean) {
  return {
    default_duration: type.default_duration,
    description: type.description ?? "",
    disabled: disabled ? 1 : 0,
    approver: type.approver ?? "",
    branches: type.branches.map((b) => ({
      branch: b.branch,
      approver: b.approver,
    })),
  };
}

/** a type in use can't go, but it can stop being offered */
async function turnOff() {
  if (!deleting.value) return;
  saving.value = true;
  try {
    await call("helpdesk.api.meetings.save_meeting_type", {
      name: deleting.value.name,
      values: valuesOf(deleting.value, true),
    });
    toast.success(__("{0} is turned off.", deleting.value.name));
    showDelete.value = false;
    types.reload();
  } catch (e) {
    deleteError.value = errorText(e, __("Couldn't turn the meeting type off."));
  } finally {
    saving.value = false;
  }
}

async function save() {
  if (!branchesComplete.value) return;
  saving.value = true;
  error.value = "";
  try {
    await call("helpdesk.api.meetings.save_meeting_type", {
      name: editing.value?.name ?? null,
      values: {
        meeting_type: form.name.trim(),
        default_duration: Number(form.duration),
        description: form.description.trim(),
        disabled: form.disabled ? 1 : 0,
        approver: form.approver,
        branches: form.branches.map((b) => ({
          branch: b.branch.trim(),
          approver: b.approver,
        })),
      },
    });
    toast.success(__("Meeting type saved."));
    showForm.value = false;
    types.reload();
  } catch (e) {
    error.value = errorText(e, __("Couldn't save the meeting type."));
  } finally {
    saving.value = false;
  }
}
</script>
