<template>
  <SettingsLayoutBase
    :title="isHrOnboarding ? __('Employees') : __('Agents')"
    :description="
      isHrOnboarding
        ? __(
            'Everyone who works here. Set the team someone works in, or add them to a division, from their menu.'
          )
        : __(
            'Everyone who works here: agent or manager, and their wall (ERP, Digital or Sales team), set from each agent\'s menu. Only the content team sees the content calendar; put someone on the Digital team to add them. The Sales team sees only Leads and the Scoreboard.'
          )
    "
  >
    <template #header-actions>
      <Button
        variant="solid"
        :label="isHrOnboarding ? __('Invite employees') : __('Invite agents')"
        @click="
          () =>
            setActiveSettingsTab(
              isHrOnboarding ? 'Invite employees' : 'Invite Agents'
            )
        "
      >
        <template #prefix>
          <LucidePlus class="size-4" aria-hidden="true" />
        </template>
      </Button>
    </template>
    <template #header-bottom>
      <div class="flex items-center gap-2">
        <SettingsSearch v-model="search" :placeholder="__('Search agents')" />
        <Dropdown :options="dropdownOptions" placement="right">
          <Button :aria-label="__('Show agents: {0}', __(activeFilter))">
            {{ __(activeFilter) }}
            <template #suffix>
              <LucideChevronDown class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </Dropdown>
      </div>
    </template>
    <template #content>
      <SettingsList
        :items="agents.data"
        :label="__('Agents')"
        row-key="name"
        :loading="agents.list.loading"
        :error="agents.list.error"
        :filtered="Boolean(search) || activeFilter !== 'All'"
        :has-more="agents.hasNextPage"
        :empty-icon="AgentIcon"
        :empty-title="__('No agents yet')"
        :empty-message="__('Invite the people who will answer tickets.')"
        @retry="agents.reload()"
        @more="agents.next()"
        @clear-filters="clearFilters"
      >
        <template #default="{ item: agent }">
          <SettingsListItem
            :title="agent.agent_name"
            :subtitle="agent.name"
            :muted="!agent.is_active"
          >
            <template #prefix>
              <Avatar
                :image="agent.user_image"
                :label="agent.agent_name"
                size="lg"
              />
            </template>
            <template #badges>
              <TaskyBadge v-if="!agent.is_active" :label="__('Inactive')" />
              <TaskyBadge
                v-if="wallLabel(agent.name)"
                :label="wallLabel(agent.name)"
                :icon="LucideBrickWall"
              />
              <TaskyBadge
                v-if="contentTeam.data?.includes(agent.name)"
                :label="__('Content team')"
                :icon="LucideCalendarDays"
              />
            </template>
            <template #actions>
              <Dropdown
                v-if="isManager"
                :options="getRoles(agent.name)"
                placement="right"
              >
                <Button
                  :aria-label="
                    __(
                      'Role of {0}: {1}',
                      agent.agent_name,
                      getUserRole(agent.name)
                    )
                  "
                >
                  {{ __(getUserRole(agent.name)) }}
                  <template #suffix>
                    <LucideChevronDown class="size-4" aria-hidden="true" />
                  </template>
                </Button>
              </Dropdown>
              <Dropdown :options="getOptions(agent)" placement="right">
                <Button
                  variant="ghost"
                  :label="__('More actions for {0}', agent.agent_name)"
                >
                  <template #icon>
                    <LucideEllipsis class="size-4" aria-hidden="true" />
                  </template>
                </Button>
              </Dropdown>
            </template>
          </SettingsListItem>
        </template>
      </SettingsList>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import { useAuthStore } from "@/stores/auth";
import { useUserStore } from "@/stores/user";
import { errorText } from "@/utils";
import {
  Avatar,
  Button,
  call,
  createResource,
  Dropdown,
  toast,
} from "frappe-ui";
import { h, onUnmounted, ref, watch } from "vue";
import LucideBrickWall from "~icons/lucide/brick-wall";
import LucideCalendarDays from "~icons/lucide/calendar-days";
import LucideCheck from "~icons/lucide/check";
import LucideChevronDown from "~icons/lucide/chevron-down";
import LucideEllipsis from "~icons/lucide/ellipsis";
import LucidePlus from "~icons/lucide/plus";
import { activeFilter, ONBOARDING_API, useAgents } from "./agents";
import AgentIcon from "../icons/AgentIcon.vue";
import { setActiveSettingsTab } from "./settingsModal";
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import TaskyBadge from "@/components/TaskyBadge.vue";
import SettingsList from "./SettingsList.vue";
import SettingsListItem from "./SettingsListItem.vue";
import SettingsSearch from "./SettingsSearch.vue";
import { __ } from "@/translation";
import { renderOptionIcon } from "@/utils";

const { getUserRole, updateUserRoleCache } = useUserStore();
const authStore = useAuthStore();
const { isManager, isAdmin, isHrOnboarding } = authStore;

const agentStore = useAgents();
const search = agentStore.search;
const agents = agentStore.agents;

function getRoles(agent: string) {
  const agentRole = getUserRole(agent);
  const roles = [
    {
      label: "Agent",
      component: (props) =>
        RoleOption({
          role: "Agent",
          active: props.active,
          selected: agentRole === "Agent",
          icon: "lucide-user",
          onClick: () => {
            updateRole(agent, "Agent");
          },
        }),
    },
  ];
  if (isManager) {
    roles.unshift({
      label: "Manager",
      component: (props) =>
        RoleOption({
          role: "Manager",
          active: props.active,
          selected: agentRole === "Manager",
          icon: "lucide-briefcase",
          onClick: () => {
            updateRole(agent, "Manager");
          },
        }),
    });
  }

  return roles;
}

function RoleOption({ active, role, onClick, selected, icon = null }) {
  return h(
    "button",
    {
      class: [
        active ? "bg-surface-gray-2" : "text-ink-gray-7",

        "group flex w-full text-ink-gray-8 justify-between items-center rounded-md px-2 py-2 text-sm hover:bg-surface-gray-3",
      ],
      onClick: !selected ? onClick : null,
    },
    [
      h("div", { class: "flex gap-2" }, [
        renderOptionIcon(icon),
        h("span", { class: "whitespace-nowrap" }, role),
      ]),
      selected
        ? h(LucideCheck, {
            class: ["h-4 w-4 shrink-0 text-ink-gray-7"],
            "aria-hidden": true,
          })
        : null,
    ]
  );
}
function updateRole(agent: string, newRole: string) {
  const currentRole = getUserRole(agent);
  if (currentRole === newRole) {
    return;
  }

  call("helpdesk.helpdesk.doctype.hd_agent.hd_agent.update_agent_role", {
    user: agent,
    new_role: newRole,
  }).then(() => {
    updateUserRoleCache(agent, newRole);
    loadContentTeam();
    toast.success(__(`Role updated to ${newRole} successfully.`));
  });
}

function getOptions(agent) {
  // an HR Manager brings people in; deactivating stays with the admins
  if (isHrOnboarding) return hrOptions(agent.name);
  let filters = agentStore.filters;
  const agentOptions = [
    {
      label: __("Deactivate agent"),
      icon: "lucide-x-circle",
      onClick: async () => {
        await agentStore.updateAgent(agent.name, 0);
        agents.reload({ ...filters, search: search.value });
      },
      condition: () => agent.is_active,
    },
    {
      label: __("Reactivate agent"),
      icon: "lucide-check-circle",
      onClick: async () => {
        await agentStore.updateAgent(agent.name, 1);
        agents.reload({ ...filters, search: search.value });
      },
      condition: () => !agent.is_active,
    },
  ];
  if (!isManager) return agentOptions;
  return [
    { group: __("Agent"), hideLabel: true, options: agentOptions },
    { group: __("Department wall"), options: wallOptions(agent.name) },
  ];
}

// --- an HR Manager's menu (docs/employee-onboarding.md) ---

// who is in each division the HR Manager may add people to
const onboarding = createResource({
  url: `${ONBOARDING_API}.get_onboarding`,
  auto: isHrOnboarding,
  // the menu then offers the teams only
  onError() {},
});

function hrOptions(agent: string) {
  const members: Record<string, string[]> = onboarding.data?.members ?? {};
  const divisions = authStore.divisions.filter((d) => members[d.name]);
  return [
    { group: __("Department wall"), options: wallOptions(agent) },
    ...(divisions.length
      ? [
          {
            group: __("Add to division"),
            options: divisions.map((d) => ({
              label: d.division_name,
              selected: members[d.name].includes(agent),
              disabled: members[d.name].includes(agent),
              onClick: () => addToDivision(agent, d.name, d.division_name),
            })),
          },
        ]
      : []),
  ];
}

async function addToDivision(user: string, division: string, label: string) {
  try {
    await call(`${ONBOARDING_API}.add_to_division`, { user, division });
    toast.success(__("{0} is now in {1}", user, label));
    onboarding.reload();
  } catch (e) {
    toast.error(errorText(e, __("Couldn't add them to the division.")));
  }
}

// --- department walls (docs/departments.md): keep an agent out of the other team's work ---

const WALLS = [
  { role: "", label: __("No wall: every department") },
  { role: "ERP Employee", label: __("ERP team: no Digital or content") },
  { role: "DM Employee", label: __("Digital team: content calendar, no ERP") },
  {
    role: "Sales Employee",
    label: __("Sales team: leads only, no tasks or tickets"),
  },
];

const walls = createResource({
  url: "helpdesk.api.departments.get_department_walls",
  // shown in the menu instead, with Retry
  onError() {},
});
// the agent whose wall is being saved; every choice waits so saves can't cross
const savingWall = ref("");

// who sees the content calendar, from their roles (content_team.in_content_team)
const contentTeam = createResource({
  url: "helpdesk.api.departments.get_content_team",
  // only a badge; without it the list still works
  onError() {},
});

function loadWalls() {
  const names = (agents.data ?? []).map((a) => a.name);
  if ((isManager || isHrOnboarding) && names.length)
    walls.submit({ users: names });
  loadContentTeam();
}

function loadContentTeam() {
  const names = (agents.data ?? []).map((a) => a.name);
  // System Managers may read it too, with or without the Agent Manager role
  if ((isManager || isAdmin || isHrOnboarding) && names.length)
    contentTeam.submit({ users: names });
}

watch(() => (agents.data ?? []).map((a) => a.name).join(","), loadWalls, {
  immediate: true,
});

function wallOptions(agent: string) {
  const current: string[] | undefined = walls.data?.[agent];
  if (!current && walls.error && !walls.loading) {
    return [
      {
        label: __("Couldn't load the walls. Retry"),
        icon: "lucide-refresh-cw",
        onClick: loadWalls,
      },
    ];
  }
  return WALLS.map((wall) => ({
    label: wall.label,
    // nothing is marked until the agent's roles have loaded
    selected:
      !!current &&
      (wall.role
        ? current.length === 1 && current[0] === wall.role
        : !current.length),
    // one save at a time, so no pick is dropped while another agent's is saving
    disabled: !current || !!savingWall.value,
    onClick: () => setWall(agent, wall.role),
  }));
}

function wallLabel(agent: string) {
  const roles: string[] = walls.data?.[agent] ?? [];
  if (roles.length > 1) return __("More than one wall");
  if (roles[0] === "ERP Employee") return __("ERP team");
  if (roles[0] === "DM Employee") return __("Digital team");
  if (roles[0] === "Sales Employee") return __("Sales team");
  return "";
}

function setWall(agent: string, role: string) {
  if (savingWall.value) return;
  savingWall.value = agent;
  call("helpdesk.api.departments.set_department_wall", { user: agent, role })
    .then((roles: string[]) => {
      walls.setData({ ...(walls.data ?? {}), [agent]: roles });
      loadContentTeam();
      toast.success(
        role
          ? __("{0} is now on the {1}", agent, wallLabel(agent))
          : __("{0} now sees every department", agent)
      );
    })
    .catch((e) =>
      toast.error(errorText(e, __("Couldn't change the department wall.")))
    )
    .finally(() => (savingWall.value = ""));
}

const dropdownOptions = [
  {
    label: "All",
    onClick: () => {
      agentStore.filters["is_active"] = ["in", [0, 1]];
      activeFilter.value = "All";
    },
  },
  {
    label: "Active",
    onClick: () => {
      agentStore.filters["is_active"] = ["=", 1];
      activeFilter.value = "Active";
    },
  },
  {
    label: "Inactive",
    onClick: () => {
      agentStore.filters["is_active"] = ["=", 0];
      activeFilter.value = "Inactive";
    },
  },
];

function clearFilters() {
  search.value = "";
  dropdownOptions[0].onClick();
}

onUnmounted(() => {
  agents.filters = {};
});
</script>
