<template>
  <Dialog
    :open="open"
    :title="__('New task')"
    size="xl"
    @update:open="(value: boolean) => emit('update:open', value)"
  >
    <form
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="submit"
    >
      <!-- opened outside a project (My board), the task's project is picked here -->
      <template v-if="!projectId">
        <div
          v-if="projects.error && !projects.data"
          role="alert"
          class="flex items-start gap-2 rounded-md bg-danger-soft px-3 py-2 text-p-sm text-danger"
        >
          <LucideCircleAlert
            class="mt-0.5 size-4 shrink-0"
            aria-hidden="true"
          />
          <span class="flex-1">{{ __("Couldn't load your projects.") }}</span>
          <Button size="sm" :label="__('Retry')" @click="projects.reload()" />
        </div>
        <template v-else>
          <Combobox
            v-model="pickedProject"
            :label="__('Project')"
            :options="projectOptions"
            :placeholder="__('Pick a project')"
            :loading="projects.loading"
            :empty-text="__('No matching project')"
            required
          />
          <p
            v-if="projects.data && !projectOptions.length"
            class="text-p-sm text-ink-gray-6"
          >
            {{
              __(
                "There's no open project you can add tasks to. Ask a project manager to add you to one."
              )
            }}
          </p>
        </template>
      </template>

      <TextInput
        v-model="form.task_name"
        :label="__('Task name')"
        :placeholder="__('e.g. Configure chart of accounts')"
        required
        autofocus
      />

      <TaskDescriptionField
        v-model="form.description"
        v-model:ai-text="aiText"
        :context="draftContext"
        :placeholder="__('Optional details, acceptance criteria, links…')"
      />

      <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <TextInput
          v-model="form.phase"
          :label="__('Phase')"
          :placeholder="__('e.g. Discovery')"
          :list="phaseOptions.length ? `${formId}-phases` : undefined"
          autocomplete="off"
        />
        <datalist v-if="phaseOptions.length" :id="`${formId}-phases`">
          <option v-for="p in phaseOptions" :key="p" :value="p" />
        </datalist>

        <!-- Combobox layers inside the dialog, so Escape and clicking outside still close it -->
        <div class="flex flex-col gap-1.5">
          <Combobox
            :label="__('Assignee')"
            :options="assigneeOptions"
            :placeholder="__('Unassigned')"
            :loading="!membersLoaded || assignable.loading"
            :model-value="form.assigned_to || UNASSIGNED"
            @update:model-value="
              (v: string | null) => {
                assigneeTouched = true;
                form.assigned_to = v && v !== UNASSIGNED ? v : '';
              }
            "
          />
          <p v-if="assigneeIsNew" class="text-p-xs text-ink-gray-5">
            {{ __("They'll be added to the project as a Developer.") }}
          </p>
        </div>

        <FormControl
          v-model="form.category"
          type="select"
          :label="__('Category')"
          :options="categoryOptions()"
        />

        <FormControl
          v-model="form.priority"
          type="select"
          :label="__('Priority')"
          :options="priorityOptions()"
        />

        <EstimateInput
          v-model="form.estimated_hours"
          :label="__('Estimate')"
          due-or-estimate
        />

        <TextInput v-model="form.due_date" type="date" :label="__('Due date')">
          <template #label>
            {{ __("Due date") }}
            <RequiredMark
              :hint="__('(a due date or an estimate is required)')"
            />
          </template>
        </TextInput>
        <DueDateNote :date="form.due_date" class="sm:col-span-2" />
        <p
          v-if="!hasDueOrEstimate(form.due_date, form.estimated_hours)"
          class="text-p-xs text-ink-gray-6 sm:col-span-2"
        >
          {{ dueOrEstimateHint() }}
        </p>
      </div>

      <FormControl
        v-model="form.depends_on_task"
        type="select"
        :label="__('Depends on')"
        :options="dependencyOptions"
        :disabled="!openTasks.data && !openTasks.error"
        :description="
          __(
            'Optional. The task can\'t start or finish until this one is done.'
          )
        "
      />

      <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <FormControl
          v-model="form.is_key"
          type="checkbox"
          :label="__('Key task')"
          :description="
            __('Key tasks are highlighted in My Work and the overview')
          "
        />
        <FormControl
          v-model="form.is_milestone"
          type="checkbox"
          :label="__('Milestone')"
          :description="
            __('Milestones are listed on the project dashboard by due date')
          "
        />
      </div>

      <PendingAttachments
        ref="pendingAttachments"
        v-model="files"
        :rules="rules.data"
        :rules-error="!!rules.error"
        :disabled="busy"
      />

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
          :label="
            attaching
              ? __(
                  'Attaching {0} of {1}…',
                  String(attaching),
                  String(files.length)
                )
              : __('Create task')
          "
          :loading="busy"
          :disabled="
            !form.task_name.trim() ||
            !project ||
            !hasDueOrEstimate(form.due_date, form.estimated_hours)
          "
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { useOnLeave } from "@/composables/onLeave";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import {
  Button,
  Combobox,
  Dialog,
  FormControl,
  TextInput,
  createResource,
  toast,
} from "frappe-ui";
import { computed, reactive, ref, useId, watch } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import {
  categoryOptions,
  dueOrEstimateHint,
  hasDueOrEstimate,
  isAiDrafted,
  priorityOptions,
} from "../taskMeta";
import DueDateNote from "@/components/DueDateNote.vue";
import RequiredMark from "@/components/RequiredMark.vue";
import EstimateInput from "./EstimateInput.vue";
import PendingAttachments from "./PendingAttachments.vue";
import { uploadTaskFile } from "../taskAttachments";
import TaskDescriptionField, {
  type DraftContext,
} from "./TaskDescriptionField.vue";

interface Member {
  user: string;
  full_name?: string;
}

const props = defineProps<{
  open: boolean;
  /** Without one, the dialog asks which of the person's projects the task is for. */
  projectId?: string;
  /** Existing phase names, offered as suggestions. */
  phases?: string[];
  defaultPhase?: string;
}>();

const emit = defineEmits<{
  "update:open": [value: boolean];
  created: [task: Record<string, any>];
}>();

const formId = `tasky-new-task-${useId()}`;

const pickedProject = ref<string | null>(null);
const project = computed(() => props.projectId || pickedProject.value || "");

const projects = createResource({
  url: "helpdesk.tasky.api.get_projects",
  // shown inline in the dialog
  onError() {},
});

// add_task only takes projects the person is on; closed ones get no new work
const projectOptions = computed(() =>
  (
    (projects.data ?? []) as {
      name: string;
      project_name?: string;
      customer?: string;
      status?: string;
      can_add_tasks?: boolean;
    }[]
  )
    .filter((p) => p.can_add_tasks && (p.status || "Open") === "Open")
    .map((p) => ({
      label: p.project_name || p.name,
      value: p.name,
      description: p.customer || p.name,
    }))
);

const form = reactive({
  task_name: "",
  description: "",
  phase: "",
  category: "Functional",
  priority: "Medium",
  estimated_hours: 0 as number | string,
  due_date: "",
  assigned_to: "",
  is_key: false,
  is_milestone: false,
  depends_on_task: "",
});

const auth = useAuthStore();
// once the person picks an assignee (even Unassigned), the default never overrides it
const assigneeTouched = ref(false);

// what the AI wrote into the description, so an unedited draft is saved as AI drafted
const aiText = ref<string | null>(null);

const draftContext = computed<DraftContext>(() => ({
  task_name: form.task_name,
  project: project.value,
  category: form.category,
  phase: form.phase.trim(),
  priority: form.priority,
  estimated_hours: Number(form.estimated_hours) || 0,
  assigned_to: form.assigned_to,
}));

function resetForm() {
  form.task_name = "";
  form.description = "";
  aiText.value = null;
  form.phase = props.defaultPhase ?? "";
  form.category = "Functional";
  form.priority = "Medium";
  form.estimated_hours = 0;
  form.due_date = "";
  form.assigned_to = "";
  assigneeTouched.value = false;
  form.is_key = false;
  form.is_milestone = false;
  form.depends_on_task = "";
}

const projectDetail = createResource({
  url: "helpdesk.tasky.api.get_project_detail",
  makeParams: () => ({ project: project.value }),
});

const openTasks = createResource({
  url: "helpdesk.tasky.api.get_project_tasks",
  makeParams: () => ({ project: project.value }),
  onError() {},
});

const dependencyOptions = computed(() => [
  {
    label:
      openTasks.data || !project.value
        ? __("No dependency")
        : __("Loading tasks…"),
    value: "",
  },
  ...((openTasks.data ?? []) as { name: string; subject: string }[]).map(
    (t) => ({ label: t.subject, value: t.name })
  ),
]);

const members = computed<Member[]>(() => projectDetail.data?.users ?? []);
const membersLoaded = computed(
  () => !project.value || !!projectDetail.data || !!projectDetail.error
);

// active agents with enabled accounts; deleted or disabled people never appear
const assignable = createResource({
  url: "helpdesk.tasky.api.get_users",
});

const assignableUsers = computed(
  () => (assignable.data ?? []) as { name: string; full_name?: string }[]
);
const { leaveLabel } = useOnLeave();

const memberIds = computed(() => new Set(members.value.map((m) => m.user)));

const UNASSIGNED = "__unassigned__";

// team first; anyone else picked here joins the team as a Developer
const assigneeOptions = computed(() => {
  const toOption = (u: { name: string; full_name?: string }) => ({
    label: u.full_name || u.name,
    value: u.name,
    description: leaveLabel(u.name) || u.name,
  });
  const team = assignableUsers.value.filter((u) => memberIds.value.has(u.name));
  const others = assignableUsers.value.filter(
    (u) => !memberIds.value.has(u.name)
  );
  // only who runs the project or its department brings new people onto the team
  const canBringIn = !!projectDetail.data?.can_bring_in_people;
  return [
    { label: __("Unassigned"), value: UNASSIGNED },
    ...(team.length
      ? [{ group: __("Project team"), options: team.map(toOption) }]
      : []),
    ...(others.length && canBringIn
      ? [{ group: __("Other agents"), options: others.map(toOption) }]
      : []),
  ];
});

// the person creating the task is its assignee by default when they're on the project
// team; someone outside it would be added as a Developer, so they pick that themselves
watch([assignableUsers, memberIds], () => {
  if (assigneeTouched.value || form.assigned_to || !props.open) return;
  const me = auth.userId;
  if (
    memberIds.value.has(me) &&
    assignableUsers.value.some((u) => u.name === me)
  )
    form.assigned_to = me;
});

// an assignee picked for another project stays only if this one can take them:
// they're on its team, or the person may bring them onto it
watch(
  () => projectDetail.data,
  (detail) => {
    if (
      detail &&
      form.assigned_to &&
      !memberIds.value.has(form.assigned_to) &&
      !detail.can_bring_in_people
    )
      form.assigned_to = "";
  }
);

const assigneeIsNew = computed(
  () => !!form.assigned_to && !memberIds.value.has(form.assigned_to)
);

const phaseOptions = computed(() =>
  [...new Set((props.phases ?? []).filter(Boolean))].sort((a, b) =>
    a.localeCompare(b)
  )
);

// images and videos picked before the task exists; uploaded once it's created
const files = ref<File[]>([]);
const pendingAttachments = ref<InstanceType<typeof PendingAttachments> | null>(
  null
);
// the file being uploaded (1-based), 0 when none
const attaching = ref(0);
const busy = computed(() => addTask.loading || attaching.value > 0);

const rules = createResource({
  url: "helpdesk.api.task_attachments.attachment_rules",
  cache: "tasky-attachment-rules",
  // the picker says it couldn't load them
  onError() {},
});

// the task is created already, so a file that fails doesn't stop the others or the dialog
// from closing; the toast names them so they can be added from the task's details
async function attachFiles(task: string) {
  const failed: string[] = [];
  for (const [i, file] of files.value.entries()) {
    attaching.value = i + 1;
    try {
      await uploadTaskFile(task, file);
    } catch (e: any) {
      failed.push(e?.message || file.name);
    }
  }
  attaching.value = 0;
  return failed;
}

const addTask = createResource({
  url: "helpdesk.tasky.api.add_task",
  async onSuccess(data: Record<string, any>) {
    const failed = files.value.length ? await attachFiles(data.name) : [];
    if (failed.length)
      toast.warning(
        __(
          "Task created, but some files weren't attached: {0}. Add them from the task's details.",
          failed.join(" ")
        )
      );
    else toast.success(__("Task created"));
    emit("created", data);
    emit("update:open", false);
  },
  // shown inline in the dialog instead of the global error toast
  onError() {},
});

const errorMessage = computed(() => {
  const err = addTask.error as { messages?: string[]; message?: string } | null;
  if (!err) return "";
  return err.messages?.length
    ? err.messages.join(" ")
    : err.message || __("Couldn't create the task.");
});

watch(
  () => props.open,
  (open) => {
    if (!open) return;
    resetForm();
    files.value = [];
    pendingAttachments.value?.reset();
    rules.fetch();
    addTask.reset();
    pickedProject.value = null;
    if (props.projectId) {
      projectDetail.reload();
      openTasks.reload();
    } else {
      projects.reload();
    }
    assignable.reload();
  },
  { immediate: true }
);

// the team, dependencies and default assignee all belong to the picked project
watch(pickedProject, (picked) => {
  form.depends_on_task = "";
  if (!assigneeTouched.value) form.assigned_to = "";
  // a late answer for the previous project would otherwise land after the reset
  projectDetail.abort();
  openTasks.abort();
  projectDetail.reset();
  openTasks.reset();
  if (!picked) return;
  projectDetail.reload();
  openTasks.reload();
});

function submit() {
  if (!form.task_name.trim() || !project.value || busy.value) return;
  addTask.submit({
    project: project.value,
    task_name: form.task_name.trim(),
    description: form.description,
    phase: form.phase.trim(),
    category: form.category,
    priority: form.priority,
    estimated_hours: Number(form.estimated_hours) || 0,
    assigned_to: form.assigned_to,
    due_date: form.due_date || null,
    is_key: form.is_key,
    is_milestone: form.is_milestone,
    depends_on_task: form.depends_on_task || null,
    ai_description: isAiDrafted(form.description, aiText.value),
  });
}
</script>
