// Health checks: the Business Health Checks from the TBO website, for the people who follow
// them up (docs/business-health-check.md). Managers see every check and make its lead;
// everyone else sees the checks whose lead they own.
import { __ } from "@/translation";

const API = "helpdesk.api.health_checks";
export const HEALTH_CHECKS_API = {
  list: `${API}.get_health_checks`,
  one: `${API}.get_health_check`,
  leadForm: `${API}.get_lead_form`,
  createLead: `${API}.create_lead`,
  setLead: `${API}.set_lead`,
  findLeads: `${API}.find_leads`,
};

export interface HealthCheckRow {
  name: string;
  business_name: string;
  contact_name: string | null;
  phone: string | null;
  email: string | null;
  report_link: string | null;
  stage2_report_link: string | null;
  erp_report_link: string | null;
  lead: string | null;
  lead_name: string | null;
  lead_owner: string | null;
  lead_owner_name: string | null;
  creation: string;
  modified: string;
}

export interface HealthCheck extends HealthCheckRow {
  stage2_summary: string | null;
  erp_summary: string | null;
  problem_summary: string | null;
  client_note: string | null;
  voice_note: string | null;
}

export interface HealthCheckList {
  rows: HealthCheckRow[];
  total: number;
  can_see_all: boolean;
  can_make_leads: boolean;
}

export interface HealthCheckDetail {
  check: HealthCheck;
  can_make_leads: boolean;
  can_link_lead: boolean;
}

/** A lead to link, from the hub's copy of the ERP's leads (docs/lead-mirror.md). */
export interface LeadMatch {
  name: string;
  lead_name: string | null;
  company_name: string | null;
  lead_owner: string | null;
  lead_owner_name: string | null;
  tbo_stage: string | null;
}

/** The New Lead form's pick lists, as the ERP site sends them (names, or rows with one). */
export interface HealthCheckLeadOptions {
  sources?: string[];
  segments?: string[];
  territories?: string[];
  industries?: (string | { name?: string; value?: string })[];
  departments?: { name: string }[];
  owners?: { email: string; full_name?: string }[];
}

export interface HealthCheckLeadForm {
  values: Record<string, string>;
  options: HealthCheckLeadOptions;
}

/** Each report the client has, in the order they take the checks. */
export function reportsOf(check: HealthCheckRow) {
  return [
    { label: __("Stage 1"), url: check.report_link },
    { label: __("Stage 2"), url: check.stage2_report_link },
    { label: __("ERP check"), url: check.erp_report_link },
  ].filter((report): report is { label: string; url: string } =>
    isWebLink(report.url)
  );
}

// only real web links: the website always sends https://…/results/#id=…&k=…
export function isWebLink(url: string | null | undefined): url is string {
  return /^https?:\/\//i.test(url || "");
}

/** A pick list as select options, with an empty first choice. */
export function choices(
  list: HealthCheckLeadOptions["industries"] | undefined,
  blank = __("Not set")
) {
  const values = (list || [])
    .map((item) =>
      typeof item === "string" ? item : item?.name || item?.value || ""
    )
    .filter(Boolean);
  return [
    { label: blank, value: "" },
    ...values.map((v) => ({ label: v, value: v })),
  ];
}
