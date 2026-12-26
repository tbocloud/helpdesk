<template>
  <SettingsLayoutBase
    :title="isNew ? __('New company') : form.division_name || name || ''"
    :description="
      isNew
        ? __('A company on the ERP site with its own people and records.')
        : __(
            'Profile, ERP company, people, teams and departments of this company.'
          )
    "
    :back-label="__('Back to companies')"
    :dirty="dirty"
    :saving="saving"
    :save-label="isNew ? __('Create company') : undefined"
    :save-disabled="isNew ? !requiredSet : undefined"
    :loading="!isNew && division.loading && !division.data"
    :error="isNew ? null : division.error"
    @retry="division.reload()"
    @back="emit('back')"
    @save="save"
  >
    <template v-if="!isNew && canEditCentral" #header-actions>
      <Dropdown :options="moreOptions">
        <Button
          variant="ghost"
          :aria-label="__('More actions')"
          @click="isConfirmingDelete = false"
        >
          <template #icon>
            <LucideEllipsis class="size-4" aria-hidden="true" />
          </template>
        </Button>
      </Dropdown>
    </template>
    <template #content>
      <div class="flex flex-col">
        <SettingsSection
          :title="__('Profile')"
          :description="
            canEditCentral
              ? undefined
              : __(
                  'Name, ERP company, country, currency and rate are set by Super Admins.'
                )
          "
        >
          <div class="flex flex-col gap-5">
            <SettingRow :label="__('Company name')" v-slot="{ id }">
              <FormControl
                :id="id"
                v-model="form.division_name"
                class="w-full sm:w-64"
                :disabled="!canEditCentral"
                :placeholder="__('e.g. India')"
              />
            </SettingRow>
            <SettingRow
              :label="__('Company code')"
              :description="
                __('2 to 10 capital letters or digits. It can\'t change later.')
              "
              v-slot="{ id }"
            >
              <FormControl
                :id="id"
                v-model="form.division_code"
                class="w-full sm:w-64"
                :disabled="!isNew"
                :placeholder="__('e.g. IND')"
                @update:model-value="
                  form.division_code = ($event || '').toUpperCase()
                "
              />
            </SettingRow>
            <SettingRow
              :label="__('ERP company')"
              :description="
                __(
                  'The Company on the ERP site (Settings → CRM). Its leads, customers and quotations are this company\'s.'
                )
              "
              v-slot="{ id, labelledby }"
            >
              <div class="flex w-full flex-col gap-1 sm:w-64">
                <Autocomplete
                  v-if="canEditCentral"
                  :id="id"
                  :labelledby="labelledby"
                  :model-value="form.erp_company"
                  :options="companyOptions"
                  :loading="erpCompanies.loading"
                  class="w-full"
                  :placeholder="__('Select ERP company')"
                  @update:model-value="pickCompany($event?.value || '')"
                />
                <FormControl
                  v-else
                  :id="id"
                  :model-value="form.erp_company"
                  class="w-full"
                  disabled
                />
                <p
                  v-if="canEditCentral && erpCompanies.data?.error"
                  role="status"
                  class="text-p-xs text-danger"
                >
                  {{ __("Couldn't read the ERP site's companies:") }}
                  {{ erpCompanies.data.error }}
                </p>
              </div>
            </SettingRow>
            <SettingRow :label="__('Country')" v-slot="{ id, labelledby }">
              <Link
                v-if="canEditCentral"
                :id="id"
                :labelledby="labelledby"
                v-model="form.country"
                doctype="Country"
                class="w-full sm:w-64"
              />
              <FormControl
                v-else
                :id="id"
                :model-value="form.country"
                class="w-full sm:w-64"
                disabled
              />
            </SettingRow>
            <SettingRow :label="__('Currency')" v-slot="{ id, labelledby }">
              <!-- Link searches Currency on mount, which company admins can't read -->
              <Link
                v-if="canEditCentral"
                :id="id"
                :labelledby="labelledby"
                v-model="form.currency"
                doctype="Currency"
                class="w-full sm:w-64"
              />
              <FormControl
                v-else
                :id="id"
                :model-value="form.currency"
                class="w-full sm:w-64"
                disabled
              />
            </SettingRow>
            <SettingRow
              :label="__('Rate to the reporting currency')"
              :description="
                __(
                  'What 1 {0} is in the reporting currency (Settings → Companies → Lead reporting), for the overview\'s money.',
                  [form.currency || __('of this currency')]
                )
              "
              v-slot="{ id }"
            >
              <FormControl
                :id="id"
                v-model="form.exchange_rate"
                type="number"
                min="0"
                step="any"
                class="w-full font-mono tabular-nums sm:w-64"
                :disabled="!canEditCentral || form.rate_from_erp === '1'"
              />
            </SettingRow>
            <Switch
              :model-value="form.rate_from_erp === '1'"
              :label="__('Update the rate daily from the ERP site')"
              :description="
                __(
                  'Its Currency Exchange records, else ERPNext\'s rate service. Turn off to type the rate yourself.'
                )
              "
              :disabled="!canEditCentral"
              @update:model-value="form.rate_from_erp = $event ? '1' : '0'"
            />
            <SettingRow
              :label="__('Time zone')"
              :description="
                __('Its people see times in it, unless they picked their own.')
              "
              v-slot="{ id, labelledby }"
            >
              <Autocomplete
                :id="id"
                :labelledby="labelledby"
                :model-value="form.time_zone"
                :options="timeZones"
                class="w-full sm:w-64"
                :placeholder="__('Select time zone')"
                @update:model-value="form.time_zone = $event?.value || ''"
              />
            </SettingRow>
            <SettingRow
              :label="__('Default language')"
              :description="
                __(
                  'Its people get the hub in it, unless they picked their own.'
                )
              "
              v-slot="{ id, labelledby }"
            >
              <Link
                :id="id"
                :labelledby="labelledby"
                v-model="form.language"
                doctype="Language"
                class="w-full sm:w-64"
              />
            </SettingRow>
            <SettingRow
              :label="__('Company administrator')"
              :description="__('Added to the people as Company Admin.')"
              v-slot="{ id, labelledby }"
            >
              <Link
                :id="id"
                :labelledby="labelledby"
                v-model="form.division_admin"
                doctype="User"
                class="w-full sm:w-64"
                :disabled="!canEditCentral"
              />
            </SettingRow>
            <SettingRow
              :label="__('Status')"
              :description="
                __('An inactive company\'s records are hidden from its people.')
              "
              v-slot="{ id }"
            >
              <FormControl
                :id="id"
                v-model="form.status"
                type="select"
                class="w-full sm:w-64"
                :disabled="!canEditCentral"
                :options="[
                  { label: __('Active'), value: 'Active' },
                  { label: __('Inactive'), value: 'Inactive' },
                ]"
              />
            </SettingRow>
            <Switch
              :model-value="form.weekly_lead_report === '1'"
              :label="__('Lead report')"
              :description="
                __(
                  'Sales → Lead report for its people: each salesperson\'s leads created or updated in a week, in the KSA template.'
                )
              "
              :disabled="!canEditCentral || !form.erp_company"
              @update:model-value="form.weekly_lead_report = $event ? '1' : ''"
            />
          </div>
        </SettingsSection>

        <template v-if="!isNew">
          <SettingsSection
            :title="__('People')"
            :description="
              __(
                'Members see this company\'s records; their role (Settings → Roles & permissions) says what they open and do in it. Saving gives each of them this company on the ERP site, so its leads are the only ones they see there, and the sales role their role\'s leads call for: every lead of the company makes a Sales Manager there, their own leads a Sales User.'
              )
            "
          >
            <div class="flex flex-col gap-3">
              <div
                v-if="erpProblems.length"
                role="status"
                class="flex items-start gap-2 rounded-lg bg-warning-soft px-3 py-2 text-p-sm text-warning"
              >
                <LucideTriangleAlert
                  class="mt-0.5 size-4 shrink-0"
                  aria-hidden="true"
                />
                <div>
                  <p>
                    {{
                      __(
                        "Saved, but the ERP site couldn't be set for everyone:"
                      )
                    }}
                  </p>
                  <ul class="mt-1 list-disc pl-4">
                    <li v-for="problem in erpProblems" :key="problem">
                      {{ problem }}
                    </li>
                  </ul>
                </div>
              </div>
              <div class="flex flex-wrap items-end gap-2">
                <Link
                  v-model="newMember"
                  doctype="User"
                  class="w-full sm:w-64"
                  :placeholder="__('Add a person')"
                  :aria-label="__('Add a person')"
                />
                <div class="w-full sm:w-48">
                  <FormControl
                    v-model="newRole"
                    type="select"
                    :aria-label="__('Their role')"
                    :options="companyRoleOptions"
                  />
                </div>
                <Button
                  :label="__('Add')"
                  :disabled="!newMember"
                  @click="addMember"
                />
              </div>
              <p v-if="!members.length" class="text-p-sm text-ink-gray-6">
                {{ __("Nobody is in this company yet.") }}
              </p>
              <ul
                v-else
                class="divide-y divide-outline-gray-1 overflow-hidden rounded-xl border border-outline-gray-2"
                :aria-label="__('People')"
              >
                <li
                  v-for="(member, i) in members"
                  :key="member.user"
                  class="flex flex-wrap items-center gap-3 px-3 py-2.5"
                >
                  <PersonAvatar :name="member.full_name" />
                  <div class="flex min-w-0 flex-1 flex-col">
                    <span class="truncate text-base text-ink-gray-9">{{
                      member.full_name
                    }}</span>
                    <span
                      class="truncate font-mono text-p-xs text-ink-gray-6"
                      >{{ member.user }}</span
                    >
                  </div>
                  <div class="w-44 shrink-0">
                    <FormControl
                      v-model="member.company_role"
                      type="select"
                      :aria-label="__('Role of {0}', member.full_name)"
                      :disabled="!canGive(member.company_role)"
                      :options="companyRoleOptions"
                    />
                  </div>
                  <Button
                    variant="ghost"
                    :aria-label="__('Remove {0}', member.full_name)"
                    :disabled="!canGive(member.company_role)"
                    @click="members.splice(i, 1)"
                  >
                    <template #icon>
                      <LucideX class="size-4" aria-hidden="true" />
                    </template>
                  </Button>
                </li>
              </ul>
            </div>
          </SettingsSection>

          <SettingsSection
            v-for="unit in UNITS"
            :key="unit.key"
            :title="unit.title"
            :description="unit.description"
          >
            <div class="flex flex-col gap-3">
              <Link
                :model-value="''"
                :doctype="unit.doctype"
                class="w-full sm:w-64"
                :placeholder="unit.add"
                :aria-label="unit.add"
                @update:model-value="addUnit(unit.key, $event)"
              />
              <p
                v-if="!units[unit.key].length"
                class="text-p-sm text-ink-gray-6"
              >
                {{ unit.empty }}
              </p>
              <ul v-else class="flex flex-wrap gap-2" :aria-label="unit.title">
                <li
                  v-for="(entry, i) in units[unit.key]"
                  :key="entry"
                  class="flex items-center gap-1 rounded-lg border border-outline-gray-2 bg-surface-gray-1 py-1 pl-2.5 pr-1 text-sm text-ink-gray-8"
                >
                  {{ entry }}
                  <Button
                    variant="ghost"
                    size="sm"
                    :aria-label="__('Remove {0}', entry)"
                    @click="units[unit.key].splice(i, 1)"
                  >
                    <template #icon>
                      <LucideX class="size-3.5" aria-hidden="true" />
                    </template>
                  </Button>
                </li>
              </ul>
            </div>
          </SettingsSection>
        </template>
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import PersonAvatar from "@/components/PersonAvatar.vue";
import { DIVISIONS_API } from "@/pages/divisions/divisions";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { ConfirmDelete } from "@/utils";
import {
  Button,
  call,
  createResource,
  Dropdown,
  FormControl,
  Switch,
  toast,
} from "frappe-ui";
import { computed, reactive, ref, watch } from "vue";
import LucideEllipsis from "~icons/lucide/ellipsis";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import LucideX from "~icons/lucide/x";
import SettingRow from "../SettingRow.vue";
import SettingsSection from "../SettingsSection.vue";

interface Member {
  user: string;
  full_name: string;
  role: string;
  /** their HD Company Role, which decides `role` */
  company_role: string;
}
interface CompanyRole {
  name: string;
  role_name: string;
  is_super_admin: 0 | 1;
  /** the viewer may give it: only Super Admins and Company Super Admins give the
   * Company Super Admin role (and any role with as much) */
  can_give: boolean;
}
type UnitKey = "teams" | "departments";

const props = defineProps<{ name: string | null }>();
const emit = defineEmits<{
  back: [];
  created: [name: string];
}>();

const auth = useAuthStore();
const isNew = computed(() => props.name === null);

const FIELDS = [
  "division_name",
  "division_code",
  "status",
  "country",
  "currency",
  "time_zone",
  "language",
  "division_admin",
  "erp_company",
  "exchange_rate",
  // Checks, kept as "1" or "0"/"" like the text fields
  "rate_from_erp",
  "weekly_lead_report",
] as const;
type Profile = Record<typeof FIELDS[number], string>;

const DEFAULTS: Partial<Profile> = {
  status: "Active",
  exchange_rate: "1",
  rate_from_erp: "1",
};
const blank = (): Profile =>
  Object.fromEntries(FIELDS.map((f) => [f, DEFAULTS[f] || ""])) as Profile;

const form = reactive<Profile>(blank());
const saved = ref<Profile>(blank());
const members = ref<Member[]>([]);
const savedMembers = ref("[]");
const units = reactive<Record<UnitKey, string[]>>({
  teams: [],
  departments: [],
});
const savedUnits = ref("{}");
const canEditCentral = ref(true);
// people the ERP site couldn't be given the company or their sales role, from the last save
const erpProblems = ref<string[]>([]);

const division = createResource({
  url: `${DIVISIONS_API}.get_division`,
  makeParams: () => ({ name: props.name }),
  onSuccess(data: any) {
    const profile = { ...blank() };
    for (const f of FIELDS) profile[f] = String(data.division[f] ?? "");
    Object.assign(form, profile);
    saved.value = profile;
    members.value = data.members.map((m: Member) => ({ ...m }));
    savedMembers.value = JSON.stringify(data.members);
    units.teams = [...data.teams];
    units.departments = [...data.departments];
    savedUnits.value = JSON.stringify(units);
    companyRoles.value = data.company_roles || [];
    const employee = companyRoles.value.find((r) => r.role_name === "Employee");
    newRole.value =
      employee?.name ||
      companyRoles.value.find((r) => r.can_give && !r.is_super_admin)?.name ||
      "";
    canEditCentral.value = data.can_edit_central;
  },
});

const options = createResource({
  url: `${DIVISIONS_API}.get_options`,
  auto: true,
});
interface ErpCompany {
  name: string;
  abbr?: string;
  country?: string;
  default_currency?: string;
}
// only Super Admins may read the ERP site's companies; the rest see the saved one
const erpCompanies = createResource({
  url: `${DIVISIONS_API}.get_erp_companies`,
});
watch(
  canEditCentral,
  (can) => {
    if (can && !erpCompanies.data) erpCompanies.fetch();
  },
  { immediate: true }
);
const companyOptions = computed(() => {
  const used: Record<string, string> = erpCompanies.data?.used || {};
  return (erpCompanies.data?.companies || []).map((c: ErpCompany) => ({
    label: c.abbr ? `${c.name} (${c.abbr})` : c.name,
    value: c.name,
    // one hub company per ERP company
    disabled: !!used[c.name] && used[c.name] !== props.name,
  }));
});

/** Picks the ERP company and fills in what the ERP site says of it. */
function pickCompany(name: string) {
  form.erp_company = name;
  const company = (erpCompanies.data?.companies || []).find(
    (c: ErpCompany) => c.name === name
  );
  if (company?.default_currency) form.currency = company.default_currency;
  if (company?.country) form.country = company.country;
}

const timeZones = computed(() =>
  (options.data?.time_zones || []).map((tz: string) => ({
    label: tz,
    value: tz,
  }))
);

watch(
  () => props.name,
  (name) => {
    if (name) division.reload();
  },
  { immediate: true }
);

const companyRoles = ref<CompanyRole[]>([]);
const companyRoleOptions = computed(() =>
  companyRoles.value.map((r) => ({
    label: r.role_name,
    value: r.name,
    disabled: !r.can_give,
  }))
);
function canGive(role: string): boolean {
  return !!companyRoles.value.find((r) => r.name === role)?.can_give;
}

const profileDirty = computed(() =>
  // a number input hands back numbers; the saved values are strings
  FIELDS.some((f) => String(form[f] ?? "") !== String(saved.value[f] ?? ""))
);
const membersDirty = computed(
  () =>
    JSON.stringify(
      members.value.map(({ user, company_role }) => ({ user, company_role }))
    ) !==
    JSON.stringify(
      JSON.parse(savedMembers.value).map(({ user, company_role }: Member) => ({
        user,
        company_role,
      }))
    )
);
const unitsDirty = computed(() => JSON.stringify(units) !== savedUnits.value);
const dirty = computed(
  () => profileDirty.value || membersDirty.value || unitsDirty.value
);
const requiredSet = computed(
  () =>
    !!(
      form.division_name &&
      form.division_code &&
      form.country &&
      form.currency
    )
);

const newMember = ref("");
const newRole = ref("");

function addMember() {
  if (members.value.some((m) => m.user === newMember.value)) {
    toast.error(__("{0} is already in this company", newMember.value));
    return;
  }
  members.value.push({
    user: newMember.value,
    full_name: newMember.value,
    role: "",
    company_role: newRole.value,
  });
  newMember.value = "";
}

const UNITS: {
  key: UnitKey;
  doctype: string;
  title: string;
  description: string;
  add: string;
  empty: string;
}[] = [
  {
    key: "teams",
    doctype: "HD Team",
    title: __("Teams"),
    description: __("The helpdesk teams that belong to this company."),
    add: __("Add a team"),
    empty: __("No teams in this company."),
  },
  {
    key: "departments",
    doctype: "HD Department",
    title: __("Departments"),
    description: __("The departments that belong to this company."),
    add: __("Add a department"),
    empty: __("No departments in this company."),
  },
];

function addUnit(key: UnitKey, value: string) {
  if (value && !units[key].includes(value)) units[key].push(value);
}

const saving = ref(false);

async function save() {
  saving.value = true;
  try {
    if (isNew.value) {
      const result = await call(`${DIVISIONS_API}.save_division`, {
        values: { ...form },
      });
      toast.success(__("Company created"));
      auth.reloadUser();
      emit("created", result.name);
      return;
    }
    const problems: string[] = [];
    if (profileDirty.value) {
      const result = await call(`${DIVISIONS_API}.save_division`, {
        name: props.name,
        values: { ...form },
      });
      problems.push(...(result.erp_problems || []));
    }
    if (membersDirty.value) {
      const result = await call(`${DIVISIONS_API}.set_members`, {
        division: props.name,
        members: members.value.map(({ user, company_role }) => ({
          user,
          company_role,
        })),
      });
      problems.push(...(result.erp_problems || []));
    }
    erpProblems.value = problems;
    if (unitsDirty.value)
      await call(`${DIVISIONS_API}.set_units`, {
        division: props.name,
        teams: units.teams,
        departments: units.departments,
      });
    toast.success(__("Company saved"));
    auth.reloadUser();
    division.reload();
  } catch (error: any) {
    toast.error(error?.messages?.[0] || __("Couldn't save the company"));
  } finally {
    saving.value = false;
  }
}

const isConfirmingDelete = ref(false);
// Frappe refuses while a project, team or department is still in the company
const moreOptions = computed(() =>
  ConfirmDelete({ isConfirmingDelete, onConfirmDelete: remove })
);

async function remove() {
  try {
    const result = await call(`${DIVISIONS_API}.delete_division`, {
      name: props.name,
    });
    const problems: string[] = result?.erp_problems || [];
    if (problems.length) {
      // deleted all the same: say who still has the company on the ERP site
      toast.warning(
        __("Company deleted. Take these off on the ERP site: {0}", [
          problems.join("; "),
        ])
      );
    } else {
      toast.success(__("Company deleted"));
    }
    auth.reloadUser();
    emit("back");
  } catch (error: any) {
    isConfirmingDelete.value = false;
    toast.error(error?.messages?.[0] || __("Couldn't delete the company"));
  }
}
</script>
