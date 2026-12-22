import { __ } from "@/translation";

export const LEAD_REPORTING_API = "helpdesk.api.lead_reporting";
/** get_reporting is read by the Companies page's section and the editor; they share one copy. */
export const LEAD_REPORTING_CACHE = "leadReporting";

/** What the setup maps, from helpdesk/crm_dashboard/registry.py (describe). */
export interface Registry {
  categories: string[];
  mapped_fields: Record<string, { label: string; kind: string }>;
  required_fields: string[];
  field_types: Record<string, string[]>;
}

export interface StatusRow {
  status: string;
  category: string;
  company: string;
}

/** helpdesk.api.lead_reporting.get_source: the one setup (an HD CRM Source). */
export interface ReportingSource {
  name: string;
  source_name: string;
  enabled: 0 | 1;
  last_sync_status: "" | "OK" | "Failed" | null;
  last_synced_on: string | null;
  last_full_sync_on: string | null;
  leads_synced: number;
  last_error: string | null;
  running: boolean;
  status_map: StatusRow[];
  statuses: {
    status: string;
    company: string;
    category: string;
    leads: number;
  }[];
  modified: string;
  [field: string]: unknown;
}

/** helpdesk.api.lead_reporting.get_reporting */
export interface LeadReportingData {
  currency: string | null;
  crm_connection: { enabled: boolean; site_url: string | null };
  registry: Registry;
  /** null until lead reporting is set up */
  source: ReportingSource | null;
}

/** One line on the copy's last sync, for its row and its page. */
export function syncSummary(
  source: Pick<
    ReportingSource,
    | "enabled"
    | "running"
    | "last_sync_status"
    | "leads_synced"
    | "last_synced_on"
  >,
  fromNow: (date: string) => string
) {
  if (source.running) return __("Syncing now…");
  if (!source.enabled) return __("Switched off; the leads aren't read.");
  if (!source.last_synced_on)
    return source.last_sync_status === "Failed"
      ? __("Couldn't be read yet.")
      : __("Not read yet.");
  const when = fromNow(source.last_synced_on);
  return source.last_sync_status === "Failed"
    ? __(
        "Last read failed; {0} leads from {1}.",
        String(source.leads_synced),
        when
      )
    : __("{0} leads, read {1}.", String(source.leads_synced), when);
}
