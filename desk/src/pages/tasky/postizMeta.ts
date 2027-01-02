import type { Tone } from "@/components/tone";
import { __ } from "@/translation";
import type { Component } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideClock from "~icons/lucide/clock";
import LucideLoader from "~icons/lucide/loader";
import LucideSend from "~icons/lucide/send";

/** What the Social tab and the Publish dialog share about Postiz channels. */

export type ChannelStatus = "Connected" | "Expired" | "Error";

export interface ChannelDefaults {
  visibility?: string;
  made_for_kids?: string;
  privacy_level?: string;
}

export interface PostizChannel {
  name: string;
  platform: string;
  display_name?: string | null;
  profile?: string | null;
  profile_url?: string | null;
  picture?: string | null;
  status: ChannelStatus;
  last_error?: string | null;
  connected_by?: string | null;
  connected_on?: string | null;
  defaults: ChannelDefaults;
}

// the values match helpdesk.integrations.postiz.rules.DEFAULT_CHOICES
export const YOUTUBE_VISIBILITY = [
  { label: __("Public"), value: "public" },
  { label: __("Unlisted"), value: "unlisted" },
  { label: __("Private"), value: "private" },
];
export const MADE_FOR_KIDS = [
  { label: __("No, not made for kids"), value: "no" },
  { label: __("Yes, made for kids"), value: "yes" },
];
export const TIKTOK_PRIVACY = [
  { label: __("Everyone"), value: "PUBLIC_TO_EVERYONE" },
  { label: __("Friends"), value: "MUTUAL_FOLLOW_FRIENDS" },
  { label: __("Followers"), value: "FOLLOWER_OF_CREATOR" },
  { label: __("Only the account"), value: "SELF_ONLY" },
];

/** ChannelIcon draws LinkedIn's mark for a LinkedIn Page too. */
export function iconFor(platform: string): string {
  return platform === "LinkedIn Page" ? "LinkedIn" : platform;
}

export const CHANNEL_STATUS: Record<
  ChannelStatus,
  { label: string; tone: Tone; icon: Component }
> = {
  Connected: { label: "Connected", tone: "success", icon: LucideCircleCheck },
  Expired: { label: "Expired", tone: "danger", icon: LucideCircleAlert },
  Error: { label: "Needs attention", tone: "danger", icon: LucideCircleAlert },
};

export type RowStatus =
  | "Queued"
  | "Publishing"
  | "Sent"
  | "Published"
  | "Failed";

export const ROW_STATUS: Record<
  RowStatus,
  { label: string; tone: Tone; icon: Component }
> = {
  Queued: { label: "Queued", tone: "info", icon: LucideClock },
  Publishing: { label: "Sending", tone: "info", icon: LucideLoader },
  // Postiz took it; the network hasn't shown it yet
  Sent: { label: "Sent to Postiz", tone: "info", icon: LucideSend },
  Published: { label: "Published", tone: "success", icon: LucideCircleCheck },
  Failed: { label: "Failed", tone: "danger", icon: LucideCircleAlert },
};
