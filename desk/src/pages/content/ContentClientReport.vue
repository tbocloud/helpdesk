<template>
  <div class="flex h-full flex-col">
    <LayoutHeader>
      <template #left-header>
        <div class="flex min-w-0 flex-col gap-1">
          <div
            class="flex min-w-0 items-center gap-1.5 text-lg font-bold md:text-[28px] md:leading-[1.2] md:tracking-[-0.02em]"
          >
            <router-link
              :to="{ name: 'ContentCalendar' }"
              class="truncate rounded text-ink-gray-6 hover:text-ink-gray-9"
              >{{ __("Content Calendar") }}</router-link
            >
            <LucideChevronRight
              class="size-5 shrink-0 text-ink-gray-5"
              aria-hidden="true"
            />
            <h1 class="truncate text-ink-gray-9">{{ __("Client report") }}</h1>
          </div>
          <p class="hidden text-[14px] text-ink-gray-6 md:block">
            {{
              __(
                "How the client's social media accounts did and what the content calendar delivered."
              )
            }}
          </p>
        </div>
      </template>
      <template #right-header>
        <Button
          v-if="syncable.length"
          size="md"
          :label="__('Sync now')"
          :tooltip="__('Read the last 90 days from Meta again')"
          :loading="syncing"
          @click="syncNow"
        >
          <template #prefix
            ><LucideRefreshCw class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
        <Button
          size="md"
          :label="__('Download PDF')"
          :tooltip="__('Download this report as a PDF to send to the client')"
          :disabled="!data?.report"
          @click="downloadPdf"
        >
          <template #prefix
            ><LucideFileText class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
      </template>
    </LayoutHeader>

    <div class="relative flex-1 overflow-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <div
          class="flex flex-wrap items-end gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
        >
          <div class="w-full sm:w-72">
            <FormControl
              v-model="filters.customer"
              type="select"
              size="md"
              :label="__('Client')"
              :options="clientOptions"
              :disabled="!clientOptions.length"
            />
          </div>
          <div class="flex flex-col gap-1.5">
            <span class="text-xs text-ink-gray-5">{{ __("Period") }}</span>
            <TabButtons
              :model-value="filters.period"
              :aria-label="__('Period')"
              :options="periodOptions"
              @update:model-value="setPeriod"
            />
          </div>
          <template v-if="filters.period === 'custom'">
            <div class="w-full sm:w-44">
              <FormControl
                v-model="filters.from_date"
                type="date"
                size="md"
                :label="__('From')"
              />
            </div>
            <div class="w-full sm:w-44">
              <FormControl
                v-model="filters.to_date"
                type="date"
                size="md"
                :label="__('To')"
              />
            </div>
          </template>
          <span class="pb-2.5 text-[13px] text-ink-gray-6">{{
            periodLabel
          }}</span>
        </div>

        <div
          v-if="report.error"
          class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-[13px] text-danger"
          role="alert"
        >
          {{ errorText(report.error, __("Couldn't load the report.")) }}
          <Button size="sm" :label="__('Retry')" @click="report.reload()" />
        </div>

        <div
          v-else-if="report.loading && !data"
          class="grid grid-cols-2 gap-3 lg:grid-cols-4"
          aria-busy="true"
        >
          <div
            v-for="i in 8"
            :key="i"
            class="h-28 animate-pulse rounded-xl bg-surface-gray-3"
          />
          <div
            class="col-span-2 h-72 animate-pulse rounded-xl bg-surface-gray-3 lg:col-span-4"
          />
        </div>

        <template v-else-if="data">
          <p
            v-if="!data.clients.length"
            class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-14 text-center text-p-sm text-ink-gray-6"
          >
            {{
              __(
                "No clients to report on yet. A client shows here once it has a post in the content calendar or a connected Meta account."
              )
            }}
          </p>

          <div
            v-else-if="data.report"
            class="flex flex-col gap-4 transition-opacity"
            :class="report.loading ? 'opacity-60' : ''"
          >
            <!-- why some social numbers are missing, and what to do about it -->
            <p
              v-if="!social"
              class="flex items-start gap-2 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3.5 text-p-sm text-ink-gray-7"
            >
              <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              {{
                __(
                  "No social media account is connected for this client, so only the content calendar is reported. Connect Meta from the client's project, on its Meta tab."
                )
              }}
            </p>
            <p
              v-else-if="!data.insights_enabled"
              class="flex items-start gap-2 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3.5 text-p-sm text-ink-gray-7"
            >
              <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              {{
                __(
                  "Reach reports are off, so no new numbers come from Meta. A System Manager turns them on in Settings → Meta once Meta has approved the insights permissions."
                )
              }}
            </p>
            <div
              v-for="account in accountNotices"
              :key="account.project"
              class="flex flex-wrap items-center justify-between gap-3 rounded-xl px-4 py-3.5 text-p-sm text-ink-gray-8"
              :class="
                account.tone === 'info' ? 'bg-info-soft' : 'bg-warning-soft'
              "
              :role="account.tone === 'info' ? 'status' : 'alert'"
            >
              <span class="flex items-start gap-2">
                <component
                  :is="
                    account.tone === 'info' ? LucideClock : LucideTriangleAlert
                  "
                  class="mt-0.5 size-4 shrink-0"
                  :class="
                    account.tone === 'info' ? 'text-info' : 'text-warning'
                  "
                  aria-hidden="true"
                />
                <span>
                  <b class="font-semibold">{{ account.name }}:</b>
                  {{ account.text }}
                </span>
              </span>
              <Button
                v-if="account.fix"
                size="sm"
                :label="__('Open the Meta tab')"
                :route="{
                  name: 'TaskyMeta',
                  params: { projectId: account.project },
                }"
              />
            </div>

            <section
              v-if="data.report.highlights.length"
              class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
              :aria-labelledby="ids.highlights"
            >
              <h2
                :id="ids.highlights"
                class="text-base font-semibold text-ink-gray-9"
              >
                {{ __("Highlights") }}
              </h2>
              <ul class="flex flex-col gap-2">
                <li
                  v-for="(line, i) in data.report.highlights"
                  :key="i"
                  class="flex items-start gap-2 text-p-sm text-ink-gray-8"
                >
                  <component
                    :is="TONES[line.tone].icon"
                    class="mt-0.5 size-4 shrink-0"
                    :class="TONES[line.tone].ink"
                    aria-hidden="true"
                  />
                  <span>
                    <span class="sr-only">{{ TONES[line.tone].label }}: </span>
                    {{ line.text }}
                  </span>
                </li>
              </ul>
            </section>

            <template v-if="social">
              <section
                class="grid grid-cols-2 gap-3 lg:grid-cols-4"
                :aria-label="__('Account totals')"
              >
                <StatTile
                  v-for="tile in tiles"
                  :key="tile.label"
                  :label="tile.label"
                  :value="tile.value"
                  :sub="tile.sub"
                  :icon="tile.icon"
                  :delta="tile.delta"
                  :delta-text="tile.deltaText"
                />
              </section>

              <section
                class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
                :aria-labelledby="ids.daily"
              >
                <div class="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2
                      :id="ids.daily"
                      class="text-base font-semibold text-ink-gray-9"
                    >
                      {{ __("Day by day") }}
                    </h2>
                    <p class="text-p-sm text-ink-gray-6">
                      {{ metricHint }}
                    </p>
                  </div>
                  <TabButtons
                    :model-value="metric"
                    :aria-label="__('Number to show')"
                    :options="metricOptions"
                    @update:model-value="metric = $event"
                  />
                </div>
                <WeekLineChart
                  v-if="social.days.length && hasDaily"
                  :days="social.days"
                  :series="chartSeries"
                  :label="__('{0} per day', currentMetricLabel)"
                  day-format="D MMM"
                  area
                  height="h-64"
                />
                <p v-else class="py-14 text-center text-p-sm text-ink-gray-6">
                  {{ __("No numbers from Meta for these days yet.") }}
                </p>
              </section>

              <section
                class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
                :aria-labelledby="ids.content"
              >
                <div>
                  <h2
                    :id="ids.content"
                    class="text-base font-semibold text-ink-gray-9"
                  >
                    {{ __("Content") }}
                  </h2>
                  <p class="text-p-sm text-ink-gray-6">
                    {{
                      __(
                        "What the period's posts added up to on Facebook and Instagram. Likes on Facebook are all reactions; only Instagram counts saves."
                      )
                    }}
                  </p>
                </div>
                <dl class="grid grid-cols-3 gap-3 sm:grid-cols-6">
                  <div
                    v-for="item in contentCounts"
                    :key="item.label"
                    class="flex flex-col gap-0.5 rounded-lg bg-surface-gray-1 px-3 py-2"
                  >
                    <dt class="text-xs text-ink-gray-6">{{ item.label }}</dt>
                    <dd
                      class="font-mono text-lg font-semibold tabular-nums text-ink-gray-9"
                    >
                      {{ item.value }}
                    </dd>
                  </div>
                </dl>
              </section>

              <div
                class="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]"
              >
                <div class="flex min-w-0 flex-col gap-4">
                  <section
                    v-for="list in postLists"
                    :key="list.id"
                    class="flex min-w-0 flex-col rounded-xl border border-outline-gray-2 bg-surface-base"
                    :aria-labelledby="list.id"
                  >
                    <header class="px-4 pb-2 pt-4">
                      <h2
                        :id="list.id"
                        class="text-base font-semibold text-ink-gray-9"
                      >
                        {{ list.title }}
                      </h2>
                      <p class="text-p-sm text-ink-gray-6">{{ list.hint }}</p>
                    </header>
                    <p
                      v-if="!list.posts.length"
                      class="px-4 pb-10 pt-6 text-center text-p-sm text-ink-gray-6"
                    >
                      {{ __("Nothing was posted in this period.") }}
                    </p>
                    <ul v-else class="divide-y divide-outline-gray-1">
                      <li
                        v-for="post in list.posts"
                        :key="post.name"
                        class="flex gap-3 px-4 py-3"
                      >
                        <div
                          class="grid size-14 shrink-0 place-items-center overflow-hidden rounded-lg bg-surface-gray-2"
                        >
                          <img
                            v-if="
                              post.thumbnail_url && !brokenImages.has(post.name)
                            "
                            :src="post.thumbnail_url"
                            alt=""
                            class="size-full object-cover"
                            loading="lazy"
                            referrerpolicy="no-referrer"
                            @error="brokenImages.add(post.name)"
                          />
                          <component
                            :is="KIND_ICONS[post.kind] || LucideImage"
                            v-else
                            class="size-5 text-ink-gray-5"
                            aria-hidden="true"
                          />
                        </div>
                        <div class="flex min-w-0 flex-1 flex-col gap-1">
                          <p class="line-clamp-2 text-p-sm text-ink-gray-9">
                            {{ post.caption || __("No caption") }}
                          </p>
                          <p class="text-xs text-ink-gray-6">
                            {{ __(post.platform) }} ·
                            {{ __(post.kind || "Other") }}
                            ·
                            {{ dateFormat(post.posted_on, "D MMM, h:mm a") }}
                            <template v-if="post.content_post">
                              ·
                              <router-link
                                :to="{
                                  name: 'ContentCalendar',
                                  query: { post: post.content_post },
                                }"
                                class="rounded text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                                >{{ __("In the calendar") }}</router-link
                              >
                            </template>
                          </p>
                          <p
                            v-if="post.insights_note"
                            class="text-xs text-ink-gray-6"
                          >
                            {{ post.insights_note }}
                          </p>
                        </div>
                        <dl
                          class="grid shrink-0 grid-cols-[auto_auto] content-start gap-x-3 gap-y-0.5 text-right text-xs tabular-nums"
                        >
                          <dt class="text-ink-gray-6">{{ __("Reach") }}</dt>
                          <dd class="font-semibold text-ink-gray-9">
                            {{ formatCount(post.reach) }}
                          </dd>
                          <dt class="text-ink-gray-6">
                            {{ __("Interactions") }}
                          </dt>
                          <dd class="text-ink-gray-8">
                            {{ formatCount(post.interactions) }}
                          </dd>
                        </dl>
                        <a
                          v-if="post.permalink"
                          :href="post.permalink"
                          target="_blank"
                          rel="noopener noreferrer"
                          class="grid size-8 shrink-0 place-items-center rounded-lg text-ink-gray-6 hover:bg-surface-gray-2 hover:text-ink-gray-9 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                          :aria-label="
                            __('Open the post on {0}', __(post.platform))
                          "
                        >
                          <LucideExternalLink
                            class="size-4"
                            aria-hidden="true"
                          />
                        </a>
                      </li>
                    </ul>
                  </section>
                </div>

                <section
                  class="flex flex-col gap-3 self-start rounded-xl border border-outline-gray-2 bg-surface-base p-4"
                  :aria-labelledby="ids.kinds"
                >
                  <div>
                    <h2
                      :id="ids.kinds"
                      class="text-base font-semibold text-ink-gray-9"
                    >
                      {{ __("What works best") }}
                    </h2>
                    <p class="text-p-sm text-ink-gray-6">
                      {{ __("Average reach per post, by kind") }}
                    </p>
                  </div>
                  <p
                    v-if="!social.kinds.length"
                    class="py-6 text-center text-p-sm text-ink-gray-6"
                  >
                    {{ __("No posts in this period.") }}
                  </p>
                  <ul v-else class="flex flex-col gap-3">
                    <li
                      v-for="kind in social.kinds"
                      :key="kind.kind"
                      class="flex flex-col gap-1"
                    >
                      <div
                        class="flex items-baseline justify-between gap-2 text-sm"
                      >
                        <span class="text-ink-gray-8">
                          {{ __(kind.kind) }}
                          <span class="text-xs text-ink-gray-6">
                            · {{ __("{0} posts", String(kind.posts)) }}
                          </span>
                        </span>
                        <b class="font-semibold tabular-nums text-ink-gray-9">{{
                          formatCount(kind.average_reach)
                        }}</b>
                      </div>
                      <span
                        class="h-1.5 overflow-hidden rounded-full bg-surface-gray-2"
                        aria-hidden="true"
                      >
                        <span
                          class="block h-full rounded-full bg-brand"
                          :style="{
                            width: `${barWidth(
                              kind.average_reach,
                              topKindReach
                            )}%`,
                          }"
                        />
                      </span>
                    </li>
                  </ul>
                </section>
              </div>
            </template>

            <section
              class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
              :aria-labelledby="ids.calendar"
            >
              <div>
                <h2
                  :id="ids.calendar"
                  class="text-base font-semibold text-ink-gray-9"
                >
                  {{ __("Content calendar") }}
                </h2>
                <p class="text-p-sm text-ink-gray-6">
                  {{
                    __(
                      "The client's posts due in this period, where they are in approval, and their open tasks."
                    )
                  }}
                </p>
              </div>
              <p
                v-if="!calendar.summary.posts"
                class="py-6 text-center text-p-sm text-ink-gray-6"
              >
                {{ __("No posts were due in this period.") }}
              </p>
              <div v-else class="grid grid-cols-1 gap-6 lg:grid-cols-2">
                <dl class="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div
                    v-for="item in deliveryCounts"
                    :key="item.label"
                    class="flex flex-col gap-0.5 rounded-lg bg-surface-gray-1 px-3 py-2"
                  >
                    <dt class="text-xs text-ink-gray-6">{{ item.label }}</dt>
                    <dd
                      class="font-mono text-lg font-semibold tabular-nums"
                      :class="
                        item.attention ? 'text-danger' : 'text-ink-gray-9'
                      "
                    >
                      {{ item.value }}
                    </dd>
                  </div>
                </dl>
                <ul class="flex flex-col gap-2.5" :aria-label="__('Approval')">
                  <li
                    v-for="stage in approvalStages"
                    :key="stage.key"
                    class="flex flex-col gap-1"
                  >
                    <div
                      class="flex items-baseline justify-between gap-2 text-sm"
                    >
                      <span class="text-ink-gray-8">{{ stage.label }}</span>
                      <b class="font-semibold tabular-nums text-ink-gray-9">{{
                        stage.value
                      }}</b>
                    </div>
                    <span
                      class="h-1.5 overflow-hidden rounded-full bg-surface-gray-2"
                      aria-hidden="true"
                    >
                      <span
                        class="block h-full rounded-full bg-brand"
                        :style="{
                          width: `${barWidth(
                            stage.value,
                            calendar.summary.posts
                          )}%`,
                        }"
                      />
                    </span>
                  </li>
                </ul>
              </div>
            </section>

            <p class="text-xs text-ink-gray-6">
              <template v-if="social">
                {{ __("Social numbers from Meta, synced every night.") }}
                {{
                  __(
                    "Reach is added up day by day, so a person reached on two days counts twice. Meta can be up to two days late."
                  )
                }}
              </template>
              {{
                __(
                  "Changes are against the period of the same length just before."
                )
              }}
            </p>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import StatTile from "@/components/StatTile.vue";
import WeekLineChart, {
  type WeekLine,
} from "@/pages/sales-dashboard/WeekLineChart.vue";
import { __ } from "@/translation";
import { dateFormat, errorText } from "@/utils";
import {
  Button,
  call,
  createResource,
  dayjs,
  FormControl,
  TabButtons,
  toast,
} from "frappe-ui";
import { computed, reactive, ref, useId, watch, type Component } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideClock from "~icons/lucide/clock";
import LucideExternalLink from "~icons/lucide/external-link";
import LucideEye from "~icons/lucide/eye";
import LucideFileText from "~icons/lucide/file-text";
import LucideFilm from "~icons/lucide/film";
import LucideGalleryHorizontal from "~icons/lucide/gallery-horizontal";
import LucideHeart from "~icons/lucide/heart";
import LucideImage from "~icons/lucide/image";
import LucideInfo from "~icons/lucide/info";
import LucideLink from "~icons/lucide/link";
import LucidePlay from "~icons/lucide/play";
import LucideRadio from "~icons/lucide/radio";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import LucideText from "~icons/lucide/text";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import LucideUserPlus from "~icons/lucide/user-plus";
import LucideUserRound from "~icons/lucide/user-round";
import LucideUsers from "~icons/lucide/users";
import { formatCount } from "./boost";

type Platform = "Facebook" | "Instagram";
type Metric = "reach" | "views" | "engagements";
type Period =
  | "this_week"
  | "last_week"
  | "this_month"
  | "last_month"
  | "custom";
type Tone = "good" | "attention" | "info";

interface Account {
  project: string;
  facebook_page_name: string | null;
  instagram_username: string | null;
  insights_allowed: boolean;
  insights_synced_on: string | null;
  insights_error: string | null;
  can_sync: boolean;
}
interface Totals {
  reach: number;
  views: number;
  engagements: number;
  profile_visits: number;
  link_clicks: number;
  net_follows: number;
}
interface ContentTotals {
  posts: number;
  videos: number;
  video_views: number;
  likes: number;
  comments: number;
  shares: number;
  saves: number;
}
interface PlatformSummary {
  platform: Platform;
  current: Totals;
  previous: Totals | null;
  followers: number | null;
  follows_counted: boolean;
  content: ContentTotals;
  engagement_rate: number | null;
}
interface Post {
  name: string;
  platform: Platform;
  kind: string | null;
  posted_on: string;
  caption: string | null;
  permalink: string | null;
  thumbnail_url: string | null;
  reach: number;
  interactions: number;
  content_post: string | null;
  insights_note: string | null;
}
interface Social {
  platforms: PlatformSummary[];
  days: string[];
  series: Record<Platform, Record<Metric, number[]>>;
  posts: Post[];
  lowest: Post[];
  post_count: number;
  content: ContentTotals;
  kinds: { kind: string; posts: number; average_reach: number }[];
  engagement_rate: number | null;
  unavailable: Partial<Record<string, string>>;
}
interface Calendar {
  summary: {
    posts: number;
    published: number;
    missed: number;
    upcoming: number;
    on_time_pct: number | null;
  };
  approvals: Record<string, number>;
  tasks: { pending: number; overdue: number };
}
interface ClientReport {
  insights_enabled: boolean;
  clients: { customer: string; accounts: number }[];
  selected: string | null;
  report: {
    accounts: Account[];
    social: Social | null;
    calendar: Calendar;
    highlights: { tone: Tone; text: string }[];
  } | null;
}

// one accent and a neutral: the legend names each line, so colour is never the only cue
const PLATFORM_COLORS: Record<Platform, string> = {
  Facebook: "--brand",
  Instagram: "--ink-gray-6",
};
const KIND_ICONS: Record<string, Component> = {
  Image: LucideImage,
  Carousel: LucideGalleryHorizontal,
  Video: LucideFilm,
  Reel: LucideFilm,
  Story: LucideRadio,
  Text: LucideText,
};
// a highlight's tone is said in words too, for readers who can't see the icon
const TONES: Record<Tone, { icon: Component; ink: string; label: string }> = {
  good: {
    icon: LucideCircleCheck,
    ink: "text-success",
    label: __("Going well"),
  },
  attention: {
    icon: LucideTriangleAlert,
    ink: "text-warning",
    label: __("Needs attention"),
  },
  info: { icon: LucideInfo, ink: "text-info", label: __("Note") },
};
// the server keeps more for the PDF
const VISIBLE_POSTS = 10;

const route = useRoute();
const router = useRouter();
const ids = {
  highlights: useId(),
  daily: useId(),
  content: useId(),
  kinds: useId(),
  calendar: useId(),
};

// -- the client and the period

const periodOptions = computed(() => [
  { label: __("This week"), value: "this_week" },
  { label: __("Last week"), value: "last_week" },
  { label: __("This month"), value: "this_month" },
  { label: __("Last month"), value: "last_month" },
  { label: __("Custom"), value: "custom" },
]);

// weeks run Monday to Sunday, whatever dayjs's locale says
function mondayOf(day: dayjs.Dayjs) {
  return day.subtract((day.day() + 6) % 7, "day").startOf("day");
}
function periodRange(period: Exclude<Period, "custom">): [string, string] {
  const today = dayjs();
  const [from, to] = {
    this_week: [mondayOf(today), mondayOf(today).add(6, "day")],
    last_week: [
      mondayOf(today).subtract(7, "day"),
      mondayOf(today).subtract(1, "day"),
    ],
    this_month: [today.startOf("month"), today.endOf("month")],
    last_month: [
      today.subtract(1, "month").startOf("month"),
      today.subtract(1, "month").endOf("month"),
    ],
  }[period];
  return [from.format("YYYY-MM-DD"), to.format("YYYY-MM-DD")];
}

// a link keeps its period: ?period=last_week, or ?period=custom&from=…&to=…
function startFilters() {
  const asked = String(route.query.period || "");
  const custom =
    asked === "custom" &&
    dayjs(String(route.query.from)).isValid() &&
    dayjs(String(route.query.to)).isValid();
  const period = (
    custom ||
    periodOptions.value.some((o) => o.value === asked && o.value !== "custom")
      ? asked
      : "this_month"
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
const calendar = computed(() => data.value!.report!.calendar);
const accounts = computed(() => data.value?.report?.accounts ?? []);

const clientOptions = computed(() =>
  (data.value?.clients ?? []).map((c) => ({
    label: c.accounts
      ? `${c.customer} · ${__("{0} Meta accounts", String(c.accounts))}`
      : c.customer,
    value: c.customer,
  }))
);

function accountName(a: Account) {
  return [
    a.facebook_page_name,
    a.instagram_username && `@${a.instagram_username}`,
  ]
    .filter(Boolean)
    .join(" · ");
}

// what stops an account's numbers, one line each
const accountNotices = computed(() =>
  accounts.value.flatMap((a) => {
    const notice = (tone: "info" | "attention", text: string, fix = false) => [
      { project: a.project, name: accountName(a), tone, text, fix },
    ];
    if (!a.insights_allowed)
      return notice(
        "attention",
        __(
          "the client hasn't allowed Meta to share these numbers. Connect Meta again from the project and allow the insights permissions."
        ),
        true
      );
    if (a.insights_error) return notice("attention", a.insights_error);
    if (!a.insights_synced_on)
      return notice(
        "info",
        __(
          "the first sync is running: the last 90 days arrive in a few minutes. Reload then."
        )
      );
    return [];
  })
);

// -- the tiles: both platforms added up, the split underneath

const platforms = computed(() => social.value?.platforms ?? []);
const instagram = computed(() =>
  platforms.value.find((p) => p.platform === "Instagram")
);

function sum(field: keyof Totals) {
  return platforms.value.reduce((n, p) => n + p.current[field], 0);
}

function split(value: (p: PlatformSummary) => string) {
  return platforms.value.length > 1
    ? platforms.value.map((p) => `${__(p.platform)} ${value(p)}`).join(" · ")
    : undefined;
}

// only platforms with numbers in the period before: one connected since would
// otherwise read as growth
function change(field: keyof Totals) {
  const compared = platforms.value.filter((p) => p.previous);
  const before = compared.reduce((n, p) => n + (p.previous?.[field] ?? 0), 0);
  if (!before) return { delta: null, deltaText: undefined };
  const now = compared.reduce((n, p) => n + p.current[field], 0);
  const pct = Math.round(((now - before) / before) * 100);
  return {
    delta: pct,
    deltaText: __("{0}% on the period before", `${pct > 0 ? "+" : ""}${pct}`),
  };
}

// a number the report can't give shows N/A and why, never a 0 that isn't true
function notAvailable(label: string, icon: Component, reason: string) {
  return { label, icon, value: __("N/A"), sub: reason, delta: null };
}

function instagramOnly(
  field: "profile_visits" | "link_clicks",
  label: string,
  icon: Component
) {
  const reason = social.value?.unavailable[field];
  if (reason) return notAvailable(label, icon, reason);
  return {
    label,
    icon,
    value: formatCount(instagram.value?.current[field] ?? 0),
    sub: __("Instagram only: Facebook Pages don't give it here"),
    ...change(field),
  };
}

const tiles = computed(() => {
  const counted = platforms.value.filter((p) => p.follows_counted);
  const net = counted.reduce((n, p) => n + p.current.net_follows, 0);
  const withFollowers = platforms.value.filter((p) => p.followers != null);
  const followers = withFollowers.reduce((n, p) => n + (p.followers ?? 0), 0);
  const rate = social.value?.engagement_rate;
  const content = social.value?.content;
  return [
    {
      label: __("Followers"),
      value: withFollowers.length ? formatCount(followers) : "—",
      sub: split((p) => (p.followers == null ? "—" : formatCount(p.followers))),
      icon: LucideUsers,
      delta: null,
    },
    counted.length
      ? {
          label: __("New followers"),
          value: `${net > 0 ? "+" : ""}${formatCount(net)}`,
          sub:
            counted.length < platforms.value.length
              ? __("Facebook only: Instagram gives follows from 100 followers")
              : __("Follows minus unfollows"),
          icon: LucideUserPlus,
          delta: null,
        }
      : notAvailable(
          __("New followers"),
          LucideUserPlus,
          __("Instagram gives follows only from 100 followers")
        ),
    {
      label: __("Reach"),
      value: formatCount(sum("reach")),
      sub: split((p) => formatCount(p.current.reach)),
      icon: LucideRadio,
      ...change("reach"),
    },
    {
      label: __("Views"),
      value: formatCount(sum("views")),
      // Meta retired impressions: the tile says so rather than show a number that isn't there
      sub: __("Impressions: {0}", social.value?.unavailable.impressions ?? ""),
      icon: LucideEye,
      ...change("views"),
    },
    {
      label: __("Engagements"),
      value: formatCount(sum("engagements")),
      sub:
        rate == null
          ? split((p) => formatCount(p.current.engagements))
          : __("{0}% of people reached by posts interacted", String(rate)),
      icon: LucideHeart,
      ...change("engagements"),
    },
    instagramOnly("profile_visits", __("Profile visits"), LucideUserRound),
    {
      label: __("Video views"),
      value: formatCount(content?.video_views ?? 0),
      sub: content?.videos
        ? __("{0} Reels and videos", String(content.videos))
        : __("No Reels or videos in this period"),
      icon: LucidePlay,
      delta: null,
    },
    instagramOnly("link_clicks", __("Link clicks"), LucideLink),
  ];
});

const contentCounts = computed(() => {
  const c = social.value?.content;
  return [
    { label: __("Posts"), value: formatCount(c?.posts ?? 0) },
    { label: __("Reels and videos"), value: formatCount(c?.videos ?? 0) },
    { label: __("Likes"), value: formatCount(c?.likes ?? 0) },
    { label: __("Comments"), value: formatCount(c?.comments ?? 0) },
    { label: __("Shares"), value: formatCount(c?.shares ?? 0) },
    { label: __("Saves"), value: formatCount(c?.saves ?? 0) },
  ];
});

// -- the chart

const metric = ref<Metric>("reach");
const metricOptions = computed(() => [
  { label: __("Reach"), value: "reach" },
  { label: __("Views"), value: "views" },
  { label: __("Engagements"), value: "engagements" },
]);
const currentMetricLabel = computed(
  () => metricOptions.value.find((o) => o.value === metric.value)?.label ?? ""
);
const metricHint = computed(
  () =>
    ({
      reach: __("People who saw the content each day"),
      views: __("Times the content was played or shown each day"),
      engagements: __("Likes, comments, shares and saves each day"),
    }[metric.value])
);

const chartSeries = computed<WeekLine[]>(() =>
  platforms.value.map((p) => ({
    name: __(p.platform),
    values: social.value?.series[p.platform]?.[metric.value] ?? [],
    color: PLATFORM_COLORS[p.platform],
  }))
);
const hasDaily = computed(() =>
  chartSeries.value.some((line) => line.values.some((v) => v > 0))
);

// -- posts

const postLists = computed(() => {
  const s = social.value;
  if (!s) return [];
  const top = s.posts.slice(0, VISIBLE_POSTS);
  const lists = [
    {
      id: `${ids.content}-top`,
      title: __("Top posts"),
      hint:
        s.post_count > top.length
          ? __(
              "The {0} of {1} posts that reached most",
              String(top.length),
              String(s.post_count)
            )
          : __("{0} posts in this period", String(s.post_count)),
      posts: top,
    },
  ];
  if (s.lowest.length)
    lists.push({
      id: `${ids.content}-lowest`,
      title: __("Lowest posts"),
      hint: __("The {0} posts that reached fewest", String(s.lowest.length)),
      posts: s.lowest,
    });
  return lists;
});

const topKindReach = computed(() =>
  Math.max(0, ...(social.value?.kinds ?? []).map((k) => k.average_reach))
);
function barWidth(value: number, whole: number) {
  return whole ? Math.round((value / whole) * 100) : 0;
}

// thumbnails are Meta's links, which expire; an icon stands in for a broken one
const brokenImages = reactive(new Set<string>());

// -- the content calendar

const deliveryCounts = computed(() => {
  const { summary, tasks } = calendar.value;
  return [
    { label: __("Due"), value: summary.posts },
    { label: __("Published"), value: summary.published },
    {
      label: __("On time"),
      value: summary.on_time_pct == null ? "—" : `${summary.on_time_pct}%`,
    },
    {
      label: __("Missed"),
      value: summary.missed,
      attention: summary.missed > 0,
    },
    { label: __("Still to come"), value: summary.upcoming },
    { label: __("Open tasks"), value: tasks.pending },
    {
      label: __("Overdue tasks"),
      value: tasks.overdue,
      attention: tasks.overdue > 0,
    },
  ];
});

const approvalStages = computed(() =>
  [
    { key: "in_production", label: __("In production") },
    { key: "with_client", label: __("Waiting on the client") },
    { key: "changes_requested", label: __("Changes requested") },
    { key: "with_head", label: __("Waiting on the Digital Marketing Head") },
    { key: "approved", label: __("Approved or scheduled") },
    { key: "published", label: __("Published") },
  ].map((stage) => ({
    ...stage,
    value: calendar.value.approvals[stage.key] ?? 0,
  }))
);

// -- actions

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
  window.open(
    `/api/method/helpdesk.api.client_report.export_pdf?${params}`,
    "_blank"
  );
}
</script>
