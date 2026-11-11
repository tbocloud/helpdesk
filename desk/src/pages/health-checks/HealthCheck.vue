<template>
  <div class="flex h-full flex-col">
    <LayoutHeader>
      <template #left-header>
        <div class="flex min-w-0 items-center gap-2">
          <router-link
            :to="{ name: 'HealthChecks' }"
            class="shrink-0 text-lg-medium text-ink-gray-5 hover:text-ink-gray-7"
          >
            {{ __("Health checks") }}
          </router-link>
          <LucideChevronRight
            class="size-4 shrink-0 text-ink-gray-4"
            aria-hidden="true"
          />
          <h1 class="truncate text-lg-medium text-ink-gray-9">
            {{ check?.business_name || name }}
          </h1>
        </div>
      </template>
    </LayoutHeader>

    <div class="flex-1 overflow-y-auto overflow-x-hidden">
      <div class="mx-auto flex w-full max-w-3xl flex-col gap-4 px-4 py-5">
        <TaskyState
          v-if="detail.error && !detail.data"
          error
          :icon="LucideCircleAlert"
          :title="__('Couldn\'t open this health check')"
          :message="
            errorText(
              detail.error,
              __('It may not be yours to see, or it no longer exists.')
            )
          "
        >
          <Button
            :label="__('Back to health checks')"
            :route="{ name: 'HealthChecks' }"
          />
        </TaskyState>

        <div
          v-else-if="!check"
          class="flex flex-col gap-3"
          aria-busy="true"
          :aria-label="__('Loading')"
        >
          <div
            v-for="i in 3"
            :key="i"
            class="h-28 animate-pulse rounded-xl bg-surface-gray-2"
          />
        </div>

        <template v-else>
          <!-- the client -->
          <section :class="CARD" :aria-label="__('Client')">
            <h2 :class="HEADING">{{ __("Client") }}</h2>
            <dl class="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <dt :class="LABEL">{{ __("Contact") }}</dt>
                <dd class="text-base text-ink-gray-9">
                  {{ check.contact_name || "—" }}
                </dd>
              </div>
              <div>
                <dt :class="LABEL">{{ __("Phone") }}</dt>
                <dd class="text-base text-ink-gray-9">
                  <a
                    v-if="check.phone"
                    :href="`tel:${check.phone}`"
                    class="hover:underline"
                    >{{ check.phone }}</a
                  >
                  <template v-else>—</template>
                </dd>
              </div>
              <div class="min-w-0">
                <dt :class="LABEL">{{ __("Email") }}</dt>
                <dd class="truncate text-base text-ink-gray-9">
                  <a
                    v-if="check.email"
                    :href="`mailto:${check.email}`"
                    class="hover:underline"
                    >{{ check.email }}</a
                  >
                  <template v-else>—</template>
                </dd>
              </div>
            </dl>
            <div v-if="reports.length" class="flex flex-wrap gap-2 pt-1">
              <Button
                v-for="report in reports"
                :key="report.label"
                :label="__('Open {0} report', report.label)"
                @click="openReport(report.url)"
              >
                <template #prefix>
                  <LucideExternalLink class="size-4" aria-hidden="true" />
                </template>
              </Button>
            </div>
          </section>

          <!-- the lead -->
          <section :class="CARD" :aria-label="__('Lead')">
            <h2 :class="HEADING">{{ __("Lead") }}</h2>
            <template v-if="check.lead">
              <dl class="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div>
                  <dt :class="LABEL">{{ __("Lead") }}</dt>
                  <dd class="text-base text-ink-gray-9">
                    {{ check.lead_name || "—" }}
                  </dd>
                </div>
                <div>
                  <dt :class="LABEL">{{ __("Lead ID") }}</dt>
                  <dd class="font-mono text-sm text-ink-gray-8">
                    {{ check.lead }}
                  </dd>
                </div>
                <div>
                  <dt :class="LABEL">{{ __("Owner") }}</dt>
                  <dd class="text-base text-ink-gray-9">
                    {{ check.lead_owner_name || "—" }}
                  </dd>
                </div>
              </dl>
              <div class="flex flex-wrap gap-2 pt-1">
                <Button
                  :label="__('Open lead')"
                  :route="{ name: 'Lead', params: { leadId: check.lead } }"
                >
                  <template #prefix>
                    <LucideHandshake class="size-4" aria-hidden="true" />
                  </template>
                </Button>
              </div>
            </template>
            <template v-else>
              <p class="text-p-sm text-ink-gray-6">
                {{
                  detail.data?.can_make_leads
                    ? __(
                        "No lead yet. Create one from this check; whoever owns it then sees the check in their Health checks."
                      )
                    : __("No lead yet.")
                }}
              </p>
              <div
                v-if="detail.data?.can_make_leads"
                class="flex flex-wrap gap-2"
              >
                <Button
                  variant="solid"
                  :label="__('Create lead')"
                  @click="showNewLead = true"
                >
                  <template #prefix>
                    <LucidePlus class="size-4" aria-hidden="true" />
                  </template>
                </Button>
              </div>
              <form
                v-if="detail.data?.can_link_lead"
                class="flex flex-wrap items-end gap-2 border-t border-outline-gray-1 pt-3"
                @submit.prevent="linkLead()"
              >
                <FormControl
                  v-model="leadId"
                  type="text"
                  class="min-w-0 flex-1"
                  :label="__('Or link a lead that already exists')"
                  :placeholder="
                    mirror
                      ? __(
                          'Search a lead by name, company, phone or email, or type its ID'
                        )
                      : __('Lead ID, e.g. CRM-LEAD-2026-00012')
                  "
                  autocomplete="off"
                />
                <Button
                  type="submit"
                  :label="__('Link lead')"
                  :loading="linking"
                  :disabled="!leadId.trim()"
                />
                <!-- matches from the hub's copy of the ERP's leads (docs/lead-mirror.md) -->
                <ul
                  v-if="matches.length"
                  role="list"
                  class="w-full divide-y divide-outline-gray-1 rounded-lg border border-outline-gray-2"
                  :aria-label="__('Matching leads')"
                >
                  <li v-for="lead in matches" :key="lead.name">
                    <button
                      type="button"
                      class="flex w-full flex-wrap items-center gap-x-3 gap-y-0.5 px-3 py-2 text-left hover:bg-surface-gray-1 focus-visible:bg-surface-gray-1 focus-visible:outline-none"
                      :disabled="linking"
                      @click="linkLead(lead.name)"
                    >
                      <span
                        class="min-w-0 flex-1 truncate text-base text-ink-gray-9"
                      >
                        {{ lead.lead_name || lead.name }}
                        <span v-if="lead.company_name" class="text-ink-gray-6"
                          >· {{ lead.company_name }}</span
                        >
                      </span>
                      <span class="text-p-xs text-ink-gray-6">
                        {{
                          [lead.lead_owner_name, lead.tbo_stage, lead.name]
                            .filter(Boolean)
                            .join(" · ")
                        }}
                      </span>
                    </button>
                  </li>
                </ul>
              </form>
            </template>
          </section>

          <!-- what the client told us at the end of their checks -->
          <section
            v-if="
              check.problem_summary || check.client_note || check.voice_note
            "
            :class="CARD"
            :aria-label="__('What they told us')"
          >
            <h2 :class="HEADING">{{ __("What they told us") }}</h2>
            <p
              v-if="check.problem_summary"
              class="whitespace-pre-line text-p-base text-ink-gray-9"
            >
              {{ check.problem_summary }}
            </p>
            <div v-if="check.client_note">
              <p :class="LABEL">{{ __("In their own words") }}</p>
              <p class="whitespace-pre-line text-p-base text-ink-gray-8">
                {{ check.client_note }}
              </p>
            </div>
            <div v-if="check.voice_note">
              <p :class="LABEL">{{ __("Voice note") }}</p>
              <audio
                :src="check.voice_note"
                controls
                preload="none"
                class="w-full"
              />
            </div>
          </section>

          <section
            v-for="part in summaries"
            :key="part.label"
            :class="CARD"
            :aria-label="part.label"
          >
            <h2 :class="HEADING">{{ part.label }}</h2>
            <p class="whitespace-pre-line text-p-base text-ink-gray-9">
              {{ part.text }}
            </p>
          </section>
        </template>
      </div>
    </div>

    <HealthCheckLeadDialog
      v-if="check"
      v-model:open="showNewLead"
      :name="check.name"
      @created="detail.reload()"
    />
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import TaskyState from "@/components/TaskyState.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { watchDebounced } from "@vueuse/core";
import { Button, call, createResource, FormControl, toast } from "frappe-ui";
import { computed, ref, watch } from "vue";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideExternalLink from "~icons/lucide/external-link";
import LucideHandshake from "~icons/lucide/handshake";
import LucidePlus from "~icons/lucide/plus";
import HealthCheckLeadDialog from "./HealthCheckLeadDialog.vue";
import {
  HEALTH_CHECKS_API,
  isWebLink,
  reportsOf,
  type HealthCheckDetail,
  type LeadMatch,
} from "./healthChecks";

const props = defineProps<{ name: string }>();

const CARD =
  "flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-4";
const HEADING = "text-base-medium text-ink-gray-9";
const LABEL = "text-p-xs text-ink-gray-6";

const detail = createResource<HealthCheckDetail>({
  url: HEALTH_CHECKS_API.one,
  makeParams: () => ({ name: props.name }),
  auto: true,
});
watch(
  () => props.name,
  () => detail.reload()
);

const check = computed(() => detail.data?.check);
const reports = computed(() => (check.value ? reportsOf(check.value) : []));
const summaries = computed(() =>
  [
    { label: __("Stage 2 summary"), text: check.value?.stage2_summary },
    { label: __("ERP check summary"), text: check.value?.erp_summary },
  ].filter((part) => part.text)
);

function openReport(url: string) {
  // only real web links, read when clicked
  if (isWebLink(url)) window.open(url, "_blank", "noopener");
}

const showNewLead = ref(false);
const leadId = ref("");
const linking = ref(false);

// leads to pick while typing, from the hub's copy of the ERP's leads; without a copy on
// this site (mirror false) the person types the lead's ID
const mirror = ref(true);
const matches = ref<LeadMatch[]>([]);
let asked = 0;
watchDebounced(
  leadId,
  (text) => {
    const search = text.trim();
    const ask = ++asked;
    if (!detail.data?.can_link_lead || search.length < 2 || !mirror.value) {
      matches.value = [];
      return;
    }
    call(HEALTH_CHECKS_API.findLeads, { search })
      .then((found: { leads: LeadMatch[]; mirror: boolean }) => {
        if (ask !== asked) return; // a newer search is on its way
        mirror.value = found.mirror;
        matches.value = found.leads;
      })
      .catch(() => {
        if (ask === asked) matches.value = [];
      });
  },
  { debounce: 300 }
);

function linkLead(picked?: string) {
  const lead = (picked || leadId.value).trim();
  if (!lead || linking.value) return;
  matches.value = [];
  linking.value = true;
  call(HEALTH_CHECKS_API.setLead, { name: props.name, lead })
    .then((result: { lead_name?: string | null }) => {
      toast.success(
        result?.lead_name
          ? __("Linked to {0}", result.lead_name)
          : __("Lead {0} linked", lead)
      );
      leadId.value = "";
      detail.reload();
    })
    .catch((e: unknown) =>
      toast.error(errorText(e, __("Couldn't link that lead.")))
    )
    .finally(() => (linking.value = false));
}
</script>
