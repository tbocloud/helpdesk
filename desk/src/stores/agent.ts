import { computed } from "vue";
import { defineStore } from "pinia";
import { createListResource } from "frappe-ui";

export const useAgentStore = defineStore("agent", () => {
  const agents = createListResource({
    doctype: "HD Agent",
    fields: ["name", "agent_name", "user", "user.user_image", "user.enabled"],
    filters: { is_active: 1 },
    // an agent whose account was disabled may still be marked active
    transform: (rows) => rows.filter((a) => a.enabled !== 0),
    // named in full: "user.user_image" joins User, which has the same columns
    orderBy: "`tabHD Agent`.`modified` desc",
    pageLength: 99999,
  });

  const dropdown = computed(() =>
    agents.data?.map((o) => ({
      label: o.agent_name,
      value: o.name,
    }))
  );

  function searchAgents(query: string) {
    return agents.data.filter((a) =>
      a.user?.toLowerCase().includes(query.toLowerCase())
    );
  }

  return {
    dropdown,
    agents,
    searchAgents,
  };
});
