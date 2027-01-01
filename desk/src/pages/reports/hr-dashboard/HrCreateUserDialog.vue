<template>
  <!-- the employee's hub account, made now from their record (docs/employee-onboarding.md,
       "From the Employee record"): the job picks where they start and what they see -->
  <Dialog
    :open="open"
    :dismissible="!create.loading"
    size="4xl"
    bare
    @update:open="emit('update:open', $event)"
  >
    <form class="flex flex-col" @submit.prevent="submit">
      <header
        class="flex items-center gap-4 border-b border-outline-gray-1 px-5 py-5 sm:px-8 sm:pb-6 sm:pt-7"
      >
        <PersonAvatar :name="fullName || email" size="xl" />
        <div class="flex min-w-0 flex-1 flex-col gap-1">
          <DialogTitle
            class="text-2xl font-bold tracking-tight text-ink-gray-9"
          >
            {{ __("Create user") }}
          </DialogTitle>
          <DialogDescription class="text-p-sm text-ink-gray-7">
            {{
              __(
                "Their hub account and ERP user are made now. They get an email to set their password and can sign in straight away."
              )
            }}
          </DialogDescription>
        </div>
        <Button
          variant="ghost"
          :aria-label="__('Close')"
          :disabled="create.loading"
          @click="emit('update:open', false)"
        >
          <template #icon><LucideX class="size-5" /></template>
        </Button>
      </header>

      <div class="flex flex-col gap-5 px-5 py-6 sm:px-8">
        <section class="flex flex-col gap-3.5" aria-labelledby="job-heading">
          <h3 id="job-heading" class="flex items-center gap-3">
            <span
              class="flex size-[26px] items-center justify-center rounded-full bg-brand text-sm font-bold text-brand-on"
              aria-hidden="true"
              >1</span
            >
            <span class="text-base font-semibold text-ink-gray-9">{{
              __("Job")
            }}</span>
            <span class="text-sm text-ink-gray-6">{{
              __("Picks their team and what they see")
            }}</span>
          </h3>
          <div
            class="flex flex-wrap gap-2.5"
            role="group"
            aria-labelledby="job-heading"
          >
            <button
              v-for="job in jobs"
              :key="job.value"
              type="button"
              class="inline-flex h-10 items-center rounded-full border px-[18px] text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
              :class="
                job.value === picked
                  ? 'border-transparent bg-brand text-brand-on'
                  : 'border-outline-gray-3 bg-surface-base text-ink-gray-8 hover:bg-surface-gray-2'
              "
              :aria-pressed="job.value === picked"
              @click="picked = job.value"
            >
              {{ job.label }}
            </button>
          </div>
          <p v-if="jobHelp" class="text-p-sm text-ink-gray-6">{{ jobHelp }}</p>
        </section>

        <section
          class="grid gap-x-5 gap-y-4 rounded-2xl border border-outline-gray-2 bg-surface-gray-1 p-5 sm:grid-cols-2"
          :aria-label="__('Their details')"
        >
          <label class="flex flex-col gap-2">
            <span class="text-sm font-semibold text-ink-gray-8"
              >{{ __("First name") }} <span class="text-danger">*</span></span
            >
            <TextInput
              v-model="firstName"
              size="lg"
              required
              autocomplete="off"
            />
          </label>
          <label class="flex flex-col gap-2">
            <span class="text-sm font-semibold text-ink-gray-8">{{
              __("Last name")
            }}</span>
            <TextInput v-model="lastName" size="lg" autocomplete="off" />
          </label>
          <div class="flex flex-col gap-2">
            <span class="text-sm font-semibold text-ink-gray-8"
              >{{ __("Company email") }}
              <span class="text-danger">*</span></span
            >
            <span
              class="flex h-10 items-center truncate rounded-lg border border-outline-gray-2 bg-surface-gray-2 px-3 font-mono text-sm text-ink-gray-8"
              >{{ email }}</span
            >
            <span class="text-p-xs text-ink-gray-6">{{
              __("Their Microsoft 365 account: they sign in with it.")
            }}</span>
          </div>
          <label class="flex flex-col gap-2 self-start">
            <span class="text-sm font-semibold text-ink-gray-8">{{
              __("Mobile")
            }}</span>
            <TextInput
              v-model="mobile"
              type="tel"
              size="lg"
              autocomplete="off"
            />
          </label>
          <div class="flex flex-col gap-2">
            <span class="text-sm font-semibold text-ink-gray-8">{{
              __("Team")
            }}</span>
            <span
              class="flex h-10 items-center rounded-lg border border-outline-gray-2 bg-surface-gray-2 px-3 text-sm text-ink-gray-8"
              >{{ teamLabel }}</span
            >
            <span class="text-p-xs text-ink-gray-6">{{ teamHelp }}</span>
          </div>
          <label class="flex flex-col gap-2 self-start">
            <span class="text-sm font-semibold text-ink-gray-8">{{
              __("Company")
            }}</span>
            <FormControl
              v-model="division"
              type="select"
              size="lg"
              :options="companyOptions"
              :disabled="companyOptions.length < 2"
            />
            <span class="text-p-xs text-ink-gray-6">{{
              division
                ? __("They join it as {0}.", jobLabel || __("Employee"))
                : __("They join no company.")
            }}</span>
          </label>
        </section>

        <p
          v-if="division"
          class="flex items-center gap-2 rounded-xl border-[1.5px] border-dashed border-outline-gray-3 px-4 py-3 text-p-sm text-ink-gray-6"
        >
          <LucideLock class="size-4 shrink-0" aria-hidden="true" />
          {{
            __(
              "Company Super Admin is given only by an admin, in Settings → Companies → People."
            )
          }}
        </p>

        <section
          class="flex flex-col gap-4 rounded-2xl border border-outline-gray-2 bg-surface-base p-5"
          aria-labelledby="gets-heading"
        >
          <h3 id="gets-heading" class="flex flex-wrap items-center gap-3">
            <span
              class="flex size-[26px] items-center justify-center rounded-full bg-brand text-sm font-bold text-brand-on"
              aria-hidden="true"
              >2</span
            >
            <span class="text-base font-semibold text-ink-gray-9">{{
              __("They get")
            }}</span>
            <span class="text-sm text-ink-gray-6">{{
              __("What the job gives, on each site")
            }}</span>
          </h3>
          <dl class="flex flex-col gap-3" aria-live="polite">
            <div
              v-for="site in given"
              :key="site.label"
              class="flex flex-col gap-1.5 sm:flex-row sm:gap-4"
            >
              <dt class="shrink-0 pt-1 text-sm text-ink-gray-6 sm:w-32">
                {{ site.label }}
              </dt>
              <dd class="flex flex-wrap gap-1.5">
                <span
                  v-for="chip in site.chips"
                  :key="chip.label"
                  class="inline-flex h-7 items-center rounded-full px-3 text-sm"
                  :class="
                    chip.strong
                      ? 'border border-brand-soft-border bg-brand-soft text-brand-ink'
                      : 'bg-surface-gray-2 text-ink-gray-8'
                  "
                  :title="chip.title"
                  >{{ chip.label }}</span
                >
              </dd>
            </div>
          </dl>
          <p
            v-if="erpRoles.length"
            class="flex items-start gap-2 rounded-xl bg-surface-gray-1 px-3.5 py-3 text-p-sm text-ink-gray-7"
          >
            <LucideShieldCheck
              class="mt-0.5 size-4 shrink-0 text-ink-gray-6"
              aria-hidden="true"
            />
            {{
              __(
                "No System Manager: the ERP site's users and settings stay with its admins."
              )
            }}
          </p>
          <p class="text-p-xs text-ink-gray-6">
            {{
              __(
                "The hub shows them only what the job opens. Their roles on the ERP site decide what they can do there, not what the hub shows."
              )
            }}
          </p>
        </section>

        <p
          v-if="create.error"
          class="rounded-lg bg-danger-soft px-3 py-2.5 text-p-sm text-danger"
          role="alert"
        >
          {{ errorText(create.error, __("The account wasn't made.")) }}
        </p>
      </div>

      <footer
        class="flex justify-end border-t border-outline-gray-1 bg-surface-gray-1 px-5 py-4 sm:px-8"
      >
        <div class="flex shrink-0 gap-3">
          <Button
            size="lg"
            :label="__('Cancel')"
            :disabled="create.loading"
            @click="emit('update:open', false)"
          />
          <Button
            type="submit"
            size="lg"
            variant="solid"
            :label="__('Create user')"
            :disabled="!firstName.trim() || onboarding.loading"
            :loading="create.loading"
          />
        </div>
      </footer>
    </form>
  </Dialog>
</template>

<script setup lang="ts">
import { ONBOARDING_API } from "@/components/Settings/agents";
import { TEAM_HELP, TEAMS } from "@/components/Settings/teams";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import PersonAvatar from "@/components/PersonAvatar.vue";
import {
  Button,
  createResource,
  Dialog,
  FormControl,
  TextInput,
} from "frappe-ui";
import { DialogDescription, DialogTitle } from "reka-ui";
import { computed, ref, watch } from "vue";
import LucideLock from "~icons/lucide/lock";
import LucideShieldCheck from "~icons/lucide/shield-check";
import LucideX from "~icons/lucide/x";

interface CompanyRole {
  name: string;
  role_name: string;
  preset: string | null;
  description: string | null;
  /** the wall it puts them on */
  team: string | null;
  /** the sales role it also gives on the ERP site */
  erp_role: string | null;
  /** the other roles it gives there */
  erp_roles: string[];
  /** the menu's names of the pages it opens */
  pages: string[];
}

const props = defineProps<{
  open: boolean;
  employee: string;
  /** the Microsoft 365 email: the account's ID */
  email: string;
  /** the Employee record, to fill the form */
  record: Record<string, any>;
}>();
const emit = defineEmits<{
  (e: "update:open", open: boolean): void;
  (e: "created", summary: string, erpProblems: string[]): void;
}>();

const auth = useAuthStore();
const onboarding = createResource({
  url: `${ONBOARDING_API}.get_onboarding`,
  auto: true,
});

const firstName = ref("");
const lastName = ref("");
const mobile = ref("");
const division = ref("");
/** a company role's name, or a team's wall without a company */
const picked = ref("");

// the companies the person may add people to (employee_onboarding.user_divisions)
const companyOptions = computed(() => [
  ...Object.keys(onboarding.data?.roles ?? {}).map((name) => ({
    value: name,
    label: auth.divisions.find((d) => d.name === name)?.division_name ?? name,
  })),
  { value: "", label: __("No company") },
]);
const companyRoles = computed<CompanyRole[]>(
  () => onboarding.data?.roles?.[division.value] ?? []
);
const jobs = computed(() =>
  division.value
    ? companyRoles.value.map((r) => ({ value: r.name, label: r.role_name }))
    : TEAMS
);
// with no company the job is the team, whose help shows under Team
const jobHelp = computed(
  () =>
    division.value &&
    companyRoles.value.find((r) => r.name === picked.value)?.description
);
const jobLabel = computed(
  () => jobs.value.find((j) => j.value === picked.value)?.label
);
// in a company the role's team is their wall; in none the job is the wall
const team = computed(() =>
  division.value
    ? companyRoles.value.find((r) => r.name === picked.value)?.team ?? ""
    : picked.value
);
// a company role without a team: its ticks alone decide what they see
const teamLabel = computed(() =>
  division.value && !team.value
    ? __("No team")
    : TEAMS.find((t) => t.value === team.value)?.label ?? team.value
);
const teamHelp = computed(() =>
  division.value && !team.value
    ? __("The role decides what they see.")
    : TEAM_HELP[team.value]
);
// in no company the Sales team is a Sales User there (employee_onboarding)
const erpRole = computed(() =>
  division.value
    ? companyRoles.value.find((r) => r.name === picked.value)?.erp_role
    : picked.value === "Sales Employee" && "Sales User"
);
const pickedRole = computed(() =>
  division.value
    ? companyRoles.value.find((r) => r.name === picked.value)
    : undefined
);
const erpRoles = computed(() => pickedRole.value?.erp_roles ?? []);
// the first pages by name, the rest counted
const SHOWN_PAGES = 4;

interface Chip {
  label: string;
  strong?: boolean;
  title?: string;
}

const given = computed(() => {
  const pages = pickedRole.value?.pages ?? [];
  const hub: Chip[] = [{ label: __("Agent") }];
  if (jobLabel.value) {
    const where = companyOptions.value.find(
      (c) => c.value && c.value === division.value
    )?.label;
    hub.push({
      label: where ? `${where}: ${jobLabel.value}` : jobLabel.value,
      strong: true,
    });
  }
  hub.push(...pages.slice(0, SHOWN_PAGES).map((label) => ({ label })));
  if (pages.length > SHOWN_PAGES)
    hub.push({
      label: __("+{0} pages", String(pages.length - SHOWN_PAGES)),
      title: pages.slice(SHOWN_PAGES).join(", "),
    });
  // the employee record's User ID gives Employee there (employee_onboarding.link_erp_user)
  const erp: Chip[] = [
    ...erpRoles.value.map((label) => ({ label, strong: true })),
    ...(erpRole.value ? [{ label: erpRole.value, strong: true }] : []),
    { label: __("Employee") },
  ];
  return [
    { label: __("On the hub"), chips: hub },
    { label: __("On the ERP site"), chips: erp },
  ];
});
const fullName = computed(() =>
  [firstName.value, lastName.value].filter(Boolean).join(" ").trim()
);
const gets = computed(
  () =>
    [
      __("Agent"),
      jobLabel.value,
      companyOptions.value.find((c) => c.value && c.value === division.value)
        ?.label,
    ].filter(Boolean) as string[]
);

// each time it opens: the record's details, and the company the person works in now
watch(
  () => props.open,
  (open) => {
    if (!open) return;
    firstName.value = props.record.first_name ?? "";
    lastName.value = props.record.last_name ?? "";
    mobile.value = props.record.cell_number ?? "";
    create.reset();
    pickCompany();
  },
  { immediate: true }
);
watch(() => onboarding.data, pickCompany);
watch(division, suggestJob);

function pickCompany() {
  const companies = Object.keys(onboarding.data?.roles ?? {});
  division.value = companies.includes(auth.activeDivision ?? "")
    ? auth.activeDivision!
    : companies[0] ?? "";
  suggestJob();
}

// the walls a department or designation names
const WALL_WORDS: [string, string][] = [
  ["digital", "DM Employee"],
  ["erp", "ERP Employee"],
  ["sales", "Sales Employee"],
];

/** the job the designation names (DM Coordinator), else the department's team, else
 * the company's Employee role; HR can change it */
function suggestJob() {
  const text = `${props.record.designation ?? ""} ${
    props.record.department ?? ""
  }`.toLowerCase();
  const wall = WALL_WORDS.find(([word]) => text.includes(word))?.[1] ?? "";
  if (!division.value) {
    picked.value = wall;
    return;
  }
  const roles = companyRoles.value;
  const named = roles
    .filter(
      (r) =>
        r.preset !== "Employee" &&
        (text.includes(r.role_name.toLowerCase()) ||
          // the designation of the people the Content Team role is for
          (r.preset === "Content Team" && text.includes("content writer")))
    )
    .sort((a, b) => b.role_name.length - a.role_name.length)[0];
  picked.value =
    (
      named ??
      (wall && roles.find((r) => r.preset === wall)) ??
      roles.find((r) => r.preset === "Employee") ??
      roles[0]
    )?.name ?? "";
}

const create = createResource({
  url: `${ONBOARDING_API}.create_hub_account`,
  onSuccess(data: { erp_problems?: string[] }) {
    emit("created", gets.value.slice(1).join(" · "), data?.erp_problems ?? []);
    emit("update:open", false);
  },
});

function submit() {
  if (!firstName.value.trim() || create.loading) return;
  create.submit({
    employee: props.employee,
    first_name: firstName.value.trim(),
    last_name: lastName.value.trim(),
    mobile: mobile.value.trim(),
    division: division.value || undefined,
    company_role: division.value ? picked.value : undefined,
    wall: division.value ? undefined : picked.value || undefined,
  });
}
</script>
