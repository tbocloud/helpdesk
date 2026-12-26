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
    "Staffing Plan",
    "Job Requisition",
    "Job Opening",
    "Job Applicant",
    "Employee Referral",
    "Interview",
    "Interview Feedback",
    "Job Offer",
    "Appointment Letter",
  ],
  onboarding: ["Employee Onboarding", "Employee"],
  employees: [
    "Employee",
    "Employee Promotion",
    "Employee Transfer",
    "Employee Skill Map",
  ],
  attendance: [
    "Attendance",
    "Employee Checkin",
    "Attendance Request",
    "Shift Request",
    "Shift Assignment",
    "Shift Schedule",
    "Shift Schedule Assignment",
  ],
  leave: [
    "Leave Application",
    "Leave Allocation",
    "Leave Policy Assignment",
    "Compensatory Leave Request",
    "Leave Encashment",
    "Leave Policy",
    "Holiday List",
  ],
  timesheets: [],
  performance: [
    "Appraisal Cycle",
    "Appraisal",
    "Goal",
    "Employee Performance Feedback",
  ],
  engagement: [
    "Employee Grievance",
    "Training Program",
    "Training Event",
    "Training Feedback",
    "Training Result",
  ],
  expenses: [
    "Expense Claim",
    "Employee Advance",
    "Travel Request",
    "Vehicle Log",
  ],
  separation: [
    "Employee Separation",
    "Exit Interview",
    "Full and Final Statement",
    "Gratuity",
  ],
  payroll: [
    "Payroll Entry",
    "Salary Slip",
    "Salary Structure",
    "Salary Structure Assignment",
    "Additional Salary",
    "Employee Incentive",
    "Retention Bonus",
    "Employee Benefit Application",
    "Employee Benefit Claim",
    "Employee Tax Exemption Declaration",
    "Employee Tax Exemption Proof Submission",
    "Employee Other Income",
    "Salary Withholding",
  ],
};

/**
 * Each step's setup: the types, templates and rules its records rest on. Each has a list
 * page like a stage's, reached from the step page's Setup card rather than the sidebar,
 * which keeps to the day-to-day work.
 */
export const HR_SETUP: Record<HrStepKey, string[]> = {
  recruitment: [
    "Interview Type",
    "Interview Round",
    "Job Applicant Source",
    "Offer Term",
    "Job Offer Term Template",
    "Appointment Letter Template",
  ],
  onboarding: ["Employee Onboarding Template"],
  employees: [
    "Department",
    "Designation",
    "Branch",
    "Employee Grade",
    "Employment Type",
    "Employee Group",
    "Skill",
    "Identification Document Type",
    "Employee Health Insurance",
  ],
  attendance: ["Shift Type", "Shift Location"],
  leave: ["Leave Type", "Leave Period", "Leave Block List"],
  timesheets: [],
  performance: ["Appraisal Template", "KRA", "Employee Feedback Criteria"],
  engagement: ["Grievance Type"],
  expenses: ["Expense Claim Type", "Purpose of Travel", "Vehicle Service Item"],
  separation: ["Employee Separation Template", "Gratuity Rule"],
  payroll: [
    "Salary Component",
    "Payroll Period",
    "Income Tax Slab",
    "Employee Tax Exemption Category",
    "Employee Tax Exemption Sub Category",
  ],
};

/** Every list page a step has: its stages, then its setup. */
export const hrListsOf = (step: HrStepKey) => [
  ...HR_STAGES[step],
  ...HR_SETUP[step],
];

/** A stage's path segment: "Job Opening" → "job-opening". */
export const stageSlug = (doctype: string) =>
  doctype.toLowerCase().replace(/ /g, "-");

/** The route name of a stage's list page. */
export const hrStageRoute = (step: HrStepKey, doctype: string) =>
  `HrStage:${step}:${stageSlug(doctype)}`;
