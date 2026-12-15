import { __ } from "@/translation";

export const CHANNELS = [
  "Instagram",
  "Facebook",
  "LinkedIn",
  "X",
  "YouTube",
  "Blog",
  "Email",
  "WhatsApp",
];
export const FORMATS = [
  "Post",
  "Carousel",
  "Reel",
  "Story",
  "Video",
  "Article",
  "Newsletter",
];
export const STATUSES = [
  "Idea",
  "Drafting",
  "Design",
  "Internal Review",
  "Manager Approved",
  "Client Review",
  "Changes Requested",
  "Manager Rejected",
  "Approved",
  "Scheduled",
  "Published",
  "Cancelled",
];

// a manager approves a post in the content portal before it goes to the client
export const MANAGER_APPROVED = "Manager Approved";
// a manager rejected it outright: it stays with the team, its parts not reopened
export const MANAGER_REJECTED = "Manager Rejected";
// statuses a post can be sent to a manager from (MANAGER_SENDABLE in hd_content_post.py)
export const MANAGER_SENDABLE = [
  "Idea",
  "Drafting",
  "Design",
  "Internal Review",
  MANAGER_APPROVED,
  "Changes Requested",
  MANAGER_REJECTED,
];

// Calendar colour by workflow stage (always shown alongside the status text)
export function stageColor(status: string) {
  if (status === "Published") return "green";
  if (["Approved", "Scheduled"].includes(status)) return "violet";
  if (
    [
      "Internal Review",
      MANAGER_APPROVED,
      "Client Review",
      "Changes Requested",
      MANAGER_REJECTED,
    ].includes(status)
  )
    return "amber";
  return "blue";
}

export type ClientApproval = "awaiting" | "approved";

// What the client's approval looks like on a post: the client still has to decide
// (Client Review, or sent back with changes), or has approved (every later stage).
// Earlier stages and Cancelled say nothing yet.
export function clientApproval(status: string): ClientApproval | null {
  if (["Client Review", "Changes Requested"].includes(status))
    return "awaiting";
  if (["Approved", "Scheduled", "Published"].includes(status))
    return "approved";
  return null;
}

export type ManagerApproval = "waiting" | "approved" | "changes" | "rejected";

export type ApprovalFields = Pick<
  ContentPost,
  "status" | "manager_decision" | "manager_feedback" | "manager_requested_by"
>;

// What the manager's approval looks like on a post, from `manager_decision` (reset each
// time the post goes to a manager): waiting in Internal Review while a request is open
// (sent, not decided); rejected while the post is Manager Rejected; sent back with changes
// (or rejected, before Manager Rejected existed) while the post is Changes Requested and
// their notes stand (going to the client clears them); approved from Manager Approved on. Nothing for posts never sent to a manager, back in the team's
// hands, or cancelled.
export function managerApproval(post: ApprovalFields): ManagerApproval | null {
  if (post.status === "Internal Review")
    return post.manager_requested_by && !post.manager_decision
      ? "waiting"
      : null;
  if (post.status === MANAGER_REJECTED) return "rejected";
  if (post.status === "Changes Requested") {
    if (!post.manager_feedback) return null;
    if (post.manager_decision === "Rejected") return "rejected";
    if (post.manager_decision === "Changes Requested") return "changes";
    return null;
  }
  if (
    post.manager_decision === "Approved" &&
    !["Idea", "Drafting", "Design", "Cancelled"].includes(post.status)
  )
    return "approved";
  return null;
}

// The client sent it back: Changes Requested that the manager didn't ask for.
export function clientAskedForChanges(post: ApprovalFields): boolean {
  return post.status === "Changes Requested" && !managerApproval(post);
}

export interface ContentPost {
  name: string;
  title: string;
  status: string;
  channel: string;
  platforms?: string;
  format?: string;
  customer: string;
  // one of the customer's branches ("Roxy - Kochi"), when it has any
  branch?: string | null;
  // the festival or occasion the post is for; the calendar highlights it
  special_day?: string;
  publish_on?: string;
  published_on?: string;
  published_url?: string;
  // the live post's link on each platform ({"Instagram": "https://…"}), as JSON
  published_links?: string | Record<string, string> | null;
  // when the hub will post it to Facebook / Instagram (Publish to Meta)
  meta_publish_on?: string;
  // a paid boost is or was running (Boost this post)
  meta_boosted?: number;
  // the manager's decision in the content portal this round
  manager_decision?: "" | "Approved" | "Changes Requested" | "Rejected" | null;
  manager_feedback?: string | null;
  // who sent it for manager approval (the latest round)
  manager_requested_by?: string | null;
  caption?: string;
  /** for the team: an example or source to follow */
  reference_link?: string;
  brief?: string;
  /** the idea of the post, the Sheet's Concept column */
  concept?: string;
  writer?: string;
  designer?: string;
  marketer?: string;
  video_editor?: string;
  writer_hours?: number;
  designer_hours?: number;
  video_editor_hours?: number;
  marketer_hours?: number;
  times_postponed?: number;
}

export const TEAM_ROLES = [
  { field: "writer", label: "Writer" },
  { field: "designer", label: "Designer" },
  { field: "video_editor", label: "Video editor" },
  { field: "marketer", label: "Digital marketer" },
] as const;

/** One person on a role, with how far they are with that role's task. */
export interface RolePerson {
  user: string;
  full_name: string;
  task?: string;
  status?: string;
  due?: string | null;
}

export type TeamRole = typeof TEAM_ROLES[number]["field"];

// each role keeps its colour across the board's role boxes and the Tasks view's cards;
// full class strings so Tailwind's scanner keeps them
export const ROLE_TONES: Record<TeamRole, string> = {
  writer: "bg-brand-soft text-brand-ink",
  designer: "bg-info-soft text-info",
  marketer: "bg-success-soft text-success",
  video_editor: "bg-warning-soft text-warning",
};
export type EntryAction = "publish" | "postpone" | "cancel" | "assign" | "meta";

// Done with: never missed, never needs a reminder
export const CLOSED_STATUSES = ["Published", "Cancelled"];

export function isMissed(post: ContentPost, now = new Date()) {
  return (
    !!post.publish_on &&
    !CLOSED_STATUSES.includes(post.status) &&
    new Date(post.publish_on.replace(" ", "T")) < now
  );
}

// Not approved yet and going live within two days: the client needs chasing
const APPROVED_STATUSES = ["Approved", "Scheduled", ...CLOSED_STATUSES];
export function needsApprovalSoon(post: ContentPost, now = new Date()) {
  if (!post.publish_on || APPROVED_STATUSES.includes(post.status)) return false;
  const left =
    new Date(post.publish_on.replace(" ", "T")).getTime() - now.getTime();
  return left >= 0 && left <= 48 * 60 * 60 * 1000;
}

export interface ContentOccasion {
  date: string;
  occasion: string;
  region: string;
  idea?: string;
}

// Text Editor fields store HTML; the dialogs edit plain text. innerText of an element
// that isn't on the page drops every line break, so paragraphs and <br> become breaks first.
export function htmlToText(html?: string) {
  if (!html) return "";
  // innerText of an element not on the page drops every line break, so the breaks are
  // put back by hand: the inverse of textToHtml (<br> a line, <p> a blank line between)
  const doc = new DOMParser().parseFromString(html, "text/html");
  doc.querySelectorAll("br").forEach((br) => br.replaceWith("\n"));
  doc.querySelectorAll("li").forEach((el) => el.append("\n"));
  doc.querySelectorAll("p, div").forEach((el) => el.append("\n\n"));
  return (doc.body.textContent ?? "").replace(/\n{3,}/g, "\n\n").trim();
}

export function textToHtml(text: string) {
  if (!text.trim()) return "";
  const escape = (s: string) => {
    const el = document.createElement("div");
    el.textContent = s;
    return el.innerHTML;
  };
  return text
    .split(/\n{2,}/)
    .map((para) => `<p>${escape(para).replace(/\n/g, "<br>")}</p>`)
    .join("");
}

// The copy holds one point per line: Enter starts the next point, and pasted blank
// lines, Windows line ends and spaces around a break are dropped so the points line up
export function copyPoints(text: string) {
  return text.replace(/[^\S\n]*(\r\n?|\n)\s*/g, "\n");
}

// Malayalam copied from a PDF splits a vowel sign off its letter ("പ ോയി" for "പോയി");
// valid Malayalam never has a space there. The server mends saves the same way.
const MALAYALAM_SPLIT_SIGN =
  /([\u0D00-\u0D7F])\s+([\u0D02\u0D03\u0D3E-\u0D4D\u0D57\u0D62\u0D63])/g;

// "campaign-ുകൾ" copied as "campaign-ു കൾ"; a "-ു" standing alone means nothing
const MALAYALAM_SPLIT_PLURAL = /-\u0D41\s+(\u0D15(?:\u0D7E|\u0D33\u0D4D))/g;

export function joinMalayalamSigns(text: string) {
  return text
    .replace(MALAYALAM_SPLIT_SIGN, "$1$2")
    .replace(MALAYALAM_SPLIT_PLURAL, "-\u0D41$1");
}

// The copy on one line, its points joined by " · ", for lists, titles and toasts
export function copyLine(title?: string) {
  return (title || "")
    .split("\n")
    .map((point) => point.trim())
    .filter(Boolean)
    .join(" · ");
}

// What a post is called: its copy, else its post type, then its ID, until the copy is written
/** Who a post is for: its branch, which names the customer too, else its customer. */
export function clientOf(post: {
  customer?: string | null;
  branch?: string | null;
}) {
  return post.branch || post.customer || "";
}

export function copyOf(post: {
  title?: string;
  format?: string;
  name?: string;
}) {
  return (
    copyLine(post.title) || post.format || post.name || __("Untitled post")
  );
}

// Every platform a post goes out on; older posts only have their channel
export function platformsOf(post: { channel?: string; platforms?: string }) {
  return (post.platforms || post.channel || "")
    .split(",")
    .map((p) => p.trim())
    .filter(Boolean);
}

// The live post's link on each platform. A post published before there was one link
// per platform has a single link, taken as its main platform's.
export function publishedLinksOf(
  post: Pick<
    ContentPost,
    "channel" | "platforms" | "published_url" | "published_links"
  >
): Record<string, string> {
  let links: Record<string, string> = {};
  try {
    links =
      typeof post.published_links === "string"
        ? JSON.parse(post.published_links || "{}")
        : post.published_links || {};
  } catch {
    links = {};
  }
  if (!Object.keys(links).length && post.published_url) {
    const main = platformsOf(post)[0];
    if (main) links = { [main]: post.published_url };
  }
  return links;
}
