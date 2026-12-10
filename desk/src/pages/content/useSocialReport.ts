/**
 * The Client report's and the Delivery report's shared state: the client and period
 * (kept in the link), the report from helpdesk.api.client_report, Sync now and the PDF.
 */
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { call, createResource, dayjs, toast } from "frappe-ui";
import { computed, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { periodRange, type ClientReport, type Period } from "./socialReport";

const PERIOD_LABELS: Record<Period, string> = {
  last_28_days: __("Last 28 days"),
  this_week: __("This week"),
  last_week: __("Last week"),
  this_month: __("This month"),
  last_month: __("Last month"),
  custom: __("Custom"),
};

export type SocialReportState = ReturnType<typeof useSocialReport>;

/**
 * `periods` are the choices offered, in order (Custom is always added); `pdfMethod` is
 * the endpoint Download PDF opens, each page sending its own report.
 */
export function useSocialReport(
  periods: Exclude<Period, "custom">[],
  fallback: Exclude<Period, "custom"> = periods[0],
  pdfMethod = "helpdesk.api.client_report.export_pdf"
) {
  const route = useRoute();
  const router = useRouter();

  const periodOptions = [...periods, "custom" as const].map((value) => ({
    label: PERIOD_LABELS[value],
    value,
  }));

  // a link keeps its period: ?period=last_week, or ?period=custom&from=…&to=…
  function startFilters() {
    const asked = String(route.query.period || "");
    const custom =
      asked === "custom" &&
      dayjs(String(route.query.from)).isValid() &&
      dayjs(String(route.query.to)).isValid();
    const period = (
      custom || periods.includes(asked as never) ? asked : fallback
    ) as Period;
    const [from_date, to_date] = custom
      ? [String(route.query.from), String(route.query.to)]
      : periodRange(period as Exclude<Period, "custom">);
    return {
      customer: String(route.query.customer || ""),
      period,
      from_date,
      to_date,
    };
  }
  const filters = reactive(startFilters());

  function setPeriod(period: Period) {
    filters.period = period;
    if (period !== "custom")
      [filters.from_date, filters.to_date] = periodRange(period);
  }
  function setFilter(key: "customer" | "from_date" | "to_date", value: string) {
    filters[key] = value;
  }

  const periodLabel = computed(() => {
    const from = dayjs(filters.from_date);
    const to = dayjs(filters.to_date);
    if (!from.isValid() || !to.isValid()) return "";
    return `${from.format("D MMM")} – ${to.format("D MMM YYYY")}`;
  });

  const report = createResource({
    url: "helpdesk.api.client_report.get_client_report",
    makeParams: () => ({
      from_date: filters.from_date,
      to_date: filters.to_date,
      ...(filters.customer ? { customer: filters.customer } : {}),
    }),
    auto: true,
    onSuccess(result: ClientReport) {
      // the server picks the first client when none was asked for
      if (result.selected) filters.customer = result.selected;
      loadedFor = filtersKey();
    },
  });

  // what the shown report was loaded for, so taking the server's pick doesn't load it again
  let loadedFor = "";
  function filtersKey() {
    return [filters.customer, filters.from_date, filters.to_date].join("|");
  }

  watch(filters, () => {
    router.replace({
      query: {
        ...(filters.customer ? { customer: filters.customer } : {}),
        period: filters.period,
        ...(filters.period === "custom"
          ? { from: filters.from_date, to: filters.to_date }
          : {}),
      },
    });
    if (filtersKey() !== loadedFor) report.reload();
  });

  const data = computed(() => report.data as ClientReport | undefined);
  const social = computed(() => data.value?.report?.social ?? null);
  const accounts = computed(() => data.value?.report?.accounts ?? []);

  const clientOptions = computed(() =>
    (data.value?.clients ?? []).map((c) => ({
      label: c.accounts
        ? `${c.customer} · ${__("{0} Meta accounts", String(c.accounts))}`
        : c.customer,
      value: c.customer,
    }))
  );

  const syncable = computed(() =>
    accounts.value.filter((a) => a.can_sync && a.insights_allowed)
  );
  const syncing = ref(false);
  async function syncNow() {
    syncing.value = true;
    try {
      await Promise.all(
        syncable.value.map((a) =>
          call("helpdesk.api.meta_insights.sync_now", { project: a.project })
        )
      );
      toast.success(
        __("Syncing the last 90 days from Meta. Reload in a few minutes.")
      );
    } catch (e) {
      toast.error(errorText(e, __("Couldn't start the sync.")));
    } finally {
      syncing.value = false;
    }
  }

  function downloadPdf() {
    if (!data.value?.selected) return;
    const params = new URLSearchParams({
      customer: data.value.selected,
      from_date: filters.from_date,
      to_date: filters.to_date,
    });
    window.open(`/api/method/${pdfMethod}?${params}`, "_blank");
  }

  return reactive({
    filters,
    periodOptions,
    periodLabel,
    setPeriod,
    setFilter,
    report,
    data,
    social,
    accounts,
    clientOptions,
    syncable,
    syncing,
    syncNow,
    downloadPdf,
  });
}
