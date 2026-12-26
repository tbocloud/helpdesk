<template>
  <details
    class="group rounded-xl border border-outline-gray-2 bg-surface-base p-4"
  >
    <summary
      class="flex cursor-pointer list-none items-center gap-2 rounded text-base font-semibold text-ink-gray-9 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
    >
      <LucideChevronRight
        class="size-4 text-ink-gray-6 transition-transform group-open:rotate-90"
        aria-hidden="true"
      />
      {{ __("Metric definitions and notes") }}
    </summary>
    <dl class="mt-3 grid grid-cols-1 gap-x-6 gap-y-3 text-p-sm md:grid-cols-2">
      <div v-for="item in DEFINITIONS" :key="item.term">
        <dt class="font-medium text-ink-gray-9">{{ item.term }}</dt>
        <dd class="text-ink-gray-7">{{ item.text }}</dd>
      </div>
    </dl>
  </details>
</template>

<script setup lang="ts">
/** What each Instagram and Facebook number means, under MetaInsights. */
import { __ } from "@/translation";
import LucideChevronRight from "~icons/lucide/chevron-right";
import { MIN_RATE_REACH } from "../socialReport";

const DEFINITIONS = [
  {
    term: __("Followers"),
    text: __(
      "The accounts' followers on the last day Meta gave. New followers are follows minus unfollows in the period; Instagram counts them only from 100 followers."
    ),
  },
  {
    term: __("Reach"),
    text: __(
      "People who saw the account's content, counted each day on each platform; the same person on both platforms counts twice."
    ),
  },
  {
    term: __("Views"),
    text: __(
      "Times the account's content was played or shown, counted each day on each platform; one person can view it many times. Views replace impressions, which Meta retired."
    ),
  },
  {
    term: __("Engagements"),
    text: __(
      "Likes (Facebook's reactions), comments, shares and saves on the whole account, each day."
    ),
  },
  {
    term: __("Engagement rate"),
    text: __(
      "The period's posts' interactions per person they reached, in percent. By day, it is the day's engagements per person reached that day, for days that reached at least {0} people: on a day that reached almost nobody, a few interactions on older posts would read as hundreds of percent.",
      String(MIN_RATE_REACH)
    ),
  },
  {
    term: __("Profile actions"),
    text: __(
      "Profile visits and website clicks as each platform counts them. Messages are the messages people sent, once the client allowed Meta to share them."
    ),
  },
  {
    term: __("Best time to post"),
    text: __(
      "The last 90 days' posts by the weekday and three hours they went out, in this site's time zone. Empty cells had no posts."
    ),
  },
  {
    term: __("Audience"),
    text: __(
      "Instagram followers this month, for accounts with 100 followers or more; Meta gives the top 45 cities only. Meta no longer gives Facebook's audience."
    ),
  },
  {
    term: __("Change"),
    text: __(
      "Against the same number of days just before. A platform with no numbers then shows no change."
    ),
  },
  {
    term: __("Updates"),
    text: __(
      "Social numbers come from Meta, synced every night; Meta can be up to two days late."
    ),
  },
];
</script>
