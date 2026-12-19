/**
 * What the HR pages read (helpdesk.api.hr_dashboard): the hub's dashboard call and the
 * ERP parts, each on its own so a slow or refused one holds nothing else up; and Refresh,
 * which drops the ERP parts the server keeps for a few minutes.
 */
import { call, createResource, toast } from "frappe-ui";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { computed, ref } from "vue";
import type { Dashboard } from "./hrDashboard";

/** What a card needs of a part: plain values, so the card stays a dumb view. */
export type PartState<T = any> = {
  loading: boolean;
  error: unknown;
  data: T | null;
};

export function useHrData(parts: string[], withDashboard = true) {
  const resources = Object.fromEntries(
    parts.map((part) => [
      part,
      createResource({
        url: "helpdesk.api.hr_dashboard.get_part",
        params: { part },
        // payroll waits for the dashboard call, which settles who may see salaries
        auto: !(withDashboard && part === "payroll"),
      }),
    ])
  );
  const dashboard = createResource({
    url: "helpdesk.api.hr_dashboard.get_dashboard",
    auto: withDashboard,
    onSuccess: () => {
      const payroll = resources.payroll;
      if (payroll && !payroll.data && !payroll.loading) payroll.fetch();
    },
  });

  const dash = computed(() => (dashboard.data ?? null) as Dashboard | null);
  const state = computed<Record<string, PartState>>(() =>
    Object.fromEntries(
      parts.map((part) => [
        part,
        {
          loading: resources[part].loading as boolean,
          error: resources[part].error as unknown,
          data: resources[part].data ?? null,
        },
      ])
    )
  );

  const refreshing = ref(false);
  async function refresh() {
    refreshing.value = true;
    try {
      await call("helpdesk.api.hr_dashboard.refresh");
    } catch (e) {
      toast.error(
        errorText(e, __("Couldn't read HR again from the ERP site."))
      );
    }
    // read again whatever Refresh got to: each answer, or its own error, shows on its card
    await Promise.allSettled([
      ...(withDashboard ? [dashboard.reload()] : []),
      ...parts.map((part) => resources[part].reload()),
    ]);
    refreshing.value = false;
  }

  return { dashboard, dash, resources, state, refresh, refreshing };
}
