<template>
  <SettingsLayoutBase
    :title="__('Roles & permissions')"
    :description="
      __(
        'Each company has its own roles. Tick what a role can open and do, whose records it sees, and the roles it gives on the ERP site.'
      )
    "
    :loading="roles.loading && !roles.data"
    :error="roles.error"
    :dirty="dirty"
    :on-save="draft && !draft.is_super_admin ? save : undefined"
    :saving="saving"
    :save-disabled="!dirty || !draft?.role_name.trim()"
    @retry="roles.reload()"
  >
    <template v-if="companies.length > 1" #header-actions>
      <FormControl
        type="select"
        :model-value="division"
        :options="companies"
        :aria-label="__('Company')"
        class="w-44"
        @update:model-value="pickCompany"
      />
    </template>
    <template #content>
      <div v-if="roles.data" class="flex flex-wrap items-start gap-4">
        <nav
          :aria-label="__('Roles')"
          class="flex min-w-[12rem] flex-1 basis-48 flex-col gap-1 sm:max-w-[15rem]"
        >
          <p class="px-2 text-xs font-medium text-ink-gray-6">
            {{ __("Roles in {0}", String(companyName)) }}
          </p>
          <button
            v-for="role in roles.data.roles"
            :key="role.name"
            type="button"
            class="flex min-h-11 items-center gap-2 rounded-lg border px-2.5 py-1.5 text-left"
            :class="
              draft?.name === role.name
                ? 'border-brand-soft-border bg-brand-soft'
                : 'border-transparent hover:bg-surface-gray-2'
            "
            :aria-current="draft?.name === role.name ? 'true' : undefined"
            @click="pick(role)"
          >
            <span class="flex min-w-0 flex-1 flex-col">
              <span
                class="truncate text-sm font-medium"
                :class="
                  draft?.name === role.name
                    ? 'text-brand-ink'
                    : 'text-ink-gray-9'
                "
              >
                {{ role.role_name }}
              </span>
              <span class="truncate text-xs text-ink-gray-6">
                {{ role.description || " " }}
              </span>
            </span>
            <LucideLock
              v-if="role.is_super_admin"
              class="size-3.5 shrink-0 text-ink-gray-6"
              :aria-label="__('Built in, can\'t be changed')"
            />
            <span class="font-mono text-xs tabular-nums text-ink-gray-6">
              {{ role.people.length }}
            </span>
          </button>
          <Button
            class="mt-1"
            variant="outline"
            :label="__('New role')"
            @click="startNew()"
          >
            <template #prefix><LucidePlus class="size-4" /></template>
          </Button>
        </nav>

        <div
          v-if="draft"
          class="flex min-w-0 flex-[999_1_28rem] flex-col gap-4"
        >
          <section
            class="flex flex-wrap items-end gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
          >
            <FormControl
              v-model="draft.role_name"
              :label="__('Role name')"
              :disabled="draft.is_super_admin"
              class="min-w-[12rem] flex-1"
            />
            <FormControl
              v-model="draft.description"
              :label="__('What it is for')"
              :disabled="draft.is_super_admin"
              class="min-w-[12rem] flex-[2]"
            />
            <FormControl
              v-if="!draft.is_super_admin"
              v-model="draft.team"
              type="select"
              :label="__('Team')"
              :options="teamOptions"
              class="min-w-[12rem] flex-1"
            />
            <div class="flex gap-2">
              <Button
                :label="__('Duplicate')"
                :disabled="!draft.name"
                @click="duplicate()"
              />
              <Button
                v-if="draft.name && !draft.is_super_admin"
                theme="red"
                variant="outline"
                :label="__('Delete')"
                :disabled="peopleOf(draft.name).length > 0"
                :title="
                  peopleOf(draft.name).length > 0
                    ? __('Give its people another role first.')
                    : undefined
                "
                @click="remove()"
              />
            </div>
            <p
              v-if="!draft.is_super_admin"
              class="basis-full text-p-xs text-ink-gray-6"
            >
              {{ teamHelp }}
            </p>
          </section>

          <p
            v-if="draft.is_super_admin"
            class="flex items-start gap-2 rounded-lg bg-info-soft px-3 py-2.5 text-p-sm text-info"
          >
            <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            {{
              __(
                "The Company Super Admin sees and manages everything in {0}, these roles included. Duplicate it to make a role you can change.",
                String(companyName)
              )
            }}
          </p>
          <p
            v-if="erpProblems.length"
            class="flex flex-col gap-1 rounded-lg bg-warning-soft px-3 py-2.5 text-p-sm text-warning"
            role="status"
          >
            <span class="font-medium">{{
              __("Saved. The ERP site couldn't be set for:")
            }}</span>
            <span v-for="line in erpProblems" :key="line">{{ line }}</span>
          </p>

          <section
            class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
          >
            <h2 class="text-base font-semibold text-ink-gray-9">
              {{ __("This role also gives") }}
            </h2>
            <dl
              class="grid grid-cols-[repeat(auto-fit,minmax(13rem,1fr))] gap-x-4 gap-y-3"
              aria-live="polite"
            >
              <div v-for="site in givenRoles" :key="site.label">
                <dt class="text-xs text-ink-gray-6">{{ site.label }}</dt>
                <dd class="mt-1 text-sm font-medium text-ink-gray-9">
                  {{ site.roles }}
                </dd>
              </div>
            </dl>
            <div
              v-if="roles.data.on_erp && !draft.is_super_admin"
              class="flex flex-col gap-2.5 border-t border-outline-gray-1 pt-3"
            >
              <div class="flex flex-wrap items-baseline justify-between gap-2">
                <h3 class="text-sm font-semibold text-ink-gray-9">
                  {{ __("ERP site roles") }}
                </h3>
                <span class="text-xs text-ink-gray-6">{{
                  __("From the ERP site's own list")
                }}</span>
              </div>
              <ul
                v-if="draft.erp_roles.length"
                class="flex flex-wrap gap-2"
                :aria-label="__('ERP site roles')"
              >
                <li
                  v-for="erpRole in draft.erp_roles"
                  :key="erpRole"
                  class="inline-flex h-8 items-center gap-1 rounded-full border border-brand-soft-border bg-brand-soft pl-3 pr-1 text-sm text-brand-ink"
                >
                  {{ erpRole }}
                  <button
                    type="button"
                    class="flex size-6 items-center justify-center rounded-full hover:bg-surface-gray-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                    :aria-label="__('Remove {0}', erpRole)"
                    @click="removeErpRole(erpRole)"
                  >
                    <LucideX class="size-3.5" aria-hidden="true" />
                  </button>
                </li>
              </ul>
              <p v-else class="text-p-sm text-ink-gray-6">
                {{ __("None besides what the ticks give.") }}
              </p>
              <PickOne
                model-value=""
                class="max-w-xs"
                :label="__('Add ERP role')"
                :placeholder="__('Search the ERP site\'s roles')"
                :options="erpRoleChoices"
                :loading="erpRoleOptions.loading"
                @update:model-value="addErpRole"
              />
              <p
                v-if="erpRoleOptions.error"
                class="text-p-xs text-danger"
                role="alert"
              >
                {{
                  errorText(
                    erpRoleOptions.error,
                    __("The ERP site's roles couldn't be read.")
                  )
                }}
              </p>
              <p class="text-p-xs text-ink-gray-6">
                {{
                  __(
                    "Given on the ERP site when someone is given this role or a user is created with it, and taken back when they lose it, unless another of their roles gives it. System Manager and Administrator aren't offered: they run the site."
                  )
                }}
              </p>
            </div>
            <p class="text-p-xs text-ink-gray-6">
              {{
                __(
                  "Set on its people's User pages when you save, so change them here, not there. Hub roles reach every company. HR, Accounts and Project Manager user roles on the hub don't come from a company role: give those on the User page."
                )
              }}
            </p>
          </section>

          <section
            v-if="draft.name"
            class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
          >
            <div class="flex items-center justify-between gap-2">
              <h2 class="text-base font-semibold text-ink-gray-9">
                {{ __("People with this role") }}
              </h2>
              <span class="font-mono text-xs tabular-nums text-ink-gray-6">
                {{ people.length }}
              </span>
            </div>
            <ul
              v-if="people.length"
              class="grid max-h-52 grid-cols-[repeat(auto-fill,minmax(13rem,1fr))] gap-x-4 gap-y-2 overflow-y-auto"
            >
              <li
                v-for="person in people"
                :key="person.user"
                class="flex min-w-0 items-center gap-2"
              >
                <PersonAvatar :name="person.full_name || person.user" />
                <span class="flex min-w-0 flex-col">
                  <span class="truncate text-sm text-ink-gray-9">
                    {{ person.full_name || person.user }}
                  </span>
                  <span
                    class="truncate font-mono text-xs text-ink-gray-6"
                    :title="person.user"
                  >
                    {{ person.user }}
                  </span>
                </span>
              </li>
            </ul>
            <p v-else class="text-p-sm text-ink-gray-6">
              {{
                __(
                  "Nobody has this role yet. Give it in Settings → Companies → People."
                )
              }}
            </p>
          </section>

          <section
            class="overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base"
          >
            <div
              class="flex flex-wrap items-center justify-between gap-2 border-b border-outline-gray-2 px-4 py-3"
            >
              <div>
                <h2 class="text-base font-semibold text-ink-gray-9">
                  {{ __("Hub sections and features") }}
                </h2>
                <p class="text-p-xs text-ink-gray-6">
                  {{
                    __(
                      "A ticked feature opens for this role, and an unticked one leaves its menu. “Switched off” is off for everyone in Settings; “Needs more” opens, but shows everything only with what it says."
                    )
                  }}
                </p>
              </div>
              <span class="font-mono text-xs tabular-nums text-ink-gray-6">
                {{
                  __("{0} of {1} open", String(openCount), String(featureCount))
                }}
              </span>
            </div>
            <!-- its own scroll area, so the column headings can stay pinned -->
            <div class="max-h-[65vh] overflow-auto">
              <table class="w-full min-w-[31rem] border-collapse text-sm">
                <thead
                  class="sticky top-0 z-10 bg-surface-gray-1 shadow-[0_1px_0_var(--outline-gray-2)]"
                >
                  <tr class="text-left text-xs text-ink-gray-7">
                    <th scope="col" class="px-3 py-2 font-medium">
                      {{ __("Section / feature") }}
                    </th>
                    <th
                      v-for="action in ACTIONS"
                      :key="action"
                      scope="col"
                      class="w-14 px-1 py-2 text-center font-medium"
                    >
                      {{ ACTION_LABELS[action] }}
                    </th>
                    <th scope="col" class="w-36 px-3 py-2 font-medium">
                      {{ __("Whose records") }}
                    </th>
                  </tr>
                </thead>
                <tbody
                  v-for="section in roles.data.sections"
                  :key="section.label"
                >
                  <tr class="border-t border-outline-gray-2 bg-surface-gray-1">
                    <th
                      scope="rowgroup"
                      colspan="6"
                      class="px-3 py-2 text-left"
                    >
                      <div class="flex items-center gap-2.5">
                        <Checkbox
                          :model-value="sectionState(section) === 'all'"
                          :disabled="draft.is_super_admin"
                          :aria-label="
                            __(
                              'Open every feature of {0}',
                              String(section.label)
                            )
                          "
                          @update:model-value="(on: boolean) => setSection(section, !!on)"
                        />
                        <span class="text-sm font-semibold text-ink-gray-9">
                          {{ section.label }}
                        </span>
                        <span class="text-xs font-normal text-ink-gray-6">
                          {{ sectionSummary(section) }}
                        </span>
                      </div>
                    </th>
                  </tr>
                  <template
                    v-for="feature in section.features"
                    :key="feature.key"
                  >
                    <tr class="border-t border-outline-gray-1">
                      <th
                        scope="row"
                        class="py-2 pl-10 pr-2 text-left font-normal text-ink-gray-8"
                      >
                        {{ feature.label }}
                      </th>
                      <td
                        v-for="action in ACTIONS"
                        :key="action"
                        class="px-1 py-2 text-center"
                      >
                        <Checkbox
                          class="inline-flex"
                          :model-value="
                            has(feature.key, action) ||
                            alwaysAllowed(feature.key, action)
                          "
                          :disabled="
                            draft.is_super_admin ||
                            (action !== 'open' && !has(feature.key, 'open')) ||
                            alwaysAllowed(feature.key, action)
                          "
                          :title="
                            action !== 'open' && !has(feature.key, 'open')
                              ? __('Tick Open first')
                              : alwaysAllowed(feature.key, action)
                              ? ALWAYS_ALLOWED[feature.key]?.reason
                              : undefined
                          "
                          :aria-label="`${ACTION_LABELS[action]} ${feature.label}`"
                          @update:model-value="(on: boolean) => set(feature, action, !!on)"
                        />
                      </td>
                      <td class="px-3 py-2">
                        <FormControl
                          type="select"
                          size="sm"
                          :model-value="scopeOf(feature.key)"
                          :options="SCOPES"
                          :disabled="
                            draft.is_super_admin || !has(feature.key, 'open')
                          "
                          :aria-label="
                            __('Whose records: {0}', String(feature.label))
                          "
                          @update:model-value="(v: string) => setScope(feature.key, v)"
                        />
                      </td>
                    </tr>
                    <tr v-if="limits[feature.key]">
                      <td colspan="6" class="pb-2.5 pl-10 pr-3">
                        <p
                          class="flex flex-wrap items-center gap-x-2 gap-y-1 text-p-xs text-ink-gray-6"
                        >
                          <span
                            class="inline-flex shrink-0 items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium"
                            :class="
                              limits[feature.key].kind === 'off'
                                ? 'bg-warning-soft text-warning'
                                : 'bg-info-soft text-info'
                            "
                          >
                            <LucideLock
                              v-if="limits[feature.key].kind === 'off'"
                              class="size-3"
                              aria-hidden="true"
                            />
                            <LucideInfo
                              v-else
                              class="size-3"
                              aria-hidden="true"
                            />
                            {{
                              limits[feature.key].kind === "off"
                                ? __("Switched off")
                                : __("Needs more")
                            }}
                          </span>
                          {{ limits[feature.key].reason }}
                        </p>
                      </td>
                    </tr>
                  </template>
                </tbody>
              </table>
            </div>
          </section>
          <p class="text-p-xs text-ink-gray-6">
            {{
              __(
                "Reports and dashboards have nothing to create, edit or delete: only Open counts there. On pages kept on the ERP site (Expenses, HR, Lead bank) the ERP site decides whose records. Leads' “whose records” sets the role on the ERP site: their own leads make a Sales User there, the whole company's a Sales Manager."
              )
            }}
          </p>
        </div>
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import PersonAvatar from "@/components/PersonAvatar.vue";
import PickOne from "@/components/PickOne.vue";
import { type CompanyPermissions } from "@/components/layouts/companyFeatures";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  Checkbox,
  FormControl,
  call,
  createResource,
  toast,
} from "frappe-ui";
import { watchDebounced } from "@vueuse/core";
import { computed, ref, watch } from "vue";
import LucideInfo from "~icons/lucide/info";
import LucideLock from "~icons/lucide/lock";
import LucidePlus from "~icons/lucide/plus";
import LucideX from "~icons/lucide/x";

const API = "helpdesk.api.company_roles";
type Action = "open" | "create" | "edit" | "delete";
const ACTIONS: Action[] = ["open", "create", "edit", "delete"];
const ACTION_LABELS: Record<Action, string> = {
  open: __("Open"),
  create: __("Create"),
  edit: __("Edit"),
  delete: __("Delete"),
};
const SCOPES = [
  { label: __("Their own"), value: "own" },
  { label: __("Whole company"), value: "company" },
];

interface Feature {
  key: string;
  label: string;
}
interface Section {
  label: string;
  features: Feature[];
}
interface Team {
  value: string;
  label: string;
  help: string;
}
interface Limit {
  kind: "off" | "needs";
  reason: string;
}
type RoleLimits = Record<string, Limit>;
/** the User roles the role sets for its people, on the hub and on the ERP site */
interface RoleGives {
  hub: string[];
  erp: string | null;
  erp_roles: string[];
}
interface Person {
  user: string;
  full_name: string | null;
}
interface Role {
  name: string;
  role_name: string;
  description: string | null;
  is_super_admin: 0 | 1;
  team: string;
  /** the roles it gives on the ERP site besides the sales role */
  erp_roles: string[];
  gives: RoleGives;
  people: Person[];
  permissions: CompanyPermissions;
  limits: RoleLimits;
}
interface Draft {
  name: string | null;
  role_name: string;
  description: string;
  is_super_admin: boolean;
  team: string;
  erp_roles: string[];
  permissions: CompanyPermissions;
}

const auth = useAuthStore();
const division = ref<string | null>(null);
const draft = ref<Draft | null>(null);
const savedJson = ref("");
const saving = ref(false);
const erpProblems = ref<string[]>([]);
// what a tick can't give by itself, feature by feature (helpdesk.company_role_limits)
const limits = ref<RoleLimits>({});
const NO_GIVES: RoleGives = { hub: [], erp: null, erp_roles: [] };
const roleGives = ref<RoleGives>(NO_GIVES);

const roles = createResource<{
  companies: { name: string; division_name: string }[];
  division: string;
  on_erp: boolean;
  sections: Section[];
  teams: Team[];
  roles: Role[];
}>({
  url: `${API}.get_roles`,
  makeParams: () => ({ division: division.value }),
  auto: true,
  onSuccess(data) {
    division.value = data.division;
    const keep = draft.value?.name;
    const role =
      data.roles.find((r) => r.name === keep) ||
      data.roles.find((r) => !r.is_super_admin) ||
      data.roles[0];
    if (role) load(role);
  },
});

const companies = computed(() =>
  (roles.data?.companies || []).map((c) => ({
    label: c.division_name,
    value: c.name,
  }))
);
const companyName = computed(
  () =>
    roles.data?.companies.find((c) => c.name === division.value)
      ?.division_name || ""
);
const teamOptions = computed(() =>
  (roles.data?.teams || []).map((t) => ({ label: t.label, value: t.value }))
);
const teamHelp = computed(
  () => roles.data?.teams.find((t) => t.value === draft.value?.team)?.help || ""
);
const givenRoles = computed(() => [
  {
    label: __("Hub user role"),
    roles: roleGives.value.hub.join(", ") || __("Nothing extra"),
  },
  {
    label: __("ERP sales role, from the ticks"),
    roles: roles.data?.on_erp
      ? roleGives.value.erp || __("None")
      : __("None: this company isn't linked to the ERP site"),
  },
]);

// the ERP site's roles a role may give, read once the page shows a company on it
const erpRoleOptions = createResource<string[]>({
  url: `${API}.erp_role_options`,
  makeParams: () => ({ division: division.value }),
});
watch(
  () => roles.data?.on_erp && division.value,
  (onErp) => {
    if (onErp) erpRoleOptions.reload();
  }
);
const erpRoleChoices = computed(() =>
  (erpRoleOptions.data || [])
    .filter((r) => !draft.value?.erp_roles.includes(r))
    .map((r) => ({ label: r, value: r }))
);

function addErpRole(role: string) {
  if (role && draft.value && !draft.value.erp_roles.includes(role))
    draft.value.erp_roles.push(role);
}

function removeErpRole(role: string) {
  if (draft.value)
    draft.value.erp_roles = draft.value.erp_roles.filter((r) => r !== role);
}
const dirty = computed(
  () => !!draft.value && JSON.stringify(draft.value) !== savedJson.value
);
const people = computed(() => peopleOf(draft.value?.name));

// a tick or another Team changes the limits and the given roles: ask again as the role is edited
let asked = 0;
watchDebounced(
  () =>
    draft.value && JSON.stringify([draft.value.permissions, draft.value.team]),
  checkLimits,
  { debounce: 250 }
);

async function checkLimits() {
  const role = draft.value;
  const request = ++asked;
  if (!role || !dirty.value || !division.value) {
    const saved = roles.data?.roles.find((r) => r.name === role?.name);
    limits.value = saved?.limits || {};
    roleGives.value = saved?.gives || NO_GIVES;
    return;
  }
  try {
    const answer = await call(`${API}.check_role`, {
      division: division.value,
      permissions: role.permissions,
      team: role.team,
    });
    if (request !== asked) return;
    limits.value = answer.limits;
    roleGives.value = answer.gives;
  } catch {
    // the last answer stays; saving reports any real problem
  }
}

const featureCount = computed(() =>
  (roles.data?.sections || []).reduce((n, s) => n + s.features.length, 0)
);
const openCount = computed(
  () =>
    Object.values(draft.value?.permissions || {}).filter((p) => p.open).length
);

function load(role: Role) {
  draft.value = {
    name: role.name,
    role_name: role.role_name,
    description: role.description || "",
    is_super_admin: !!role.is_super_admin,
    team: role.team || "",
    erp_roles: [...(role.erp_roles || [])],
    permissions: JSON.parse(JSON.stringify(role.permissions || {})),
  };
  savedJson.value = JSON.stringify(draft.value);
  erpProblems.value = [];
  asked++;
  limits.value = role.limits;
  roleGives.value = role.gives;
}

function leaveDraft(): boolean {
  return (
    !dirty.value || window.confirm(__("Discard the changes to this role?"))
  );
}

function pick(role: Role) {
  if (draft.value?.name === role.name || !leaveDraft()) return;
  load(role);
}

function pickCompany(value: string) {
  if (value === division.value || !leaveDraft()) return;
  draft.value = null;
  division.value = value;
  roles.reload();
}

function startNew(from?: Draft) {
  if (!leaveDraft()) return;
  const base: CompanyPermissions = from
    ? JSON.parse(JSON.stringify(from.permissions))
    : { home: { open: 1 } };
  draft.value = {
    name: null,
    role_name: from ? __("{0} copy", String(from.role_name)) : __("New role"),
    description: from?.description || "",
    is_super_admin: false,
    team: from?.team || "",
    erp_roles: [...(from?.erp_roles || [])],
    permissions: base,
  };
  // a new role is unsaved from the start
  savedJson.value = "";
  erpProblems.value = [];
}

function duplicate() {
  if (draft.value) startNew(draft.value);
}

function peopleOf(name?: string | null): Person[] {
  return roles.data?.roles.find((r) => r.name === name)?.people || [];
}

function has(key: string, action: Action): boolean {
  return !!draft.value?.permissions[key]?.[action];
}

// boxes every role has, whatever is saved (the server's company_roles.RECORDS skips them)
const ALWAYS_ALLOWED: Record<string, { actions: Action[]; reason: string }> = {
  "all-meetings": {
    actions: ["create"],
    reason: __("Everyone can schedule meetings"),
  },
};

function alwaysAllowed(key: string, action: Action): boolean {
  return has(key, "open") && !!ALWAYS_ALLOWED[key]?.actions.includes(action);
}

function scopeOf(key: string): string {
  return draft.value?.permissions[key]?.scope || "own";
}

function set(feature: Feature, action: Action, on: boolean) {
  const perms = draft.value!.permissions;
  if (action === "open") {
    if (on) perms[feature.key] = { open: 1, scope: "own" };
    else delete perms[feature.key];
    return;
  }
  const current = perms[feature.key] || { open: 1 };
  perms[feature.key] = { ...current, open: 1, [action]: on ? 1 : 0 };
}

function setScope(key: string, value: string) {
  const perms = draft.value!.permissions;
  if (perms[key])
    perms[key] = { ...perms[key], scope: value as "own" | "company" };
}

function sectionState(section: Section): "all" | "some" | "none" {
  const open = section.features.filter((f) => has(f.key, "open")).length;
  return open === section.features.length ? "all" : open ? "some" : "none";
}

function sectionSummary(section: Section): string {
  const open = section.features.filter((f) => has(f.key, "open")).length;
  return open
    ? __("{0} of {1} open", String(open), String(section.features.length))
    : __("Hidden");
}

function setSection(section: Section, on: boolean) {
  for (const feature of section.features) {
    if (on && !has(feature.key, "open")) set(feature, "open", true);
    if (!on) set(feature, "open", false);
  }
}

async function save() {
  if (!draft.value || !division.value) return;
  saving.value = true;
  try {
    const result = await call(`${API}.save_role`, {
      division: division.value,
      name: draft.value.name,
      role_name: draft.value.role_name.trim(),
      description: draft.value.description,
      permissions: draft.value.permissions,
      team: draft.value.team,
      erp_roles: draft.value.erp_roles,
    });
    draft.value.name = result.name;
    savedJson.value = JSON.stringify(draft.value);
    erpProblems.value = result.erp_problems || [];
    toast.success(__("Role saved"));
    roles.reload();
    // their own role may have changed what they see
    auth.reloadUser();
  } catch (error) {
    toast.error(errorText(error, __("Couldn't save the role")));
  } finally {
    saving.value = false;
  }
}

async function remove() {
  if (!draft.value?.name) return;
  if (
    !window.confirm(__("Delete the role {0}?", String(draft.value.role_name)))
  )
    return;
  try {
    await call(`${API}.delete_role`, { name: draft.value.name });
    toast.success(__("Role deleted"));
    draft.value = null;
    savedJson.value = "";
    roles.reload();
  } catch (error) {
    toast.error(errorText(error, __("Couldn't delete the role")));
  }
}
</script>
