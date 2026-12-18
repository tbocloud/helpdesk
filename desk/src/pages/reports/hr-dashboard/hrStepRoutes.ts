/**
 * The employee journey's eleven steps in order, each with its page at /hr/<step>
 * (docs/hr-dashboard.md). Kept apart from hrSteps.ts so the router and the sidebar
 * don't load the pages' code.
 */
export const HR_STEP_KEYS = [
  "recruitment",
  "onboarding",
  "employees",
  "attendance",
  "leave",
  "timesheets",
  "performance",
  "engagement",
  "expenses",
  "separation",
  "payroll",
] as const;

export type HrStepKey = typeof HR_STEP_KEYS[number];

/** The route name of a step's page. */
export const hrStepRoute = (step: HrStepKey) => `HrStep:${step}`;

/**
 * Each step's stages: the ERP record types HR works on in it, in the order the work goes.
 * Each has its own list page (/hr/<step>/<stage>) under the step in the sidebar, and the
 * step page's New menu creates them. Timesheets are the hub's own, so that step has none.
 */
export const HR_STAGES: Record<HrStepKey, string[]> = {
  recruitment: [
    "Job Requisition",
    "Job Opening",
    "Job Applicant",
    "Interview",
    "Job Offer",
  ],
  onboarding: ["Employee Onboarding", "Employee"],
  employees: ["Employee"],
  attendance: [
    "Attendance",
    "Attendance Request",
    "Shift Request",
    "Shift Assignment",
  ],
  leave: [
    "Leave Application",
    "Leave Allocation",
    "Compensatory Leave Request",
    "Leave Encashment",
    "Leave Policy",
    "Holiday List",
  ],
  timesheets: [],
  performance: ["Appraisal", "Goal", "Employee Performance Feedback"],
  engagement: ["Employee Grievance"],
  expenses: ["Expense Claim", "Employee Advance", "Travel Request"],
  separation: ["Employee Separation", "Full and Final Statement"],
  payroll: ["Additional Salary", "Salary Structure Assignment"],
};

/** A stage's path segment: "Job Opening" → "job-opening". */
export const stageSlug = (doctype: string) =>
  doctype.toLowerCase().replace(/ /g, "-");

/** The route name of a stage's list page. */
export const hrStageRoute = (step: HrStepKey, doctype: string) =>
  `HrStage:${step}:${stageSlug(doctype)}`;
