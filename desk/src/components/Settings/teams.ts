import { __ } from "@/translation";

// the walls of Settings → Agents, in HR's words (helpdesk.api.departments.WALL_ROLES), for
// someone who joins no company: Invite employees and an Employee's Create user
export const TEAMS = [
  { value: "", label: __("No team: developers, HR and others") },
  { value: "ERP Employee", label: __("ERP team") },
  { value: "DM Employee", label: __("Digital team") },
  { value: "Sales Employee", label: __("Sales team") },
];
export const TEAM_HELP: Record<string, string> = {
  "": __("Works in any department, and sees no content calendar."),
  "ERP Employee": __("Works on tickets. Sees no Digital projects or content."),
  "DM Employee": __("Gets the content calendar. Sees no ERP projects."),
  "Sales Employee": __(
    "Sees only the sales pages. Their Sales Head then gives them leads access in Sales team."
  ),
};
