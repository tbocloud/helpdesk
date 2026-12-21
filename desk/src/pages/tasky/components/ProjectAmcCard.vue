<template>
  <!-- only for projects with an AMC status or an AMC contract (docs/support-contracts.md) -->
  <SectionCard
    v-if="amc.data && (amc.data.amc_status || amc.data.contracts.length)"
    :title="__('AMC')"
    :description="
      __(
        'The project head is reminded by email before the contract ends; the days are set in Settings → Tasks.'
      )
    "
  >
    <template #actions>
      <TaskyBadge
        v-if="amc.data.amc_status"
        :label="__(amc.data.amc_status)"
        :tone="amc.data.amc_status === 'Under AMC' ? 'success' : 'warning'"
        :icon="
          amc.data.amc_status === 'Under AMC'
            ? LucideShieldCheck
            : LucideTriangleAlert
        "
      />
      <Button
        v-if="canCreate"
        :variant="amc.data.contracts.length ? 'subtle' : 'solid'"
        :label="
          amc.data.contracts.length
            ? __('Renew AMC')
            : __('Create AMC contract')
        "
        @click="openDialog(null)"
      >
        <template #prefix>
          <LucidePlus class="size-4" aria-hidden="true" />
        </template>
      </Button>
    </template>

    <p
      v-if="!amc.data.contracts.length"
      class="px-4 py-6 text-center text-p-sm text-ink-gray-6"
    >
      {{
        !amc.data.customer
          ? __(
              "Set the project's customer in Edit project to create its AMC contract."
            )
          : amc.data.can_manage
          ? __("No AMC contract yet.")
          : __(
              "No AMC contract yet. A project manager or Agent Manager creates it."
            )
      }}
    </p>
    <ul v-else role="list" class="divide-y divide-outline-gray-1">
      <li
        v-for="c in amc.data.contracts"
        :key="c.name"
        class="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3"
      >
        <div class="min-w-0 flex-1">
          <div class="flex items-center gap-2">
            <span class="truncate text-[13px] font-medium text-ink-gray-9">
              {{ c.contract_name }}
            </span>
            <TaskyBadge
              :label="__(c.status)"
              :tone="c.status === 'Active' ? 'success' : 'neutral'"
            />
          </div>
          <div
            class="mt-1 flex flex-wrap items-center gap-x-3 text-sm text-ink-gray-6"
          >
            <span class="tabular-nums">{{
              periodText({ start: c.start_date, end: c.end_date })
            }}</span>
            <span
              v-if="c.status === 'Active' && c.days_left >= 0"
              class="flex items-center gap-1 tabular-nums"
              :class="c.days_left <= 7 ? 'text-warning' : ''"
            >
              <LucideClock
                v-if="c.days_left <= 7"
                class="size-3.5"
                aria-hidden="true"
              />
              {{ endsText(c.days_left) }}
            </span>
          </div>
        </div>
        <div v-if="amc.data.can_manage" class="flex shrink-0 gap-2">
          <Button
            :label="__('Generate agreement')"
            :loading="generating === c.name"
            @click="generate(c.name)"
          >
            <template #prefix>
              <LucideFileText class="size-4" aria-hidden="true" />
            </template>
          </Button>
          <Button
            variant="ghost"
            :label="__('Edit')"
            :aria-label="__('Edit {0}', c.contract_name)"
            @click="openDialog(c)"
          >
            <template #icon>
              <LucidePencil class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </div>
      </li>
    </ul>
  </SectionCard>
  <div
    v-else-if="amc.error"
    role="alert"
    class="flex items-center justify-between gap-3 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3 text-p-sm text-ink-gray-7"
  >
    <span class="flex items-center gap-2">
      <LucideCircleAlert class="size-4 text-danger" aria-hidden="true" />
      {{ errorText(amc.error, __("Couldn't load the project's AMC.")) }}
    </span>
    <Button :label="__('Retry')" @click="amc.reload()" />
  </div>

  <SupportContractDialog
    v-if="dialog.open && amc.data?.customer"
    v-model:open="dialog.open"
    :customer="amc.data.customer"
    :contract="dialog.contract"
    :project="dialog.contract ? null : { name: projectId, label: projectLabel }"
    @saved="onSaved"
  />
</template>

<script setup lang="ts">
import SupportContractDialog from "@/components/customer/SupportContractDialog.vue";
import SectionCard from "@/components/SectionCard.vue";
import TaskyBadge from "@/components/TaskyBadge.vue";
import {
  AMC_STATUSES,
  periodText,
  type SupportContract,
} from "@/composables/supportHours";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, call, createResource, toast } from "frappe-ui";
import { computed, reactive, ref, watch } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideClock from "~icons/lucide/clock";
import LucideFileText from "~icons/lucide/file-text";
import LucidePencil from "~icons/lucide/pencil";
import LucidePlus from "~icons/lucide/plus";
import LucideShieldCheck from "~icons/lucide/shield-check";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";

const props = defineProps<{
  projectId: string;
  /** the project's name, for a new contract's name */
  projectLabel: string;
}>();

const emit = defineEmits<{ changed: [] }>();

interface ProjectAmc {
  amc_status: typeof AMC_STATUSES[number] | null;
  customer: string | null;
  can_manage: boolean;
  contracts: (SupportContract & { days_left: number })[];
}

const amc = createResource({
  url: "helpdesk.api.support_contracts.get_project_amc",
  makeParams: () => ({ project: props.projectId }),
  onError() {},
});

watch(
  () => props.projectId,
  (project) => project && amc.reload(),
  { immediate: true }
);

defineExpose({ reload: () => amc.reload() });

const data = computed(() => amc.data as ProjectAmc | null);

// a new contract (or a renewal) once the project is under AMC
const canCreate = computed(
  () =>
    !!data.value?.can_manage && !!data.value.customer && !!data.value.amc_status
);

function endsText(days: number): string {
  if (days === 0) return __("Ends today");
  if (days === 1) return __("Ends tomorrow");
  return __("Ends in {0} days", String(days));
}

const dialog = reactive<{ open: boolean; contract: SupportContract | null }>({
  open: false,
  contract: null,
});

function openDialog(contract: SupportContract | null) {
  dialog.contract = contract;
  dialog.open = true;
}

function onSaved() {
  amc.reload();
  // the contract may have changed the project's AMC status
  emit("changed");
}

const generating = ref<string | null>(null);

async function generate(contract: string) {
  generating.value = contract;
  try {
    const file: { file_url: string } = await call(
      "helpdesk.api.support_contracts.generate_amc_agreement",
      { contract }
    );
    window.open(file.file_url, "_blank", "noopener");
    toast.success(__("Agreement saved in the project's files"));
  } catch (e) {
    toast.error(errorText(e, __("Couldn't generate the agreement.")));
  } finally {
    generating.value = null;
  }
}
</script>
