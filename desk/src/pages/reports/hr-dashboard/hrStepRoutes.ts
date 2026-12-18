/**
 * The employee journey's twelve steps in order, each with its page at /hr/<step>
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
  "training",
  "engagement",
  "expenses",
  "separation",
  "payroll",
] as const;

export type HrStepKey = typeof HR_STEP_KEYS[number];

/** The route name of a step's page. */
export const hrStepRoute = (step: HrStepKey) => `HrStep:${step}`;
